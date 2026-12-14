"""SQLite memory store.

This is a log of messages and notes. It is not model weights, it does not
change a model's parameters, and loading it does not restore anyone's identity.

Opening an older database adds columns. Rows are kept. A created_at that is
already stored is left as it is. A blank created_at is filled with the
migration clock. last_recalled_at starts equal to created_at, and recall_count
starts at 0, which means the row has not been recalled yet.
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from pathlib import Path

from ..db import connect, immediate
from .place import DEFAULT_PLACE_BOOST, DEFAULT_PLACE_KIND_BOOST, PLACE_KINDS
from .temporal import (
    DEFAULT_HALF_LIFE_DAYS,
    DEFAULT_SALIENCE,
    DEFAULT_SALIENCE_PROTECTION,
    DEFAULT_SPACING_BONUS,
    DEFAULT_TIMEZONE,
    as_utc,
    elapsed_line,
    format_timestamp,
    parse_timestamp,
    resolve_salience,
    salience_for,
    score_memory,
    utc_now,
)

RECORD_CLASS = "memory"
LOCAL_USER = "local"


def _setting_float(explicit: float | None, env_name: str, default: float) -> float:
    if explicit is not None:
        return float(explicit)
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        return default
    return float(raw)


def _setting_text(explicit: str | None, env_name: str, default: str) -> str:
    if explicit is not None and explicit.strip():
        return explicit.strip()
    raw = os.environ.get(env_name, "").strip()
    return raw or default


class MemoryStore:
    """Persistent records for this runtime. record_class is always 'memory'."""

    def __init__(
        self,
        path: Path,
        *,
        clock=None,
        half_life_days: float | None = None,
        protection: float | None = None,
        spacing_bonus: float | None = None,
        timezone_name: str | None = None,
        place_boost: float | None = None,
        place_kind_boost: float | None = None,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._clock = clock or utc_now
        self.half_life_days = _setting_float(half_life_days, "EVA_MEMORY_HALF_LIFE_DAYS", DEFAULT_HALF_LIFE_DAYS)
        self.protection = _setting_float(protection, "EVA_MEMORY_SALIENCE_PROTECTION", DEFAULT_SALIENCE_PROTECTION)
        self.spacing_bonus = _setting_float(spacing_bonus, "EVA_MEMORY_SPACING_BONUS", DEFAULT_SPACING_BONUS)
        self.timezone_name = _setting_text(timezone_name, "EVA_TIMEZONE", DEFAULT_TIMEZONE)
        self.place_boost = _setting_float(place_boost, "EVA_MEMORY_PLACE_BOOST", DEFAULT_PLACE_BOOST)
        self.place_kind_boost = _setting_float(
            place_kind_boost, "EVA_MEMORY_PLACE_KIND_BOOST", DEFAULT_PLACE_KIND_BOOST
        )
        self._db = connect(self.path)
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                identity_version TEXT NOT NULL,
                provider TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                user_id TEXT NOT NULL DEFAULT 'local',
                current_place TEXT,
                current_place_kind TEXT,
                current_place_source TEXT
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
                    CHECK (record_class = 'memory'),
                last_recalled_at TEXT,
                recall_count INTEGER NOT NULL DEFAULT 0,
                salience REAL NOT NULL DEFAULT 0.35,
                place TEXT,
                place_kind TEXT
            );
            """
        )
        with immediate(self._db):
            self._migrate()

    def close(self) -> None:
        self._db.close()

    def now(self) -> datetime:
        value = self._clock()
        if isinstance(value, str):
            return parse_timestamp(value)
        return as_utc(value)

    def create_session(
        self,
        *,
        identity_version: str,
        provider: str,
        title: str = "",
        user_id: str = LOCAL_USER,
    ) -> str:
        session_id = uuid.uuid4().hex
        with immediate(self._db):
            self._db.execute(
                """
                INSERT INTO sessions (id, created_at, identity_version, provider, title, user_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (session_id, format_timestamp(self.now()), identity_version, provider, title, user_id or LOCAL_USER),
            )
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
        salience: float | None = None,
        place: str | None = None,
        place_kind: str | None = None,
    ) -> str:
        if record_class != RECORD_CLASS:
            raise ValueError(
                "This store records memory only. It does not store model weights."
            )
        if kind not in {"message", "note"}:
            raise ValueError("kind must be message or note")
        record_id = uuid.uuid4().hex
        created = format_timestamp(self.now())
        weight = resolve_salience(content, salience)
        if place_kind is not None and place_kind not in PLACE_KINDS:
            raise ValueError("place_kind must be home, outdoors, church, travel, other, or sound")
        stored_place = " ".join(place.split()) if place and place.strip() else None
        with immediate(self._db):
            self._db.execute(
                """
                INSERT INTO records (
                    id, created_at, session_id, kind, role, content, source,
                    identity_version, record_class, last_recalled_at, recall_count, salience,
                    place, place_kind
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    created,
                    session_id,
                    kind,
                    role,
                    content,
                    source,
                    identity_version,
                    RECORD_CLASS,
                    created,
                    0,
                    weight,
                    stored_place,
                    place_kind if stored_place else None,
                ),
            )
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
        rows = self._db.execute("SELECT * FROM records ORDER BY rowid").fetchall()
        return [dict(row) for row in rows]

    def count_records(self) -> int:
        row = self._db.execute("SELECT COUNT(*) AS n FROM records").fetchone()
        return int(row["n"])

    def session_by_title(self, title: str) -> str | None:
        row = self._db.execute(
            "SELECT id FROM sessions WHERE title = ? ORDER BY rowid DESC LIMIT 1",
            (title,),
        ).fetchone()
        if row is None:
            return None
        return str(row["id"])

    def mark_recalled(self, record_id: str, *, now: datetime | None = None) -> dict:
        """Restart this row's decay clock and add one to recall_count."""
        stamp = format_timestamp(now or self.now())
        with immediate(self._db):
            cursor = self._db.execute(
                """
                UPDATE records
                SET last_recalled_at = ?, recall_count = recall_count + 1
                WHERE id = ?
                """,
                (stamp, record_id),
            )
            if cursor.rowcount != 1:
                raise KeyError(f"Unknown memory {record_id}")
            row = self._db.execute("SELECT * FROM records WHERE id = ?", (record_id,)).fetchone()
        return dict(row)

    def set_session_place(
        self,
        session_id: str,
        place: str,
        place_kind: str,
        source: str,
    ) -> None:
        """Remember a place the user stated or passed in. Does not look anything up."""
        if place_kind not in PLACE_KINDS:
            raise ValueError("place_kind must be home, outdoors, church, travel, other, or sound")
        if source not in {"stated", "explicit"}:
            raise ValueError("place source must be stated or explicit")
        with immediate(self._db):
            cursor = self._db.execute(
                """
                UPDATE sessions
                SET current_place = ?, current_place_kind = ?, current_place_source = ?
                WHERE id = ?
                """,
                (place, place_kind, source, session_id),
            )
            if cursor.rowcount != 1:
                raise KeyError(f"Unknown session {session_id}")

    def last_time_at_place(self, user_id: str, place: str, *, now: datetime | None = None) -> datetime | None:
        """Latest stored message at this label, at or before the clock. None if none."""
        from .place import normalize_place

        moment = as_utc(now or self.now())
        target = normalize_place(place)
        if not target:
            return None
        latest: datetime | None = None
        rows = self._db.execute(
            """
            SELECT records.created_at, records.place
            FROM records
            JOIN sessions ON sessions.id = records.session_id
            WHERE sessions.user_id = ? AND records.kind = 'message' AND records.place IS NOT NULL
            """,
            (user_id,),
        ).fetchall()
        for row in rows:
            if normalize_place(str(row["place"])) != target:
                continue
            try:
                stamp = parse_timestamp(str(row["created_at"]))
            except ValueError:
                continue
            if stamp <= moment and (latest is None or stamp > latest):
                latest = stamp
        return latest

    def rank(
        self,
        *,
        user_id: str = LOCAL_USER,
        query: str | None = None,
        now: datetime | None = None,
        limit: int | None = None,
        current_place: str | None = None,
        current_place_kind: str | None = None,
    ) -> list[dict]:
        """Score this user's records. Highest score first. Does not mark a recall."""
        moment = now or self.now()
        ranked = []
        for record in self._records_for_user(user_id):
            created = parse_timestamp(record["created_at"])
            recalled = parse_timestamp(record["last_recalled_at"]) if record.get("last_recalled_at") else None
            parts = score_memory(
                content=record["content"],
                created_at=created,
                last_recalled_at=recalled,
                recall_count=int(record["recall_count"] or 0),
                salience=float(record["salience"]),
                now=moment,
                query=query,
                half_life_days=self.half_life_days,
                protection=self.protection,
                spacing_bonus=self.spacing_bonus,
                memory_place=record.get("place"),
                memory_place_kind=record.get("place_kind"),
                current_place=current_place,
                current_place_kind=current_place_kind,
                place_boost=self.place_boost,
                place_kind_boost=self.place_kind_boost,
            )
            ranked.append({**record, **parts})
        ranked.sort(key=lambda item: (-item["score"], item["created_at"], item["id"]))
        if limit is not None:
            return ranked[:limit]
        return ranked

    def records_for_user(self, user_id: str) -> list[dict]:
        return self._records_for_user(user_id)

    def previous_interaction_at(self, user_id: str, *, now: datetime | None = None) -> datetime | None:
        moment = now or self.now()
        previous, _future = self._interaction_bounds(user_id, moment)
        return previous

    def elapsed_context(self, user_id: str, *, now: datetime | None = None) -> str:
        moment = now or self.now()
        previous, future = self._interaction_bounds(user_id, moment)
        return elapsed_line(previous, moment, self.timezone_name, future=future)

    def export_jsonl(self) -> str:
        lines = []
        for record in self.list_records():
            if record["record_class"] != RECORD_CLASS:
                raise RuntimeError("Refusing to export a non-memory record.")
            lines.append(json.dumps(record, ensure_ascii=False, sort_keys=True))
        return ("\n".join(lines) + "\n") if lines else ""

    def _migrate(self) -> None:
        """Add missing columns. Never delete rows."""
        before = len(self.list_records()) if self._table_exists("records") else 0
        session_columns = self._columns("sessions")
        if "user_id" not in session_columns:
            self._db.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT NOT NULL DEFAULT 'local'")
        if "current_place" not in session_columns:
            self._db.execute("ALTER TABLE sessions ADD COLUMN current_place TEXT")
        if "current_place_kind" not in session_columns:
            self._db.execute("ALTER TABLE sessions ADD COLUMN current_place_kind TEXT")
        if "current_place_source" not in session_columns:
            self._db.execute("ALTER TABLE sessions ADD COLUMN current_place_source TEXT")
        record_columns = self._columns("records")
        added_salience = "salience" not in record_columns
        if "last_recalled_at" not in record_columns:
            self._db.execute("ALTER TABLE records ADD COLUMN last_recalled_at TEXT")
        if "recall_count" not in record_columns:
            self._db.execute("ALTER TABLE records ADD COLUMN recall_count INTEGER NOT NULL DEFAULT 0")
        if added_salience:
            self._db.execute(
                "ALTER TABLE records ADD COLUMN salience REAL NOT NULL DEFAULT 0.35"
            )
        if "place" not in record_columns:
            self._db.execute("ALTER TABLE records ADD COLUMN place TEXT")
        if "place_kind" not in record_columns:
            self._db.execute("ALTER TABLE records ADD COLUMN place_kind TEXT")
        migration_stamp = format_timestamp(self.now())
        self._db.execute(
            """
            UPDATE records
            SET created_at = ?
            WHERE created_at IS NULL OR TRIM(created_at) = ''
            """,
            (migration_stamp,),
        )
        self._db.execute(
            """
            UPDATE records
            SET last_recalled_at = created_at
            WHERE last_recalled_at IS NULL OR TRIM(last_recalled_at) = ''
            """
        )
        self._db.execute(
            """
            UPDATE records
            SET recall_count = 0
            WHERE recall_count IS NULL
            """
        )
        if added_salience:
            rows = self._db.execute("SELECT id, content FROM records").fetchall()
            for row in rows:
                self._db.execute(
                    "UPDATE records SET salience = ? WHERE id = ?",
                    (salience_for(row["content"] or ""), row["id"]),
                )
        after = len(self.list_records()) if self._table_exists("records") else 0
        if after < before:
            raise RuntimeError("Memory migration removed rows. That is not allowed.")

    def _table_exists(self, name: str) -> bool:
        row = self._db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (name,),
        ).fetchone()
        return row is not None

    def _columns(self, table: str) -> set[str]:
        return {row[1] for row in self._db.execute(f"PRAGMA table_info({table})")}

    def _records_for_user(self, user_id: str) -> list[dict]:
        rows = self._db.execute(
            """
            SELECT records.*
            FROM records
            LEFT JOIN sessions ON sessions.id = records.session_id
            WHERE sessions.user_id = ?
               OR (records.session_id IS NULL AND ? = ?)
            ORDER BY records.rowid
            """,
            (user_id, user_id, LOCAL_USER),
        ).fetchall()
        return [dict(row) for row in rows]

    def _interaction_bounds(self, user_id: str, now: datetime) -> tuple[datetime | None, datetime | None]:
        rows = self._db.execute(
            """
            SELECT records.created_at
            FROM records
            JOIN sessions ON sessions.id = records.session_id
            WHERE sessions.user_id = ? AND records.kind = 'message'
            """,
            (user_id,),
        ).fetchall()
        moment = as_utc(now)
        previous: datetime | None = None
        future: datetime | None = None
        for row in rows:
            raw = row["created_at"]
            if not raw or not str(raw).strip():
                continue
            try:
                stamp = parse_timestamp(str(raw))
            except ValueError:
                continue
            if stamp <= moment and (previous is None or stamp > previous):
                previous = stamp
            elif stamp > moment and (future is None or stamp > future):
                future = stamp
        return previous, future
