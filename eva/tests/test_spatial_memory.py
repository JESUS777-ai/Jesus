"""Place is a label the user stated. These tests use a clock and do not call a network."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from eva.memory.place import extract_stated_place, normalize_place, spatial_weight
from eva.memory.store import MemoryStore
from eva.memory.temporal import format_local, perspective_line, score_memory
from eva.runtime import build_runtime

ROOT = Path(__file__).resolve().parents[2]
CHICAGO_OFFSET = timezone(timedelta(hours=-6))


class Clock:
    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def __call__(self) -> datetime:
        return self.moment


def test_extractor_accepts_direct_statements_and_rejects_lookalikes():
    assert extract_stated_place("I'm at the lake") == ("the lake", "outdoors")
    assert extract_stated_place("I am in my room") == ("my room", "home")
    assert extract_stated_place("I'm at the lake.") == ("the lake", "outdoors")
    assert extract_stated_place("I'm at the lake and I feel calm") == ("the lake", "outdoors")
    assert extract_stated_place("back home") == ("home", "home")
    assert extract_stated_place("I'm at church") == ("church", "church")
    assert extract_stated_place("I'm at the airport") == ("the airport", "travel")
    assert extract_stated_place("I'm at the cafe") == ("the cafe", "other")
    assert extract_stated_place("I'm at a loss") is None
    assert extract_stated_place("I'm in trouble") is None
    assert extract_stated_place("I'm in the zone") is None
    assert extract_stated_place("I'm interested in the lake") is None
    assert extract_stated_place("I was at the lake") is None
    assert extract_stated_place("The lake is quiet") is None
    assert extract_stated_place("hello from the lake") is None
    assert normalize_place("  The   Lake. ") == normalize_place("the lake")


def test_spatial_boost_orders_matches_and_stays_neutral_without_a_place(tmp_path):
    start = datetime(2026, 5, 1, tzinfo=timezone.utc)
    clock = Clock(start)
    store = MemoryStore(tmp_path / "m.sqlite", clock=clock)
    lake = store.add_record(content="lake note", source="user", salience=0.2, place="the lake", place_kind="outdoors")
    woods = store.add_record(content="woods note", source="user", salience=0.2, place="the woods", place_kind="outdoors")
    church = store.add_record(content="church note", source="user", salience=0.2, place="church", place_kind="church")
    neutral = store.rank(now=start)
    assert {item["spatial_weight"] for item in neutral} == {1.0}
    assert neutral[0]["score"] == pytest.approx(neutral[1]["score"])

    ranked = store.rank(now=start, current_place="The Lake", current_place_kind="outdoors")
    by_id = {item["id"]: item for item in ranked}
    assert [item["id"] for item in ranked] == [lake, woods, church]
    assert by_id[lake]["spatial_weight"] == pytest.approx(1.0 + 0.5 + 0.2)
    assert by_id[woods]["spatial_weight"] == pytest.approx(1.2)
    assert by_id[church]["spatial_weight"] == pytest.approx(1.0)
    bare = score_memory(
        content="hello",
        created_at=start,
        last_recalled_at=start,
        recall_count=0,
        salience=0.0,
        now=start + timedelta(days=30),
    )
    assert bare["spatial_weight"] == 1.0
    assert bare["score"] == pytest.approx(bare["time_weight"])
    assert spatial_weight(
        memory_place=None,
        memory_place_kind=None,
        current_place=None,
        current_place_kind=None,
    ) == 1.0


def test_perspective_line_with_and_without_a_stated_place(tmp_path):
    start = datetime(2026, 12, 1, 21, 4, tzinfo=CHICAGO_OFFSET)
    clock = Clock(start)
    manager = build_runtime(tmp_path, provider="mock", clock=clock)
    session_id = manager.start()
    manager.turn(session_id, "hello")
    first = manager.provider.calls[0]["instructions"]
    assert "place: not stated" in first
    assert "Last time here: none stored." in first
    assert "No previous conversation is stored." in first
    assert manager.memory.get_session(session_id)["current_place"] is None

    manager.turn(session_id, "I'm at the lake")
    arrived = manager.provider.calls[1]["instructions"]
    assert "place: the lake (stated by the user)" in arrived
    assert "Last time here: none stored." in arrived
    assert manager.memory.get_session(session_id)["current_place"] == "the lake"
    assert manager.memory.get_session(session_id)["current_place_kind"] == "outdoors"

    clock.moment = start + timedelta(days=12)
    manager.turn(session_id, "hello again")
    later = manager.provider.calls[2]["instructions"]
    assert "place: the lake (stated by the user)" in later
    assert "Last time here: 12 days ago." in later
    assert "Last conversation: 12 days ago" in later
    assert f"Now: {format_local(clock.moment, 'America/Chicago')}" in later
    assert manager.memory.get_session(session_id)["current_place"] == "the lake"
    stored = [row["place"] for row in manager.memory.list_messages(session_id)]
    assert "the lake" in stored
    assert all(row["content"] == "I'm at the lake" or "the lake" not in (row["content"][:3]) for row in manager.memory.list_records())

    shown = [item["content"] for item in manager.provider.calls[2]["messages"]]
    assert any(item.startswith("12 days ago, at the lake:") for item in shown)
    raw = manager.memory.list_messages(session_id)[0]["content"]
    assert raw == "hello"
    assert "12 days ago" not in raw

    nowhere = perspective_line(clock.moment, "America/Chicago", place=None, source=None, last_here=None)
    assert "place: not stated" in nowhere
    assert "Chicago, IL" not in nowhere


def test_explicit_place_persists_and_a_non_statement_does_not_guess(tmp_path):
    clock = Clock(datetime(2026, 7, 4, tzinfo=timezone.utc))
    manager = build_runtime(tmp_path, provider="mock", clock=clock)
    session_id = manager.start()
    manager.turn(session_id, "I'm at a loss")
    assert manager.memory.get_session(session_id)["current_place"] is None
    manager.turn(session_id, "sitting quietly", place="my room")
    assert manager.memory.get_session(session_id)["current_place"] == "my room"
    assert manager.memory.get_session(session_id)["current_place_kind"] == "home"
    assert "place: my room (set explicitly)" in manager.provider.calls[-1]["instructions"]
    manager.turn(session_id, "still here")
    assert manager.memory.get_session(session_id)["current_place"] == "my room"
    manager.turn(session_id, "I'm in my room")
    assert manager.memory.get_session(session_id)["current_place"] == "my room"
    assert manager.memory.get_session(session_id)["current_place_source"] == "stated"


def test_three_weeks_annotation_uses_the_stored_label(tmp_path):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    clock = Clock(start)
    manager = build_runtime(tmp_path, provider="mock", clock=clock)
    session_id = manager.start()
    manager.turn(session_id, "I'm at the lake")
    clock.moment = start + timedelta(days=21)
    manager.turn(session_id, "back again")
    previous = manager.provider.calls[-1]["messages"][0]["content"]
    assert previous.startswith("3 weeks ago, at the lake:")
    assert manager.memory.list_messages(session_id)[0]["content"] == "I'm at the lake"


def test_old_database_gains_null_place_columns_without_losing_rows(tmp_path):
    path = tmp_path / "old.sqlite"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE sessions (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            identity_version TEXT NOT NULL,
            provider TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            user_id TEXT NOT NULL DEFAULT 'local'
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
                CHECK (record_class = 'memory'),
            last_recalled_at TEXT,
            recall_count INTEGER NOT NULL DEFAULT 0,
            salience REAL NOT NULL DEFAULT 0.35
        );
        INSERT INTO sessions (id, created_at, identity_version, provider, title, user_id)
        VALUES ('s1', '2026-02-09T18:00:00Z', 'proposed-runtime-v1', 'mock', '', 'local');
        INSERT INTO records (
            id, created_at, session_id, kind, role, content, source, identity_version,
            record_class, last_recalled_at, recall_count, salience
        ) VALUES (
            'r1', '2026-02-09T20:00:00Z', 's1', 'message', 'user', 'kept', 'user',
            'proposed-runtime-v1', 'memory', '2026-02-09T20:00:00Z', 0, 0.35
        );
        """
    )
    connection.commit()
    connection.close()
    store = MemoryStore(path, clock=Clock(datetime(2026, 12, 14, tzinfo=timezone.utc)))
    rows = store.list_records()
    assert len(rows) == 1
    assert rows[0]["id"] == "r1"
    assert rows[0]["content"] == "kept"
    assert rows[0]["created_at"] == "2026-02-09T20:00:00Z"
    assert rows[0]["place"] is None
    assert rows[0]["place_kind"] is None
    assert store.get_session("s1")["current_place"] is None
    reopened = MemoryStore(path, clock=Clock(datetime(2026, 12, 15, tzinfo=timezone.utc)))
    assert reopened.list_records()[0]["content"] == "kept"
    assert reopened.list_records()[0]["place"] is None


def test_place_code_does_not_geolocate_or_open_a_network(tmp_path, monkeypatch):
    calls = {"n": 0}

    def boom(*_args, **_kwargs):
        calls["n"] += 1
        raise AssertionError("network used")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    monkeypatch.setattr("socket.create_connection", boom)
    source = (ROOT / "eva/memory/place.py").read_text(encoding="utf-8")
    lowered = source.lower()
    for banned in ("urllib", "socket", "requests", "httpx", "geopy", "nominatim", "ipinfo", "geoloc"):
        assert banned not in lowered
    assert extract_stated_place("I'm at the lake") == ("the lake", "outdoors")
    clock = Clock(datetime(2026, 8, 1, tzinfo=timezone.utc))
    manager = build_runtime(tmp_path, provider="mock", clock=clock)
    manager.turn(manager.start(), "I'm at the lake")
    assert calls["n"] == 0
    assert "41." not in manager.memory.list_records()[0]["place"]
