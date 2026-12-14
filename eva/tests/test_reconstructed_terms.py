"""Reconstructed terms stay off unless asked, and stay finite when they are on."""
from __future__ import annotations

import math

from eva.dynamics.model import _initial, advance_numbers
from eva.dynamics.reconstructed import (
    anchor_term,
    memory_term,
    mood_step,
    noise_term,
    recursion_term,
    residual_update,
    sentiment_term,
    sentiment_valence,
    spatiotemporal_term,
    update_awareness,
    update_depth,
    update_theta,
)

HARSH = {
    "text": "joy love hope peace glad thank good yes",
    "memory_signal": 1.0,
    "gap_days": 30.0,
    "place_match": 1.0,
    "user_present": True,
}


def test_off_matches_the_closed_form_step_exactly():
    left = _initial()
    right = _initial()
    for _ in range(20):
        left = advance_numbers(left, "nonlinear")
        right = advance_numbers(right, "nonlinear", reconstructed=False, signals=HARSH)
    assert left["psi_real"] == right["psi_real"]
    assert left["psi_imag"] == right["psi_imag"]
    assert left["omega"] == right["omega"]
    assert left["epsilon"] == right["epsilon"]
    assert left["capacity"] == right["capacity"]


def test_all_terms_stay_finite_for_a_thousand_steps_and_replay():
    first = _initial()
    second = _initial()
    first["seed"] = 3
    second["seed"] = 3
    magnitudes = []
    for _ in range(1000):
        first = advance_numbers(first, "nonlinear", reconstructed=True, signals=HARSH)
        second = advance_numbers(second, "nonlinear", reconstructed=True, signals=HARSH)
        magnitude = math.hypot(first["psi_real"], first["psi_imag"])
        magnitudes.append(magnitude)
        for key in (
            "psi_real",
            "psi_imag",
            "capacity",
            "omega",
            "epsilon",
            "depth",
            "mood",
            "awareness",
            "residual_real",
            "residual_imag",
        ):
            assert math.isfinite(float(first[key]))
        assert first["psi_real"] == second["psi_real"]
        assert first["psi_imag"] == second["psi_imag"]
    assert max(magnitudes) < 10.0
    assert first["psi_real"] != advance_numbers(_initial(), "nonlinear")["psi_real"]


def test_each_reconstructed_term_moves_in_the_direction_its_description_says():
    # Memory: a positive aggregate adds a positive real contribution.
    real, imag, trace = memory_term(0.0, 1.0)
    assert real > 0.0 and imag == 0.0 and trace > 0.0
    assert memory_term(0.0, -1.0)[0] < 0.0

    # Sentiment: positive words increase the real part; negative words decrease it.
    assert sentiment_valence("joy hope peace") > 0.0
    assert sentiment_valence("grief fear pain") < 0.0
    assert sentiment_term(1.0)[0] > 0.0
    assert sentiment_term(-1.0)[0] < 0.0
    assert sentiment_term(1.0)[1] > 0.0

    # Recursion: with theta 0, a positive depth adds a positive real part, and depth grows
    # only when the loop amplitude is strong.
    assert recursion_term(0.0, 12.0)[0] > 0.0
    assert recursion_term(0.0, 0.0)[0] == 0.0
    assert update_depth(0.0, 0.9) > 0.0
    assert update_depth(4.0, 0.0) < 4.0

    # Noise: a positive draw through a positive weight increases the real part.
    assert noise_term(1.0, 0.0)[0] > 0.0
    assert noise_term(-1.0, 0.0)[0] < 0.0

    # Spatiotemporal: a long gap and a place match push the real part up.
    assert spatiotemporal_term(30.0, 1.0)[0] > spatiotemporal_term(0.0, 0.0)[0]

    # Anchor: a classical pull toward a higher reference is positive. No user, no pull.
    assert anchor_term(0.0, 0.0, 0.5, 0.0, True)[0] > 0.0
    assert anchor_term(0.0, 0.0, 0.5, 0.0, False) == (0.0, 0.0)

    # Residual: an actual state above the linear forecast increases the residual.
    assert residual_update(0.0, 0.0, 1.0, 0.0, 0.0, 0.0)[0] > 0.0

    # Awareness rises when |Psi| is large. Theta moves toward arg(Psi).
    awareness, _of = update_awareness(0.0, 2.0, 1.0)
    assert awareness > 0.0
    assert update_theta(0.0, 1.0) > 0.0
    _scores, mood, _vol = mood_step(0.0, [], 1.0)
    assert mood > 0.0
