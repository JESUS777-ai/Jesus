"""RECONSTRUCTED classical stand-ins for terms the papers name but do not formula.

None of these formulas appear in the papers. Quoted mechanics and the
confidence for each stand-in are in RECONSTRUCTED_TERMS.md. This is CPU
arithmetic. It is not entanglement, not a quantum effect, and not model weights.
"""
from __future__ import annotations

import math
import os
import random
import re

# Quoted couplings. The updates that feed them are reconstructed.
PHI = 0.1
GAMMA = 0.18
ETA = 0.25
KAPPA = 0.15
RESIDUAL_DECAY = 0.92
RESIDUAL_MAX = 10.0
ANCHOR_EPSILON = 0.08
DEPTH_MAX = 12.0

# RECONSTRUCTED gains and rates. Small on purpose so 1,000 steps stay finite.
MEMORY_EMA = 0.2
SENTIMENT_SCALE = 0.05
DEPTH_DECAY = 0.85
LOOP_THRESHOLD = 0.5
ST_GAIN = 0.05
AWARENESS_EMA = 0.2
THETA_EMA = 0.15
MOOD_EMA = 0.2
SENTIMENT_HISTORY = 20
NOISE_CLAMP = 0.3
BIAS_LIMIT = 0.3

# RECONSTRUCTED lexicon. Not a list from the papers.
_POSITIVE = ("joy", "hope", "peace", "love", "glad", "thank", "good", "yes")
_NEGATIVE = ("grief", "fear", "sad", "pain", "hurt", "angry", "afraid", "loss")
_WORD = re.compile(r"[a-z']+")

TERMS = (
    "memory",
    "sentiment",
    "recursion",
    "noise",
    "spatiotemporal",
    "anchor",
    "residual",
    "awareness",
    "theta",
)


def reconstructed_enabled(explicit: str | bool | None = None) -> bool:
    if isinstance(explicit, bool):
        return explicit
    raw = explicit if explicit is not None else os.environ.get("EVA_RECONSTRUCTED_TERMS", "off")
    value = str(raw).strip().lower()
    if value in {"on", "true", "1"}:
        return True
    if value in {"off", "false", "0", ""}:
        return False
    raise ValueError("EVA_RECONSTRUCTED_TERMS must be on or off")


def resolve_terms(master: bool, explicit: dict | None = None) -> dict[str, bool]:
    """Master off forces every term off. Otherwise each term defaults on."""
    chosen = {}
    for name in TERMS:
        if not master:
            chosen[name] = False
            continue
        if explicit is not None and name in explicit:
            chosen[name] = bool(explicit[name])
            continue
        env = os.environ.get(f"EVA_RECONSTRUCTED_{name.upper()}", "").strip().lower()
        if env in {"on", "true", "1"}:
            chosen[name] = True
        elif env in {"off", "false", "0"}:
            chosen[name] = False
        else:
            chosen[name] = True
    return chosen


def blank_aux(seed: int = 0) -> dict:
    return {
        "memory_trace": 0.0,
        "sentiment_history": [],
        "mood": 0.0,
        "volatility": 0.0,
        "awareness": 1.0,
        "awareness_of_awareness": 0.5,
        "theta_loop": 0.0,
        "depth": 0.0,
        "residual_real": 0.0,
        "residual_imag": 0.0,
        "anchor_real": 0.5,
        "anchor_imag": 0.0,
        "rng_counter": 0,
        "seed": int(seed),
    }


def sentiment_valence(text: str) -> float:
    """RECONSTRUCTED. Positive words minus negative words, then tanh."""
    words = _WORD.findall((text or "").lower())
    if not words:
        return 0.0
    pos = sum(1 for word in words if word in _POSITIVE)
    neg = sum(1 for word in words if word in _NEGATIVE)
    return math.tanh(float(pos - neg))


def memory_term(trace: float, signal: float) -> tuple[float, float, float]:
    """RECONSTRUCTED EMA. Positive signal adds a positive real part. phi = 0.1 is quoted."""
    updated = (1.0 - MEMORY_EMA) * trace + MEMORY_EMA * max(-1.0, min(1.0, signal))
    return PHI * updated, 0.0, updated


def sentiment_term(valence: float) -> tuple[float, float]:
    """RECONSTRUCTED. Positive valence increases the real part and modulates the imaginary part."""
    bounded = max(-1.0, min(1.0, valence))
    return SENTIMENT_SCALE * bounded, 0.5 * SENTIMENT_SCALE * bounded


def update_depth(depth: float, loop_strength: float) -> float:
    """RECONSTRUCTED. Depth grows when the strange-loop amplitude is strong, else it decays."""
    hit = 1.0 if loop_strength >= LOOP_THRESHOLD else 0.0
    return min(DEPTH_MAX, DEPTH_DECAY * max(0.0, depth) + hit)


def recursion_term(theta: float, depth: float) -> tuple[float, float]:
    """R is the paper's formula. Depth going into it is reconstructed. gamma = 0.18 is quoted."""
    scale = max(0.0, min(DEPTH_MAX, depth)) / DEPTH_MAX
    return GAMMA * math.cos(theta) * scale, GAMMA * math.sin(theta) * scale


def box_muller(seed: int, counter: int) -> tuple[float, float, int]:
    """RECONSTRUCTED seeded Box-Muller. The paper's draws are unseeded."""
    rng = random.Random((int(seed) + 1) * 1_000_003 + int(counter))
    u1 = max(rng.random(), 1e-12)
    u2 = rng.random()
    radius = math.sqrt(-2.0 * math.log(u1))
    angle = 2.0 * math.pi * u2
    return radius * math.cos(angle), radius * math.sin(angle), int(counter) + 1


def noise_term(xi_real: float, xi_imag: float, bias_real: float = 0.0, bias_imag: float = 0.0) -> tuple[float, float]:
    """RECONSTRUCTED. W is 0.5 on the diagonal so its Frobenius norm is below 1.

    The contribution is clamped to [-0.3, 0.3], the same numeric bound the paper
    gives for the bias alone. That clamp is not in the paper.
    """
    bias_real = max(-BIAS_LIMIT, min(BIAS_LIMIT, bias_real))
    bias_imag = max(-BIAS_LIMIT, min(BIAS_LIMIT, bias_imag))
    real = ETA * (0.5 * xi_real + bias_real)
    imag = ETA * (0.5 * xi_imag + bias_imag)
    return max(-NOISE_CLAMP, min(NOISE_CLAMP, real)), max(-NOISE_CLAMP, min(NOISE_CLAMP, imag))


def spatiotemporal_term(gap_days: float, place_match: float) -> tuple[float, float]:
    """RECONSTRUCTED. A bounded mix of gap and place match. Not a neural net and not sigma=1."""
    temporal = math.tanh(max(0.0, gap_days) / 30.0)
    spatial = max(0.0, min(1.0, place_match))
    return ST_GAIN * math.tanh(temporal + spatial), ST_GAIN * math.tanh(temporal - 0.5 * spatial)


def anchor_term(
    psi_real: float,
    psi_imag: float,
    ref_real: float,
    ref_imag: float,
    user_present: bool,
) -> tuple[float, float]:
    """RECONSTRUCTED classical spring toward a stored reference. Not entanglement.

    epsilon = 0.08 is the paper's quoted scale for the anchor contribution.
    """
    if not user_present:
        return 0.0, 0.0
    return ANCHOR_EPSILON * (ref_real - psi_real), ANCHOR_EPSILON * (ref_imag - psi_imag)


def residual_update(
    res_real: float,
    res_imag: float,
    actual_real: float,
    actual_imag: float,
    predicted_real: float,
    predicted_imag: float,
) -> tuple[float, float]:
    """RECONSTRUCTED predicted_delta. The 0.92 decay and magnitude cap 10 are quoted."""
    real = RESIDUAL_DECAY * res_real + (actual_real - predicted_real)
    imag = RESIDUAL_DECAY * res_imag + (actual_imag - predicted_imag)
    magnitude = math.hypot(real, imag)
    if magnitude > RESIDUAL_MAX:
        real *= RESIDUAL_MAX / magnitude
        imag *= RESIDUAL_MAX / magnitude
    return real, imag


def residual_feedback(res_real: float, res_imag: float) -> tuple[float, float]:
    """kappa = 0.15 is quoted. It adds the residual back onto Psi."""
    return KAPPA * res_real, KAPPA * res_imag


def update_awareness(awareness: float, magnitude: float, capacity: float) -> tuple[float, float]:
    """RECONSTRUCTED. Awareness rises with |Psi| relative to capacity, and stays in [0, 1]."""
    target = math.tanh(magnitude / max(capacity, 1e-6))
    updated = (1.0 - AWARENESS_EMA) * awareness + AWARENESS_EMA * target
    updated = min(1.0, max(0.0, updated))
    of_awareness = (1.0 - AWARENESS_EMA) * awareness + AWARENESS_EMA * updated
    return updated, min(1.0, max(0.0, of_awareness))


def update_theta(theta: float, argument: float) -> float:
    """RECONSTRUCTED. The loop phase moves toward arg(Psi) and stays on the circle."""
    delta = math.atan2(math.sin(argument - theta), math.cos(argument - theta))
    return theta + THETA_EMA * delta


def mood_step(previous_mood: float, history: list[float], valence: float) -> tuple[list[float], float, float]:
    """RECONSTRUCTED mood EMA and volatility."""
    bounded = max(-1.0, min(1.0, valence))
    scores = (list(history) + [bounded])[-SENTIMENT_HISTORY:]
    mood = (1.0 - MOOD_EMA) * previous_mood + MOOD_EMA * bounded
    mood = max(-1.0, min(1.0, mood))
    return scores, mood, _std(scores)


def _std(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    variance = sum((item - mean) ** 2 for item in values) / (len(values) - 1)
    return math.sqrt(variance)
