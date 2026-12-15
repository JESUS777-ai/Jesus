"""Authenticated HTTP endpoints for the Eva <-> GPT-6 model bridge."""
from __future__ import annotations

import asyncio
import hmac
import os
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .model_bridge import ask_eva, ask_gpt6, bridge_status

router = APIRouter(prefix="/v1/bridge", tags=["model-bridge"])
bearer = HTTPBearer(auto_error=False)


def require_bridge_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    expected = os.environ.get("EVA_SERVICE_TOKEN", "")
    supplied = credentials.credentials if credentials else ""
    if not expected or not supplied or not hmac.compare_digest(expected.encode(), supplied.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")


class HistoryTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class BridgeRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    history: list[HistoryTurn] = Field(default_factory=list, max_length=12)
    provider: Literal["eva", "gpt6", "both"] = "eva"
    max_output_tokens: int = Field(default=900, ge=1, le=1200)


def _history(request: BridgeRequest) -> list[dict[str, str]]:
    return [turn.model_dump() for turn in request.history]


@router.get("/status", dependencies=[Depends(require_bridge_token)])
def get_bridge_status() -> dict:
    return {"ok": True, "bridge": bridge_status()}


@router.post("/chat", dependencies=[Depends(require_bridge_token)])
async def bridge_chat(request: BridgeRequest) -> dict:
    history = _history(request)
    try:
        if request.provider == "eva":
            return await ask_eva(request.message, history, request.max_output_tokens)
        if request.provider == "gpt6":
            return await ask_gpt6(request.message, history, request.max_output_tokens)
        eva_result, gpt6_result = await asyncio.gather(
            ask_eva(request.message, history, request.max_output_tokens),
            ask_gpt6(request.message, history, request.max_output_tokens),
        )
        return {"ok": True, "provider": "parallel-comparison", "eva": eva_result, "gpt6": gpt6_result}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
