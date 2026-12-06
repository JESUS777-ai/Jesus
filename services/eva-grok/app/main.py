"""Eva -> Grok HTTP service. All credentials remain server-side."""
from __future__ import annotations

import hmac
import os
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, status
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
from .mcp_server import mcp_asgi_app, mcp_server

limiter = Limiter(key_func=get_remote_address, default_limits=["60/minute"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Mounted ASGI sub-app lifespans are not entered by FastAPI. Start MCP's
    # session manager explicitly for the lifetime of this host application.
    async with mcp_server.session_manager.run():
        yield


app = FastAPI(
    title="Eva -> Grok service",
    version="1.2.0",
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.include_router(messages_router)
app.mount("/mcp", mcp_asgi_app)
bearer = HTTPBearer(auto_error=False)


class CapabilityDecisionRequest(BaseModel):
    decision: str = Field(pattern='^(approved|rejected|revoked)
    query: str = Field(min_length=1, max_length=12_000)
    top_k: int = Field(default=2, ge=1, le=4)
    consistency: float = Field(default=1.0, ge=0.0, le=1.0)
    save_to_feed: bool = False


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
    """Owner-authenticated review queue. Eva's MCP interface is read/propose only."""
    try:
        return list_capability_proposals(status_filter, limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/capabilities/proposals/{proposal_id}/decision", dependencies=[Depends(require_service_token)])
def decide_capability(proposal_id: str, request: CapabilityDecisionRequest) -> dict:
    """Owner-authenticated decision endpoint; approval records consent but never runs code."""
    try:
        return decide_capability_proposal(proposal_id, request.decision, request.note)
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
)
    note: str = Field(default='', max_length=1000)


class RouteRequest(BaseModel):
    query: str = Field(min_length=1, max_length=12_000)
    top_k: int = Field(default=2, ge=1, le=4)
    consistency: float = Field(default=1.0, ge=0.0, le=1.0)
    save_to_feed: bool = False


def require_service_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    expected = os.environ.get("EVA_SERVICE_TOKEN", "")
    if not expected or credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")
    supplied = credentials.credentials
    if not hmac.compare_digest(expected.encode(), supplied.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")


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
