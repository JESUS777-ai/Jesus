"""Silence changes the classical step. The clock is injected. No network."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import pytest

from eva.dynamics.model import NOMINAL_SECONDS, DynamicsStore, _initial, advance_numbers
from eva.embodiment import embodied_frame
from eva.runtime import build_runtime


class Clock:
    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def __call__(self) -> datetime:
        return self.moment


def test_env_off_ignores_a_long_gap(monkeypatch):
    monkeypatch.setenv("EVA_TIME_AWARE_DYNAMICS", "off")
    start = _initial()
    start["omega"] = 2.0
    signals = {"text": "awful", "memory_signal": 1.0, "gap_days": 40.0, "place_match": 1.0}
    off = start
    closed = start
    for _ in range(20):
        off = advance_numbers(off, "nonlinear", dt_seconds=5 * 86400, signals=signals, reconstructed=True)
        closed = advance_numbers(closed, "nonlinear", time_aware=False, signals=signals, reconstructed=True)
    assert off["psi_real"] == closed["psi_real"]
    assert off["psi_imag"] == closed["psi_imag"]
    assert off["omega"] == closed["omega"]
    assert off["memory_trace"] == closed["memory_trace"]


def test_nominal_step_matches_time_unaware_exactly():
    start = _initial()
    unaware = advance_numbers(start, "nonlinear", time_aware=False)
    nominal = advance_numbers(start, "nonlinear", time_aware=True, dt_seconds=NOMINAL_SECONDS)
    assert nominal["psi_real"] == unaware["psi_real"]
    assert nominal["psi_imag"] == unaware["psi_imag"]
    assert nominal["omega"] == unaware["omega"]
    assert nominal["epsilon"] == unaware["epsilon"]
    assert nominal["capacity"] == unaware["capacity"]


def test_zero_dt_does_not_move_the_state():
    start = _initial()
    start["omega"] = 1.5
    stayed = advance_numbers(start, "nonlinear", time_aware=True, dt_seconds=0.0)
    assert stayed["psi_real"] == start["psi_real"]
    assert stayed["psi_imag"] == start["psi_imag"]
    assert stayed["omega"] == start["omega"]
    assert stayed["prev_real"] == start["prev_real"]
    backward = advance_numbers(start, "nonlinear", time_aware=True, dt_seconds=-50.0)
    assert backward["psi_real"] == start["psi_real"]
    assert backward["omega"] == start["omega"]


def test_five_days_is_not_the_same_step_as_five_minutes_and_a_year_stays_finite():
    start = _initial()
    start["omega"] = 2.0
    short = advance_numbers(start, "nonlinear", time_aware=True, dt_seconds=NOMINAL_SECONDS)
    long = advance_numbers(start, "nonlinear", time_aware=True, dt_seconds=5 * 86400)
    assert (short["psi_real"], short["psi_imag"]) != (long["psi_real"], long["psi_imag"])
    assert long["omega"] < short["omega"]
    year = advance_numbers(start, "nonlinear", time_aware=True, dt_seconds=365 * 86400)
    month = advance_numbers(start, "nonlinear", time_aware=True, dt_seconds=30 * 86400)
    assert year["psi_real"] == month["psi_real"]
    assert year["psi_imag"] == month["psi_imag"]
    assert math.isfinite(year["psi_real"]) and math.isfinite(year["psi_imag"])
    assert math.hypot(year["psi_real"], year["psi_imag"]) < 10.0
    assert year["dt_seconds"] == 30 * 86400


def test_long_silence_fades_reconstructed_memory_and_awareness():
    start = _initial()
    start["memory_trace"] = 1.0
    start["awareness"] = 1.0
    short = advance_numbers(
        start,
        "nonlinear",
        time_aware=True,
        dt_seconds=NOMINAL_SECONDS,
        reconstructed=True,
        signals={"memory_signal": 0.0},
    )
    long = advance_numbers(
        start,
        "nonlinear",
        time_aware=True,
        dt_seconds=14 * 86400,
        reconstructed=True,
        signals={"memory_signal": 0.0},
    )
    assert abs(long["memory_trace"]) < abs(short["memory_trace"])
    assert abs(long["awareness"] - 0.5) < abs(short["awareness"] - 0.5)


def test_many_tiny_gaps_stay_bounded():
    state = _initial()
    for _ in range(500):
        state = advance_numbers(state, "nonlinear", time_aware=True, dt_seconds=1.0)
        assert math.isfinite(state["psi_real"])
        assert math.isfinite(state["omega"])
    assert math.hypot(state["psi_real"], state["psi_imag"]) < 10.0


def test_store_remembers_last_step_and_a_later_call_measures_the_gap(tmp_path):
    store = DynamicsStore(tmp_path / "old.sqlite", mode="nonlinear")
    # Existing row shape: drop the new column and confirm migration keeps the row.
    store._db.execute("ALTER TABLE dynamics_state DROP COLUMN last_step_at")
    store._db.commit()
    store.close()
    reopened = DynamicsStore(tmp_path / "old.sqlite", mode="nonlinear")
    assert reopened.read().get("last_step_at") in (None, "")
    first_now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    first = reopened.advance(now=first_now)
    assert first.silence_measured is False
    later = reopened.advance(now=first_now + timedelta(days=3))
    assert later.silence_measured is True
    assert later.dt_seconds == pytest.approx(3 * 86400)


def test_conversation_after_silence_mentions_the_gap(tmp_path):
    clock = Clock(datetime(2026, 12, 1, 21, 4, tzinfo=timezone(timedelta(hours=-6))))
    manager = build_runtime(tmp_path, provider="mock", clock=clock)
    session_id = manager.start()
    manager.turn(session_id, "hello")
    first = manager.provider.calls[0]["instructions"]
    assert "not measured" in first
    clock.moment = clock.moment + timedelta(days=3)
    manager.turn(session_id, "I'm back")
    second = manager.provider.calls[1]["instructions"]
    assert "Silence since the last dynamics step: 3 days ago." in second
    assert "no physical body" in second
    quiet = embodied_frame(
        now=clock.moment,
        zone="America/Chicago",
        place=None,
        place_kind=None,
        records=[],
        last_here=None,
        previous_conversation=None,
        psi_abs=0.5,
        omega=0.0,
        silence_seconds=3 * 86400,
    )
    assert "3 days ago" in quiet
    assert "the lake" not in quiet
