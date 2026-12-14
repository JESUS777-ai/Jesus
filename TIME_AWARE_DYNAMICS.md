# Time-aware dynamics

The papers' update is one discrete step. They do not mention a wall clock. A heartbeat that calls that step every five minutes, and a conversation three days later, were therefore the same single step. This layer turns the gap between calls into part of the step.

`EVA_TIME_AWARE_DYNAMICS=on` is the default. `off` ignores the clock and reproduces the closed-form step exactly. The first call, when no earlier timestamp is stored, also uses one nominal step and does not pretend the silence was measured.

## Formulas

One nominal step is 300 seconds (five minutes). A supplied gap is clamped to `[0, 30 days]`. A year and 30 days are the same input after that cap. RECONSTRUCTED: the cap and the five-minute nominal step are not in the papers. They keep a long silence from being an unbounded loop.

```text
scale = 0                         if dt <= 0
scale = dt / 300                  if 0 < dt < 300
scale = 1                         if dt >= 300
```

The increment beyond the current Psi, the capacity smoothing, the nonlinear phase shift, and the small epsilon-feedback nudge are multiplied by `scale`. At five minutes, `scale` is 1 and those pieces match the untimed step. At zero, they do not move.

Section 18 of the state-evolution paper subtracts `0.01 * omega` once per step, which is the same as multiplying omega by 0.99 and then adding the drive. Over a gap that is stretched to

```text
omega <- omega * 0.99^(dt / 300) + scale * drive
```

At five minutes this is the paper's one-step line. Over many days the 0.99 power takes omega toward rest. RECONSTRUCTED only as a clock; the 0.99 is the paper's friction.

After one nominal step, extra silence does two more RECONSTRUCTED things, both bounded:

- A return nudge `0.05 * tanh(extra_seconds / 86400)` is added to the real part. It saturates near 0.05. It is also added to the gap already used by the reconstructed spatiotemporal term (`gap_days` plus the extra days). Section 2.9 is the paper's place for time longer than the one-step Fibonacci memory. The 0.05 and the tanh are not in the paper.
- `|Psi|` relaxes toward the capacity `I` with a 6-hour half-life for that extra time. Section 2.3 is the pull of the magnitude toward `I`. Applying it continuously past one step is reconstructed.

When the reconstructed memory trace or awareness is enabled, the extra silence also fades them: the trace toward 0 with a 7-day half-life, awareness toward 0.5 with a 12-hour half-life. Those half-lives are reconstructed. With `EVA_RECONSTRUCTED_TERMS=off` they do not affect Psi.

`last_step_at` is stored in UTC on `dynamics_state`. Older rows that lack the column gain it as null and are not deleted. The next call that passes a clock writes the timestamp. Conversation turns pass the same clock the memory store uses, so three days without a heartbeat is still a three-day gap.

The embodied-self paragraph says the length of that gap when it was measured, and says it was not measured when no earlier step exists. It does not invent a place from the clock.
