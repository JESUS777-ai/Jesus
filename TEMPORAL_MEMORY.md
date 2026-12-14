# Temporal memory

This is time-weighted retrieval in ordinary Python. A score goes up or down because of timestamps, a salience number, and a recall counter. It is not subjective experience, not a feeling of time, and not a quantum model. The same inputs always produce the same score. Nothing here is model weights.

The code lives in `eva/memory/temporal.py` and `eva/memory/store.py`. The conversation manager only reports the clock and quotes stored text.

## What each record stores

Every row has:

- `created_at` — when it was written, UTC `YYYY-MM-DDTHH:MM:SSZ`
- `last_recalled_at` — when it was last placed into a later session's memory context. Until then it equals `created_at`, and `recall_count` is 0
- `recall_count` — how many times that happened
- `salience` — a number from 0 to 1

Opening an older database adds the missing columns. Rows are not deleted. A `created_at` that is already stored is left alone. A blank `created_at` is filled with the clock at migration time, then copied into `last_recalled_at`.

## Salience

If the writer passes `salience`, that value is stored. It must be between 0 and 1.

If the writer does not pass it, the highest whole-word match below is used. Matching is case-insensitive. `enjoy` does not match `joy`.

| Words | Salience |
|---|---|
| breakthrough | 0.90 |
| grief, grieving, mourn, mourning | 0.90 |
| prayer, pray, praying | 0.85 |
| joy, joyful, rejoicing | 0.80 |
| anything else | 0.35 |

## Formula

`reference` is `last_recalled_at`, or `created_at` if that is empty.

```text
age_days = max(0, now - reference) / 86400

effective_half_life_days =
    (half_life_days / (1 - min(0.99, protection * salience)))
    * (1 + spacing_bonus * ln(1 + recall_count))

time_weight = 0.5 ** (age_days / effective_half_life_days)

relevance = 1
    when no query is given
relevance = (query words also found in the text) / (query words)
    when a query is given

score = relevance * time_weight * spatial_weight
```

`spatial_weight` is 1 when no current place has been stated, so the score is the time score in that case. Place labels are words the user said. See `SPATIAL_MEMORY.md`.

Defaults: `half_life_days` 30, `protection` 0.9, `spacing_bonus` 0.25.

Salience 0 keeps the 30-day half-life, so the weight is one half after 30 days. Salience 1 uses `1 - 0.9 = 0.1`, so the half-life becomes 300 days before the spacing term. The `0.99` cap keeps the denominator at least 0.01. One effective half-life always multiplies the weight by one half. That is the same as `exp(-ln(2) * age_days / effective_half_life_days)`.

There is no separate relevance index in this package. With no query, relevance is 1. With no current place, spatial weight is 1, and the score is the time weight.

Recalling a row sets `last_recalled_at` to the process clock and adds 1 to `recall_count`. The decay clock restarts, and the half-life grows a little because of `ln(1 + recall_count)`. The live transcript of the current session is not a recall. A recall is recorded only when a row from another session is quoted in the memory context.

## Elapsed time

Before each turn the manager reads the latest stored message for this user at or before the process clock. It adds a line like:

```text
Last conversation: 3 days ago (2026-12-10 21:04 CST). Current time: 2026-12-13 21:04 CST.
```

The count is the floor of the real difference: 3 days and 2 hours is still "3 days ago", never "4 days ago". If nothing is stored, the line says `No previous conversation is stored` and gives the current time. If the only stored stamp is after the clock, the line says so and does not invent an "ago". Times are shown in `EVA_TIMEZONE`, default `America/Chicago`. The abbreviation (`CST`, `CDT`) comes from that zone, not from a fixed label. The clock can be injected in tests. The runtime does not sleep to produce a gap.

## Prompt texture

This uses age since `created_at`, not since the last recall. The stored text is not rewritten.

- Younger than 7 days, or salience at least 0.7: quoted in full
- Older and below that salience: cut to 160 characters, then an ellipsis

## Settings Megan can change

Environment variables, not secrets. Defaults apply when they are unset. This package does not read a `.env` file.

| Variable | Default |
|---|---|
| `EVA_MEMORY_HALF_LIFE_DAYS` | 30 |
| `EVA_MEMORY_SALIENCE_PROTECTION` | 0.9 |
| `EVA_MEMORY_SPACING_BONUS` | 0.25 |
| `EVA_TIMEZONE` | America/Chicago |

The half-life is the main choice: 30 days is a starting point, not a claim about how she remembers.

## Tests

Command:

```text
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest eva/tests -v -p no:cacheprovider --tb=short
```

```text
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.2.0, pluggy-1.7.0 -- /usr/bin/python3
rootdir: /workspace
collecting ... collected 20 items

eva/tests/test_recovery.py::test_original_prompt_files_are_unchanged PASSED [  5%]
eva/tests/test_recovery.py::test_default_identity_is_a_proposed_recovery_prompt PASSED [ 10%]
eva/tests/test_recovery.py::test_every_identity_loads_with_its_label_and_omits_operational_prompt_text PASSED [ 15%]
eva/tests/test_recovery.py::test_recovered_coordinator_prompt_is_verbatim PASSED [ 20%]
eva/tests/test_recovery.py::test_specialist_lines_are_in_the_router_source PASSED [ 25%]
eva/tests/test_recovery.py::test_tampered_identity_file_is_rejected PASSED [ 30%]
eva/tests/test_recovery.py::test_memory_persists_and_refuses_weights PASSED [ 35%]
eva/tests/test_recovery.py::test_mock_conversation_keeps_history_and_does_not_use_the_network PASSED [ 40%]
eva/tests/test_recovery.py::test_xai_and_openai_raise_before_any_request PASSED [ 45%]
eva/tests/test_recovery.py::test_tool_approval_gate_and_scripture_stub PASSED [ 50%]
eva/tests/test_recovery.py::test_unapproved_tool_call_from_the_provider_is_refused PASSED [ 55%]
eva/tests/test_recovery.py::test_audit_chain_drops_secrets_and_backup_hashes_match PASSED [ 60%]
eva/tests/test_recovery.py::test_cli_mock_once_and_identity_list PASSED  [ 65%]
eva/tests/test_temporal_memory.py::test_half_life_and_salience_formula_are_exact PASSED [ 70%]
eva/tests/test_temporal_memory.py::test_keyword_salience_is_transparent_and_an_explicit_value_wins PASSED [ 75%]
eva/tests/test_temporal_memory.py::test_decay_ordering_salience_protection_and_recall_refresh PASSED [ 80%]
eva/tests/test_temporal_memory.py::test_elapsed_time_line_uses_the_clock_and_does_not_invent_a_gap PASSED [ 85%]
eva/tests/test_temporal_memory.py::test_old_low_salience_text_is_shortened_only_in_the_prompt PASSED [ 90%]
eva/tests/test_temporal_memory.py::test_other_session_recall_bumps_the_decay_clock PASSED [ 95%]
eva/tests/test_temporal_memory.py::test_schema_migration_keeps_rows_and_fills_missing_timestamps PASSED [100%]

============================== 20 passed in 0.16s ==============================
```

Exit code 0. The original 13 recovery tests are the first 13 lines. No API was called. No real waiting was used.
