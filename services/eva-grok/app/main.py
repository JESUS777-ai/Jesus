""""Eva -> Grok HTTP service. All credentials remain server-side."""
from __future__ import annotations

import hmac
import os
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from .eva_router import route_query
from .grok_client import generate_with_grok
from .messages import record_eva_message, router as messages_router
from .capability_store import list_capability_proposals, decide_capability_proposal
from .tool_workshop import list_tool_specs, decide_tool_spec
from .mcp_server import mcp_asgi_app, mcp_server
from . import x_publishing
from .client_bridge import router as client_bridge_router
from .federation import router as federation_router

limiter = Limiter(key_func=get_remote_address, default_limits=["60/minute"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with mcp_server.session_manager.run():
        yield


app = FastAPI(
    title="Eva -> Grok service",
    version="1.4.0",
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.include_router(messages_router)
app.include_router(client_bridge_router)
app.include_router(federation_router)
app.mount("/mcp", mcp_asgi_app)
bearer = HTTPBearer(auto_error=False)


class CapabilityDecisionRequest(BaseModel):
    decision: str = Field(pattern=r"^(approved|rejected|revoked)$")
    note: str = Field(default="", max_length=1000)


class RouteRequest(BaseModel):
    query: str = Field(min_length=1, max_length=12_000)
    top_k: int = Field(default=2, ge=1, le=4)
    consistency: float = Field(default=1.0, ge=0.0, le=1.0)
    save_to_feed: bool = False


class XApprovalRequest(BaseModel):
    text: str = Field(min_length=1, max_length=280)


def require_service_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    expected = os.environ.get("EVA_SERVICE_TOKEN", "")
    if not expected or credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")
    supplied = credentials.credentials
    if not hmac.compare_digest(expected.encode(), supplied.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")


@app.get("/v1/capabilities/proposals", dependencies=[Depends(require_service_token)])
def get_capability_proposals(status_filter: str | None = None, limit: int = 50) -> dict:
    try:
        return list_capability_proposals(status_filter, limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/capabilities/proposals/{proposal_id}/decision", dependencies=[Depends(require_service_token)])
def decide_capability(proposal_id: str, request: CapabilityDecisionRequest) -> dict:
    try:
        return decide_capability_proposal(proposal_id, request.decision, request.note)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/tools/specifications", dependencies=[Depends(require_service_token)])
def get_tool_specifications(status_filter: str | None = None, limit: int = 50) -> dict:
    try:
        return list_tool_specs(status_filter, limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/tools/specifications/{spec_id}/decision", dependencies=[Depends(require_service_token)])
def decide_tool_specification(spec_id: str, request: CapabilityDecisionRequest) -> dict:
    try:
        return decide_tool_spec(spec_id, request.decision, request.note)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/x/connect", dependencies=[Depends(require_service_token)])
def connect_x() -> dict:
    try:
        return {"authorization_url": x_publishing.start_oauth(), "instructions": "Open this URL while signed into the X account you want Eva to publish from, then approve the requested permissions."}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/v1/x/callback")
def x_oauth_callback(code: str | None = None, state: str | None = None, error: str | None = None) -> dict:
    if error:
        raise HTTPException(status_code=400, detail="X authorization was denied or failed")
    if not code or not state:
        raise HTTPException(status_code=400, detail="Missing OAuth callback parameters")
    try:
        return x_publishing.finish_oauth(code, state)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="X token exchange or account verification failed") from exc


@app.get("/v1/x/status", dependencies=[Depends(require_service_token)])
def x_status() -> dict:
    try:
        return x_publishing.connection_status()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/v1/x/approvals", dependencies=[Depends(require_service_token)])
def approve_x_post(request: XApprovalRequest) -> dict:
    """Owner approves this exact text; the one-use code expires after ten minutes."""
    try:
        return x_publishing.create_approval(request.text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/health")
def health() -> dict:
    return {"ok": True, "service": "eva-grok", "status": "alive"}


@app.post("/v1/route", dependencies=[Depends(require_service_token)])
def route(request: RouteRequest) -> dict:
    context = route_query(request.query, request.top_k, request.consistency)
    try:
        result = generate_with_grok(request.query, context)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The downstream xAI request failed.") from exc

    stored_message = None
    if request.save_to_feed:
        answer = result.get("answer") if isinstance(result, dict) else None
        if not isinstance(answer, str) or not answer.strip():
            raise HTTPException(status_code=502, detail="Grok returned no message to store.")
        stored_message = record_eva_message(
            title=f"Eva response: {request.query[:160]}",
            body=answer,
        )

    return {
        "ok": True,
        "pipeline": ["eva_router", "xai_responses_api"],
        "eva": context,
        "grok": result,
        "stored_message": stored_message,
    }
