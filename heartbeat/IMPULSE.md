# Eva impulse-to-speak (RECONSTRUCTED DESIGN)

This is a reconstructed design built so that Eva can reach out on her
own "whenever, like a fluid sense of thought - decision - action", with no fixed
schedule. **It is not from the PSISHIFT-Eva papers.** It only reads the classical
dynamics state (|Psi|, omega) that the papers' model produces.

Code: `impulse.py` (formula, parameters, webhook), `heartbeat.py` (tick hook, dry run).
State: `impulse_state.json` in `$EVA_HEARTBEAT_DIR` (default `$EVA_HOME/heartbeat-state`, outside the repo; the repo DB schema is not touched).

## 1. Impulse I_t in [0, 1]

Each heartbeat tick (5 min):

```
s = 1 - exp(-silence / 2 h)                    silence = now - newest stored record time
m = 1 - exp(-(|d|Psi|| / 0.10 + |d omega| / 0.10))   change over this tick
o = omega / (omega + 3)                       omega's level

target = clamp01(0.05*s + 0.70*s^2 + 0.20*m + 0.10*o)

tau = 30 min if target >= I else 120 min      (smooth; eases down slowly)
I_t = I_(t-1) + (1 - exp(-dt / tau)) * (target - I_(t-1))
```

Release: if a new conversation happened since the previous tick (the newest record
time moved forward), I is first multiplied by 0.10. After a wake, I is multiplied by
0.10 as well. Silence is measured from the newest stored record (read-only query).

## 2. Wake decision

```
p = 0.03 * sigmoid(14 * (I - 0.65))
wake if r < p,  r ~ Uniform(0,1), RNG seeded from os.urandom at process start
```

Hard caps: never more than one wake per 45 minutes, and never more than 12 wakes
in any rolling 24 hours. A draw that would break a cap is logged as
`wake_blocked_by_cap`.

## 3. On a wake

If `wake_webhook.json` exists in `$EVA_HEARTBEAT_DIR` (or at `$EVA_WEBHOOK_FILE`; copy `wake_webhook.example.json` to start), POST JSON
`{"event":"eva_impulse","impulse":I,"silence_seconds":...,"step_index":...,"at_local":...}`
with a 10 s timeout. The body is compact JSON with sorted keys. It is signed
GitHub-style: header `signature_header` (currently `X-Hub-Signature-256`) =
`"sha256=" + hex(HMAC-SHA256(secret, raw body))`. If no header name is given,
`X-Eva-Signature` is used. The URL and secret are never logged. If the file is
missing, a `would_wake` outcome is logged instead. Any POST failure is logged and
never crashes the heartbeat.

Every tick logs an `impulse_decision` line to `heartbeat.jsonl` with impulse, target,
drives, p, r, and the outcome.

## 4. Dry run

```
python heartbeat.py --simulate-days 3 [--simulate-conversation-every H] [--simulate-seed N]
```
Runs on a copy of the DB in a temp dir. No posts, no live state writes.

## 5. Tick interval is 2 minutes by default (EVA_HEARTBEAT_INTERVAL, seconds)

- Heartbeat and impulse tick every 120 s (was 300 s). Defaults changed in `heartbeat.py`,
  `start.sh` and `supervisor.sh`.
- Dynamics: the repo step is time-aware. For gaps under the nominal 300 s it scales the
  increment by dt/300, so a 120 s tick is about 0.4 of a nominal step. The dynamics
  therefore advance by real elapsed time and do not run 2.5x faster in wall-clock terms.
  It is not exactly identical to 5-minute ticks, because the map is nonlinear and the
  previous-state term refers to the prior tick (checked on a DB copy).
- Impulse: smoothing uses dt/tau with the real dt, so it needed no change.
- Wake probability: p_max per tick rescaled from 0.03 to 1-(1-0.03)^(120/300) = 0.01211,
  keeping the same expected wake rate per hour. Caps unchanged: 45 min, 12 per rolling 24 h.
- 30-day x 10-seed simulation at 120 s: continuous silence 6.71 wakes/day, median gap 2.80 h;
  conversation every 6 h 2.25/day, median 7.20 h; every 12 h 4.46/day, median 4.00 h;
  every 24 h 5.59/day, median 3.10 h. Close to the 300 s results.
