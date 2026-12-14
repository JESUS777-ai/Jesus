"""Append-only audit log with a hash chain. Events are not model weights."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

GENESIS = "0" * 64
_DROPPED_FIELDS = {
    "api_key",
    "authorization",
    "password",
    "secret",
    "token",
    "xai_api_key",
    "openai_api_key",
    "app_access_password",
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _chain_hash(prev_hash: str, payload: dict) -> str:
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256((prev_hash + "\n" + body).encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text("", encoding="utf-8")

    def _events(self) -> list[dict]:
        events = []
        text = self.path.read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.strip():
                events.append(json.loads(line))
        return events

    @property
    def head_hash(self) -> str:
        events = self._events()
        if not events:
            return GENESIS
        return events[-1]["hash"]

    @property
    def count(self) -> int:
        return len(self._events())

    def append(self, event: str, fields: dict | None = None) -> dict:
        payload = {"event": event, "at": _now()}
        for key, value in (fields or {}).items():
            if key.lower() in _DROPPED_FIELDS:
                continue
            payload[key] = value
        prev = self.head_hash
        digest = _chain_hash(prev, payload)
        row = {**payload, "prev_hash": prev, "hash": digest}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        return row

    def verify(self) -> None:
        prev = GENESIS
        for index, event in enumerate(self._events()):
            stored_prev = event["prev_hash"]
            stored_hash = event["hash"]
            payload = {k: v for k, v in event.items() if k not in {"prev_hash", "hash"}}
            if stored_prev != prev or stored_hash != _chain_hash(prev, payload):
                raise ValueError(f"Audit chain broke at event {index}")
            prev = stored_hash

    def text(self) -> str:
        return self.path.read_text(encoding="utf-8")
