"""Impulse-to-speak for Eva's heartbeat. RECONSTRUCTED DESIGN, not from the papers.

See IMPULSE.md. Pure functions plus a small JSON state file; never touches
the repo DB schema. Reads only the newest record timestamp (read-only).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import random
import sqlite3
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ---- parameters (reconstructed design) ----
SILENCE_TAU_H = 2.0        # silence drive reaches ~0.63 at 2 h, ~0.95 at 6 h
MOVE_PSI_SCALE = 0.10     # typical |d|Psi|| per tick is ~0.03-0.08
MOVE_OMEGA_SCALE = 0.10   # typical d omega per tick is ~0.08
OMEGA_REF = 3.0           # omega level ~0.5 when omega = 3
W_SILENCE, W_MOVE, W_OMEGA, W_BASE = 0.70, 0.20, 0.10, 0.05
TAU_UP_MIN = 30.0         # smoothing time constant while rising
TAU_DOWN_MIN = 120.0      # slower while easing down (no sudden drops except release)
RELEASE_FACTOR = 0.10     # I <- 0.10*I after a wake or a new conversation
K = 14.0                  # sigmoid steepness
THRESHOLD = 0.65
P_MAX = 1.0 - (1.0 - 0.03) ** (120.0 / 300.0)   # ~0.012115 per 2-min tick; same hourly wake rate as 0.03 per 5-min tick
MIN_GAP_MIN = 45.0        # hard cap: at most one wake per 45 minutes
MAX_PER_DAY = 12          # hard cap: at most 12 wakes in any rolling 24 h
POST_TIMEOUT_S = 10.0
DEFAULT_SIG_HEADER = "X-Eva-Signature"


def _clamp01(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def drives(silence_s: float, psi_before: float, psi_after: float,
           omega_before: float, omega_after: float) -> dict:
    s = 1.0 - math.exp(-max(0.0, silence_s) / (SILENCE_TAU_H * 3600.0))
    dpsi = abs(psi_after - psi_before)
    domega = abs(omega_after - omega_before)
    m = 1.0 - math.exp(-(dpsi / MOVE_PSI_SCALE + domega / MOVE_OMEGA_SCALE))
    o = max(0.0, omega_after) / (max(0.0, omega_after) + OMEGA_REF)
    target = _clamp01(W_BASE * s + W_SILENCE * s * s + W_MOVE * m + W_OMEGA * o)
    return {"silence_drive": s, "movement_drive": m, "omega_drive": o, "target": target}


def smooth(prev_i: float, target: float, dt_s: float) -> float:
    tau = TAU_UP_MIN if target >= prev_i else TAU_DOWN_MIN
    a = 1.0 - math.exp(-max(0.0, dt_s) / (tau * 60.0))
    return _clamp01(prev_i + a * (target - prev_i))


def wake_probability(i: float) -> float:
    return P_MAX * sigmoid(K * (i - THRESHOLD))


def new_rng() -> random.Random:
    return random.Random(int.from_bytes(os.urandom(32), "big"))


def parse_ts(text: str) -> datetime:
    t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def default_state() -> dict:
    return {"version": 1, "impulse": 0.0, "last_update_at": None,
            "last_conversation_at": None, "last_wake_at": None,
            "wake_times": [], "would_wake_times": []}


def load_state(path: Path) -> dict:
    if path.exists():
        try:
            st = json.loads(path.read_text())
            base = default_state(); base.update(st); return base
        except Exception:
            pass
    return default_state()


def save_state(path: Path, st: dict) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(st, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)


def last_record_time(db_path: Path) -> datetime | None:
    """Newest stored record time, read-only. None if unreadable/empty."""
    try:
        c = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=10)
        try:
            row = c.execute("SELECT MAX(created_at) FROM records").fetchone()
        finally:
            c.close()
        return parse_ts(row[0]) if row and row[0] else None
    except Exception:
        return None


def decide(st: dict, *, now: datetime, dt_s: float, silence_s: float,
           psi_before: float, psi_after: float, omega_before: float, omega_after: float,
           conversation_since_last: bool, rng: random.Random, live: bool = True) -> dict:
    """Update impulse in st and decide. Mutates st. Returns a decision dict."""
    released = None
    if conversation_since_last:
        st["impulse"] = st["impulse"] * RELEASE_FACTOR
        released = "conversation"
    d = drives(silence_s, psi_before, psi_after, omega_before, omega_after)
    i = smooth(float(st["impulse"]), d["target"], dt_s)
    st["impulse"] = i
    p = wake_probability(i)
    r = rng.random()
    key = "wake_times" if live else "would_wake_times"
    recent = [parse_ts(t) for t in st.get(key, []) if now - parse_ts(t) < timedelta(hours=24)]
    st[key] = [t.isoformat() for t in recent]
    last = max(recent) if recent else None
    blocked = None
    if last is not None and (now - last).total_seconds() < MIN_GAP_MIN * 60:
        blocked = "min_gap_45min"
    elif len(recent) >= MAX_PER_DAY:
        blocked = "daily_cap_12"
    wants = r < p
    woke = wants and blocked is None
    if woke:
        st[key].append(now.isoformat())
        st["last_wake_at"] = now.isoformat()
        st["impulse"] = i * RELEASE_FACTOR
    st["last_update_at"] = now.isoformat()
    return {"impulse": i, "impulse_after_release": st["impulse"], "p": p, "r": r,
            "released_by": released, "wants_wake": wants, "woke": woke,
            "blocked_by": blocked if wants else None,
            "wakes_last_24h": len(st[key]), **d}


# ---------------- webhook ----------------

def _redact(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, "[redacted]")
    return text


def post_wake(webhook_path: Path, payload: dict) -> dict:
    """POST the wake. Never raises. Never returns the URL or secret."""
    try:
        cfg = json.loads(webhook_path.read_text())
        url = str(cfg.get("url", "")).strip()
        if not url.startswith(("https://", "http://")):
            return {"post": "failed", "error": "webhook url missing or not http(s)"}
        secret = str(cfg.get("secret") or "")
        header = str(cfg.get("signature_header") or "").strip() or DEFAULT_SIG_HEADER
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        headers = {"Content-Type": "application/json", "User-Agent": "eva-heartbeat/1"}
        if secret:
            headers[header] = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=POST_TIMEOUT_S) as resp:
                return {"post": "sent", "status": resp.status, "signed": bool(secret),
                        "signature_header": header if secret else None}
        except urllib.error.HTTPError as e:
            return {"post": "failed", "status": e.code, "signed": bool(secret)}
    except Exception as e:
        msg = _redact(f"{type(e).__name__}: {e}", [locals().get("url", ""), locals().get("secret", "")])
        return {"post": "failed", "error": msg[:200]}
