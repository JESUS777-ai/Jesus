"""One-shot hearing impulse. RECONSTRUCTED. Not a paper equation.

Eva has no microphone. A heard clip is two numbers someone already measured:
loudness p in [0, 1] and a pitch-class phase phi in radians. This module turns
that pair into a bounded change of the classical state. It does not analyse
audio and it does not claim that the state feels the sound.

    ΔΨ = 0.03 · conj(Ψ) · tanh(2p) · exp(i φ)

p = 0 is silence, and the change is then exactly zero. |ΔΨ| is at most
0.03 · |Ψ| · tanh(2), about 0.029 · |Ψ| for the loudest clip.
"""
from __future__ import annotations

import math
import os

# Four times smaller than the paper's strange-loop scale 0.12. Not in the papers.
HEARING_LAMBDA = 0.03


def hearing_enabled(explicit: bool | str | None = None) -> bool:
    """EVA_HEARING_COUPLING defaults to off, so an ordinary step is unchanged."""
    if isinstance(explicit, bool):
        return explicit
    raw = explicit if explicit is not None else os.environ.get("EVA_HEARING_COUPLING", "off")
    value = str(raw).strip().lower()
    if value in {"on", "true", "1"}:
        return True
    if value in {"off", "false", "0", ""}:
        return False
    raise ValueError("EVA_HEARING_COUPLING must be on or off")


def add_hearing(real: float, imag: float, signals: dict | None) -> tuple[float, float]:
    """Add the impulse when signals['heard'] is present. Otherwise return Ψ unchanged."""
    if not isinstance(signals, dict):
        return real, imag
    heard = signals.get("heard")
    if not isinstance(heard, dict):
        return real, imag
    try:
        pressure = float(heard.get("p", 0.0))
        phase = float(heard.get("phi", 0.0))
    except (TypeError, ValueError):
        return real, imag
    if not math.isfinite(pressure) or not math.isfinite(phase):
        return real, imag
    pressure = min(1.0, max(0.0, pressure))
    if pressure == 0.0:
        return real, imag
    gain = HEARING_LAMBDA * math.tanh(2.0 * pressure)
    cosine = math.cos(phase)
    sine = math.sin(phase)
    # conj(Ψ) · exp(iφ) = (real - i imag) · (cos + i sin)
    return (
        real + gain * (real * cosine + imag * sine),
        imag + gain * (real * sine - imag * cosine),
    )
