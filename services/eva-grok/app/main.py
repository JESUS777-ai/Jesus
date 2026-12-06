"""Eva -> Grok HTTP service. All credentials remain server-side."""
from __future__ import annotations

import hmac
import os
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .eva_router import route_query
from .grok_client import generate_with_grok

app = FastAPI(
    title="Eva -> Grok service",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
)
bearer = HTTPBearer(auto_error=False)


class RouteRequest(BaseModel):
    query: str = Field(min_length=1, max_length=12_000)
    top_k: int = Field(default=2, ge=1, le=4)
    consistency: float = Field(default=1.0, ge=0.0, le=1.0)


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
        # Configuration errors are safe to return; never include provider payloads or keys.
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        # Avoid returning provider internals, request headers, or credentials.
        raise HTTPException(status_code=502, detail="The downstream xAI request failed.") from exc

    return {
        "ok": True,
        "pipeline": ["eva_router", "xai_responses_api"],
        "eva": context,
        "grok": result,
    }
