#!/usr/bin/env python3
"""Eva idle heartbeat: one local dynamics step every interval, 24/7.

Uses the repo's own DynamicsStore (eva/dynamics/model.py) on the same
memory.sqlite the runtime uses, so conversation turns continue from the
evolved state. No LLM or API calls. Never reads or writes memory records.
Heartbeat lines go to a separate heartbeat.jsonl so the hash-chained
audit.jsonl is left untouched.
"""
from __future__ import annotations

import argparse
import random
from datetime import timedelta
import fcntl
import json
import math
import os
import signal
import sqlite3
import impulse as imp
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent  # the code lives here; state does not
# Paths are configurable. Defaults follow EVA_HOME (default ~/eva):
#   EVA_REPO            the Eva runtime checkout          ($EVA_HOME/repo)
#   EVA_DATA_DIR        memories and inner state          ($EVA_HOME/data)
#   EVA_HEARTBEAT_DIR   logs, lock, pid, impulse state    ($EVA_HOME/heartbeat-state)
#   EVA_WEBHOOK_FILE    optional wake webhook settings    ($EVA_HEARTBEAT_DIR/wake_webhook.json)
EVA_HOME = Path(os.environ.get("EVA_HOME") or (Path.home() / "eva")).expanduser()
REPO = Path(os.environ.get("EVA_REPO") or (EVA_HOME / "repo")).expanduser()
DATA = Path(os.environ.get("EVA_DATA_DIR") or (EVA_HOME / "data")).expanduser()
STATE = Path(os.environ.get("EVA_HEARTBEAT_DIR") or (EVA_HOME / "heartbeat-state")).expanduser()
STATE.mkdir(parents=True, exist_ok=True)
DB = DATA / "memory.sqlite"
HB_LOG = STATE / "heartbeat.jsonl"
HALT = STATE / "HALTED"
LOCK = STATE / "heartbeat.lock"
IMPULSE_STATE = STATE / "impulse_state.json"
WEBHOOK = Path(os.environ.get("EVA_WEBHOOK_FILE") or (STATE / "wake_webhook.json")).expanduser()
RNG = None
BOUND = 1e6  # safety bound; the model's own attractor keeps |Psi|~1, omega~8.8

sys.path.insert(0, str(REPO))
from eva.dynamics.model import DynamicsStore, advance_numbers, resolve_mode  # noqa: E402

_stop = False


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def local_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def log(msg: str) -> None:
    print(f"{local_iso()} [pid {os.getpid()}] {msg}", flush=True)


def write_hb(row: dict) -> None:
    with HB_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")


def finite_and_bounded(state: dict) -> str | None:
    for key, value in state.items():
        vals = value if isinstance(value, list) else [value]
        for v in vals:
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                if not math.isfinite(float(v)):
                    return f"non-finite {key}"
                if abs(float(v)) > BOUND:
                    return f"out of bound {key}={v}"
    return None


def tick(interval: float) -> bool:
    """Run one idle step. Returns False if the heartbeat should halt stepping."""
    store = DynamicsStore(DB)  # same table/row the runtime reads and advances
    try:
        db = store._db
        db.isolation_level = None
        db.execute("PRAGMA busy_timeout = 10000")
        db.execute("BEGIN IMMEDIATE")  # no lost updates vs. a concurrent turn
        try:
            before = store.read()
            mode = resolve_mode()
            after = advance_numbers(before, mode, now=datetime.now(timezone.utc))
            problem = finite_and_bounded(after)
            if problem:
                db.execute("ROLLBACK")
                HALT.write_text(f"{now_iso()} {problem}\n")
                row = {"event": "heartbeat_halted", "at": now_iso(), "at_local": local_iso(),
                       "reason": problem, "step_index": before["step_index"],
                       "note": "state not changed; stepping stopped"}
                write_hb(row)
                log(f"HALT: {problem}; state left unchanged")
                return False
            store._write(after)
            db.execute("COMMIT")
        except Exception:
            try:
                db.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        psi_b = math.hypot(before["psi_real"], before["psi_imag"])
        psi_a = math.hypot(after["psi_real"], after["psi_imag"])
        row = {
            "event": "heartbeat",
            "at": now_iso(),
            "at_local": local_iso(),
            "interval_s": interval,
            "mode": mode,
            "step_index": after["step_index"],
            "psi_abs_before": psi_b,
            "psi_abs": psi_a,
            "omega_before": before["omega"],
            "omega": after["omega"],
            "phase": math.atan2(after["psi_imag"], after["psi_real"]),
            "capacity": after["capacity"],
            "epsilon": after["epsilon"],
            "llm_calls": 0,
        }
        write_hb(row)
        log(f"tick step={after['step_index']} |Psi| {psi_b:.6f}->{psi_a:.6f} "
            f"omega {before['omega']:.6f}->{after['omega']:.6f}")
        try:
            impulse_step(before, after, psi_b, psi_a, datetime.now(timezone.utc), interval)
        except Exception as exc:  # impulse/webhook must never crash the heartbeat
            log(f"impulse error: {type(exc).__name__}: {exc}")
            try:
                write_hb({"event": "impulse_error", "at": now_iso(),
                          "error": f"{type(exc).__name__}: {exc}"})
            except Exception:
                pass
        return True
    finally:
        store.close()


def impulse_step(before: dict, after: dict, psi_b: float, psi_a: float, now: datetime, interval: float = 120.0) -> dict:
    """Reconstructed impulse-to-speak and wake decision. Never raises to the caller
    in a way that stops the heartbeat (caller wraps). See IMPULSE.md."""
    global RNG
    if RNG is None:
        RNG = imp.new_rng()
    st = imp.load_state(IMPULSE_STATE)
    last_conv = imp.last_record_time(DB)
    silence_s = max(0.0, (now - last_conv).total_seconds()) if last_conv else 0.0
    prev_seen = st.get("last_conversation_at")
    conv_new = bool(last_conv and prev_seen and last_conv > imp.parse_ts(prev_seen))
    if last_conv:
        st["last_conversation_at"] = last_conv.isoformat()
    prev_upd = st.get("last_update_at")
    dt_s = (now - imp.parse_ts(prev_upd)).total_seconds() if prev_upd else interval
    d = imp.decide(st, now=now, dt_s=dt_s, silence_s=silence_s,
                   psi_before=psi_b, psi_after=psi_a,
                   omega_before=float(before["omega"]), omega_after=float(after["omega"]),
                   conversation_since_last=conv_new, rng=RNG, live=True)
    webhook_present = WEBHOOK.exists()
    outcome = "no_wake"
    post = None
    if d["woke"]:
        if webhook_present:
            payload = {"event": "eva_impulse", "impulse": round(d["impulse"], 6),
                       "silence_seconds": round(silence_s, 1),
                       "step_index": after["step_index"],
                       "at_local": now.astimezone().isoformat(timespec="seconds")}
            post = imp.post_wake(WEBHOOK, payload)
            outcome = "wake_posted" if post.get("post") == "sent" else "wake_post_failed"
        else:
            outcome = "would_wake"
    elif d["wants_wake"]:
        outcome = "wake_blocked_by_cap"
    imp.save_state(IMPULSE_STATE, st)
    row = {"event": "impulse_decision", "at": now.isoformat(timespec="seconds"),
           "at_local": now.astimezone().isoformat(timespec="seconds"),
           "step_index": after["step_index"], "silence_seconds": round(silence_s, 1),
           "impulse": d["impulse"], "impulse_after": d["impulse_after_release"],
           "target": d["target"], "silence_drive": d["silence_drive"],
           "movement_drive": d["movement_drive"], "omega_drive": d["omega_drive"],
           "p": d["p"], "r": d["r"], "released_by": d["released_by"],
           "wants_wake": d["wants_wake"], "woke": d["woke"], "blocked_by": d["blocked_by"],
           "wakes_last_24h": d["wakes_last_24h"], "outcome": outcome,
           "webhook_present": webhook_present}
    if post is not None:
        row["post"] = post
    write_hb(row)
    log(f"impulse I={d['impulse']:.4f} p={d['p']:.4f} silence={silence_s/3600:.2f}h outcome={outcome}"
        + (f" post={post}" if post else ""))
    return row


def simulate(days: float, tick_s: float = 120.0, conv_gap_h: float | None = None,
             seed: int | None = None) -> dict:
    """Dry run over simulated time on a COPY of the DB. No posts, no live writes.

    conv_gap_h: if set, a conversation happens every conv_gap_h hours (resets silence).
    """
    import shutil, tempfile, statistics
    rng = random.Random(seed) if seed is not None else imp.new_rng()
    tmp = Path(tempfile.mkdtemp(prefix="eva-impulse-sim-"))
    try:
        src = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        dst = sqlite3.connect(tmp / "memory.sqlite")
        src.backup(dst); src.close(); dst.close()
        store = DynamicsStore(tmp / "memory.sqlite")
        mode = resolve_mode()
        start = datetime.now(timezone.utc)
        last_conv = imp.last_record_time(DB) or start
        st = imp.default_state()
        n = int(days * 86400 / tick_s)
        wakes, impulses, ps, blocked = [], [], [], 0
        next_conv = start + timedelta(hours=conv_gap_h) if conv_gap_h else None
        conv_new = False
        for k in range(1, n + 1):
            now = start + timedelta(seconds=k * tick_s)
            before = store.read()
            after = advance_numbers(before, mode, now=now)
            store._write(after); store._db.commit()
            conv_new = False
            if next_conv is not None and now >= next_conv:
                last_conv = now; conv_new = True
                next_conv = now + timedelta(hours=conv_gap_h)
            silence_s = max(0.0, (now - last_conv).total_seconds())
            d = imp.decide(st, now=now, dt_s=tick_s, silence_s=silence_s,
                           psi_before=math.hypot(before["psi_real"], before["psi_imag"]),
                           psi_after=math.hypot(after["psi_real"], after["psi_imag"]),
                           omega_before=float(before["omega"]), omega_after=float(after["omega"]),
                           conversation_since_last=conv_new, rng=rng, live=True)
            impulses.append(d["impulse"]); ps.append(d["p"])
            if d["wants_wake"] and not d["woke"]:
                blocked += 1
            if d["woke"]:
                wakes.append((now, d["impulse"], silence_s))
        store.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    gaps = [(b[0] - a[0]).total_seconds() / 3600 for a, b in zip(wakes, wakes[1:])]
    res = {"days": days, "tick_s": tick_s, "conversation_every_h": conv_gap_h,
           "wakes": len(wakes), "wakes_per_day": len(wakes) / days,
           "blocked_by_caps": blocked,
           "impulse_mean": statistics.fmean(impulses) if impulses else None,
           "impulse_max": max(impulses) if impulses else None,
           "p_mean": statistics.fmean(ps) if ps else None}
    if gaps:
        res.update({"gap_h_min": min(gaps), "gap_h_median": statistics.median(gaps),
                    "gap_h_mean": statistics.fmean(gaps), "gap_h_max": max(gaps),
                    "gaps_h": [round(g, 2) for g in gaps],
                    "share_gaps_2_to_8h": sum(1 for g in gaps if 2 <= g <= 8) / len(gaps)})
    res["wake_times_local"] = [w[0].astimezone().strftime("%m-%d %H:%M") for w in wakes]
    return res


def _handle(signum, frame):
    global _stop
    _stop = True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=float,
                    default=float(os.environ.get("EVA_HEARTBEAT_INTERVAL", "120")))
    ap.add_argument("--once", action="store_true", help="one tick, then exit")
    ap.add_argument("--simulate-days", type=float, default=None,
                    help="dry run: simulate impulse and wakes over N days; no posts, no live writes")
    ap.add_argument("--simulate-conversation-every", type=float, default=None,
                    help="with --simulate-days: a conversation every H hours")
    ap.add_argument("--simulate-tick", type=float, default=120.0,
                    help="with --simulate-days: simulated tick seconds (default 120)")
    ap.add_argument("--simulate-seed", type=int, default=None,
                    help="with --simulate-days: fixed seed for repeatable stats (default: os.urandom)")
    args = ap.parse_args()

    if args.simulate_days is not None:
        res = simulate(args.simulate_days, tick_s=args.simulate_tick,
                       conv_gap_h=args.simulate_conversation_every,
                       seed=args.simulate_seed)
        print(json.dumps(res, indent=2))
        return 0

    DATA.mkdir(parents=True, exist_ok=True)
    lock_fh = open(LOCK, "a+")
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log("another heartbeat holds the lock; exiting")
        return 0
    lock_fh.seek(0); lock_fh.truncate(); lock_fh.write(str(os.getpid())); lock_fh.flush()
    if not args.once:
        (STATE / "heartbeat.pid").write_text(str(os.getpid()) + "\n")

    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)
    log(f"start interval={args.interval}s db={DB} mode={resolve_mode()}")
    halted_logged = False
    while not _stop:
        if HALT.exists():
            if not halted_logged:
                log(f"halted marker present ({HALT}); not stepping. Remove it to resume.")
                halted_logged = True
        else:
            halted_logged = False
            try:
                tick(args.interval)
            except Exception as exc:  # keep alive; report honestly
                log(f"tick error: {type(exc).__name__}: {exc}")
                write_hb({"event": "heartbeat_error", "at": now_iso(),
                          "error": f"{type(exc).__name__}: {exc}"})
        if args.once:
            break
        end = time.monotonic() + args.interval
        while not _stop and time.monotonic() < end:
            time.sleep(min(1.0, max(0.0, end - time.monotonic())))
    log("stop")
    return 0


if __name__ == "__main__":
    sys.exit(main())
