"""Authenticated two-way bridge between Eva's host and a consumer app.

Chat uses the configured Eva router and the existing xAI provider already deployed
on this service. The separate local GGUF/LoRA host remains an optional future
provider; this bridge never claims those weights are loaded when they are not.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .eva_router import route_query
from .grok_client import generate_with_grok

router = APIRouter(prefix="/v1/client", tags=["eva-client-bridge"])
bearer = HTTPBearer(auto_error=False)
_store_lock = threading.RLock()
_message_id = re.compile(r"^[0-9a-f]{32}$")
_max_outbox_items = 5000


class HistoryTurn(BaseModel):
    user: str = Field(default="", max_length=4000)
    assistant: str = Field(default="", max_length=4000)


class ClientChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    history: list[HistoryTurn] = Field(default_factory=list, max_length=12)


class OutboundMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)


def _secret(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if len(value) < 32:
        raise HTTPException(status_code=503, detail=f"{name} must be configured as a 32+ character secret")
    return value


def require_client(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
    # Preserve the existing client token while allowing a dedicated Coordinator
    # credential. This avoids rotating or breaking other existing clients.
    expected_tokens = [
        os.environ.get("EVA_CLIENT_API_TOKEN", "").strip(),
        os.environ.get("EVA_COORDINATOR_API_TOKEN", "").strip(),
    ]
    expected_tokens = [token for token in expected_tokens if len(token) >= 32]
    if not expected_tokens:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="A 32+ character Eva client token must be configured",
        )
    supplied = credentials.credentials if credentials else ""
    if not supplied or not any(hmac.compare_digest(token, supplied) for token in expected_tokens):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")


def require_host_push(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
    expected = _secret("EVA_HOST_PUSH_TOKEN")
    supplied = credentials.credentials if credentials else ""
    if not supplied or not hmac.compare_digest(expected, supplied):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")


def _store_path() -> Path:
    return Path(os.environ.get("EVA_CLIENT_OUTBOX_PATH", "/var/lib/eva/client-outbox.json"))


def _read_store() -> list[dict[str, Any]]:
    path = _store_path()
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("Eva client outbox could not be read") from exc
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise RuntimeError("Eva client outbox has an invalid format")
    return rows


def _write_store(rows: list[dict[str, Any]]) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(rows, stream, ensure_ascii=False, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def enqueue_for_client(message: str) -> dict[str, str]:
    """Internal helper for trusted Eva app code to enqueue a message for its client."""
    text = message.strip()
    if not text or len(text) > 12000:
        raise ValueError("message must contain 1-12,000 characters")
    row = {
        "id": uuid.uuid4().hex,
        "message": text,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "acknowledged_at": None,
    }
    with _store_lock:
        rows = _read_store()
        if len(rows) >= _max_outbox_items:
            rows = [item for item in rows if item.get("acknowledged_at") is None]
            if len(rows) >= _max_outbox_items:
                raise RuntimeError("Eva client outbox is full; pending messages were preserved")
        rows.append(row)
        _write_store(rows)
    return {"id": row["id"], "created_at": row["created_at"]}


def _chat_with_eva(message: str, history: list[HistoryTurn]) -> dict[str, Any]:
    """Route chat through the already-configured Eva -> xAI provider path."""
    history_text = "\n".join(
        f"User: {turn.user}\nAssistant: {turn.assistant}"
        for turn in history[-12:] if turn.user or turn.assistant
    )
    query = f"Recent conversation (context only):\n{history_text}\n\nCurrent user message:\n{message}" if history_text else message
    context = route_query(query, top_k=2, consistency=1.0)
    result = generate_with_grok(query, context)
    answer = result.get("answer") if isinstance(result, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("Eva provider returned no text output")
    return {
        "ok": True,
        "host": "eva",
        "reply": answer.strip()[:12000],
        "providers": {"routing": "eva-past-maximum", "inference": "xai-api"},
        "eva_model": result.get("model", "configured-xai-model"),
        "eva_routing": context,
    }


@router.post("/chat", dependencies=[Depends(require_client)])
def client_chat(request: ClientChatRequest) -> dict[str, Any]:
    """Consumer app -> Eva specialist routing -> configured xAI inference -> consumer."""
    try:
        return _chat_with_eva(request.message.strip(), request.history)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Eva inference provider is unavailable.") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Eva inference request failed.") from exc


@router.post("/outbound", dependencies=[Depends(require_host_push)])
def client_outbound(request: OutboundMessageRequest) -> dict[str, Any]:
    """Trusted Eva app process can queue an asynchronous message for the client host."""
    try:
        queued = enqueue_for_client(request.message)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"accepted": True, **queued}


@router.get("/inbox", dependencies=[Depends(require_client)])
def client_inbox(limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
    """Consumer app polls Eva-originated messages that have not been acknowledged."""
    with _store_lock:
        rows = _read_store()
    pending = [row for row in rows if row.get("acknowledged_at") is None][:limit]
    return {"messages": [
        {"id": row["id"], "message": row["message"], "created_at": row["created_at"]}
        for row in pending
    ]}


@router.post("/inbox/{message_id}/ack", dependencies=[Depends(require_client)])
def acknowledge_client_message(message_id: str) -> dict[str, Any]:
    if not _message_id.fullmatch(message_id):
        raise HTTPException(status_code=400, detail="Invalid message ID")
    with _store_lock:
        rows = _read_store()
        for row in rows:
            if row.get("id") == message_id and row.get("acknowledged_at") is None:
                row["acknowledged_at"] = datetime.now(timezone.utc).isoformat()
                _write_store(rows)
                return {"acknowledged": True, "id": message_id}
    raise HTTPException(status_code=404, detail="Pending message not found")
