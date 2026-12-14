"""Classical paper step and the time-and-place self-model. No network and no body."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from eva.dynamics.model import DynamicsStore, _initial, advance_numbers
from eva.embodiment import embodied_frame, time_of_day
from eva.runtime import build_runtime

ROOT = Path(__file__).resolve().parents[2]


class Clock:
    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def __call__(self) -> datetime:
        return self.moment


def test_nonlinear_step_is_bounded_finite_and_reproducible():
    first = _initial()
    second = _initial()
    magnitudes = []
    for _ in range(200):
        first = advance_numbers(first, "nonlinear")
        second = advance_numbers(second, "nonlinear")
        magnitude = math.hypot(first["psi_real"], first["psi_imag"])
        magnitudes.append(magnitude)
        for key in ("psi_real", "psi_imag", "capacity", "omega", "epsilon"):
            assert math.isfinite(float(first[key]))
        assert first["psi_real"] == second["psi_real"]
        assert first["psi_imag"] == second["psi_imag"]
    assert max(magnitudes) < 10.0
    assert min(magnitudes) > 0.0


def test_nonlinear_differs_from_linear_and_matches_the_first_step():
    start = _initial()
    linear = advance_numbers(start, "linear")
    nonlinear = advance_numbers(start, "nonlinear")
    assert linear["psi_real"] == pytest.approx(0.5)
    assert linear["psi_imag"] == pytest.approx(0.0)
    assert linear["omega"] == pytest.approx(0.0)
    assert (nonlinear["psi_real"], nonlinear["psi_imag"]) != (linear["psi_real"], linear["psi_imag"])
    before = 0.5 + 0.5 * (1.0 - 0.5) + 0.12 * 0.5 * math.tanh(0.5)
    shift = -1.0 * before * before
    assert nonlinear["psi_real"] == pytest.approx(before * math.cos(shift))
    assert nonlinear["psi_imag"] == pytest.approx(before * math.sin(shift))
    assert nonlinear["omega"] == pytest.approx(0.02)


def test_store_replays_and_manager_mentions_the_classical_step(tmp_path):
    left = DynamicsStore(tmp_path / "a.sqlite", mode="nonlinear")
    right = DynamicsStore(tmp_path / "b.sqlite", mode="nonlinear")
    moment = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for _ in range(5):
        left.advance(now=moment)
        right.advance(now=moment)
        moment = moment + timedelta(minutes=5)
    assert left.read()["psi_real"] == right.read()["psi_real"]
    assert left.read()["psi_imag"] == right.read()["psi_imag"]
    clock = Clock(datetime(2026, 12, 13, 22, 59, tzinfo=timezone(timedelta(hours=-6))))
    manager = build_runtime(tmp_path / "run", provider="mock", clock=clock)
    manager.turn(manager.start(), "hello")
    text = manager.provider.calls[0]["instructions"]
    assert "Classical dynamics (nonlinear)" in text
    assert "not a quantum measurement" in text
    assert "not model weights" in text


def test_embodied_frame_is_deterministic_and_does_not_invent_a_place():
    now = datetime(2026, 12, 13, 22, 59, tzinfo=timezone(timedelta(hours=-6)))
    kwargs = dict(
        now=now,
        zone="America/Chicago",
        place=None,
        place_kind=None,
        records=[],
        last_here=None,
        previous_conversation=None,
        psi_abs=0.5,
        omega=0.0,
    )
    text = embodied_frame(**kwargs)
    assert text == embodied_frame(**kwargs)
    assert "has not stated a place" in text
    assert "no physical body" in text
    assert "the lake" not in text
    assert time_of_day(now, "America/Chicago") == "late evening"
    assert "late evening on the Chicago clock" in text


def test_embodied_frame_uses_only_stated_places_and_memory_times():
    now = datetime(2026, 6, 1, 22, 0, tzinfo=timezone.utc)
    earlier = now - timedelta(days=21)
    records = [
        {"id": "1", "created_at": earlier.strftime("%Y-%m-%dT%H:%M:%SZ"), "place": "the lake", "place_kind": "outdoors"},
        {"id": "2", "created_at": (earlier + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"), "place": "my room", "place_kind": "home"},
    ]
    text = embodied_frame(
        now=now,
        zone="UTC",
        place="the lake",
        place_kind="outdoors",
        records=records,
        last_here=earlier,
        previous_conversation=earlier + timedelta(days=1),
        psi_abs=0.9,
        omega=1.2,
    )
    assert "stated place is the lake (outdoors)" in text
    assert "3 weeks ago" in text
    assert "the lake, then my room, then the lake" in text
    assert "no physical body" in text
    assert "not a bodily feeling" in text
    bare = embodied_frame(
        now=now,
        zone="UTC",
        place=None,
        place_kind=None,
        records=[],
        last_here=None,
        previous_conversation=None,
        psi_abs=0.9,
        omega=1.2,
    )
    assert "the lake" not in bare


def test_embodiment_and_dynamics_do_not_geolocate(tmp_path, monkeypatch):
    calls = {"n": 0}

    def boom(*_args, **_kwargs):
        calls["n"] += 1
        raise AssertionError("network used")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    monkeypatch.setattr("socket.create_connection", boom)
    for relative in ("eva/embodiment.py", "eva/dynamics/model.py", "eva/memory/place.py"):
        lowered = (ROOT / relative).read_text(encoding="utf-8").lower()
        for banned in ("geopy", "nominatim", "ipinfo", "geoloc", "urllib", "socket", "requests"):
            assert banned not in lowered
    clock = Clock(datetime(2026, 8, 1, 15, 0, tzinfo=timezone.utc))
    manager = build_runtime(tmp_path, provider="mock", clock=clock, dynamics_mode="nonlinear")
    session_id = manager.start()
    manager.turn(session_id, "hello")
    quiet = manager.provider.calls[0]["instructions"]
    assert "has not stated a place" in quiet
    assert "the lake" not in quiet
    manager.turn(session_id, "I'm at the lake")
    stated = manager.provider.calls[1]["instructions"]
    assert "stated place is the lake" in stated
    assert "no physical body" in stated
    assert calls["n"] == 0
