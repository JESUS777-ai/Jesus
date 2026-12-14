"""Hearing is an optional one-shot impulse. The default leaves every step unchanged."""
from __future__ import annotations

import math
import socket

import pytest

from eva.audit.log import AuditLog
from eva.dynamics.hearing import HEARING_LAMBDA
from eva.dynamics.model import I_MAX, I_MIN, _initial, advance_numbers
from eva.memory.store import MemoryStore
from eva.__main__ import main

LOUD = {"heard": {"p": 1.0, "phi": 0.4}}


def _psi(state: dict) -> float:
    return math.hypot(state["psi_real"], state["psi_imag"])


def test_hearing_is_off_by_default_and_silence_adds_nothing(monkeypatch):
    monkeypatch.delenv("EVA_HEARING_COUPLING", raising=False)
    start = _initial()
    plain = advance_numbers(start, "nonlinear")
    flagged_off = advance_numbers(start, "nonlinear", hearing=False, signals=LOUD)
    env_off = advance_numbers(start, "nonlinear", signals=LOUD)
    silent = advance_numbers(start, "nonlinear", hearing=True, signals={"heard": {"p": 0.0, "phi": 1.7}})
    for other in (flagged_off, env_off, silent):
        assert other["psi_real"] == plain["psi_real"]
        assert other["psi_imag"] == plain["psi_imag"]
        assert other["omega"] == plain["omega"]
        assert other["capacity"] == plain["capacity"]
        assert other["epsilon"] == plain["epsilon"]


def test_one_clip_matches_the_formula_and_stays_within_about_0_03():
    start = _initial()
    plain = advance_numbers(start, "nonlinear", time_aware=False)
    heard = advance_numbers(start, "nonlinear", time_aware=False, hearing=True, signals=LOUD)
    gain = HEARING_LAMBDA * math.tanh(2.0)
    cosine = math.cos(0.4)
    sine = math.sin(0.4)
    expect_real = plain["psi_real"] + gain * (plain["psi_real"] * cosine + plain["psi_imag"] * sine)
    expect_imag = plain["psi_imag"] + gain * (plain["psi_real"] * sine - plain["psi_imag"] * cosine)
    assert heard["psi_real"] == pytest.approx(expect_real)
    assert heard["psi_imag"] == pytest.approx(expect_imag)
    delta = math.hypot(heard["psi_real"] - plain["psi_real"], heard["psi_imag"] - plain["psi_imag"])
    assert delta <= HEARING_LAMBDA * _psi(plain) * math.tanh(2.0) + 1e-12
    assert abs(_psi(heard) - _psi(plain)) <= 0.03
    assert heard["capacity"] == plain["capacity"]
    assert I_MIN <= heard["capacity"] <= I_MAX
    assert heard["omega"] == plain["omega"]


def test_many_loud_clips_stay_finite_and_inside_capacity_bounds():
    state = _initial()
    for step in range(200):
        state = advance_numbers(
            state,
            "nonlinear",
            hearing=True,
            dt_seconds=300.0,
            signals={"heard": {"p": 1.0, "phi": step * 0.7}},
        )
        assert math.isfinite(state["psi_real"]) and math.isfinite(state["psi_imag"])
        assert math.isfinite(state["omega"])
        assert I_MIN <= state["capacity"] <= I_MAX
    assert _psi(state) < 10.0


def test_zero_dt_with_hearing_off_does_not_move_and_a_clip_is_only_the_impulse():
    start = _initial()
    start["omega"] = 1.5
    stayed = advance_numbers(
        start, "nonlinear", time_aware=True, dt_seconds=0.0, hearing=False, signals=LOUD
    )
    assert stayed["psi_real"] == start["psi_real"]
    assert stayed["omega"] == start["omega"]
    nudged = advance_numbers(
        start, "nonlinear", time_aware=True, dt_seconds=0.0, hearing=True, signals=LOUD
    )
    assert nudged["omega"] == start["omega"]
    assert nudged["capacity"] == start["capacity"]
    delta = math.hypot(nudged["psi_real"] - start["psi_real"], nudged["psi_imag"] - start["psi_imag"])
    assert 0.0 < delta <= 0.03 * _psi(start) * math.tanh(2.0) + 1e-12


def test_remember_keeps_a_heard_record_off_the_session_place(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("EVA_HEARING_COUPLING", raising=False)

    def refuse(*_args, **_kwargs):
        raise AssertionError("network")

    monkeypatch.setattr(socket, "create_connection", refuse)
    data = str(tmp_path)
    assert main(["remember", "--data-dir", data, "--role", "user", "--content", "at the water", "--place", "the lake"]) == 0
    capsys.readouterr()
    code = main(
        [
            "remember",
            "--data-dir",
            data,
            "--role",
            "user",
            "--content",
            "[heard] a tone",
            "--no-place",
            "--heard-p",
            "0.8",
            "--heard-phi",
            "0.4",
        ]
    )
    assert code == 0
    printed = capsys.readouterr().out
    assert "place=not stated" in printed
    assert "hearing=stored-only" in printed
    store = MemoryStore(tmp_path / "memory.sqlite")
    try:
        rows = store.list_records()
        heard = next(row for row in rows if row["content"] == "[heard] a tone")
        assert heard["place"] is None
        assert heard["place_kind"] is None
        session_id = heard["session_id"]
        assert store.get_session(session_id)["current_place"] == "the lake"
    finally:
        store.close()
    from eva.dynamics.model import DynamicsStore

    dynamics = DynamicsStore(tmp_path / "memory.sqlite")
    try:
        state = dynamics.read()
        assert state["psi_real"] == 0.5
        assert state["step_index"] == 0
    finally:
        dynamics.close()
    audit = AuditLog(tmp_path / "audit.jsonl")
    audit.verify()
    text = audit.text()
    assert "heard_p" in text
    assert "[heard] a tone" not in text


def test_remember_applies_one_clip_when_the_flag_is_on(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("EVA_HEARING_COUPLING", "on")
    data = str(tmp_path)
    code = main(
        [
            "remember",
            "--data-dir",
            data,
            "--role",
            "user",
            "--content",
            "[heard] a loud tone",
            "--no-place",
            "--heard-p",
            "1",
            "--heard-phi",
            "0.4",
            "--json",
        ]
    )
    assert code == 0
    import json

    saved = json.loads(capsys.readouterr().out)
    assert saved["hearing_applied"] is True
    assert saved["place"] is None
    expected = advance_numbers(_initial(), "nonlinear", hearing=True, signals=LOUD)
    from eva.dynamics.model import DynamicsStore

    dynamics = DynamicsStore(tmp_path / "memory.sqlite")
    try:
        state = dynamics.read()
    finally:
        dynamics.close()
    assert state["psi_real"] == pytest.approx(expected["psi_real"])
    assert state["psi_imag"] == pytest.approx(expected["psi_imag"])
    assert abs(_psi(state) - 0.5) <= 0.03 or abs(_psi(state) - _psi(expected)) < 1e-9
    assert I_MIN <= state["capacity"] <= I_MAX


def test_sound_is_an_allowed_place_kind(tmp_path, capsys):
    code = main(
        [
            "remember",
            "--data-dir",
            str(tmp_path),
            "--role",
            "user",
            "--content",
            "a filed sound",
            "--place",
            "the recording",
            "--place-kind",
            "sound",
        ]
    )
    assert code == 0
    capsys.readouterr()
    store = MemoryStore(tmp_path / "memory.sqlite")
    try:
        row = store.list_records()[0]
        assert row["place"] == "the recording"
        assert row["place_kind"] == "sound"
    finally:
        store.close()
