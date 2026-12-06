"""Public, read-only feed of messages recorded as Eva-generated."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, HttpUrl

router = APIRouter(prefix="/v1", tags=["eva-generated-messages"])
MESSAGES_PATH = Path(__file__).resolve().parent.parent / "data" / "approved_messages.json"


class EvaGeneratedMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    timestamp: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=12000)
    scripture_references: list[str] = Field(default_factory=list, max_length=30)
    attribution: str = Field(min_length=1, max_length=200)
    source_url: HttpUrl
    generated_by: Literal["eva"]


def _load_eva_generated_messages() -> list[EvaGeneratedMessage]:
    try:
        raw = json.loads(MESSAGES_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError("message store must be a JSON array")
        # A record is included when it exists in the store and declares Eva as
        # its generator. This is provenance metadata, not a separate approval.
        generated_records = [
            item for item in raw
            if isinstance(item, dict) and item.get("generated_by") == "eva"
        ]
        return [EvaGeneratedMessage.model_validate(item) for item in generated_records]
    except FileNotFoundError:
        return []
    except Exception as exc:
        # Fail closed without exposing file paths or stored message contents.
        raise HTTPException(status_code=503, detail="Eva message feed is temporarily unavailable.") from exc


@router.get("/messages")
def list_messages(
    limit: int = Query(default=20, ge=1, le=100),
    cursor: int = Query(default=0, ge=0),
) -> dict:
    messages = _load_eva_generated_messages()
    page = messages[cursor : cursor + limit]
    next_cursor = cursor + limit if cursor + limit < len(messages) else None
    return {
        "messages": [message.model_dump(mode="json") for message in page],
        "next_cursor": next_cursor,
    }


@router.get("/messages/{message_id}")
def get_message(message_id: str) -> dict:
    for message in _load_eva_generated_messages():
        if message.id == message_id:
            return message.model_dump(mode="json")
    raise HTTPException(status_code=404, detail="Message not found")
