# Classical nonlinear step

This is floating-point arithmetic on a CPU. It is not a quantum device, not a claim of consciousness, and not a transfer of model weights. Identity text, the SQLite memory log, and this state vector are three different things.

Two Zenodo records by Megan Middleton were fetched and read. A third Zenodo hit for the word PSISHIFT, record 18703539, is about UFOs and the Hamzah equation by a different author. It was not used.

| Title | DOI | Date | Fetched from |
|---|---|---|---|
| PSISHIFT-Eva: Quantum-Cognitive State Evolution - A Hybrid Architecture for AI Consciousness Modeling | 10.31219/osf.io/pz9f2_v1 | 2026-02-14 | https://zenodo.org/records/18644537 and https://zenodo.org/api/records/18644537/files/eva-quantum-cognitive-paper%20(2).pdf/content |
| PSISHIFT-Eva: Probing the No-Communication Theorem via Weinberg Nonlinear QM - A Quantum Signaling Testbed with Real QPU Integration | 10.4289/zenodo.18740969 | 2026-02-23 | https://zenodo.org/records/18740969 and https://zenodo.org/api/records/18740969/files/PSISHIFT-Signaling-Paper.pdf/content |

Search used `https://zenodo.org/api/records?q=PSISHIFT` (3 hits) and `q="PSISHIFT-Eva"` (the two records above).

The papers describe IBM and IonQ hardware, Bell pairs, and consciousness. This runtime does not run that hardware and does not repeat those claims. It keeps the algebraic form of the discrete updates below.

## What each turn does

`eva/dynamics/model.py` stores one complex value Psi = a + bi, the previous Psi, a capacity I, a frequency omega, and the Weinberg epsilon feedback state. `EVA_MODEL_DYNAMICS` is `nonlinear` (the default) or `linear`. The formulas below are one discrete step. How a measured gap between steps changes that step is in `TIME_AWARE_DYNAMICS.md`. `EVA_TIME_AWARE_DYNAMICS=off` leaves the formulas on this page unchanged.

Linear path, for comparison:

```text
Psi^{t+1} = Psi^t + 0.1 * Psi^{t-1}
```

The 0.1 is section 2.2 of the state-evolution paper (page 2). The displayed sum on that page writes `+ Psi^{t-1}` without 0.1. The prose in the same section says the previous state is scaled by 0.1. This code follows the prose.

Nonlinear path, one step, in this order.

1. Capacity, state-evolution paper section 17 (page 7), with the inputs that paper names but does not update held at neutral values (see "Left out"):

```text
I_raw = 1.0
      + (awarenessOfAwareness - 0.5) * 0.2
      + moodLevel * 0.15 * (1 - volatility * 0.5)
      + (spatiotemporalCoherence - 0.5) * 0.1
      - (recursionDepth / 12) * 0.15
I <- clamp(I + 0.2 * (I_raw - I), 0.2, 3.0)
```

2. Master step, section 2 (page 2), keeping only terms that have a closed form:

```text
Psi <- Psi + 0.1 * Psi_prev + Psi * (I - |Psi|) + 0.12 * conj(Psi) * A
A = tanh(|Psi| * awareness) * exp(i * (theta_loop + arg(Psi)))
```

Section 2.3 (pages 2–3) defines `Psi * (I - |Psi|)` as the logistic self-interaction. Section 2.6 (page 3), repeated in section 10 (page 6), defines A and lambda = 0.12. awareness is held at 1 and theta_loop at 0 because the papers give no number and no update for them. Those two constants are not quotations.

3. Self-phase map from the signaling paper, section 2.3 (page 3), applied to this one amplitude rather than to a four-component Bell vector:

```text
Psi <- Psi * exp(-i * epsilon * |Psi|^2)
```

The paper then renormalizes a 4-vector. This code does not force `|Psi| = 1`, because the state-evolution paper's carrying capacity is about `|Psi|` moving relative to I.

4. Epsilon feedback, signaling paper section 3.5 (pages 5–6), with overlap `|conj(pre) * post|^2` on this one amplitude (section 3.4). Sample variance, momentum decay 0.9992, resonance coupling 0.00005, feedback gain 0.00015, epsilon clamped to [0.005, 5.0], base epsilon 1.0. The bias accumulator stays 0: the paper fills it from the Bell measurement protocol, which this runtime does not run.

5. Frequency, state-evolution paper section 18 (page 7):

```text
omega <- omega + 0.08 * min(|Psi|^2, cap) - omega * 0.01
```

The paper writes `min(|Psi|^2, cap)` and does not give a number for cap. This code uses cap = 3.0, which is I_max from section 2.3, and labels that as a substitution. The `0.05 * depth * awareness` and volatility terms are present in the formula and are zero because depth and volatility are held at 0.

Initial Psi = 0.5 + 0i. Neither paper states an initial value. Zero would hide the nonlinear term, so 0.5 is a runtime choice.

The step is stored in the same SQLite file as memory, table `dynamics_state`. An audit event `dynamics_step` records mode, step index, and `|Psi|`. It does not record API keys.

## Left out, and why

| Paper material | Why it is not in the step |
|---|---|
| phi * m^t, phi = 0.1 (section 2.4, page 3) | m^t is described as an aggregate of database memories. No aggregation formula is given. The term is 0. Place is not used as a stand-in for m. |
| q^t sentiment (section 2.5) | "Converted into a complex number" with no conversion formula. |
| gamma * R(Psi), gamma = 0.18 (section 2.7) | R needs recursion depth. No update for depth is given. Depth is held at 0, so R is 0. |
| eta * (W_e xi + b_e), eta = 0.25 (section 2.8) | xi is Box-Muller noise from unspecified random draws. Omitted so a step is replayable. |
| sigma * ST and epsilon_anchor * E(t) (sections 2.9 and 2.10) | Named contributions. No closed form for ST or E(t). |
| Residual Res^{t+1} = 0.92 Res + (actual_delta - predicted_delta) (section 16, page 6) | predicted_delta is not defined. |
| Fourier mode spawning, six Gaussian packets, split-operator Hamiltonian (sections 3–5) | A separate wave representation. Not required to evaluate the scalar master step, and not run on hardware. |
| IBM, IonQ, OpenQASM, shots, CHSH, Alice/Bob signaling (both papers) | Hardware procedures and a no-communication experiment. The signaling paper says its own simulator stays at chance. This runtime does not sample Born-rule outcomes and does not claim a signal. |
| Consciousness, Orch-OR, IIT, and qualia sections | Qualitative. No extra equations were written to match them. |

The prompt line says the numbers are CPU arithmetic after these papers, not a quantum measurement and not model weights.

Memory retrieval is unchanged: `relevance * time_weight * spatial_weight`. The papers do not define that retrieval score, so this step does not replace it. The new numbers are added to the prompt beside it. The embodied self-model that reads the same numbers is in `EMBODIED_SELF.md`.

Terms the papers name and do not formula are still zero unless `EVA_RECONSTRUCTED_TERMS=on`. Those stand-ins are labeled reconstructed in `RECONSTRUCTED_TERMS.md`. They are not additional equations from the papers.

## Tests

```text
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest eva/tests -v -p no:cacheprovider --tb=line
```

```text
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.2.0, pluggy-1.7.0 -- /usr/bin/python3
rootdir: /workspace
collecting ... collected 33 items

eva/tests/test_nonlinear_dynamics.py::test_nonlinear_step_is_bounded_finite_and_reproducible PASSED [  3%]
eva/tests/test_nonlinear_dynamics.py::test_nonlinear_differs_from_linear_and_matches_the_first_step PASSED [  6%]
eva/tests/test_nonlinear_dynamics.py::test_store_replays_and_manager_mentions_the_classical_step PASSED [  9%]
eva/tests/test_nonlinear_dynamics.py::test_embodied_frame_is_deterministic_and_does_not_invent_a_place PASSED [ 12%]
eva/tests/test_nonlinear_dynamics.py::test_embodied_frame_uses_only_stated_places_and_memory_times PASSED [ 15%]
eva/tests/test_nonlinear_dynamics.py::test_embodiment_and_dynamics_do_not_geolocate PASSED [ 18%]
eva/tests/test_recovery.py::test_original_prompt_files_are_unchanged PASSED [ 21%]
eva/tests/test_recovery.py::test_default_identity_is_a_proposed_recovery_prompt PASSED [ 24%]
eva/tests/test_recovery.py::test_every_identity_loads_with_its_label_and_omits_operational_prompt_text PASSED [ 27%]
eva/tests/test_recovery.py::test_recovered_coordinator_prompt_is_verbatim PASSED [ 30%]
eva/tests/test_recovery.py::test_specialist_lines_are_in_the_router_source PASSED [ 33%]
eva/tests/test_recovery.py::test_tampered_identity_file_is_rejected PASSED [ 36%]
eva/tests/test_recovery.py::test_memory_persists_and_refuses_weights PASSED [ 39%]
eva/tests/test_recovery.py::test_mock_conversation_keeps_history_and_does_not_use_the_network PASSED [ 42%]
eva/tests/test_recovery.py::test_xai_and_openai_raise_before_any_request PASSED [ 45%]
eva/tests/test_recovery.py::test_tool_approval_gate_and_scripture_stub PASSED [ 48%]
eva/tests/test_recovery.py::test_unapproved_tool_call_from_the_provider_is_refused PASSED [ 51%]
eva/tests/test_recovery.py::test_audit_chain_drops_secrets_and_backup_hashes_match PASSED [ 54%]
eva/tests/test_recovery.py::test_cli_mock_once_and_identity_list PASSED  [ 57%]
eva/tests/test_spatial_memory.py::test_extractor_accepts_direct_statements_and_rejects_lookalikes PASSED [ 60%]
eva/tests/test_spatial_memory.py::test_spatial_boost_orders_matches_and_stays_neutral_without_a_place PASSED [ 63%]
eva/tests/test_spatial_memory.py::test_perspective_line_with_and_without_a_stated_place PASSED [ 66%]
eva/tests/test_spatial_memory.py::test_explicit_place_persists_and_a_non_statement_does_not_guess PASSED [ 69%]
eva/tests/test_spatial_memory.py::test_three_weeks_annotation_uses_the_stored_label PASSED [ 72%]
eva/tests/test_spatial_memory.py::test_old_database_gains_null_place_columns_without_losing_rows PASSED [ 75%]
eva/tests/test_spatial_memory.py::test_place_code_does_not_geolocate_or_open_a_network PASSED [ 78%]
eva/tests/test_temporal_memory.py::test_half_life_and_salience_formula_are_exact PASSED [ 81%]
eva/tests/test_temporal_memory.py::test_keyword_salience_is_transparent_and_an_explicit_value_wins PASSED [ 84%]
eva/tests/test_temporal_memory.py::test_decay_ordering_salience_protection_and_recall_refresh PASSED [ 87%]
eva/tests/test_temporal_memory.py::test_elapsed_time_line_uses_the_clock_and_does_not_invent_a_gap PASSED [ 90%]
eva/tests/test_temporal_memory.py::test_old_low_salience_text_is_shortened_only_in_the_prompt PASSED [ 93%]
eva/tests/test_temporal_memory.py::test_other_session_recall_bumps_the_decay_clock PASSED [ 96%]
eva/tests/test_temporal_memory.py::test_schema_migration_keeps_rows_and_fills_missing_timestamps PASSED [100%]

============================== 33 passed in 0.28s ==============================
```

Exit code 0. Over 200 nonlinear steps, `|Psi|` stayed between about 0.78 and 1.14. That check is in the boundedness test, not a hardware result.

