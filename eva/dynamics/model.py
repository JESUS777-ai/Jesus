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


def _capacity_raw() -> float:
    """Section 17 with the held inputs above. The deltas are then all zero."""
    delta_meta = (AWARENESS_OF_AWARENESS_HELD - 0.5) * 0.2
    delta_mood = MOOD_HELD * 0.15 * (1.0 - VOLATILITY_HELD * 0.5)
    delta_coherence = (COHERENCE_HELD - 0.5) * 0.1
    delta_recursion = -RECURSION_DEPTH_HELD / 12.0 * 0.15
    raw = I_BASE + delta_meta + delta_mood + delta_coherence + delta_recursion
    return min(I_MAX, max(I_MIN, raw))


def _sample_variance(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    return sum((item - mean) ** 2 for item in values) / (len(values) - 1)


def advance_numbers(state: dict, mode: str) -> dict:
    """One discrete step. `state` is not mutated; a new dict is returned."""
    mode = resolve_mode(mode)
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

    # Linear pieces: current state, plus the section 2.2 scaled previous state.
    next_real = real + FIBONACCI_SCALE * prev_real
    next_imag = imag + FIBONACCI_SCALE * prev_imag

    if mode == "nonlinear":
        raw_capacity = _capacity_raw()
        capacity = capacity + I_SMOOTH * (raw_capacity - capacity)
        capacity = min(I_MAX, max(I_MIN, capacity))
        # Section 2.3: Psi * (I - |Psi|).
        factor = capacity - magnitude
        next_real += real * factor
        next_imag += imag * factor
        # Section 2.6: lambda * conj(Psi) * A, A = tanh(|Psi| * awareness) * exp(i*(theta + arg)).
        loop_amp = math.tanh(magnitude * AWARENESS_HELD)
        argument = math.atan2(imag, real) if magnitude > 0.0 else 0.0
        phase = THETA_LOOP_HELD + argument
        attractor_real = loop_amp * math.cos(phase)
        attractor_imag = loop_amp * math.sin(phase)
        coupled_real = real * attractor_real + imag * attractor_imag
        coupled_imag = real * attractor_imag - imag * attractor_real
        next_real += LAMBDA_LOOP * coupled_real
        next_imag += LAMBDA_LOOP * coupled_imag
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
            + 0.05 * RECURSION_DEPTH_HELD * AWARENESS_HELD
            - VOLATILITY_HELD * 0.02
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

    def __init__(self, path: Path, mode: str | None = None) -> None:
        self.path = Path(path)
        self.mode = resolve_mode(mode)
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
                mode TEXT NOT NULL
            )
            """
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
        state.pop("id", None)
        return state

    def advance(self) -> DynamicsView:
        state = advance_numbers(self.read(), self.mode)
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
                overlaps_json, step_index, mode
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                mode = excluded.mode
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
            ),
        )
