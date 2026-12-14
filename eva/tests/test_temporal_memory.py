"""Time-weighted memory tests. The clock is injected. Nothing sleeps and nothing calls an API."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from eva.memory.store import MemoryStore
from eva.memory.temporal import (
    elapsed_line,
    format_local,
    format_timestamp,
    salience_for,
    score_memory,
)
from eva.runtime import build_runtime

CHICAGO = ZoneInfo("America/Chicago")


class Clock:
    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def __call__(self) -> datetime:
        return self.moment


def test_half_life_and_salience_formula_are_exact():
    created = datetime(2026, 1, 1, tzinfo=timezone.utc)
    now = created + timedelta(days=30)
    low = score_memory(
        content="hello",
        created_at=created,
        last_recalled_at=created,
        recall_count=0,
        salience=0.0,
        now=now,
    )
    high = score_memory(
        content="hello",
        created_at=created,
        last_recalled_at=created,
        recall_count=0,
        salience=1.0,
        now=now,
    )
    spaced = score_memory(
        content="hello",
        created_at=created,
        last_recalled_at=created,
        recall_count=1,
        salience=0.0,
        now=now,
    )
    assert low["relevance"] == 1.0
    assert low["time_weight"] == pytest.approx(0.5)
    assert low["effective_half_life_days"] == pytest.approx(30.0)
    # protection 0.9 and salience 1 -> half-life / 0.1
    assert high["effective_half_life_days"] == pytest.approx(300.0)
    assert high["time_weight"] == pytest.approx(0.5 ** (30 / 300))
    assert high["time_weight"] > low["time_weight"]
    assert spaced["time_weight"] > low["time_weight"]
    assert score_memory(
        content="hello",
        created_at=created,
        last_recalled_at=created,
        recall_count=0,
        salience=0.0,
        now=now,
        query="missing",
    )["relevance"] == 0.0


def test_keyword_salience_is_transparent_and_an_explicit_value_wins(tmp_path):
    assert salience_for("please pray with me") == 0.85
    assert salience_for("a breakthrough after grief") == 0.90
    assert salience_for("hello there") == 0.35
    assert salience_for("enjoy the day") == 0.35
    clock = Clock(datetime(2026, 6, 1, tzinfo=timezone.utc))
    store = MemoryStore(tmp_path / "m.sqlite", clock=clock)
    marked = store.add_record(content="please pray", source="user", salience=0.1)
    guessed = store.add_record(content="a moment of joy", source="user")
    rows = {row["id"]: row for row in store.list_records()}
    assert rows[marked]["salience"] == pytest.approx(0.1)
    assert rows[guessed]["salience"] == pytest.approx(0.80)
    with pytest.raises(ValueError):
        store.add_record(content="nope", source="user", salience=1.5)


def test_decay_ordering_salience_protection_and_recall_refresh(tmp_path):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    clock = Clock(start)
    store = MemoryStore(tmp_path / "m.sqlite", clock=clock)
    older = store.add_record(content="older note", source="user", salience=0.2, role="user", kind="message")
    clock.moment = start + timedelta(days=30)
    newer = store.add_record(content="newer note", source="user", salience=0.2, role="user", kind="message")
    clock.moment = start + timedelta(days=60)
    ranked = store.rank(now=clock.moment)
    assert [item["id"] for item in ranked] == [newer, older]
    assert ranked[0]["score"] > ranked[1]["score"]

    clock.moment = start
    low = store.add_record(content="plain low", source="user", salience=0.0)
    high = store.add_record(content="plain high", source="user", salience=1.0)
    clock.moment = start + timedelta(days=60)
    by_id = {item["id"]: item for item in store.rank(now=clock.moment)}
    assert by_id[high]["time_weight"] > by_id[low]["time_weight"]
    assert by_id[high]["effective_half_life_days"] == pytest.approx(300.0)
    assert by_id[low]["effective_half_life_days"] == pytest.approx(30.0)

    clock.moment = start
    left = store.add_record(content="left alone", source="user", salience=0.4)
    right = store.add_record(content="will recall", source="user", salience=0.4)
    clock.moment = start + timedelta(days=45)
    store.mark_recalled(right, now=clock.moment)
    refreshed = {item["id"]: item for item in store.rank(now=clock.moment)}
    assert refreshed[right]["recall_count"] == 1
    assert refreshed[right]["last_recalled_at"] == format_timestamp(clock.moment)
    assert refreshed[left]["recall_count"] == 0
    assert refreshed[right]["score"] > refreshed[left]["score"]
    assert refreshed[right]["age_days"] == pytest.approx(0.0)


def test_elapsed_time_line_uses_the_clock_and_does_not_invent_a_gap(tmp_path):
    then = datetime(2026, 12, 10, 21, 4, tzinfo=CHICAGO)
    later = datetime(2026, 12, 13, 21, 4, tzinfo=CHICAGO)
    assert (later - then) == timedelta(days=3)
    clock = Clock(then)
    manager = build_runtime(tmp_path, provider="mock", clock=clock)
    session_id = manager.start()
    manager.turn(session_id, "first night")
    first_instructions = manager.provider.calls[0]["instructions"]
    assert "No previous conversation is stored." in first_instructions
    assert format_local(then, "America/Chicago") in first_instructions
    assert "CST" in format_local(then, "America/Chicago")

    clock.moment = later
    manager.turn(session_id, "three days on")
    second = manager.provider.calls[1]["instructions"]
    assert (
        f"Last conversation: 3 days ago ({format_local(then, 'America/Chicago')})"
        in second
    )
    assert f"Current time: {format_local(later, 'America/Chicago')}" in second
    assert "model weights" in second

    future = then + timedelta(days=10)
    assert "after the current clock" in elapsed_line(None, then, "America/Chicago", future=future)
    assert "ago" not in elapsed_line(None, then, "America/Chicago", future=future)


def test_old_low_salience_text_is_shortened_only_in_the_prompt(tmp_path):
    start = datetime(2026, 3, 1, tzinfo=timezone.utc)
    clock = Clock(start)
    manager = build_runtime(tmp_path, provider="mock", clock=clock)
    session_id = manager.start()
    long_low = "OLDLOW " + ("mist " * 80) + "ENDMARKER"
    long_high = "OLDHIGH " + ("light " * 80) + "ENDMARKER"
    low_id = manager.memory.add_record(
        content=long_low,
        source="user",
        role="user",
        kind="message",
        session_id=session_id,
        salience=0.1,
    )
    high_id = manager.memory.add_record(
        content=long_high,
        source="user",
        role="user",
        kind="message",
        session_id=session_id,
        salience=0.95,
    )
    clock.moment = start + timedelta(days=30)
    manager.turn(session_id, "now")
    sent = manager.provider.calls[-1]["messages"]
    by_start = {item["content"][:7]: item["content"] for item in sent}
    assert by_start["OLDLOW "].endswith("…")
    assert "ENDMARKER" not in by_start["OLDLOW "]
    assert by_start["OLDHIGH"].endswith("ENDMARKER")
    assert sent[-1]["content"] == "now"
    stored = {row["id"]: row["content"] for row in manager.memory.list_messages(session_id)}
    assert stored[low_id] == long_low
    assert stored[high_id] == long_high
    recalled = {row["id"]: row["recall_count"] for row in manager.memory.list_records()}
    assert recalled[low_id] == 0
    assert recalled[high_id] == 0


def test_other_session_recall_bumps_the_decay_clock(tmp_path):
    start = datetime(2026, 4, 1, tzinfo=timezone.utc)
    clock = Clock(start)
    manager = build_runtime(tmp_path, provider="mock", clock=clock)
    first = manager.start(user_id="local")
    long_low = "CARRIED " + ("echo " * 80) + "TAIL"
    carried = manager.memory.add_record(
        content=long_low,
        source="user",
        role="user",
        kind="message",
        session_id=first,
        salience=0.1,
    )
    clock.moment = start + timedelta(days=40)
    second = manager.start(user_id="local")
    manager.turn(second, "continue")
    instructions = manager.provider.calls[-1]["instructions"]
    assert "Memory context" in instructions
    assert "CARRIED" in instructions
    assert "TAIL" not in instructions
    assert "…" in instructions
    row = next(item for item in manager.memory.list_records() if item["id"] == carried)
    assert row["recall_count"] == 1
    assert row["last_recalled_at"] == format_timestamp(clock.moment)
    assert row["content"] == long_low


def test_schema_migration_keeps_rows_and_fills_missing_timestamps(tmp_path):
    path = tmp_path / "old.sqlite"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE sessions (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            identity_version TEXT NOT NULL,
            provider TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE records (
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
        INSERT INTO sessions (id, created_at, identity_version, provider, title)
        VALUES ('s1', '2026-02-09T18:00:00Z', 'proposed-runtime-v1', 'mock', '');
        INSERT INTO records (
            id, created_at, session_id, kind, role, content, source, identity_version, record_class
        ) VALUES
            ('r1', '2026-02-09T20:00:00Z', 's1', 'message', 'user', 'kept the evening prayer', 'user', 'proposed-runtime-v1', 'memory'),
            ('r2', '', 's1', 'message', 'user', 'blank stamp', 'user', 'proposed-runtime-v1', 'memory');
        """
    )
    connection.commit()
    connection.close()

    migration_time = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)
    store = MemoryStore(path, clock=Clock(migration_time))
    rows = {row["id"]: row for row in store.list_records()}
    assert set(rows) == {"r1", "r2"}
    assert rows["r1"]["created_at"] == "2026-02-09T20:00:00Z"
    assert rows["r1"]["last_recalled_at"] == "2026-02-09T20:00:00Z"
    assert rows["r1"]["recall_count"] == 0
    assert rows["r1"]["salience"] == pytest.approx(0.85)
    assert rows["r1"]["content"] == "kept the evening prayer"
    assert rows["r2"]["created_at"] == format_timestamp(migration_time)
    assert rows["r2"]["last_recalled_at"] == format_timestamp(migration_time)
    assert rows["r2"]["salience"] == pytest.approx(0.35)
    assert store.get_session("s1")["user_id"] == "local"

    store.mark_recalled("r1", now=migration_time)
    connection = sqlite3.connect(path)
    connection.execute("UPDATE records SET salience = 0.15 WHERE id = 'r1'")
    connection.commit()
    connection.close()
    reopened = MemoryStore(path, clock=Clock(migration_time + timedelta(days=1)))
    again = {row["id"]: row for row in reopened.list_records()}
    assert again["r1"]["created_at"] == "2026-02-09T20:00:00Z"
    assert again["r1"]["salience"] == pytest.approx(0.15)
    assert again["r1"]["recall_count"] == 1
    assert again["r2"]["content"] == "blank stamp"
