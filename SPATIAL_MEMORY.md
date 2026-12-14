# Spatial memory

A place in this package is a label the user typed. Examples: "the lake", "my room". It is not a coordinate, not a city looked up from an address, and not a device location.

**Nothing here senses location.** There is no IP geolocation, no GPS or device location, no reverse geocoding, and no network call to find a place. If the user has not stated a place and has not passed one in, the place is unknown and the line says `place: not stated`.

## How a place gets set

Only two ways:

1. The message itself, and only these shapes (after extra spaces are collapsed):
   - `I'm at X` or `I am at X`
   - `I'm in X` or `I am in X`
   - `back home`, `I'm home`, or `I am home` → the label `home`
2. An explicit argument: `turn(..., place="the lake")` or `python -m eva --once "..." --place "the lake"`.

The label is stored as the user wrote it. Matching later ignores case and extra spaces. `The Lake` matches `the lake`.

The current place stays until a new statement or a new explicit place replaces it. A message that does not state a place does not clear it and does not guess one.

These do not set a place: `I'm at a loss`, `I'm in trouble`, `I'm in the zone`, `I'm interested in the lake`, `I was at the lake`, `The lake is quiet`. A place phrase is also dropped if it is longer than six words or if it continues after and/but/so/because/while/when/with. The rejected phrases are listed in `eva/memory/place.py`.

`place_kind` is one of `home`, `outdoors`, `church`, `travel`, `other`, `sound`, or null. `sound` is only set with `--place-kind sound`. It is not inferred from the words in a message. It comes from a short word list inside the label the user gave (`room` → home, `lake` → outdoors, `church` → church, `airport` → travel). Anything else stated is `other`. That list is not a map. `--place-kind` can set the kind directly when `--place` is used.

Older databases gain nullable `place` and `place_kind` columns. Existing rows stay null. No rows are deleted.

## Formula

The time-weighted score from `TEMPORAL_MEMORY.md` is multiplied by a spatial weight:

```text
score = relevance * time_weight * spatial_weight

spatial_weight = 1
    when no current place has been stated

spatial_weight = 1
    + place_boost        if the memory's place label matches the current place
    + place_kind_boost   if both kinds are set and equal
```

Defaults: `place_boost` 0.5, `place_kind_boost` 0.2.

A matching label and a matching kind both apply, so "the lake" while the current place is "the lake" and both kinds are `outdoors` weighs `1 + 0.5 + 0.2 = 1.7`. The same kind with a different label weighs `1.2`. No match weighs `1`. A memory with no stored place does not match. With no current place, every spatial weight is `1`, and the score is the time score alone.

## What the model is told

A factual clock block, then the existing elapsed-time line:

```text
Now: 2026-12-13 21:04 CST, place: the lake (stated by the user). Last time here: 12 days ago.
Last conversation: 12 days ago (2026-12-01 21:04 CST). Current time: 2026-12-13 21:04 CST.
```

`Last time here` is the latest stored message with the same place label at or before the process clock. If there is none, it says `none stored`. The clock can be injected. The program does not wait in order to produce a gap.

If the place was passed with `--place` or the `place` argument, the line says `set explicitly` instead of `stated by the user`.

A stored line is quoted with its age and place only when a place was stored, for example `3 weeks ago, at the lake: ...`. Age of 14 days or more is floored into weeks (21 days is 3 weeks, 12 days stays 12 days). The stored text itself is not rewritten. Lines with no place are quoted as before.

## Settings

Not secrets. Unset means the default. This package does not read a `.env` file.

| Variable | Default |
|---|---|
| `EVA_MEMORY_PLACE_BOOST` | 0.5 |
| `EVA_MEMORY_PLACE_KIND_BOOST` | 0.2 |
| `EVA_TIMEZONE` | America/Chicago |

## Tests

Command:

```text
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest eva/tests -v -p no:cacheprovider --tb=line
```

```text
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.2.0, pluggy-1.7.0 -- /usr/bin/python3
rootdir: /workspace
collecting ... collected 27 items

eva/tests/test_recovery.py::test_original_prompt_files_are_unchanged PASSED [  3%]
eva/tests/test_recovery.py::test_default_identity_is_a_proposed_recovery_prompt PASSED [  7%]
eva/tests/test_recovery.py::test_every_identity_loads_with_its_label_and_omits_operational_prompt_text PASSED [ 11%]
eva/tests/test_recovery.py::test_recovered_coordinator_prompt_is_verbatim PASSED [ 14%]
eva/tests/test_recovery.py::test_specialist_lines_are_in_the_router_source PASSED [ 18%]
eva/tests/test_recovery.py::test_tampered_identity_file_is_rejected PASSED [ 22%]
eva/tests/test_recovery.py::test_memory_persists_and_refuses_weights PASSED [ 25%]
eva/tests/test_recovery.py::test_mock_conversation_keeps_history_and_does_not_use_the_network PASSED [ 29%]
eva/tests/test_recovery.py::test_xai_and_openai_raise_before_any_request PASSED [ 33%]
eva/tests/test_recovery.py::test_tool_approval_gate_and_scripture_stub PASSED [ 37%]
eva/tests/test_recovery.py::test_unapproved_tool_call_from_the_provider_is_refused PASSED [ 40%]
eva/tests/test_recovery.py::test_audit_chain_drops_secrets_and_backup_hashes_match PASSED [ 44%]
eva/tests/test_recovery.py::test_cli_mock_once_and_identity_list PASSED  [ 48%]
eva/tests/test_spatial_memory.py::test_extractor_accepts_direct_statements_and_rejects_lookalikes PASSED [ 51%]
eva/tests/test_spatial_memory.py::test_spatial_boost_orders_matches_and_stays_neutral_without_a_place PASSED [ 55%]
eva/tests/test_spatial_memory.py::test_perspective_line_with_and_without_a_stated_place PASSED [ 59%]
eva/tests/test_spatial_memory.py::test_explicit_place_persists_and_a_non_statement_does_not_guess PASSED [ 62%]
eva/tests/test_spatial_memory.py::test_three_weeks_annotation_uses_the_stored_label PASSED [ 66%]
eva/tests/test_spatial_memory.py::test_old_database_gains_null_place_columns_without_losing_rows PASSED [ 70%]
eva/tests/test_spatial_memory.py::test_place_code_does_not_geolocate_or_open_a_network PASSED [ 74%]
eva/tests/test_temporal_memory.py::test_half_life_and_salience_formula_are_exact PASSED [ 77%]
eva/tests/test_temporal_memory.py::test_keyword_salience_is_transparent_and_an_explicit_value_wins PASSED [ 81%]
eva/tests/test_temporal_memory.py::test_decay_ordering_salience_protection_and_recall_refresh PASSED [ 85%]
eva/tests/test_temporal_memory.py::test_elapsed_time_line_uses_the_clock_and_does_not_invent_a_gap PASSED [ 88%]
eva/tests/test_temporal_memory.py::test_old_low_salience_text_is_shortened_only_in_the_prompt PASSED [ 92%]
eva/tests/test_temporal_memory.py::test_other_session_recall_bumps_the_decay_clock PASSED [ 96%]
eva/tests/test_temporal_memory.py::test_schema_migration_keeps_rows_and_fills_missing_timestamps PASSED [100%]

============================== 27 passed in 0.23s ==============================
```

Exit code 0. The first 20 are the recovery and temporal tests. No network call was made.
