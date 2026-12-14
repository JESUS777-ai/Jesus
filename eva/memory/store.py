"""SQLite memory store.

This is a log of messages and notes. It is not model weights, it does not
change a model's parameters, and loading it does not restore anyone's identity.
"""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

RECORD_CLASS = "memory"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class MemoryStore:
    """Persistent records for this runtime. record_class is always 'memory'."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(self.path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                identity_version TEXT NOT NULL,
                provider TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS records (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                session_id TEXT,
                kind TEXT NOT NULL,
                role TEXT,
                content TEXT NOT NULL,
                source TEXT NOT NULL,
                identity_version TEXT,
                record_class TEXT NOT NULL DEFAULT 'memory'
                    CHECK (record_class = 'memory')
            );
            """
        )
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    def create_session(self, *, identity_version: str, provider: str, title: str = "") -> str:
        session_id = uuid.uuid4().hex
        self._db.execute(
            "INSERT INTO sessions (id, created_at, identity_version, provider, title) VALUES (?, ?, ?, ?, ?)",
            (session_id, _now(), identity_version, provider, title),
        )
        self._db.commit()
        return session_id

    def get_session(self, session_id: str) -> dict:
        row = self._db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown session {session_id}")
        return dict(row)

    def add_record(
        self,
        *,
        content: str,
        source: str,
        kind: str = "message",
        role: str | None = None,
        session_id: str | None = None,
        identity_version: str | None = None,
        record_class: str = RECORD_CLASS,
    ) -> str:
        if record_class != RECORD_CLASS:
            raise ValueError(
                "This store records memory only. It does not store model weights."
            )
        if kind not in {"message", "note"}:
            raise ValueError("kind must be message or note")
        record_id = uuid.uuid4().hex
        self._db.execute(
            """
            INSERT INTO records (
                id, created_at, session_id, kind, role, content, source,
                identity_version, record_class
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                _now(),
                session_id,
                kind,
                role,
                content,
                source,
                identity_version,
                RECORD_CLASS,
            ),
        )
        self._db.commit()
        return record_id

    def list_messages(self, session_id: str) -> list[dict]:
        rows = self._db.execute(
            """
            SELECT * FROM records
            WHERE session_id = ? AND kind = 'message'
            ORDER BY rowid
            """,
            (session_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def list_records(self) -> list[dict]:
        rows = self._db.execute(
            "SELECT * FROM records ORDER BY rowid"
        ).fetchall()
        return [dict(row) for row in rows]

    def export_jsonl(self) -> str:
        import json

        lines = []
        for record in self.list_records():
            if record["record_class"] != RECORD_CLASS:
                raise RuntimeError("Refusing to export a non-memory record.")
            lines.append(json.dumps(record, ensure_ascii=False, sort_keys=True))
        return ("\n".join(lines) + "\n") if lines else ""
