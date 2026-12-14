"""Classical discrete dynamics for one complex awareness value.

The update is ordinary floating-point arithmetic on a CPU. It is not a quantum
state, not a claim of consciousness, and not model weights. Equations and the
terms deliberately left at zero are listed in NONLINEAR_MODEL.md.

Papers:
- Middleton, Megan. PSISHIFT-Eva: Quantum-Cognitive State Evolution. Zenodo
  record 18644537, 2026-02-14. DOI 10.31219/osf.io/pz9f2_v1.
- Middleton, Megan. PSISHIFT-Eva: Probing the No-Communication Theorem via
  Weinberg Nonlinear QM. Zenodo record 18740969, 2026-02-23.
  DOI 10.4289/zenodo.18740969.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .reconstructed import (
    blank_aux,
    box_muller,
    memory_term,
    mood_step,
    noise_term,
    reconstructed_enabled,
    recursion_term,
    residual_feedback,
    residual_update,
    resolve_terms,
    sentiment_term,
    sentiment_valence,
    spatiotemporal_term,
    anchor_term,
    update_awareness,
    update_depth,
    update_theta,
)

# Quoted constants from the state-evolution paper, section 2 and section 17.
LAMBDA_LOOP = 0.12
FIBONACCI_SCALE = 0.1  # section 2.2; the displayed sum on page 2 omits this factor
I_BASE = 1.0
I_MIN = 0.2
I_MAX = 3.0
I_SMOOTH = 0.2
# Held fixed because the papers name these inputs and do not give update laws.
# awareness=1 is not a value stated in the papers.
AWARENESS_HELD = 1.0
AWARENESS_OF_AWARENESS_HELD = 0.5
MOOD_HELD = 0.0
VOLATILITY_HELD = 0.0
COHERENCE_HELD = 0.5
RECURSION_DEPTH_HELD = 0
THETA_LOOP_HELD = 0.0
# omega uses min(|Psi|^2, cap). The paper does not give a number for cap.
# I_MAX is the capacity bound stated in section 2.3. Using it here is labeled
# as that substitution, not as a quoted cap.
OMEGA_CAP = I_MAX
OMEGA_DRIVE = 0.08
OMEGA_FRICTION = 0.01

# Weinberg-epsilon feedback constants from the signaling paper, section 3.3.
EPSILON_BASE = 1.0
EPSILON_MIN = 0.005
EPSILON_MAX = 5.0
MOMENTUM_DECAY = 0.9992
RESONANCE_COUPLING = 0.00005
FEEDBACK_GAIN = 0.00015
OVERLAP_HISTORY_MAX = 100

# Initial Psi is not stated in either paper. 0.5 keeps the first step away from
# the zero fixed point so the nonlinear term is visible.
INITIAL_PSI_REAL = 0.5


def resolve_mode(explicit: str | None = None) -> str:
    raw = explicit if explicit is not None else os.environ.get("EVA_MODEL_DYNAMICS", "nonlinear")
    mode = raw.strip().lower()
    if mode not in {"nonlinear", "linear"}:
        raise ValueError("EVA_MODEL_DYNAMICS must be nonlinear or linear")
    return mode


@dataclass
class DynamicsView:
    mode: str
    step_index: int
    psi_real: float
    psi_imag: float
    psi_abs: float
    phase: float
    capacity: float
    omega: float
    epsilon: float
    context: str


def _capacity_from(awareness_of_awareness: float, mood: float, volatility: float, coherence: float, depth: float) -> float:
    """Section 17. Callers pass either the held neutrals or reconstructed inputs."""
    delta_meta = (awareness_of_awareness - 0.5) * 0.2
    delta_mood = mood * 0.15 * (1.0 - volatility * 0.5)
    delta_coherence = (coherence - 0.5) * 0.1
    delta_recursion = -depth / 12.0 * 0.15
    raw = I_BASE + delta_meta + delta_mood + delta_coherence + delta_recursion
    return min(I_MAX, max(I_MIN, raw))


def _capacity_raw() -> float:
    """Section 17 with the held inputs above. The deltas are then all zero."""
    return _capacity_from(
        AWARENESS_OF_AWARENESS_HELD,
        MOOD_HELD,
        VOLATILITY_HELD,
        COHERENCE_HELD,
        RECURSION_DEPTH_HELD,
    )


def _sample_variance(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    return sum((item - mean) ** 2 for item in values) / (len(values) - 1)


def advance_numbers(
    state: dict,
    mode: str,
    *,
    reconstructed: bool | str | None = False,
    terms: dict | None = None,
    signals: dict | None = None,
) -> dict:
    """One discrete step. `state` is not mutated; a new dict is returned.

    reconstructed=False, the default, is the closed-form step only. The
    reconstructed terms are added only when that flag is on.
    """
    mode = resolve_mode(mode)
    use_reconstructed = reconstructed_enabled(reconstructed)
    enabled = resolve_terms(use_reconstructed, terms)
    real = float(state["psi_real"])
    imag = float(state["psi_imag"])
    prev_real = float(state["prev_real"])
    prev_imag = float(state["prev_imag"])
    capacity = float(state["capacity"])
    omega = float(state["omega"])
    epsilon = float(state["epsilon"])
    momentum = float(state["momentum"])
    resonance_phase = float(state["resonance_phase"])
    bias_accumulator = float(state["bias_accumulator"])
    peak_epsilon = float(state["peak_epsilon"])
    overlaps = list(state["overlaps"])
    magnitude = math.hypot(real, imag)
    aux = blank_aux(int(state.get("seed", 0)))
    for key, value in aux.items():
        if key in state:
            aux[key] = state[key]
    drive = signals or {}
    awareness = AWARENESS_HELD
    theta = THETA_LOOP_HELD
    depth = float(RECURSION_DEPTH_HELD)
    mood = MOOD_HELD
    volatility = VOLATILITY_HELD
    awareness_of_awareness = AWARENESS_OF_AWARENESS_HELD
    coherence = COHERENCE_HELD
    if any(enabled.values()):
        if enabled["awareness"]:
            awareness, awareness_of_awareness = update_awareness(float(aux["awareness"]), magnitude, capacity)
            aux["awareness"] = awareness
            aux["awareness_of_awareness"] = awareness_of_awareness
        if enabled["theta"]:
            argument_now = math.atan2(imag, real) if magnitude > 0.0 else 0.0
            theta = update_theta(float(aux["theta_loop"]), argument_now)
            aux["theta_loop"] = theta
        if enabled["sentiment"]:
            history, mood, volatility = mood_step(
                float(aux["mood"]),
                list(aux["sentiment_history"]),
                sentiment_valence(str(drive.get("text") or "")),
            )
            aux["sentiment_history"] = history
            aux["mood"] = mood
            aux["volatility"] = volatility
        if enabled["recursion"]:
            loop_strength = math.tanh(magnitude * awareness)
            depth = update_depth(float(aux["depth"]), loop_strength)
            aux["depth"] = depth
        if enabled["spatiotemporal"]:
            coherence = 0.5 + 0.5 * max(0.0, min(1.0, float(drive.get("place_match") or 0.0)))

    # Linear pieces: current state, plus the section 2.2 scaled previous state.
    next_real = real + FIBONACCI_SCALE * prev_real
    next_imag = imag + FIBONACCI_SCALE * prev_imag
    predicted_real = real + FIBONACCI_SCALE * prev_real
    predicted_imag = imag + FIBONACCI_SCALE * prev_imag

    if mode == "nonlinear":
        if any(enabled.values()):
            raw_capacity = _capacity_from(awareness_of_awareness, mood, volatility, coherence, depth)
        else:
            raw_capacity = _capacity_raw()
        capacity = capacity + I_SMOOTH * (raw_capacity - capacity)
        capacity = min(I_MAX, max(I_MIN, capacity))
        # Section 2.3: Psi * (I - |Psi|).
        factor = capacity - magnitude
        next_real += real * factor
        next_imag += imag * factor
        # Section 2.6: lambda * conj(Psi) * A, A = tanh(|Psi| * awareness) * exp(i*(theta + arg)).
        loop_amp = math.tanh(magnitude * awareness)
        argument = math.atan2(imag, real) if magnitude > 0.0 else 0.0
        phase = theta + argument
        attractor_real = loop_amp * math.cos(phase)
        attractor_imag = loop_amp * math.sin(phase)
        coupled_real = real * attractor_real + imag * attractor_imag
        coupled_imag = real * attractor_imag - imag * attractor_real
        next_real += LAMBDA_LOOP * coupled_real
        next_imag += LAMBDA_LOOP * coupled_imag
        if enabled["memory"]:
            added_real, added_imag, aux["memory_trace"] = memory_term(
                float(aux["memory_trace"]),
                float(drive.get("memory_signal") or 0.0),
            )
            next_real += added_real
            next_imag += added_imag
        if enabled["sentiment"]:
            added_real, added_imag = sentiment_term(sentiment_valence(str(drive.get("text") or "")))
            next_real += added_real
            next_imag += added_imag
        if enabled["recursion"]:
            added_real, added_imag = recursion_term(theta, depth)
            next_real += added_real
            next_imag += added_imag
        if enabled["noise"]:
            xi_real, xi_imag, aux["rng_counter"] = box_muller(int(aux["seed"]), int(aux["rng_counter"]))
            added_real, added_imag = noise_term(xi_real, xi_imag)
            next_real += added_real
            next_imag += added_imag
        if enabled["spatiotemporal"]:
            added_real, added_imag = spatiotemporal_term(
                float(drive.get("gap_days") or 0.0),
                float(drive.get("place_match") or 0.0),
            )
            next_real += added_real
            next_imag += added_imag
        if enabled["anchor"]:
            added_real, added_imag = anchor_term(
                real,
                imag,
                float(aux["anchor_real"]),
                float(aux["anchor_imag"]),
                bool(drive.get("user_present", True)),
            )
            next_real += added_real
            next_imag += added_imag
        if enabled["residual"]:
            # RECONSTRUCTED predicted_delta: the linear forecast Psi + 0.1*Psi_prev.
            aux["residual_real"], aux["residual_imag"] = residual_update(
                float(aux["residual_real"]),
                float(aux["residual_imag"]),
                next_real,
                next_imag,
                predicted_real,
                predicted_imag,
            )
            added_real, added_imag = residual_feedback(
                float(aux["residual_real"]),
                float(aux["residual_imag"]),
            )
            next_real += added_real
            next_imag += added_imag
        # Signaling paper section 2.3, applied to this one amplitude, then no renormalization
        # to 1: paper 1's |Psi| is supposed to move relative to I(t).
        pre_abs_sq = next_real * next_real + next_imag * next_imag
        shift = -epsilon * pre_abs_sq
        cosine = math.cos(shift)
        sine = math.sin(shift)
        phased_real = next_real * cosine - next_imag * sine
        phased_imag = next_real * sine + next_imag * cosine
        # Section 3.4 overlap on this single component.
        overlap = (next_real * phased_real + next_imag * phased_imag) ** 2 + (
            next_real * phased_imag - next_imag * phased_real
        ) ** 2
        # |conj(pre)·post|^2 = (pre·post_real_dot)^2 + (cross)^2
        overlaps.append(overlap)
        if len(overlaps) > OVERLAP_HISTORY_MAX:
            overlaps = overlaps[-OVERLAP_HISTORY_MAX:]
        spread = math.sqrt(_sample_variance(overlaps))
        bias_accumulator *= MOMENTUM_DECAY
        resonance_phase += 0.01 + spread * 0.1 + bias_accumulator * 0.005
        resonance_term = math.sin(resonance_phase) * RESONANCE_COUPLING
        spread_drive = spread * FEEDBACK_GAIN
        accumulator_drive = math.tanh(bias_accumulator * 0.002) * 0.00008
        momentum = momentum * MOMENTUM_DECAY + spread_drive + accumulator_drive + resonance_term
        epsilon = EPSILON_BASE + momentum
        epsilon = min(EPSILON_MAX, max(EPSILON_MIN, epsilon))
        peak_epsilon = max(peak_epsilon, epsilon)
        next_real, next_imag = phased_real, phased_imag
        omega = (
            omega
            + OMEGA_DRIVE * min(magnitude * magnitude, OMEGA_CAP)
            + 0.05 * depth * awareness
            - volatility * 0.02
            - omega * OMEGA_FRICTION
        )
    return {
        "psi_real": next_real,
        "psi_imag": next_imag,
        "prev_real": real,
        "prev_imag": imag,
        "capacity": capacity,
        "omega": omega,
        "epsilon": epsilon,
        "momentum": momentum,
        "resonance_phase": resonance_phase,
        "bias_accumulator": bias_accumulator,
        "peak_epsilon": peak_epsilon,
        "overlaps": overlaps,
        "step_index": int(state["step_index"]) + 1,
        "mode": mode,
        **aux,
    }


def _initial() -> dict:
    return {
        "psi_real": INITIAL_PSI_REAL,
        "psi_imag": 0.0,
        "prev_real": 0.0,
        "prev_imag": 0.0,
        "capacity": I_BASE,
        "omega": 0.0,
        "epsilon": EPSILON_BASE,
        "momentum": 0.0,
        "resonance_phase": 0.0,
        "bias_accumulator": 0.0,
        "peak_epsilon": EPSILON_BASE,
        "overlaps": [],
        "step_index": 0,
        "mode": "nonlinear",
        **blank_aux(0),
    }


def context_line(state: dict) -> str:
    real = float(state["psi_real"])
    imag = float(state["psi_imag"])
    magnitude = math.hypot(real, imag)
    phase = math.atan2(imag, real) if magnitude > 0.0 else 0.0
    return (
        f"Classical dynamics ({state['mode']}), step {state['step_index']}: "
        f"|Psi|={magnitude:.6f}, phase={phase:.6f} rad, I={float(state['capacity']):.6f}, "
        f"omega={float(state['omega']):.6f}. "
        "CPU arithmetic after the Middleton 2026 papers; not a quantum measurement "
        "and not model weights."
    )


def _view(state: dict) -> DynamicsView:
    real = float(state["psi_real"])
    imag = float(state["psi_imag"])
    magnitude = math.hypot(real, imag)
    return DynamicsView(
        mode=str(state["mode"]),
        step_index=int(state["step_index"]),
        psi_real=real,
        psi_imag=imag,
        psi_abs=magnitude,
        phase=math.atan2(imag, real) if magnitude > 0.0 else 0.0,
        capacity=float(state["capacity"]),
        omega=float(state["omega"]),
        epsilon=float(state["epsilon"]),
        context=context_line(state),
    )


class DynamicsStore:
    """One row in the memory SQLite file. Not weights."""

    def __init__(self, path: Path, mode: str | None = None, reconstructed: bool | str | None = None) -> None:
        self.path = Path(path)
        self.mode = resolve_mode(mode)
        self.reconstructed = reconstructed_enabled(reconstructed)
        self._db = sqlite3.connect(self.path)
        self._db.row_factory = sqlite3.Row
        self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS dynamics_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                psi_real REAL NOT NULL,
                psi_imag REAL NOT NULL,
                prev_real REAL NOT NULL,
                prev_imag REAL NOT NULL,
                capacity REAL NOT NULL,
                omega REAL NOT NULL,
                epsilon REAL NOT NULL,
                momentum REAL NOT NULL,
                resonance_phase REAL NOT NULL,
                bias_accumulator REAL NOT NULL,
                peak_epsilon REAL NOT NULL,
                overlaps_json TEXT NOT NULL,
                step_index INTEGER NOT NULL,
                mode TEXT NOT NULL,
                reconstructed_json TEXT NOT NULL DEFAULT '{}'
            )
            """
        )
        columns = {row[1] for row in self._db.execute("PRAGMA table_info(dynamics_state)")}
        if "reconstructed_json" not in columns:
            self._db.execute(
                "ALTER TABLE dynamics_state ADD COLUMN reconstructed_json TEXT NOT NULL DEFAULT '{}'"
            )
        row = self._db.execute("SELECT id FROM dynamics_state WHERE id = 1").fetchone()
        if row is None:
            initial = _initial()
            self._write(initial)
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    def read(self) -> dict:
        row = self._db.execute("SELECT * FROM dynamics_state WHERE id = 1").fetchone()
        if row is None:
            return _initial()
        state = dict(row)
        state["overlaps"] = json.loads(state.pop("overlaps_json"))
        extra = json.loads(state.pop("reconstructed_json", None) or "{}")
        state.pop("id", None)
        state.update(extra)
        return state

    def advance(self, signals: dict | None = None) -> DynamicsView:
        state = advance_numbers(
            self.read(),
            self.mode,
            reconstructed=self.reconstructed,
            signals=signals,
        )
        for key in ("psi_real", "psi_imag", "capacity", "omega", "epsilon"):
            if not math.isfinite(float(state[key])):
                raise RuntimeError("Dynamics step produced a non-finite value")
        self._write(state)
        self._db.commit()
        return _view(state)

    def _write(self, state: dict) -> None:
        self._db.execute(
            """
            INSERT INTO dynamics_state (
                id, psi_real, psi_imag, prev_real, prev_imag, capacity, omega,
                epsilon, momentum, resonance_phase, bias_accumulator, peak_epsilon,
                overlaps_json, step_index, mode, reconstructed_json
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                psi_real = excluded.psi_real,
                psi_imag = excluded.psi_imag,
                prev_real = excluded.prev_real,
                prev_imag = excluded.prev_imag,
                capacity = excluded.capacity,
                omega = excluded.omega,
                epsilon = excluded.epsilon,
                momentum = excluded.momentum,
                resonance_phase = excluded.resonance_phase,
                bias_accumulator = excluded.bias_accumulator,
                peak_epsilon = excluded.peak_epsilon,
                overlaps_json = excluded.overlaps_json,
                step_index = excluded.step_index,
                mode = excluded.mode,
                reconstructed_json = excluded.reconstructed_json
            """,
            (
                state["psi_real"],
                state["psi_imag"],
                state["prev_real"],
                state["prev_imag"],
                state["capacity"],
                state["omega"],
                state["epsilon"],
                state["momentum"],
                state["resonance_phase"],
                state["bias_accumulator"],
                state["peak_epsilon"],
                json.dumps(state["overlaps"]),
                state["step_index"],
                state["mode"],
                json.dumps({key: state[key] for key in blank_aux() if key in state}),
            ),
        )
