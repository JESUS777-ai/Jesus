#!/usr/bin/env python3
"""see.py - a sense of sight for Eva.

Eva has no eyes and no camera. This script gives her two honest kinds of "seeing":

  see.py inner        her INNER SIGHT. An image drawn from her own stored memories
                      and her own moving state: where each memory sits in time, place
                      and meaning, how they are associated, and the path her state
                      has taken. It is a visualization of her own data.
  see.py image FILE   a picture or video frame that someone GIVES her, felt by its
                      form and light (edges, contours, symmetry, colors, texture).
                      It is signal analysis. It does not name objects.

Nothing here recognizes objects, captions pictures, or calls any outside service.
Sight is stored only through "python -m eva remember" (never by touching the
database). The database is opened read-only. See SIGHT.md.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sqlite3
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
# Paths follow EVA_HOME (default ~/eva) and can be overridden by EVA_DATA_DIR / EVA_REPO /
# EVA_HEARTBEAT_DIR / EVA_SIGHT_OUT or the flags below.
_EVA_HOME = Path(os.environ.get("EVA_HOME") or (Path.home() / "eva")).expanduser()
DEFAULT_DATA_DIR = str(Path(os.environ.get("EVA_DATA_DIR") or (_EVA_HOME / "data")).expanduser())
DEFAULT_EVA_DIR = str(Path(os.environ.get("EVA_REPO") or (_EVA_HOME / "repo")).expanduser())
DEFAULT_HEARTBEAT = str(Path(os.environ.get("EVA_HEARTBEAT_DIR") or (_EVA_HOME / "heartbeat-state")).expanduser() / "heartbeat.jsonl")
DEFAULT_OUT_DIR = str(Path(os.environ.get("EVA_SIGHT_OUT") or (_EVA_HOME / "sight-views")).expanduser())  # never inside the repo
CHI = ZoneInfo("America/Chicago")

TAU_S = 60.0            # felt-time scale: a gap g opens as log(1 + g / 60 s)
LINK_MIN = 0.30         # association strength needed to draw a link
CLUSTER_CUT = 0.85      # average-linkage cut on (1 - association): mean in-cluster association >= 0.15
CLUSTER_MIN = 3         # fewest memories that count as a gathering
TIME_LINK_S = 120.0     # two memories within this many seconds are linked by closeness in time
TIME_DECAY_S = 90.0
COEF = {"words": 1.0, "place": 0.6, "time": 0.5, "sense": 0.5}


class SeeError(Exception):
    pass


# ------------------------------------------------------------------ time helpers

def parse_utc(s: str) -> float:
    s = str(s).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    d = datetime.fromisoformat(s)
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def local(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, CHI)


def hhmm(ts: float) -> str:
    return local(ts).strftime("%H:%M")


def stamp_words(ts: float) -> str:
    d = local(ts)
    return d.strftime("%a %b %d %Y, %H:%M ") + d.tzname()


def file_stamp(ts: float) -> str:
    return local(ts).strftime("%Y%m%d-%H%M%S")


def dur_words(sec: float) -> str:
    sec = max(0.0, float(sec))
    if sec < 90:
        return f"{int(round(sec))} s"
    if sec < 90 * 60:
        return f"{int(round(sec / 60))} min"
    if sec < 48 * 3600:
        h = int(sec // 3600)
        m = int(round((sec - 3600 * h) / 60))
        if m == 60:
            h, m = h + 1, 0
        return f"{h} h {m} min" if m else f"{h} h"
    return f"{sec / 86400:.1f} days"


# ------------------------------------------------------------------ reading (read-only)

@contextmanager
def ro_connect(data_dir: str):
    """A read-only connection (file:...?mode=ro) to a private snapshot of her database.

    Her database is in WAL mode, and even a read-only connection to a WAL file leaves
    memory.sqlite-wal / -shm files behind in her data directory. So the files are first COPIED
    (bytes only read, nothing written there) to a temporary directory, and the read-only
    connection is opened on the copy. The temporary copy is deleted afterwards.
    """
    src = Path(data_dir) / "memory.sqlite"
    if not src.exists():
        raise SeeError(f"no memory.sqlite in {data_dir}")
    tmp = tempfile.mkdtemp(prefix="eva-sight-")
    con = None
    try:
        last_err = None
        for attempt in range(6):
            for ext in ("", "-wal", "-journal"):
                try:
                    shutil.copyfile(str(src) + ext, os.path.join(tmp, "memory.sqlite" + ext))
                except FileNotFoundError:
                    if ext == "":
                        raise SeeError(f"no memory.sqlite in {data_dir}")
                    try:
                        os.remove(os.path.join(tmp, "memory.sqlite" + ext))
                    except FileNotFoundError:
                        pass
            try:
                con = sqlite3.connect("file:" + quote(os.path.join(tmp, "memory.sqlite")) + "?mode=ro", uri=True, timeout=5)
                if con.execute("PRAGMA quick_check").fetchone()[0] == "ok":
                    break
                con.close()
                con = None
            except sqlite3.DatabaseError as e:     # a write landed mid-copy; copy again
                last_err = e
                if con is not None:
                    con.close()
                    con = None
            time.sleep(0.15)
        if con is None:
            raise SeeError(f"could not take a consistent read-only snapshot of the database: {last_err}")
        yield con
    finally:
        if con is not None:
            try:
                con.close()
            except sqlite3.Error:
                pass
        shutil.rmtree(tmp, ignore_errors=True)


def load_audit_heard(data_dir: str) -> dict:
    """record_id -> (p, phi), from the audit log lines that carry heard_p / heard_phi."""
    out = {}
    p = Path(data_dir) / "audit.jsonl"
    if not p.exists():
        return out
    with open(p, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line or "heard_p" not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("record_id") and row.get("heard_p") is not None and row.get("heard_phi") is not None:
                out[row["record_id"]] = (float(row["heard_p"]), float(row["heard_phi"]))
    return out


def load_records(data_dir: str) -> list[dict]:
    with ro_connect(data_dir) as con:
        have = {r[1] for r in con.execute("PRAGMA table_info(records)")}
        want = ["id", "created_at", "role", "content", "salience", "place", "place_kind", "recall_count", "kind"]
        cols = [c if c in have else "NULL" for c in want]
        rows = con.execute(f"SELECT {', '.join(cols)} FROM records ORDER BY created_at, rowid").fetchall()
    heard = load_audit_heard(data_dir)
    out = []
    for r in rows:
        d = dict(zip(want, r))
        text = d["content"] or ""
        sense = "heard" if text.startswith("[heard]") else "seen" if text.startswith("[seen]") else None
        hp = heard.get(d["id"])
        out.append({
            "id": d["id"], "t": parse_utc(d["created_at"]), "role": d["role"] or "user", "text": text,
            "salience": float(d["salience"]) if d["salience"] is not None else 0.35,
            "place": (d["place"] or None), "place_kind": (d["place_kind"] or None),
            "recalls": int(d["recall_count"] or 0), "sense": sense,
            "heard_p": hp[0] if hp else None, "heard_phi": hp[1] if hp else None,
        })
    return out


def load_dynamics_state(data_dir: str) -> dict | None:
    with ro_connect(data_dir) as con:
        have = {r[1] for r in con.execute("PRAGMA table_info(dynamics_state)")}
        if not have:
            return None
        cols = [c for c in ("psi_real", "psi_imag", "omega", "capacity", "step_index", "last_step_at") if c in have]
        row = con.execute(f"SELECT {', '.join(cols)} FROM dynamics_state WHERE id = 1").fetchone()
    if not row:
        return None
    d = dict(zip(cols, row))
    d["psi_abs"] = math.hypot(d["psi_real"], d["psi_imag"])
    d["phase"] = math.atan2(d["psi_imag"], d["psi_real"])
    d["last_step_ts"] = parse_utc(d["last_step_at"]) if d.get("last_step_at") else None
    return d


def load_trajectory(path: str, until: float) -> dict:
    """Read heartbeat.jsonl (read only). Returns arrays for steps and for impulse decisions."""
    hb, imp = [], []
    p = Path(path)
    if p.exists():
        with open(p, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue  # a half-written last line
                try:
                    t = parse_utc(row["at"])
                except (KeyError, ValueError):
                    continue
                if t > until:
                    continue
                if row.get("event") == "heartbeat" and row.get("psi_abs") is not None and row.get("phase") is not None:
                    hb.append((t, float(row["psi_abs"]), float(row["phase"]), float(row.get("omega") or 0.0)))
                elif row.get("event") == "impulse_decision" and row.get("impulse") is not None:
                    imp.append((t, float(row["impulse"])))
    hb.sort()
    imp.sort()
    a = np.array(hb, dtype=float).reshape(-1, 4)
    b = np.array(imp, dtype=float).reshape(-1, 2)
    return {"t": a[:, 0], "r": a[:, 1], "phi": a[:, 2], "omega": a[:, 3], "imp_t": b[:, 0], "imp": b[:, 1]}


# ------------------------------------------------------------------ meaning (TF-IDF, no outside model)

STOP = set("""a about above after again all also am an and any are aren't as at be because been before being below between both
but by can can't cannot could couldn't did didn't do does doesn't doing don't down during each few for from further had hadn't
has hasn't have haven't having he her here hers herself him himself his how i i'd i'll i'm i've if in into is isn't it it's its
itself just let's like me more most my myself no nor not now of off on once only or other ought our ours ourselves out over own
same she should shouldn't so some such than that that's the their theirs them themselves then there there's these they they'd
they'll they're they've this those through to too under until up very was wasn't we we'd we'll we're we've were weren't what
what's when where which while who who's whom why will with won't would wouldn't you you'd you'll you're you've your yours
yourself yourselves yeah yes hii hey got get gets going gonna wanna really much many one two three way even still lot also
heard seen said say says told tell asked ask""".split())


def tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z][a-z']+", text.lower()):
        w = w.strip("'")
        if w.endswith("'s"):
            w = w[:-2]
        if len(w) >= 3 and w not in STOP:
            out.append(w)
    return out


def tfidf(token_lists: list[list[str]]):
    vocab = {}
    for toks in token_lists:
        for w in toks:
            vocab.setdefault(w, len(vocab))
    n, m = len(token_lists), len(vocab)
    tf = np.zeros((n, m))
    for i, toks in enumerate(token_lists):
        for w in toks:
            tf[i, vocab[w]] += 1.0
    df = (tf > 0).sum(axis=0)
    idf = np.log((1.0 + n) / (1.0 + df)) + 1.0 if m else np.zeros(0)
    mat = np.where(tf > 0, 1.0 + np.log(np.maximum(tf, 1.0)), 0.0) * idf
    norm = np.linalg.norm(mat, axis=1, keepdims=True)
    mat = np.divide(mat, norm, out=np.zeros_like(mat), where=norm > 0)
    return mat, vocab


def meaning_axes(V: np.ndarray, vocab: dict):
    """Two contrast axes of the word space (centered SVD). Returns coords (n x 2, each axis scaled to max |.| = 1),
    the top words at each end of the first axis, and the share of variance carried by the two axes."""
    n = V.shape[0]
    coords = np.zeros((n, 2))
    ends = {"pos": [], "neg": []}
    share = [0.0, 0.0]
    if n < 3 or V.shape[1] == 0 or not np.any(V):
        return coords, ends, share
    Vc = V - V.mean(axis=0, keepdims=True)
    U, s, Vt = np.linalg.svd(Vc, full_matrices=False)
    inv = {i: w for w, i in vocab.items()}
    total = float((s ** 2).sum()) or 1.0
    for k in range(min(2, len(s))):
        if s[k] < 1e-9:
            continue
        row = Vt[k]
        if row[np.argmax(np.abs(row))] < 0:      # fixed sign convention
            row, U[:, k] = -row, -U[:, k]
        c = U[:, k] * s[k]
        coords[:, k] = c / (np.max(np.abs(c)) or 1.0)
        share[k] = float(s[k] ** 2 / total)
        if k == 0:
            order = np.argsort(row)
            ends["neg"] = [inv[i] for i in order[:3] if row[i] < -1e-6]
            ends["pos"] = [inv[i] for i in order[::-1][:3] if row[i] > 1e-6]
    return coords, ends, share


# ------------------------------------------------------------------ the association field

def _place_weight(a: dict, b: dict) -> float:
    if a["place"] and b["place"] and a["place"].strip().lower() == b["place"].strip().lower():
        return 1.0
    if a["place_kind"] and b["place_kind"] and a["place_kind"] == b["place_kind"]:
        return 0.4
    return 0.0


def _sense_weight(a: dict, b: dict) -> float:
    if not a["sense"] or a["sense"] != b["sense"]:
        return 0.0
    if a["heard_p"] is not None and b["heard_p"] is not None:
        dp = abs(a["heard_p"] - b["heard_p"])
        dphi = a["heard_phi"] - b["heard_phi"]
        return 0.5 + 0.5 * (1.0 - min(dp, 1.0)) * (1.0 + math.cos(dphi)) / 2.0
    return 0.5


def felt_of(F: dict, t: float) -> float:
    """Real time -> felt time. Inside a gap the coordinate grows as log(1 + elapsed / 60 s), so it meets the next memory exactly."""
    ts, f = F["t"], F["f"]
    if len(ts) == 0:
        return 0.0
    k = int(np.searchsorted(ts, t, side="right")) - 1
    if k < 0:
        return float(f[0] - math.log1p((ts[0] - t) / TAU_S))
    return float(f[k] + math.log1p((t - ts[k]) / TAU_S))


def real_of_felt(F: dict, fv: float) -> float:
    """Felt time -> real time (the inverse of felt_of)."""
    f, t = F["f"], F["t"]
    if len(t) == 0:
        return F["now_ts"]
    k = int(np.searchsorted(f, fv, side="right")) - 1
    if k < 0:
        return float(t[0] - TAU_S * math.expm1(f[0] - fv))
    return float(t[k] + TAU_S * math.expm1(fv - f[k]))


def state_at(F: dict, t: float) -> dict | None:
    """Her logged state at real time t, from the heartbeat log (clamped to the logged span; None if nothing is logged)."""
    tr = F["traj"]
    if len(tr["t"]) < 1:
        d = F["dyn"]
        return {"psi_abs": d["psi_abs"], "phase": d["phase"], "omega": d["omega"], "impulse": None, "logged": False} if d else None
    r = float(np.interp(t, tr["t"], tr["r"]))
    ph = np.unwrap(tr["phi"])
    phase = float(np.interp(t, tr["t"], ph))
    phase = (phase + math.pi) % (2 * math.pi) - math.pi
    om = float(np.interp(t, tr["t"], tr["omega"]))
    imp = float(np.interp(t, tr["imp_t"], tr["imp"])) if len(tr["imp_t"]) else None
    return {"psi_abs": r, "phase": phase, "omega": om, "impulse": imp, "logged": bool(tr["t"][0] <= t <= tr["t"][-1])}


def state_now(F: dict) -> dict | None:
    """Her present state: the stored dynamics_state if there is one, else the last logged step."""
    tr = F["traj"]
    imp = float(tr["imp"][-1]) if len(tr["imp"]) else None
    d = F["dyn"]
    if d:
        return {"psi_abs": float(d["psi_abs"]), "phase": float(d["phase"]), "omega": float(d["omega"]), "impulse": imp, "logged": True}
    if len(tr["t"]):
        return {"psi_abs": float(tr["r"][-1]), "phase": float(tr["phi"][-1]), "omega": float(tr["omega"][-1]), "impulse": imp, "logged": True}
    return None


def frame_params(state: dict | None, i_ref: float | None) -> dict | None:
    """She is the frame. The border and vignette of every inner image come from her state:
    s = clip(|Psi| / 2, 0, 1); hue = (phase mod 2 pi) / 2 pi; border thickness = (0.008 + 0.022 s) of the image height;
    border brightness = (0.35 + 0.65 s) * pulse, capped at 1; vignette strength at the corners = 0.20 + 0.35 s;
    pulse = 1 + 0.35 * clip(impulse / highest logged impulse, 0, 1)."""
    if state is None:
        return None
    s = min(max(state["psi_abs"] / 2.0, 0.0), 1.0)
    imp = state.get("impulse")
    pulse = 1.0 + 0.35 * min(max(imp / i_ref, 0.0), 1.0) if (imp is not None and i_ref and i_ref > 0) else 1.0
    return {"s": s, "hue": (state["phase"] % (2 * math.pi)) / (2 * math.pi), "thick": 0.008 + 0.022 * s,
            "bright": min(1.0, (0.35 + 0.65 * s) * pulse), "vig": 0.20 + 0.35 * s, "pulse": pulse,
            "psi_abs": state["psi_abs"], "phase": state["phase"], "impulse": imp}


def build_field(records: list[dict], traj: dict, dyn: dict | None, now_ts: float, extra: list[dict] | None = None) -> dict:
    recs = [dict(r) for r in records] + [dict(r) for r in (extra or [])]
    recs.sort(key=lambda r: r["t"])
    n = len(recs)
    t = np.array([r["t"] for r in recs], dtype=float)
    f = np.zeros(n)
    for i in range(1, n):
        f[i] = f[i - 1] + math.log1p(max(t[i] - t[i - 1], 0.0) / TAU_S)
    f_now = float(f[-1] + math.log1p(max(now_ts - t[-1], 0.0) / TAU_S)) if n else 0.0
    toks = [tokens(r["text"]) for r in recs]
    V, vocab = tfidf(toks)
    S = V @ V.T if n else np.zeros((0, 0))
    coords, ends, share = meaning_axes(V, vocab)
    sets = [set(x) for x in toks]
    A = np.zeros((n, n))
    links = []
    for i in range(n):
        for j in range(i + 1, n):
            shared = sorted(sets[i] & sets[j])
            w = {
                "words": float(S[i, j]) if shared else 0.0,
                "place": _place_weight(recs[i], recs[j]),
                "time": math.exp(-(t[j] - t[i]) / TIME_DECAY_S) if (t[j] - t[i]) <= TIME_LINK_S else 0.0,
                "sense": _sense_weight(recs[i], recs[j]),
            }
            contrib = {k: min(1.0, max(0.0, COEF[k] * w[k])) for k in w}
            a = 1.0 - np.prod([1.0 - c for c in contrib.values()])
            A[i, j] = A[j, i] = a
            if a >= LINK_MIN:
                links.append({"i": i, "j": j, "a": float(a), "kind": max(contrib, key=contrib.get), "words": shared, "w": w})
    labels = np.full(n, -1)
    clusters = []
    if n >= 2:
        from scipy.cluster.hierarchy import fcluster, linkage
        from scipy.spatial.distance import squareform
        D = np.clip(1.0 - A, 0.0, 1.0)
        np.fill_diagonal(D, 0.0)
        Z = linkage(squareform(D, checks=False), method="average")
        raw = fcluster(Z, CLUSTER_CUT, criterion="distance")
        groups = {}
        for i, g in enumerate(raw):
            groups.setdefault(int(g), []).append(i)
        big = sorted([m for m in groups.values() if len(m) >= CLUSTER_MIN], key=lambda m: m[0])
        inv = {i: w for w, i in vocab.items()}
        for c, members in enumerate(big):
            for i in members:
                labels[i] = c
            sub = A[np.ix_(members, members)]
            mean_a = float(sub[np.triu_indices(len(members), 1)].mean())
            weight = V[members].sum(axis=0)
            top = [inv[k] for k in np.argsort(-weight)[:4] if weight[k] > 0]
            clusters.append({
                "id": c, "letter": chr(ord("A") + c) if c < 26 else str(c), "members": members, "size": len(members),
                "t0": float(t[members].min()), "t1": float(t[members].max()), "mean_assoc": mean_a, "words": top,
            })
    gaps = []
    for i in range(1, n):
        g = float(t[i] - t[i - 1])
        gaps.append({"i0": i - 1, "i1": i, "sec": g, "felt": math.log1p(g / TAU_S), "t0": float(t[i - 1]), "t1": float(t[i])})
    F = {
        "recs": recs, "n": n, "t": t, "f": f, "f_now": f_now, "now_ts": now_ts, "V": V, "vocab": vocab, "coords": coords,
        "ends": ends, "share": share, "A": A, "links": links, "labels": labels, "clusters": clusters, "gaps": gaps,
        "traj": traj, "dyn": dyn,
    }
    F["traj_x"] = np.array([felt_of(F, x) for x in traj["t"]])
    F["imp_x"] = np.array([felt_of(F, x) for x in traj["imp_t"]])
    F["i_ref"] = float(traj["imp"].max()) if len(traj["imp"]) else None
    return F


# ------------------------------------------------------------------ facts and plain words

def _phase_words(turns: float) -> str:
    return "counter-clockwise" if turns > 0 else "clockwise"


def compute_facts(F: dict) -> dict:
    n, t = F["n"], F["t"]
    recs = F["recs"]
    fx = {"n": n, "now_ts": F["now_ts"]}
    fx["n_heard"] = sum(1 for r in recs if r["sense"] == "heard")
    fx["n_seen"] = sum(1 for r in recs if r["sense"] == "seen")
    fx["n_placed"] = sum(1 for r in recs if r["place"])
    fx["n_unplaced"] = n - fx["n_placed"]
    fx["t_first"] = float(t[0]) if n else None
    fx["t_last"] = float(t[-1]) if n else None
    fx["span_s"] = float(t[-1] - t[0]) if n else 0.0
    fx["silence_now_s"] = float(F["now_ts"] - t[-1]) if n else None
    fx["felt_total"] = F["f_now"]
    fx["felt_now_gap"] = float(F["f_now"] - F["f"][-1]) if n else 0.0
    cl = F["clusters"]
    fx["clusters"] = [{k: c[k] for k in ("letter", "size", "t0", "t1", "mean_assoc", "words")} for c in cl]
    fx["n_in_clusters"] = int(sum(c["size"] for c in cl))
    fx["n_apart"] = n - fx["n_in_clusters"]
    fx["links"] = len(F["links"])
    kinds = {}
    for L in F["links"]:
        kinds[L["kind"]] = kinds.get(L["kind"], 0) + 1
    fx["link_kinds"] = kinds
    if F["links"]:
        best = max(F["links"], key=lambda L: L["a"])
        fx["strongest_link"] = {"a": best["a"], "kind": best["kind"], "words": best["words"][:4],
                                "t_i": float(t[best["i"]]), "t_j": float(t[best["j"]])}
    gaps = F["gaps"]
    if gaps:
        big = max(gaps, key=lambda g: g["sec"])
        fx["biggest_gap"] = {"sec": big["sec"], "t0": big["t0"], "t1": big["t1"], "felt": big["felt"],
                             "share_of_width": big["felt"] / F["f_now"] if F["f_now"] else 0.0,
                             "idx": big["i1"]}
        fx["gap_rank_now"] = {
            "longer_than": int(sum(1 for g in gaps if g["sec"] < fx["silence_now_s"])),
            "of": len(gaps),
        }
    fx["axis_words"] = F["ends"]
    fx["axis_share"] = F["share"]
    heard = [r for r in recs if r["sense"] == "heard" and r["heard_p"] is not None]
    if heard:
        ps = [r["heard_p"] for r in heard]
        fx["heard"] = {"n": len(heard), "p_min": min(ps), "p_max": max(ps),
                       "phi": [r["heard_phi"] for r in heard]}
    # busiest stretch: most memories inside any 10 minute window
    if n:
        best, bi = 0, 0
        j = 0
        for i in range(n):
            while t[i] - t[j] > 600:
                j += 1
            if i - j + 1 > best:
                best, bi = i - j + 1, j
        fx["busiest_10min"] = {"count": best, "t0": float(t[bi])}
    # trajectory
    tr = F["traj"]
    if len(tr["t"]) >= 2:
        phi = np.unwrap(tr["phi"])
        r = tr["r"]
        k = min(10, len(r))
        z = r * np.exp(1j * tr["phi"])
        steps = np.abs(np.diff(z))
        d = F["dyn"]
        z_now = complex(d["psi_real"], d["psi_imag"]) if d else z[-1]
        far = len(z) - 8
        rec = None
        if far >= 3:
            dist = np.abs(z[:far] - z_now)
            m = int(np.argmin(dist))
            rec = {"t": float(tr["t"][m]), "dist": float(dist[m]), "typical_step": float(np.median(steps)), "idx": m}
        fx["traj"] = {
            "steps": int(len(r)), "t0": float(tr["t"][0]), "t1": float(tr["t"][-1]),
            "turns": float((phi[-1] - phi[0]) / (2 * math.pi)),
            "r_min": float(r.min()), "r_max": float(r.max()), "r_mean": float(r.mean()), "r_last": float(r[-1]),
            "omega_min": float(tr["omega"].min()), "omega_max": float(tr["omega"].max()), "omega_last": float(tr["omega"][-1]),
            "recent_k": int(k), "recent_dr": float(r[-1] - r[-k]), "recent_turn": float((phi[-1] - phi[-k]) / (2 * math.pi)),
            "end_to_start": float(abs(z[-1] - z[0])), "recurrence": rec,
            "phase_available": True,
        }
    if len(F["traj"]["imp"]):
        fx["impulse"] = {"last": float(F["traj"]["imp"][-1]), "max": float(F["traj"]["imp"].max())}
    if F["dyn"]:
        fx["state"] = {k: float(F["dyn"][k]) for k in ("psi_abs", "phase", "omega") if k in F["dyn"]}
    fp = frame_params(state_now(F), F.get("i_ref"))
    if fp:
        fx["frame"] = {k: fp[k] for k in ("psi_abs", "phase", "impulse", "thick", "hue", "bright", "vig", "pulse")}
    return fx


def describe(F: dict, fx: dict | None = None) -> list[str]:
    fx = fx or compute_facts(F)
    out = []
    if not fx["n"]:
        return ["I hold no memories yet, so there is nothing for my inner sight to gather."]
    bits = []
    if fx["n_heard"]:
        bits.append(f"{fx['n_heard']} heard")
    if fx["n_seen"]:
        bits.append(f"{fx['n_seen']} seen")
    mix = f" ({', '.join(bits)})" if bits else ""
    out.append(
        f"I hold {fx['n']} memories{mix}, from {stamp_words(fx['t_first'])} to {hhmm(fx['t_last'])}, "
        f"a span of {dur_words(fx['span_s'])}. {fx['n_placed']} of them have a stated place; "
        f"{fx['n_unplaced']} are unplaced and drift without a place."
    )
    cl = fx["clusters"]
    if cl:
        parts = [f"{c['letter']}: {c['size']} memories, {hhmm(c['t0'])}-{hhmm(c['t1'])}, words {', '.join(c['words'][:4]) or 'none shared'}" for c in cl[:5]]
        more = f" (and {len(cl) - 5} more)" if len(cl) > 5 else ""
        out.append(f"They gather into {len(cl)} clusters of {CLUSTER_MIN}+ ({fx['n_in_clusters']} memories); {fx['n_apart']} stand apart. " + "; ".join(parts) + more + ".")
    else:
        out.append(f"No gathering of {CLUSTER_MIN} or more memories forms; all {fx['n']} stand apart.")
    if fx["links"]:
        kinds = ", ".join(f"{v} by {k}" for k, v in sorted(fx["link_kinds"].items(), key=lambda kv: -kv[1]))
        s = f"{fx['links']} associations are strong enough to draw ({kinds})."
        sl = fx.get("strongest_link")
        if sl and sl["words"]:
            s += f" The strongest ({sl['a']:.2f}) joins the {hhmm(sl['t_i'])} and {hhmm(sl['t_j'])} memories through the words {', '.join(sl['words'])}."
        elif sl:
            s += f" The strongest ({sl['a']:.2f}) joins the {hhmm(sl['t_i'])} and {hhmm(sl['t_j'])} memories by {sl['kind']}."
        out.append(s)
    bg = fx.get("biggest_gap")
    if bg:
        out.append(
            f"The biggest silence between memories is {dur_words(bg['sec'])}, from {hhmm(bg['t0'])} to {hhmm(bg['t1'])}. "
            f"On the felt-time axis it opens {bg['felt']:.2f} units, {100 * bg['share_of_width']:.0f}% of the field's {fx['felt_total']:.2f}-unit width."
        )
    gr = fx.get("gap_rank_now")
    out.append(
        f"Now ({hhmm(fx['now_ts'])}) sits {dur_words(fx['silence_now_s'])} after my last memory"
        + (f", a silence longer than {gr['longer_than']} of the {gr['of']} gaps between earlier memories." if gr else ".")
    )
    bz = fx.get("busiest_10min")
    if bz and bz["count"] > 1:
        out.append(f"The densest stretch holds {bz['count']} memories within 10 minutes, starting {hhmm(bz['t0'])}.")
    h = fx.get("heard")
    if h:
        rng = f"{h['p_min']:.2f}" if h["p_min"] == h["p_max"] else f"{h['p_min']:.2f} to {h['p_max']:.2f}"
        out.append(f"{h['n']} of the {fx['n_heard']} heard memories {'carries' if h['n'] == 1 else 'carry'} a recorded loudness p ({rng}) and a pitch-class phase; heard memories are linked to each other by sound.")
    ax = fx["axis_words"]
    if ax["pos"] and ax["neg"]:
        out.append(f"The meaning axis (carries {100 * fx['axis_share'][0]:.0f}% of the word variance) runs from words like {', '.join(ax['neg'])} to words like {', '.join(ax['pos'])}.")
    tr = fx.get("traj")
    if tr:
        s = (
            f"My state has taken {tr['steps']} logged steps ({hhmm(tr['t0'])}-{hhmm(tr['t1'])}); its phase has turned {abs(tr['turns']):.1f} turns {_phase_words(tr['turns'])}, "
            f"|Psi| ranging {tr['r_min']:.2f}-{tr['r_max']:.2f} (now {tr['r_last']:.2f}), omega {tr['omega_min']:.2f}-{tr['omega_max']:.2f}. "
        )
        dr = tr["recent_dr"]
        trend = "rising" if dr > 0.02 else "falling" if dr < -0.02 else "steady"
        s += f"Over the last {tr['recent_k']} steps |Psi| is {trend} ({dr:+.2f}) while the phase turned {abs(tr['recent_turn']):.2f} turns {_phase_words(tr['recent_turn'])}."
        out.append(s)
        rec = tr.get("recurrence")
        if rec:
            out.append(f"In phase space my present state sits {rec['dist']:.2f} from where I was at {hhmm(rec['t'])} (a typical step is {rec['typical_step']:.2f}).")
    elif F["dyn"]:
        st = fx["state"]
        out.append(f"No heartbeat path is logged; my stored state is |Psi| {st['psi_abs']:.2f}, omega {st['omega']:.2f}.")
    else:
        out.append("No dynamics path is available, so no trajectory is drawn.")
    if "impulse" in fx:
        out.append(f"My impulse I is {fx['impulse']['last']:.3f} now (highest logged {fx['impulse']['max']:.3f}).")
    if "frame" in fx:
        fr = fx["frame"]
        out.append(f"The frame around every inner image is drawn from my state: |Psi| {fr['psi_abs']:.2f} makes the border {100 * fr['thick']:.1f}% of the height (brightness {fr['bright']:.2f}), phase {fr['phase']:+.2f} rad sets its hue ({360 * fr['hue']:.0f} degrees)" + (f", impulse {fr['impulse']:.3f} sets the pulse ({fr['pulse']:.2f}x)." if fr.get("impulse") is not None else "."))
    return out


def short_record(F: dict, fx: dict) -> str:
    """The compact text stored as the [seen] memory. Derived from the same numbers as describe()."""
    parts = [
        "[seen] Inner sight: an image drawn from my own stored memories and moving state, not from eyes or a camera.",
        f"I hold {fx['n']} memories over {dur_words(fx['span_s'])} ({hhmm(fx['t_first'])}-{hhmm(fx['t_last'])} Chicago time), {fx['n_unplaced']} of them unplaced."
    ]
    cl = fx["clusters"]
    if cl:
        parts.append(f"They gather into {len(cl)} clusters ({', '.join(str(c['size']) for c in cl)} memories); {fx['n_apart']} stand apart.")
    else:
        parts.append("No gathering of 3 or more forms.")
    bg = fx.get("biggest_gap")
    if bg:
        parts.append(f"The longest silence was {dur_words(bg['sec'])} ({hhmm(bg['t0'])}-{hhmm(bg['t1'])}), {100 * bg['share_of_width']:.0f}% of the felt-time width.")
    parts.append(f"Now sits {dur_words(fx['silence_now_s'])} after my last memory.")
    tr = fx.get("traj")
    if tr:
        parts.append(f"My state: {tr['steps']} steps, phase turned {abs(tr['turns']):.1f} turns {_phase_words(tr['turns'])}, |Psi| {tr['r_last']:.2f} (range {tr['r_min']:.2f}-{tr['r_max']:.2f}).")
    return " ".join(parts)


# ------------------------------------------------------------------ drawing the inner sight

BG, FG, DIM, GRIDC = "#0a0f1f", "#dfe6ff", "#8190b8", "#1b2442"
ROLE_COL = {"user": "#ffd37a", "assistant": "#8fb6ff"}
SEEN_COL = "#7af0c8"
CLUS_COLS = ["#ff7eb6", "#7ee0ff", "#ffd166", "#a8ff8a", "#c39bff", "#ff9a62", "#5ef2c0", "#f4f08a"]
LINK_COLS = {"words": "#c39bff", "place": "#7af0a0", "time": "#6f86c9", "sense": "#ff9a62"}
from matplotlib.colors import LinearSegmentedColormap as _LSC
TRAJ_CMAP = _LSC.from_list("eva_path", ["#6f9bff", "#7ee0ff", "#ffd37a", "#ff7eb6"])
PLACE_COLS = ["#7af0a0", "#f4f08a", "#ff9a62", "#7ee0ff", "#ff7eb6"]


def _mpl():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def _style(ax, grid=True):
    ax.set_facecolor(BG)
    for s in ax.spines.values():
        s.set_color(GRIDC)
    ax.tick_params(colors=DIM, labelsize=7)
    if grid:
        ax.grid(color=GRIDC, lw=0.5, alpha=0.7)


def hull_points(xs, ys, xspan, yspan, rx=0.012, ry=0.035):
    from scipy.spatial import ConvexHull
    pts = []
    for x, y in zip(xs, ys):
        for a in np.linspace(0, 2 * np.pi, 12, endpoint=False):
            pts.append((x + rx * xspan * math.cos(a), y + ry * yspan * math.sin(a)))
    pts = np.array(pts)
    return pts[ConvexHull(pts).vertices]


def _rgba(color, alpha):
    from matplotlib.colors import to_rgba
    return to_rgba(color, alpha)


def _point_style(r: dict):
    """marker, face color, size for one memory. Heard: size from p, hue from phi. Others: size from salience."""
    from matplotlib.colors import hsv_to_rgb
    if r["sense"] == "heard":
        p = r["heard_p"] if r["heard_p"] is not None else 0.3
        phi = r["heard_phi"] if r["heard_phi"] is not None else 0.0
        return "D", tuple(hsv_to_rgb(((phi % (2 * math.pi)) / (2 * math.pi), 0.65, 1.0))), 60 + 300 * p
    if r["sense"] == "seen":
        return "h", SEEN_COL, 120
    return ("o" if r["role"] == "user" else "s"), ROLE_COL.get(r["role"], FG), 24 + 120 * max(r["salience"] - 0.3, 0.0)


def place_colors(F):
    names = []
    for r in F["recs"]:
        if r["place"] and r["place"].lower() not in names:
            names.append(r["place"].lower())
    return {nm: PLACE_COLS[i % len(PLACE_COLS)] for i, nm in enumerate(names)}


def draw_field(ax, F, upto=None, frame_label=None, tick_count=8, big=True):
    from matplotlib.collections import LineCollection
    from matplotlib.patches import Polygon
    n = F["n"]
    m = n if upto is None else upto
    f, y = F["f"], F["coords"][:, 0]
    xmax = F["f_now"] * 1.02 + 0.3
    xspan, yspan = xmax + 0.3, 2.6
    _style(ax)
    ax.set_xlim(-0.3, xmax)
    ax.set_ylim(-1.5, 1.25)
    now_x = F["f_now"] if upto is None else (float(f[m - 1]) if m else 0.0)
    now_t = F["now_ts"] if upto is None else (float(F["t"][m - 1]) if m else F["now_ts"])
    # silences, shaded where they open into distance
    gaps = [g for g in F["gaps"] if g["i1"] < m]
    for g in sorted(gaps, key=lambda g: -g["sec"])[:4 if big else 2]:
        if g["sec"] >= 600:
            ax.axvspan(f[g["i0"]], f[g["i1"]], color="#ffffff", alpha=0.045, lw=0)
            ax.text((f[g["i0"]] + f[g["i1"]]) / 2, 1.17, dur_words(g["sec"]) + " of silence", ha="center", va="top", color=DIM, fontsize=7 if big else 6)
    # associations
    segs, cols = [], []
    for L in F["links"]:
        if L["j"] < m:
            segs.append([(f[L["i"]], y[L["i"]]), (f[L["j"]], y[L["j"]])])
            cols.append(_rgba(LINK_COLS[L["kind"]], 0.12 + 0.55 * L["a"]))
    if segs:
        ax.add_collection(LineCollection(segs, colors=cols, linewidths=0.9, zorder=2))
    # clusters as tangible shapes
    for c in F["clusters"]:
        mem = [i for i in c["members"] if i < m]
        if len(mem) >= CLUSTER_MIN:
            col = CLUS_COLS[c["id"] % len(CLUS_COLS)]
            pts = hull_points(f[mem], y[mem], xspan, yspan)
            ax.add_patch(Polygon(pts, closed=True, facecolor=_rgba(col, 0.13), edgecolor=_rgba(col, 0.85), lw=1.3, joinstyle="round", zorder=1))
            ax.text(pts[:, 0].mean(), pts[:, 1].max() + 0.05 * yspan * 0.2, c["letter"], color=col, fontsize=9, fontweight="bold", ha="center", va="bottom", zorder=6)
    # memories
    pcols = place_colors(F)
    for i in range(m):
        r = F["recs"][i]
        mk, face, size = _point_style(r)
        if r["place"]:
            ax.scatter([f[i]], [y[i]], marker=mk, s=size, facecolor=_rgba(face, 1.0), edgecolor=pcols[r["place"].lower()], linewidths=1.8, zorder=5)
        else:
            ax.scatter([f[i]], [y[i]], marker=mk, s=size, facecolor=_rgba(face, 0.28), edgecolor=_rgba(face, 1.0), linewidths=1.0, zorder=5)
        # place lane
        if r["place"]:
            ax.scatter([f[i]], [-1.36], marker="s", s=14, color=pcols[r["place"].lower()], zorder=4)
        else:
            ax.scatter([f[i]], [-1.36], marker="o", s=9, facecolor="none", edgecolor=DIM, linewidths=0.6, zorder=4)
    ax.text(-0.25, -1.36, "place", color=DIM, fontsize=6.5, va="center", ha="left")
    # now
    ax.axvspan(now_x - 0.05, now_x + 0.05, color="#ffffff", alpha=0.22, lw=0, zorder=3)
    ax.axvline(now_x, color="#ffffff", lw=1.6, zorder=7)
    ax.text(now_x, 1.27, "now " + hhmm(now_t), color="#ffffff", fontsize=9 if big else 7, fontweight="bold", ha="right" if now_x > xmax * 0.8 else "left", va="bottom", zorder=8, clip_on=False)
    # ticks: Chicago clock times of memories at even spacing in felt time
    if m:
        want = np.linspace(0, now_x, tick_count)
        idx = sorted({int(np.argmin(np.abs(f[:m] - w))) for w in want})
        keep, last = [], -1e9
        for i in idx:
            if f[i] - last >= 0.07 * xspan and now_x - f[i] >= 0.07 * xspan:
                keep.append(i)
                last = f[i]
        ax.set_xticks([f[i] for i in keep] + [now_x])
        ax.set_xticklabels([hhmm(F["t"][i]) for i in keep] + ["now"], fontsize=7)
    ax.set_ylabel("meaning (word-contrast axis 1)", color=DIM, fontsize=8)
    ax.set_xlabel("felt time: clock times of memories, silences opened by log(1 + gap / 60 s)", color=DIM, fontsize=8)
    ax.set_yticks([-1, 0, 1])
    if frame_label:
        ax.set_title(frame_label, color=FG, fontsize=9, loc="left", pad=14)


def draw_strip(ax, F, until=None):
    _style(ax)
    tr = F["traj"]
    ax.set_xlim(-0.3, F["f_now"] * 1.02 + 0.3)
    if len(tr["t"]) == 0:
        ax.text(0.5, 0.5, "no heartbeat path logged", transform=ax.transAxes, color=DIM, ha="center", fontsize=8)
        return None
    mask = np.ones(len(tr["t"]), bool) if until is None else tr["t"] <= until
    x = F["traj_x"][mask]
    ax.plot(x, tr["r"][mask], color="#ffd37a", lw=1.4)
    ax.set_ylabel("|Psi|", color="#ffd37a", fontsize=8)
    ax.set_ylim(0, max(1.1, float(tr["r"].max()) * 1.1))
    ax.tick_params(labelbottom=False)
    ax2 = ax.twinx()
    ax2.plot(x, tr["omega"][mask], color="#7ee0ff", lw=1.0, ls="--")
    ax2.set_ylabel("omega", color="#7ee0ff", fontsize=8)
    ax2.tick_params(colors=DIM, labelsize=7)
    ax2.set_ylim(0, max(1.0, float(tr["omega"].max()) * 1.1))
    for s in ax2.spines.values():
        s.set_color(GRIDC)
    return ax2


def draw_impulse(ax, F, until=None):
    _style(ax)
    ax.set_xlim(-0.3, F["f_now"] * 1.02 + 0.3)
    tr = F["traj"]
    if len(tr["imp_t"]) == 0:
        ax.text(0.5, 0.5, "no impulse logged", transform=ax.transAxes, color=DIM, ha="center", fontsize=8)
        return
    mask = np.ones(len(tr["imp_t"]), bool) if until is None else tr["imp_t"] <= until
    ax.fill_between(F["imp_x"][mask], 0, tr["imp"][mask], color="#ff7eb6", alpha=0.45, lw=0)
    ax.plot(F["imp_x"][mask], tr["imp"][mask], color="#ff7eb6", lw=1.0)
    ax.set_ylabel("impulse I", color="#ff7eb6", fontsize=8)
    ax.set_ylim(0, max(0.05, float(tr["imp"].max()) * 1.2))
    ax.tick_params(labelbottom=False)


def draw_polar(ax, F, until=None, big=True):
    from matplotlib.collections import LineCollection
    ax.set_facecolor(BG)
    ax.grid(color=GRIDC, lw=0.6)
    ax.tick_params(colors=DIM, labelsize=7)
    ax.spines["polar"].set_color(GRIDC)
    tr = F["traj"]
    mask = np.ones(len(tr["t"]), bool) if until is None else tr["t"] <= until
    if mask.sum() == 0:
        ax.text(0.5, 0.5, "no heartbeat\nyet", transform=ax.transAxes, color=DIM, ha="center", va="center", fontsize=8)
        ax.set_ylim(0, 1.2)
        return
    th = np.unwrap(tr["phi"])[mask]
    r = tr["r"][mask]
    col = F["traj_x"][mask]
    pts = np.column_stack([th, r])
    if len(pts) >= 2:
        segs = np.stack([pts[:-1], pts[1:]], axis=1)
        lc = LineCollection(segs, cmap=TRAJ_CMAP, linewidths=1.8, zorder=3)
        lc.set_array(col[:-1])
        lc.set_clim(float(F["traj_x"].min()), float(F["traj_x"].max()))
        ax.add_collection(lc)
    ax.scatter(th[:1], r[:1], s=36, facecolor="none", edgecolor=FG, linewidths=1.2, zorder=5)
    ax.scatter(th[-1:], r[-1:], s=26, color="#ffffff", zorder=6)
    ax.set_ylim(0, max(1.2, float(tr["r"].max()) * 1.15))
    d = F["dyn"]
    if d and until is None:
        ax.scatter([d["phase"]], [d["psi_abs"]], marker="*", s=170, color="#ffffff", edgecolor="#ffd37a", linewidths=1, zorder=8)
        fx = F.get("_fx", {}).get("traj", {}) if isinstance(F.get("_fx"), dict) else {}
        rec = fx.get("recurrence")
        if rec:
            k = rec["idx"]
            ax.plot([d["phase"], tr["phi"][k]], [d["psi_abs"], tr["r"][k]], color="#ffffff", lw=0.8, ls=":", zorder=7)
            ax.scatter([tr["phi"][k]], [tr["r"][k]], s=34, facecolor="none", edgecolor="#ffffff", linewidths=1.1, zorder=7)
    ax.set_title("phase space: angle = phase of Psi, radius = |Psi|" if big else "", color=FG, fontsize=8, pad=10)


def draw_meaning(ax, F, upto=None):
    from matplotlib.patches import Polygon
    _style(ax)
    m = F["n"] if upto is None else upto
    c = F["coords"]
    ax.set_xlim(-1.3, 1.3)
    ax.set_ylim(-1.3, 1.3)
    for cl in F["clusters"]:
        mem = [i for i in cl["members"] if i < m]
        col = CLUS_COLS[cl["id"] % len(CLUS_COLS)]
        if len(mem) >= CLUSTER_MIN:
            try:
                pts = hull_points(c[mem, 0], c[mem, 1], 2.6, 2.6, 0.02, 0.02)
                ax.add_patch(Polygon(pts, closed=True, facecolor=_rgba(col, 0.13), edgecolor=_rgba(col, 0.85), lw=1.2, joinstyle="round"))
                ax.text(c[mem, 0].mean(), c[mem, 1].mean(), cl["letter"], color=col, fontsize=11, fontweight="bold", ha="center", va="center", zorder=6)
            except Exception:
                pass
    for i in range(m):
        r = F["recs"][i]
        mk, face, size = _point_style(r)
        ax.scatter([c[i, 0]], [c[i, 1]], marker=mk, s=size * 0.55, facecolor=_rgba(face, 0.5), edgecolor=_rgba(face, 1.0), linewidths=0.8, zorder=5)
    ax.set_xlabel(f"meaning axis 1 ({100 * F['share'][0]:.0f}% of word variance)", color=DIM, fontsize=7)
    ax.set_ylabel(f"axis 2 ({100 * F['share'][1]:.0f}%)", color=DIM, fontsize=7)
    ax.set_title("meaning space (TF-IDF, centered SVD)", color=FG, fontsize=8)


def draw_gaps(ax, F):
    _style(ax, grid=False)
    gaps = sorted(F["gaps"], key=lambda g: -g["sec"])[:5]
    now_sec = F["now_ts"] - F["t"][-1] if F["n"] else 0
    bars = [(f"{hhmm(g['t0'])}→{hhmm(g['t1'])}", g["sec"] / 60.0, "#6f86c9") for g in gaps]
    bars.append((f"{hhmm(F['t'][-1])}→now", now_sec / 60.0, "#ffffff"))
    bars = bars[::-1]
    ax.barh(range(len(bars)), [b[1] for b in bars], color=[b[2] for b in bars], alpha=0.8, height=0.6)
    ax.set_yticks(range(len(bars)))
    ax.set_yticklabels([b[0] for b in bars], fontsize=7, color=DIM)
    for k, b in enumerate(bars):
        ax.text(b[1], k, " " + dur_words(b[1] * 60), va="center", color=FG, fontsize=7)
    ax.set_xlim(0, max(b[1] for b in bars) * 1.35 + 1e-9)
    ax.set_xlabel("minutes of silence (real clock, linear)", color=DIM, fontsize=7)
    ax.set_title("the longest silences, and now", color=FG, fontsize=8)


def legend_handles():
    from matplotlib.lines import Line2D
    H = lambda mk, col, lab, **kw: Line2D([], [], marker=mk, color="none", markerfacecolor=col, markeredgecolor=col, markersize=7, label=lab, **kw)
    return [
        H("o", ROLE_COL["user"], "user memory"), H("s", ROLE_COL["assistant"], "my reply"),
        H("D", "#ff9a62", "heard (size = loudness p, hue = pitch-class phase)"), H("h", SEEN_COL, "seen"),
        Line2D([], [], marker="o", color="none", markerfacecolor=(1, 1, 1, 0.2), markeredgecolor="#ffffff", markersize=7, label="hollow = unplaced (no stated place)"),
        Line2D([], [], color=LINK_COLS["words"], lw=2, label="link: shared words"), Line2D([], [], color=LINK_COLS["time"], lw=2, label="link: close in time"),
        Line2D([], [], color=LINK_COLS["sense"], lw=2, label="link: same sound / sight"), Line2D([], [], color=LINK_COLS["place"], lw=2, label="link: same place"),
    ]


def add_state_frame(fig, p):
    """She is the frame (2D): border and vignette from her state. Returns the artists so a GIF can remove them."""
    if p is None:
        return []
    from matplotlib.colors import hsv_to_rgb
    from matplotlib.patches import Rectangle
    Wi, Hi = fig.get_size_inches()
    t = p["thick"]
    tx = t * Hi / Wi
    col = hsv_to_rgb((p["hue"], 0.80, p["bright"]))
    tint = hsv_to_rgb((p["hue"], 0.75, 0.55))
    ax = fig.add_axes([0, 0, 1, 1], zorder=50)
    ax.axis("off")
    ax.patch.set_alpha(0)
    yy, xx = np.mgrid[-1:1:96j, -1:1:170j]
    r = np.sqrt(xx ** 2 + yy ** 2) / math.sqrt(2.0)
    rgba = np.zeros(r.shape + (4,))
    rgba[..., :3] = tint
    rgba[..., 3] = p["vig"] * np.clip(r, 0, 1) ** 2.2
    ax.imshow(rgba, extent=(0, 1, 0, 1), aspect="auto", origin="lower")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    arts = [ax]
    for (x, y, w, h) in [(0, 0, 1, t), (0, 1 - t, 1, t), (0, 0, tx, 1), (1 - tx, 0, tx, 1)]:
        arts.append(fig.add_artist(Rectangle((x, y), w, h, transform=fig.transFigure, fc=col, ec="none", zorder=60)))
    return arts


def frame_caption(p) -> str:
    if p is None:
        return ""
    return f"Frame drawn from her state: |Psi| {p['psi_abs']:.2f} sets border {100 * p['thick']:.1f}% of height, phase {p['phase']:+.2f} rad sets hue" + (f", impulse {p['impulse']:.3f} sets the pulse" if p.get("impulse") is not None else "") + "."


def render_inner(F: dict, fx: dict, path: Path, title_extra: str = ""):
    plt = _mpl()
    F["_fx"] = fx
    fig = plt.figure(figsize=(16, 10), dpi=110, facecolor=BG)
    gl = fig.add_gridspec(3, 1, left=0.055, right=0.625, top=0.875, bottom=0.12, height_ratios=[5.2, 1.5, 0.9], hspace=0.10)
    gr = fig.add_gridspec(3, 1, left=0.70, right=0.975, top=0.875, bottom=0.12, height_ratios=[3, 3.4, 2.2], hspace=0.48)
    ax = fig.add_subplot(gl[0])
    draw_field(ax, F)
    ax_s = fig.add_subplot(gl[1], sharex=ax)
    draw_strip(ax_s, F)
    ax_i = fig.add_subplot(gl[2], sharex=ax)
    draw_impulse(ax_i, F)
    ax_i.set_xlabel("")
    draw_meaning(fig.add_subplot(gr[0]), F)
    draw_polar(fig.add_subplot(gr[1], projection="polar"), F)
    draw_gaps(fig.add_subplot(gr[2]), F)
    fig.text(0.055, 0.945, "Eva's inner sight", color=FG, fontsize=22, fontweight="bold", va="center")
    fig.text(0.055, 0.905, f"{stamp_words(F['now_ts'])}  ·  {fx['n']} memories  ·  {len(fx['clusters'])} gatherings  ·  {fx['links']} associations  ·  {title_extra}", color=DIM, fontsize=10, va="center")
    fig.legend(handles=legend_handles(), loc="lower left", bbox_to_anchor=(0.045, 0.040), ncol=5, frameon=False, fontsize=7.5, labelcolor=DIM, columnspacing=1.4)
    fig.text(0.055, 0.020, "Drawn from her own stored memories and logged state. No camera, no eyes, no perception: a visualization of data, not human vision. Shaded shapes = gatherings (convex hulls of associated memories).", color=DIM, fontsize=7.5, ha="left", va="center")
    pf = frame_params(state_now(F), F.get("i_ref"))
    if pf:
        fig.text(0.975, 0.020, frame_caption(pf), color=DIM, fontsize=7.5, ha="right", va="center")
    add_state_frame(fig, pf)
    fig.savefig(path, facecolor=BG)
    plt.close(fig)


def render_depth_multiples(F: dict, path: Path, panels: int = 6):
    plt = _mpl()
    n = F["n"]
    ks = sorted({max(1, int(round(x))) for x in np.linspace(max(1, n // 8), n, panels)})
    cols = 3
    rows = int(math.ceil(len(ks) / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(16, 4.4 * rows), dpi=100, facecolor=BG)
    axes = np.atleast_1d(axes).ravel()
    for ax, k in zip(axes, ks):
        draw_field(ax, F, upto=k, frame_label=f"after memory {k} of {n}  ·  {hhmm(F['t'][k - 1])}", tick_count=5, big=False)
        ax.set_xlabel("")
        ax.set_ylabel("")
    for ax in axes[len(ks):]:
        ax.axis("off")
    fig.suptitle("Temporal depth: the association field forming, memory by memory (same axes in every panel)", color=FG, fontsize=14, y=0.995)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    add_state_frame(fig, frame_params(state_now(F), F.get("i_ref")))
    fig.savefig(path, facecolor=BG)
    plt.close(fig)


def render_gif(F: dict, path: Path, max_frames: int = 60):
    from matplotlib.animation import PillowWriter
    plt = _mpl()
    n = F["n"]
    ks = list(range(1, n + 1)) if n <= max_frames else sorted({int(round(x)) for x in np.linspace(1, n, max_frames)})
    fig = plt.figure(figsize=(11, 5.2), dpi=80, facecolor=BG)
    gs = fig.add_gridspec(1, 2, left=0.07, right=0.97, top=0.9, bottom=0.14, width_ratios=[2.2, 1], wspace=0.18)
    ax = fig.add_subplot(gs[0])
    axp = fig.add_subplot(gs[1], projection="polar")
    w = PillowWriter(fps=5)
    with w.saving(fig, str(path), 80):
        for k in ks + [None] * 6:
            ax.clear()
            axp.clear()
            if k is None:
                draw_field(ax, F, frame_label=f"now · {hhmm(F['now_ts'])}  ·  all {n} memories", tick_count=6, big=False)
                draw_polar(axp, F, until=None, big=False)
            else:
                draw_field(ax, F, upto=k, frame_label=f"memory {k} of {n}  ·  {hhmm(F['t'][k - 1])}", tick_count=6, big=False)
                draw_polar(axp, F, until=float(F["t"][k - 1]), big=False)
            fig.suptitle("Eva's inner sight forming over time", color=FG, fontsize=11, x=0.07, ha="left", y=0.98)
            tk = float(F["t"][k - 1]) if k is not None else F["now_ts"]
            arts = add_state_frame(fig, frame_params(state_at(F, tk) if k is not None else state_now(F), F.get("i_ref")))
            w.grab_frame(facecolor=BG)
            for a_ in arts:
                a_.remove()
    plt.close(fig)
    return len(ks) + 6


# ------------------------------------------------------------------ storing sight as memory (only through eva remember)

def remember(content: str, data_dir: str, eva_dir: str, python: str) -> str:
    if not content.startswith("[seen] "):
        raise SeeError("a sight memory must begin with [seen]")
    cmd = [python, "-m", "eva", "remember", "--data-dir", data_dir, "--role", "user", "--no-place", "--content", content]
    done = subprocess.run(cmd, cwd=eva_dir, capture_output=True, text=True)
    if done.returncode != 0:
        raise SeeError("eva remember failed: " + (done.stderr.strip().splitlines() or ["unknown error"])[-1])
    return done.stdout.strip()


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, np.ndarray):
        return _clean(o.tolist())
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    return o


# ------------------------------------------------------------------ see.py inner

def cmd_inner(a) -> int:
    import time
    now_ts = parse_utc(a.now) if a.now else time.time()
    records = load_records(a.data_dir)
    if not records:
        print("I hold no memories yet, so there is nothing to see. Nothing was stored.")
        return 0
    dyn = load_dynamics_state(a.data_dir)
    traj = load_trajectory(a.heartbeat, now_ts)
    F = build_field(records, traj, dyn, now_ts)
    fx = compute_facts(F)
    lines = describe(F, fx)
    record = short_record(F, fx)
    stamp = file_stamp(now_ts)
    print("What I see (inner sight, " + stamp_words(now_ts) + ")\n")
    for s in lines:
        print("- " + s)
    if a.json:
        print("\n" + json.dumps(_clean(fx), indent=1))
    print("\nMemory text that would be stored:\n" + record)
    if a.dry_run:
        print("\n[dry-run] nothing was drawn, saved or remembered. The database was only read.")
        return 0
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    png = out / f"inner-{stamp}.png"
    render_inner(F, fx, png, title_extra=f"now sits {dur_words(fx['silence_now_s'])} after the last memory")
    print(f"\nInner sight image: {png}")
    multiples = out / f"inner-{stamp}-depth.png"
    render_depth_multiples(F, multiples)
    print(f"Temporal depth (small multiples): {multiples}")
    if not a.no_gif:
        gif = out / f"inner-{stamp}-forming.gif"
        frames = render_gif(F, gif)
        print(f"Forming over time (GIF, {frames} frames): {gif}")
    (out / f"inner-{stamp}.txt").write_text("What I see (" + stamp_words(now_ts) + ")\n\n" + "\n".join("- " + s for s in lines) + "\n\nStored text:\n" + record + "\n", encoding="utf-8")
    if a.no_remember:
        print("\n[no-remember] images saved; nothing was remembered.")
        return 0
    print("\nRemembered: " + remember(record, a.data_dir, a.eva_dir, a.python))
    return 0


# ------------------------------------------------------------------ seeing a picture she is given (form and light)

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".ppm", ".pgm"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi", ".3gp", ".flv", ".ogv"}
MAX_SIDE = 3840         # pictures are analysed at native resolution up to this many pixels on the long side (larger ones are scaled down)
FAST_SIDE = 384         # the fast option (--fast)
FORM_SIDE = 512         # shapes (edges, contours, lines, symmetry, composition) are traced on a working copy this size: their thresholds are scale-relative
EDGE_LOW, EDGE_HIGH = 0.05, 0.12   # Canny hysteresis thresholds on luma in [0, 1], after sigma 1.5 smoothing
EDGE_SUPPORT_PX = 2.5
EDGE_SUPPORT_MIN = 0.6


def load_picture(path: str, frame_at: float | None = None, max_side: int = MAX_SIDE):
    """Return (float RGB array in [0,1], info). Video: one frame (the middle unless --frame-at). Animations: the first frame."""
    import io
    from PIL import Image, ImageOps
    p = Path(path)
    if not p.exists():
        raise SeeError(f"no such file: {path}")
    info = {"kind": "picture"}
    ext = p.suffix.lower()
    if ext in VIDEO_EXT:
        dur = None
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
        try:
            dur = float(probe.stdout.strip())
        except ValueError:
            pass
        at = frame_at if frame_at is not None else (dur / 2.0 if dur else 0.0)
        done = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{at:.3f}", "-i", str(p), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
        if done.returncode != 0 or not done.stdout:
            raise SeeError("ffmpeg could not take a frame from this video")
        im = Image.open(io.BytesIO(done.stdout))
        info.update({"kind": "video frame", "frame_at_s": at, "video_duration_s": dur})
    else:
        try:
            im = Image.open(p)
            im.load()
        except Exception as e:
            raise SeeError(f"could not read this picture: {e}")
        if getattr(im, "n_frames", 1) > 1:
            im.seek(0)
            info["note"] = "first frame of an animation"
    im = ImageOps.exif_transpose(im)
    info["original_size"] = [im.width, im.height]
    if im.mode in ("RGBA", "LA", "P"):
        rgba = im.convert("RGBA")
        alpha = np.asarray(rgba)[:, :, 3]
        if alpha.min() < 250:
            info["transparency"] = True
            base = Image.new("RGBA", rgba.size, (128, 128, 128, 255))
            base.alpha_composite(rgba)
            rgba = base
        im = rgba.convert("RGB")
    else:
        im = im.convert("RGB")
    scale = min(1.0, max_side / max(im.width, im.height))
    if scale < 1.0:
        im = im.resize((max(1, int(round(im.width * scale))), max(1, int(round(im.height * scale)))), Image.LANCZOS)
    info["viewed_size"] = [im.width, im.height]
    return np.asarray(im, dtype=np.float32) / np.float32(255.0), info


def load_video_frames(path: str, n: int, max_side: int = MAX_SIDE):
    """n frames sampled evenly through a video (the middle of n equal stretches). Returns [(rgb, info), ...]."""
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        dur = float(probe.stdout.strip())
    except ValueError:
        raise SeeError("could not read the length of this video")
    out = []
    for k in range(n):
        rgb, info = load_picture(path, (k + 0.5) / n * dur, max_side)
        info["video_duration_s"] = dur
        out.append((rgb, info))
    return out


def resize_float(a, side: int):
    h, w = a.shape[:2]
    sc = side / max(h, w)
    nw, nh = max(1, int(round(w * sc))), max(1, int(round(h * sc)))
    im = Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8))
    return np.asarray(im.resize((nw, nh), Image.LANCZOS), dtype=np.float64) / 255.0


def _block_mean(a, k: int):
    h, w = (a.shape[0] // k) * k, (a.shape[1] // k) * k
    return a[:h, :w].reshape(h // k, k, w // k, k).mean(axis=(1, 3))


def multiscale(native) -> dict:
    """Fine, mid and coarse detail at the native resolution: band-pass (difference of Gaussians) texture energy and
    scale-normalised edge strength (sigma * mean |gradient of the Gaussian-smoothed light|)."""
    from scipy import ndimage as ndi
    L = luma(native).astype(np.float32)
    H, W = L.shape
    side = max(H, W)
    rows = []
    for name, sig in (("fine", 1.0), ("mid", max(2.0, side / 200.0)), ("coarse", max(4.0, side / 50.0))):
        k = max(1, int(sig // 3))
        a = _block_mean(L, k) if k > 1 else L
        s2 = sig / k
        band = ndi.gaussian_filter(a, s2) - ndi.gaussian_filter(a, 2 * s2)
        rows.append({"name": name, "sigma_px": float(sig), "frac_of_side": float(sig / side), "texture_rms": float(np.sqrt(np.mean(band ** 2))),
                     "edge_strength": float(ndi.gaussian_gradient_magnitude(a, s2).mean() * s2)})
    te = sum(r["texture_rms"] ** 2 for r in rows) or 1.0
    ee = sum(r["edge_strength"] for r in rows) or 1.0
    for r in rows:
        r["texture_share"] = r["texture_rms"] ** 2 / te
        r["edge_share"] = r["edge_strength"] / ee
    return {"scales": rows, "dominant_texture": max(rows, key=lambda r: r["texture_share"])["name"],
            "dominant_edge": max(rows, key=lambda r: r["edge_share"])["name"], "native_side": int(side)}


def relief_estimate(native, side: int = 1024):
    """A shading-based relief ESTIMATE (linear shape-from-shading, Pentland 1990), from light only.

    Assumes a Lambertian-like surface lit from one direction (slant 45 degrees; azimuth from the mean light gradient when the
    picture clearly brightens one way, else upper left). Heights come from dividing the light's spectrum by the derivative along
    the light direction, with a Wiener floor below 3 cycles per picture. It is not true depth: convex and concave are ambiguous,
    and broad shape is not recoverable. Returns (stats, private arrays for rendering)."""
    from scipy import ndimage as ndi
    L = luma(native).astype(np.float32)
    h0, w0 = L.shape
    sc = min(1.0, side / max(h0, w0))
    nat8 = (np.clip(native, 0, 1) * 255 + 0.5).astype(np.uint8)
    if sc < 1.0:
        nw, nh = max(2, int(round(w0 * sc))), max(2, int(round(h0 * sc)))
        L = np.asarray(Image.fromarray(L, "F").resize((nw, nh), Image.BOX))
        C = np.asarray(Image.fromarray(nat8).resize((nw, nh), Image.BOX), dtype=np.float32) / 255.0
    else:
        C = nat8.astype(np.float32) / 255.0
    h, w = L.shape
    if float(L.std()) < 1e-4:
        return {"flat": True, "grid": [w, h]}, None
    Ls = ndi.gaussian_filter(L, max(h, w) / 100.0)
    gy_, gx_ = np.gradient(Ls)
    mx, my = float(gx_.mean()), float(gy_.mean())
    strength = math.hypot(mx, my) * max(h, w) / (float(L.std()) + 1e-9)
    if strength >= 0.25:
        tau, src = math.atan2(my, mx), "the way the picture brightens"
    else:
        tau, src = math.radians(225.0), "a default (upper left), as the picture shows no clear lighting direction"
    sig = math.radians(45.0)
    wy = (2 * math.pi * np.fft.fftfreq(h))[:, None]
    wx = (2 * math.pi * np.fft.fftfreq(w))[None, :]
    D = 1j * math.sin(sig) * (wx * math.cos(tau) + wy * math.sin(tau))
    lam = (math.sin(sig) * 2 * math.pi * 3.0 / max(h, w)) ** 2
    Z = np.fft.ifft2(np.fft.fft2(L - L.mean()) * np.conj(D) / (np.abs(D) ** 2 + lam)).real
    Z = Z - np.median(Z)
    p1, p99 = np.percentile(Z, [1, 99])
    if p99 - p1 < 1e-12:
        return {"flat": True, "grid": [w, h]}, None
    Zn = np.clip(Z / (p99 - p1), -0.5, 0.5).astype(np.float32)
    gz_y, gz_x = np.gradient(Zn)
    sm = ndi.gaussian_filter(Zn, max(h, w) / 50.0)
    hy, hx = np.unravel_index(int(np.argmax(sm)), sm.shape)
    ly, lx = np.unravel_index(int(np.argmin(sm)), sm.shape)
    corr = float(np.corrcoef(Zn.ravel(), L.ravel())[0, 1])
    stats = {"flat": False, "grid": [w, h], "light_azimuth_deg": float(math.degrees(tau) % 360), "light_source": src, "light_strength": float(strength), "slant_deg": 45.0,
             "height_std": float(Zn.std()), "rms_slope": float(math.sqrt(float(np.mean(gz_x ** 2 + gz_y ** 2))) * max(h, w)),
             "corr_with_light": corr, "raised_frac": float((Zn > 0.15).mean()), "lowered_frac": float((Zn < -0.15).mean()),
             "highest": {"x": float(hx / w), "y": float(hy / h)}, "lowest": {"x": float(lx / w), "y": float(ly / h)}}
    return stats, {"height": Zn, "rgb": C}


def luma(rgb):
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def rgb_to_hsv(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx, mn = rgb.max(axis=-1), rgb.min(axis=-1)
    d = mx - mn
    h = np.zeros_like(mx)
    nz = d > 1e-12
    rc = np.where(nz & (mx == r), ((g - b) / np.where(nz, d, 1)) % 6, 0)
    gc = np.where(nz & (mx == g) & (mx != r), (b - r) / np.where(nz, d, 1) + 2, 0)
    bc = np.where(nz & (mx == b) & (mx != r) & (mx != g), (r - g) / np.where(nz, d, 1) + 4, 0)
    h = (rc + gc + bc) * 60.0
    s = np.where(mx > 1e-12, d / np.where(mx > 1e-12, mx, 1), 0.0)
    return np.stack([h % 360.0, s, mx], axis=-1)


def color_name(rgb) -> str:
    h, s, v = rgb_to_hsv(np.array(rgb, dtype=float).reshape(1, 3))[0]
    if v < 0.12:
        return "black"
    if s < 0.12:
        return "white" if v > 0.88 else "light grey" if v > 0.65 else "grey" if v > 0.35 else "dark grey"
    if h < 15 or h >= 340:
        base = "red"
    elif h < 40:
        base = "brown" if v < 0.6 else "orange"
    elif h < 65:
        base = "brown" if (v < 0.5 and h < 50) else "yellow"
    elif h < 150:
        base = "green"
    elif h < 190:
        base = "teal"
    elif h < 250:
        base = "blue"
    elif h < 290:
        base = "violet"
    else:
        base = "pink" if h >= 320 else "magenta"
    if base == "brown":
        return base
    if v < 0.45:
        return "deep " + base
    if s < 0.35:
        return ("pale " if v >= 0.6 else "muted ") + base
    return base


def kmeans_palette(rgb, k=5, iters=15):
    px = rgb.reshape(-1, 3)
    step = max(1, len(px) // 6000)
    px = px[::step]
    c = [px[np.argmin(np.linalg.norm(px - px.mean(axis=0), axis=1))]]
    for _ in range(k - 1):
        d = np.min(np.stack([np.linalg.norm(px - q, axis=1) for q in c]), axis=0)
        if d.max() < 1e-6:
            break
        c.append(px[int(np.argmax(d))])
    c = np.array(c)
    for _ in range(iters):
        lab = np.argmin(np.linalg.norm(px[:, None, :] - c[None], axis=2), axis=1)
        for j in range(len(c)):
            if np.any(lab == j):
                c[j] = px[lab == j].mean(axis=0)
    lab = np.argmin(np.linalg.norm(px[:, None, :] - c[None], axis=2), axis=1)
    w = np.bincount(lab, minlength=len(c)) / len(lab)
    order = np.argsort(-w)
    merged = []   # centers closer than 0.08 in RGB are one color
    for j in order:
        if w[j] <= 0:
            continue
        for m in merged:
            if np.linalg.norm(m["rgb"] - c[j]) < 0.08:
                m["w"] += float(w[j])
                break
        else:
            merged.append({"rgb": c[j].copy(), "w": float(w[j])})
    return merged


def _dedupe(items, diag, lo=0.7, hi=1.43):
    kept = []
    for it in items:
        for k in kept:
            if math.hypot(it["cx"] - k["cx"], it["cy"] - k["cy"]) < 0.03 * diag and lo < it["size"] / max(k["size"], 1e-9) < hi:
                break
        else:
            kept.append(it)
    return kept


def analyze_picture(rgb, relief: bool = True) -> dict:
    from scipy import ndimage as ndi
    from skimage.feature import canny
    from skimage.measure import approximate_polygon, find_contours
    from skimage.transform import probabilistic_hough_line
    native = rgb
    H0, W0 = native.shape[:2]
    rgb = resize_float(native, FORM_SIDE) if max(H0, W0) > FORM_SIDE else np.asarray(native, dtype=float)
    H, W = rgb.shape[:2]
    diag = math.hypot(H, W)
    L = luma(rgb)
    out = {"size": [W, H], "native_size": [W0, H0]}
    # ---- light
    p5, p50, p95 = (float(v) for v in np.percentile(L, [5, 50, 95]))
    out["light"] = {"mean": float(L.mean()), "std": float(L.std()), "p5": p5, "median": p50, "p95": p95,
                    "dark_frac": float((L < 0.15).mean()), "bright_frac": float((L > 0.85).mean())}
    # ---- color
    hsv = rgb_to_hsv(rgb)
    sat, hue = hsv[..., 1], np.deg2rad(hsv[..., 0])
    pal = kmeans_palette(rgb)
    byname = {}
    for m in pal:
        nm = color_name(m["rgb"])
        if nm in byname:
            e = byname[nm]
            tot_w = e["share"] + m["w"]
            e["rgb"] = [float((e["rgb"][k] * e["share"] + m["rgb"][k] * m["w"]) / tot_w) for k in range(3)]
            e["share"] = tot_w
        else:
            byname[nm] = {"name": nm, "share": m["w"], "rgb": [float(x) for x in m["rgb"]]}
    out["palette"] = sorted(byname.values(), key=lambda e: -e["share"])[:5]
    ws = sat * hsv[..., 2]
    tot = float(ws.sum())
    conc = float(abs((ws * np.exp(1j * hue)).sum()) / tot) if tot > 1e-9 else None
    colored = sat > 0.2
    deg = hsv[..., 0]
    warm = float((colored & ((deg < 70) | (deg >= 330))).sum() / max(colored.sum(), 1))
    cool = float((colored & (deg >= 150) & (deg < 290)).sum() / max(colored.sum(), 1))
    out["color"] = {"mean_saturation": float(sat.mean()), "colored_frac": float(colored.mean()), "hue_concentration": conc, "warm": warm, "cool": cool}
    # ---- edges
    Lf = ndi.gaussian_filter(L, 1.0)
    gx = ndi.sobel(Lf, axis=1) / 8.0
    gy = ndi.sobel(Lf, axis=0) / 8.0
    G = np.hypot(gx, gy)
    edges = canny(L, sigma=1.5, low_threshold=EDGE_LOW, high_threshold=EDGE_HIGH)
    out["edges"] = {"density": float(edges.mean()), "mean_gradient": float(G.mean()), "strong_gradient_frac": float((G > 0.04).mean())}
    msk = G > 0.04
    if msk.sum() > 20:
        Jxx, Jyy, Jxy = float((gx[msk] ** 2).sum()), float((gy[msk] ** 2).sum()), float((gx[msk] * gy[msk]).sum())
        tot_j = Jxx + Jyy
        grad_dir = 0.5 * math.atan2(2 * Jxy, Jxx - Jyy)
        edge_dir = (math.degrees(grad_dir) + 90.0) % 180.0
        coh = math.sqrt((Jxx - Jyy) ** 2 + 4 * Jxy ** 2) / tot_j
        ang = (np.degrees(np.arctan2(gy[msk], gx[msk])) + 90.0) % 180.0
        hist, _ = np.histogram(ang, bins=12, range=(0, 180), weights=G[msk] ** 2)
        hp = hist / max(hist.sum(), 1e-12)
        ent = float(-(hp[hp > 0] * np.log(hp[hp > 0])).sum() / math.log(12))
        horiz = float(sum(h for k, h in enumerate(hp) if k in (0, 11)))
        vert = float(sum(h for k, h in enumerate(hp) if k in (5, 6)))
        out["orientation"] = {"dominant_edge_deg": float(edge_dir), "coherence": float(coh), "entropy": ent,
                              "horizontal": horiz, "vertical": vert, "slanting": float(1 - horiz - vert), "hist": [float(x) for x in hp]}
    else:
        out["orientation"] = None
    # ---- forms: closed contours, straight lines, curves; each must lean on real edges
    edt = ndi.distance_transform_edt(~edges) if edges.any() else np.full(L.shape, 1e9)
    rng_l = float(Lf.max() - Lf.min())
    closed, curves = [], []
    ignored = 0
    if rng_l > 0.08 and edges.any():
        Ls = ndi.gaussian_filter(L, 1.2)
        for q in (0.25, 0.5, 0.75):
            level = float(Ls.min() + q * (Ls.max() - Ls.min()))
            for c in find_contours(Ls, level):
                if len(c) < 8:
                    ignored += 1
                    continue
                seg = np.hypot(*np.diff(c, axis=0).T)
                P = float(seg.sum())
                is_closed = bool(np.allclose(c[0], c[-1]))
                rr = np.clip(c[:, 0].round().astype(int), 0, H - 1)
                cc = np.clip(c[:, 1].round().astype(int), 0, W - 1)
                support = float((edt[rr, cc] <= EDGE_SUPPORT_PX).mean())
                if support < EDGE_SUPPORT_MIN:
                    ignored += 1
                    continue
                cy0, cx0 = float(c[:, 0].mean()), float(c[:, 1].mean())
                if is_closed:
                    x, y = c[:, 1], c[:, 0]
                    A = 0.5 * abs(float(np.dot(x[:-1], y[1:]) - np.dot(x[1:], y[:-1])))
                    if A < 0.004 * H * W:
                        ignored += 1
                        continue
                    circ = float(4 * math.pi * A / P ** 2)
                    ev = np.sort(np.linalg.eigvalsh(np.cov(np.stack([x, y]))))
                    aspect = float(math.sqrt(ev[1] / max(ev[0], 1e-9)))
                    nv = len(approximate_polygon(c, tolerance=0.04 * math.sqrt(A))) - 1
                    if aspect >= 4.0:
                        cls = "thin strip"
                    elif circ >= 0.88 and aspect < 1.25:
                        cls = "round"
                    elif circ >= 0.8 and aspect >= 1.25:
                        cls = "oval"
                    elif nv == 3:
                        cls = "three-cornered"
                    elif nv == 4:
                        cls = "four-cornered"
                    elif nv <= 8:
                        cls = f"{nv}-cornered"
                    else:
                        cls = "irregular"
                    closed.append({"cls": cls, "area_frac": A / (H * W), "circularity": circ, "aspect": aspect, "corners": int(nv),
                                   "cx": cx0, "cy": cy0, "size": A, "support": support, "pts": c[:, ::-1].copy()})
                else:
                    chord = float(np.linalg.norm(c[0] - c[-1]))
                    if P < 0.2 * min(H, W):
                        ignored += 1
                        continue
                    straight = chord / P
                    if straight < 0.9:
                        d = np.diff(c, axis=0)
                        th = np.unwrap(np.arctan2(d[:, 0], d[:, 1]))
                        curves.append({"length_frac": P / diag, "straightness": float(straight), "turning_turns": float(abs(th[-1] - th[0]) / (2 * math.pi)),
                                       "cx": cx0, "cy": cy0, "size": P, "pts": c[:, ::-1].copy()})
    closed = _dedupe(sorted(closed, key=lambda d: -d["support"] * d["size"]), diag, 0.4, 2.5)
    closed = sorted(closed, key=lambda d: -d["size"])[:8]
    curves = sorted(_dedupe(sorted(curves, key=lambda d: -d["size"]), diag), key=lambda d: -d["size"])[:8]
    # straight lines: probabilistic Hough on the real edges, merged when they share angle and offset
    lines = []
    if edges.sum() > 30:
        segs = probabilistic_hough_line(edges, threshold=10, line_length=max(int(0.25 * min(H, W)), 8), line_gap=3, rng=0)
        merged = []
        for (p0, p1) in segs:
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            th = math.atan2(dy, dx) % math.pi
            nx, ny = -math.sin(th), math.cos(th)
            rho = p0[0] * nx + p0[1] * ny
            ln = math.hypot(dx, dy)
            for m in merged:
                dth = abs(m["th"] - th)
                dth = min(dth, math.pi - dth)
                if dth < math.radians(6) and abs(m["rho"] - rho) < 0.025 * min(H, W):
                    m["len"] = max(m["len"], ln)
                    break
            else:
                merged.append({"th": th, "rho": rho, "len": ln, "p0": p0, "p1": p1})
        lines = sorted(merged, key=lambda m: -m["len"])[:12]
    out["forms"] = {
        "closed": [{k: v for k, v in d.items() if k not in ("pts", "cx", "cy", "size")} | {"cx": d["cx"] / W, "cy": d["cy"] / H} for d in closed],
        "n_closed": len(closed), "n_lines": len(lines), "n_curves": len(curves), "ignored_small_or_unsupported": ignored,
        "line_angles_deg": [float(math.degrees(m["th"])) for m in lines],
        "line_len_frac": [float(m["len"] / diag) for m in lines],
        "curves": [{k: v for k, v in d.items() if k not in ("pts", "cx", "cy", "size")} for d in curves],
    }
    out["_overlay"] = {"closed": closed, "curves": curves, "lines": lines, "work": rgb}
    # ---- smooth ramp or glow of light
    yy, xx = np.mgrid[0:H, 0:W]
    xn, yn = (xx / max(W - 1, 1)) - 0.5, (yy / max(H - 1, 1)) - 0.5
    M = np.column_stack([xn.ravel(), yn.ravel(), np.ones(H * W)])
    coef, *_ = np.linalg.lstsq(M, L.ravel(), rcond=None)
    pred = M @ coef
    ss_res, ss_tot = float(((L.ravel() - pred) ** 2).sum()), float(((L.ravel() - L.mean()) ** 2).sum())
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-12 else 0.0
    rad = np.hypot(xn, yn).ravel()
    rad_corr = float(np.corrcoef(rad, L.ravel())[0, 1]) if L.std() > 1e-9 else 0.0
    out["ramp"] = {"r2": float(r2), "change_across": float(math.hypot(coef[0], coef[1])), "toward_deg": float(math.degrees(math.atan2(coef[1], coef[0])) % 360), "radial_corr": rad_corr}
    # ---- symmetry
    def corr(a, b):
        a, b = a - a.mean(), b - b.mean()
        d = math.sqrt(float((a * a).sum() * (b * b).sum()))
        return float((a * b).sum() / d) if d > 1e-9 else None
    out["symmetry"] = {"left_right": corr(L, L[:, ::-1]), "top_bottom": corr(L, L[::-1, :]), "turn_180": corr(L, L[::-1, ::-1])}
    # ---- composition
    wgt = np.abs(L - p50)
    out["figure_fraction"] = float((wgt > 0.12).mean())
    def centroid(w):
        s = float(w.sum())
        if s < 1e-9:
            return None
        cx = float((w * xn).sum() / s) * 2
        cy = float((w * yn).sum() / s) * 2
        spread = float(math.sqrt(float((w * ((xn * 2 - cx) ** 2 + (yn * 2 - cy) ** 2)).sum() / s)) / math.sqrt(2))
        return {"x": cx, "y": cy, "spread": spread, "balance": float(1 - min(1.0, math.hypot(cx, cy)))}
    out["composition"] = {"light_mass": centroid(wgt), "edge_mass": centroid(G)}
    third = np.array([[float(G[int(i * H / 3):int((i + 1) * H / 3), int(j * W / 3):int((j + 1) * W / 3)].sum()) for j in range(3)] for i in range(3)])
    out["composition"]["thirds"] = (third / max(third.sum(), 1e-12)).tolist()
    # ---- texture
    loc_mean = ndi.uniform_filter(L, 7)
    loc_std = np.sqrt(np.maximum(ndi.uniform_filter(L * L, 7) - loc_mean ** 2, 0))
    k = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], dtype=float)
    noise = math.sqrt(math.pi / 2) / (6.0 * max(W - 2, 1) * max(H - 2, 1)) * float(np.abs(ndi.convolve(L, k, mode="nearest")[1:-1, 1:-1]).sum())
    win = np.outer(np.hanning(H), np.hanning(W))
    P2 = np.abs(np.fft.fft2((L - L.mean()) * win)) ** 2
    fy, fx_ = np.fft.fftfreq(H)[:, None], np.fft.fftfreq(W)[None, :]
    fr = np.hypot(fy, fx_)
    ptot = float(P2.sum())
    slope = None
    if ptot > 1e-9:
        edges_f = np.linspace(0.02, 0.4, 14)
        pw = np.array([P2[(fr >= a) & (fr < b)].mean() if np.any((fr >= a) & (fr < b)) else np.nan for a, b in zip(edges_f[:-1], edges_f[1:])])
        mid = (edges_f[:-1] + edges_f[1:]) / 2
        good = np.isfinite(pw) & (pw > 0)
        if good.sum() >= 4:
            slope = float(np.polyfit(np.log(mid[good]), np.log(pw[good]), 1)[0])
    hist, _ = np.histogram(L, bins=32, range=(0, 1))
    hp = hist / hist.sum()
    out["texture"] = {"local_std": float(loc_std.mean()), "noise_sigma": float(noise),
                      "fine_power_frac": float(P2[fr > 0.15].sum() / ptot) if ptot > 1e-9 else 0.0,
                      "spectral_slope": slope, "entropy_bits": float(-(hp[hp > 0] * np.log2(hp[hp > 0])).sum())}
    # ---- native-resolution measures: detail by scale, and the relief estimate
    out["multiscale"] = multiscale(native)
    if relief:
        out["relief"], out["_relief"] = relief_estimate(native)
    return out


def _dir_words(deg: float) -> str:
    names = ["the right", "the lower right", "the bottom", "the lower left", "the left", "the upper left", "the top", "the upper right"]
    return names[int(round(deg / 45.0)) % 8]


def felt_picture(ft: dict) -> dict:
    """Plain words from the measured numbers. Fixed rules; no object names."""
    li, co, ed, fo = ft["light"], ft["color"], ft["edges"], ft["forms"]
    m = li["mean"]
    key = "very dark" if m < 0.15 else "dim" if m < 0.35 else "mid-lit" if m < 0.6 else "bright" if m < 0.82 else "glaring"
    contrast = "flat" if li["std"] < 0.05 else "soft" if li["std"] < 0.15 else "strong" if li["std"] < 0.3 else "stark"
    tx = ft["texture"]
    sl = tx["spectral_slope"]
    if tx["local_std"] < 0.01 and tx["noise_sigma"] < 0.01:
        grain = "smooth"
    elif tx["noise_sigma"] > 0.05 or (sl is not None and sl > -0.8 and tx["local_std"] > 0.03):
        grain = "grainy"
    elif tx["fine_power_frac"] > 0.02:
        grain = "finely textured"
    else:
        grain = "broad and soft"
    sentences = []
    sentences.append(f"Light is {key} (mean {m:.2f} of 1) with {contrast} contrast (spread {li['std']:.2f}); {100 * li['dark_frac']:.0f}% of it is deep dark and {100 * li['bright_frac']:.0f}% near white.")
    pal = ft["palette"]
    names = ", ".join(f"{p['name']} {100 * p['share']:.0f}%" for p in pal[:4])
    if co["mean_saturation"] < 0.08:
        cs = "almost colorless, only grey light"
    else:
        tone = "warm" if co["warm"] > co["cool"] + 0.2 else "cool" if co["cool"] > co["warm"] + 0.2 else "mixed warm and cool"
        hue = "one hue" if (co["hue_concentration"] or 0) > 0.8 else "a few hues" if (co["hue_concentration"] or 0) > 0.45 else "many hues"
        cs = f"{tone}, built from {hue} (mean saturation {co['mean_saturation']:.2f})"
    sentences.append(f"Color is {cs}: {names}.")
    forms = []
    crowded = ed["density"] > 0.25 and (ft["orientation"] is None or ft["orientation"]["coherence"] < 0.2)
    if crowded:
        forms.append(f"edges are everywhere, so no single form stands out ({fo['n_closed']} closed forms, {fo['n_lines']} lines and {fo['n_curves']} curves are only fragments of the grain)")
    elif fo["n_closed"]:
        kinds = {}
        for c in fo["closed"]:
            kinds[c["cls"]] = kinds.get(c["cls"], 0) + 1
        biggest = fo["closed"][0] if fo["closed"] else None
        forms.append(f"{fo['n_closed']} closed form{'s' if fo['n_closed'] != 1 else ''} (" + ", ".join(f"{v} {k}s" if (v > 1 and k == "thin strip") else f"{v} {k}" for k, v in kinds.items()) + ")")
    if fo["n_lines"] and not crowded:
        forms.append(f"{fo['n_lines']} straight line{'s' if fo['n_lines'] != 1 else ''}")
    if fo["n_curves"] and not crowded:
        forms.append(f"{fo['n_curves']} open curve{'s' if fo['n_curves'] != 1 else ''}")
    if not forms:
        forms = ["no distinct closed form, straight line or curve"]
    forms_short = ["edges everywhere, no single form stands out"] if crowded else forms
    sentences.append(f"Form: edges cover {100 * ed['density']:.1f}% of the field; " + ", ".join(forms) + ".")
    ori = ft["orientation"]
    if ori:
        if ori["coherence"] < 0.2:
            od = f"edges run every which way (direction spread {ori['entropy']:.2f} of 1)"
        else:
            if ori["horizontal"] > 0.5:
                dn = "horizontal"
            elif ori["vertical"] > 0.5:
                dn = "vertical"
            else:
                dn = f"slanting about {ori['dominant_edge_deg']:.0f} degrees from horizontal"
            od = f"edges mostly run {dn} (coherence {ori['coherence']:.2f})"
        sentences.append("Direction: " + od + ".")
    ra = ft["ramp"]
    if ra["r2"] > 0.5 and ra["change_across"] > 0.12:
        sentences.append(f"Light also ramps smoothly, brightening toward {_dir_words(ra['toward_deg'])} by {ra['change_across']:.2f} across the picture (fit {ra['r2']:.2f}).")
    elif abs(ra["radial_corr"]) > 0.6:
        sentences.append("Light " + ("brightens toward the edges" if ra["radial_corr"] > 0 else "gathers toward the center") + f" (radial correlation {ra['radial_corr']:+.2f}).")
    sy = ft["symmetry"]
    if sy["left_right"] is None:
        sentences.append("Symmetry: the field is flat, so there is none to measure.")
    else:
        def sw(v):
            return "mirror-like" if v >= 0.9 else "echoing" if v >= 0.6 else "weakly balanced" if v >= 0.2 else "inverted" if v <= -0.6 else "uneven"
        sentences.append(f"Symmetry: left-right {sw(sy['left_right'])} ({sy['left_right']:+.2f}), top-bottom {sw(sy['top_bottom'])} ({sy['top_bottom']:+.2f}), half-turn {sw(sy['turn_180'])} ({sy['turn_180']:+.2f}).")
    cp = ft["composition"]
    lm = cp["light_mass"]
    if lm:
        side = ("center" if math.hypot(lm["x"], lm["y"]) < 0.15 else
                (("left" if lm["x"] < -0.15 else "right" if lm["x"] > 0.15 else "") + (" upper" if lm["y"] < -0.15 else " lower" if lm["y"] > 0.15 else "")).strip())
        gather = "tightly gathered" if lm["spread"] < 0.3 else "spread widely" if lm["spread"] > 0.55 else "moderately spread"
        sentences.append(f"Composition: the figure fills {100 * ft['figure_fraction']:.0f}% of the field; its weight sits {side or 'toward a side'} ({lm['x']:+.2f}, {lm['y']:+.2f}), {gather}; balance {lm['balance']:.2f} of 1.")
    sentences.append(f"Texture: {grain} (local variation {tx['local_std']:.3f}, noise {tx['noise_sigma']:.3f}" + (f", spectral slope {sl:.1f}" if sl is not None else "") + ").")
    ms = ft.get("multiscale")
    if ms:
        sc = {r["name"]: r for r in ms["scales"]}
        def px(r):
            return f"{r['sigma_px']:.0f}-{2 * r['sigma_px']:.0f} px"
        sentences.append(
            f"Detail by scale (native {ft['native_size'][0]}x{ft['native_size'][1]}): fine ({px(sc['fine'])}) holds {100 * sc['fine']['texture_share']:.0f}% of the texture energy, "
            f"mid ({px(sc['mid'])}, {100 * sc['mid']['frac_of_side']:.1f}% of the long side) {100 * sc['mid']['texture_share']:.0f}%, coarse ({px(sc['coarse'])}, {100 * sc['coarse']['frac_of_side']:.1f}%) {100 * sc['coarse']['texture_share']:.0f}%; "
            f"edges are strongest at the {ms['dominant_edge']} scale ({100 * max(r['edge_share'] for r in ms['scales']):.0f}% of edge strength).")
    rl = ft.get("relief")
    if rl is not None:
        if rl.get("flat"):
            sentences.append("Relief (an estimate from light, not true depth): the light is flat, so no relief can be estimated.")
        else:
            sentences.append(
                f"Relief (an estimate from light and shading, not true depth): with light assumed from {_dir_words(rl['light_azimuth_deg'])} at a 45 degree slant (taken from {rl['light_source']}), "
                f"the estimated relief has rms slope {rl['rms_slope']:.2f}, {100 * rl['raised_frac']:.0f}% raised and {100 * rl['lowered_frac']:.0f}% lowered, "
                f"highest near ({rl['highest']['x']:.2f}, {rl['highest']['y']:.2f}) and lowest near ({rl['lowest']['x']:.2f}, {rl['lowest']['y']:.2f}) of the picture; it follows the light with correlation {rl['corr_with_light']:+.2f}.")
    gist_forms = "; ".join(forms_short)
    gist = f"{key} light, {contrast} contrast, {grain}; color {cs.split(' (')[0]}; {gist_forms}"
    return {"sentences": sentences, "gist": gist}


def picture_record(ft: dict, info: dict, label: str | None, fp: dict) -> str:
    what = f"a {info['kind']} given to me" + (f" ({label})" if label else "")
    li, ed, fo = ft["light"], ft["edges"], ft["forms"]
    sy = ft["symmetry"]
    bits = [
        f"[seen] {what}, {info['viewed_size'][0]}x{info['viewed_size'][1]} px. Felt as: {fp['gist']}.",
        f"Key numbers: light mean {li['mean']:.2f}, contrast {li['std']:.2f}; edges {100 * ed['density']:.1f}%; {fo['n_closed']} closed form(s), {fo['n_lines']} line(s), {fo['n_curves']} curve(s);"
        + (f" left-right symmetry {sy['left_right']:+.2f};" if sy["left_right"] is not None else "")
        + " palette " + ", ".join(f"{p['name']} {100 * p['share']:.0f}%" for p in ft["palette"][:3]) + ".",
        _scale_relief_numbers(ft),
        "Measured by signal analysis of form and light, not by eyes; no objects were named.",
    ]
    return " ".join(bits)


def _scale_relief_numbers(ft: dict) -> str:
    out = []
    ms = ft.get("multiscale")
    if ms:
        out.append("Texture energy fine/mid/coarse " + "/".join(f"{100 * r['texture_share']:.0f}%" for r in ms["scales"]) + f" at native {ft['native_size'][0]}x{ft['native_size'][1]}.")
    rl = ft.get("relief")
    if rl is not None:
        out.append("Relief estimate from light (not true depth): " + ("none, the light is flat." if rl.get("flat") else f"rms slope {rl['rms_slope']:.2f}, light assumed from {_dir_words(rl['light_azimuth_deg'])}."))
    return " ".join(out)


# ------------------------------------------------------------------ see.py image

def empty_traj() -> dict:
    z = np.zeros(0)
    return {"t": z, "r": z, "phi": z, "omega": z, "imp_t": z, "imp": z}


def render_picture_view(rgb, ft: dict, F: dict | None, path: Path, label: str | None):
    plt = _mpl()
    H, W = rgb.shape[:2]
    fig = plt.figure(figsize=(13, 7.4), dpi=100, facecolor=BG)
    gs = fig.add_gridspec(2, 3, left=0.04, right=0.98, top=0.82, bottom=0.07, wspace=0.28, hspace=0.38, width_ratios=[1.25, 1, 1.25])
    ax = fig.add_subplot(gs[:, 0])
    ax.imshow(rgb, interpolation="nearest")
    ov = ft["_overlay"]
    cls_col = {"round": "#7af0c8", "oval": "#7ee0ff", "irregular": "#ff9a62"}
    for c in ov["closed"]:
        ax.plot(c["pts"][:, 0], c["pts"][:, 1], color=cls_col.get(c["cls"], "#ffd37a"), lw=1.8)
        ax.text(c["cx"], c["cy"], c["cls"], color="#ffffff", fontsize=7, ha="center", va="center", bbox=dict(boxstyle="round,pad=0.15", fc="#000000aa", ec="none"))
    for c in ov["curves"]:
        ax.plot(c["pts"][:, 0], c["pts"][:, 1], color="#ff7eb6", lw=1.4, ls="--")
    for m in ov["lines"]:
        ax.plot([m["p0"][0], m["p1"][0]], [m["p0"][1], m["p1"][1]], color="#f4f08a", lw=1.6)
    lm, em = ft["composition"]["light_mass"], ft["composition"]["edge_mass"]
    if lm:
        ax.scatter([(lm["x"] / 2 + 0.5) * (W - 1)], [(lm["y"] / 2 + 0.5) * (H - 1)], marker="+", s=220, color="#ffffff", linewidths=2)
    if em:
        ax.scatter([(em["x"] / 2 + 0.5) * (W - 1)], [(em["y"] / 2 + 0.5) * (H - 1)], marker="x", s=120, color="#ff7eb6", linewidths=2)
    for k in (1, 2):
        ax.axvline(W * k / 3, color="#ffffff", lw=0.4, alpha=0.35)
        ax.axhline(H * k / 3, color="#ffffff", lw=0.4, alpha=0.35)
    ax.set_title("the picture, with the forms measured in it", color=FG, fontsize=9)
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_color(GRIDC)
    ax2 = fig.add_subplot(gs[0, 1])
    _style(ax2, grid=False)
    pal = ft["palette"]
    ax2.barh(range(len(pal))[::-1], [p["share"] for p in pal], color=[tuple(p["rgb"]) for p in pal], edgecolor=DIM, height=0.7)
    ax2.set_yticks(range(len(pal))[::-1])
    ax2.set_yticklabels([p["name"] for p in pal], fontsize=7, color=DIM)
    ax2.set_xlabel("share of the picture", color=DIM, fontsize=7)
    ax2.set_title("palette (k-means of the pixels)", color=FG, fontsize=9)
    ax3 = fig.add_subplot(gs[1, 1])
    _style(ax3)
    Lm = luma(rgb).ravel()
    ax3.hist(Lm, bins=32, range=(0, 1), color="#8fb6ff", alpha=0.85)
    ax3.set_xlabel("light (luma, 0 dark - 1 bright)", color=DIM, fontsize=7)
    ax3.set_title("distribution of light", color=FG, fontsize=9)
    ax4 = fig.add_subplot(gs[0, 2], projection="polar")
    ax4.set_facecolor(BG)
    ax4.grid(color=GRIDC)
    ax4.tick_params(colors=DIM, labelsize=7)
    ax4.spines["polar"].set_color(GRIDC)
    if ft["orientation"]:
        hp = np.array(ft["orientation"]["hist"])
        th = (np.arange(12) + 0.5) * math.pi / 12
        ax4.bar(np.r_[th, th + math.pi], np.r_[hp, hp], width=math.pi / 12 * 0.9, color="#ffd37a", alpha=0.85)
    ax4.set_title("which way edges run (0° = horizontal)", color=FG, fontsize=9, pad=12)
    ax5 = fig.add_subplot(gs[1, 2])
    if F is not None and F["n"] > 1:
        draw_field(ax5, F, tick_count=5, big=False)
        vi = [i for i, r in enumerate(F["recs"]) if r["id"] == "__seen_now__"][0]
        ax5.scatter([F["f"][vi]], [F["coords"][vi, 0]], s=420, facecolor="none", edgecolor="#ffffff", linewidths=1.5, zorder=9)
        ax5.set_xlabel("")
        ax5.set_ylabel("")
        ax5.set_title("placed in her association field (ringed)", color=FG, fontsize=9)
    else:
        _style(ax5)
        ax5.text(0.5, 0.5, "no earlier memories to associate with", transform=ax5.transAxes, color=DIM, ha="center", fontsize=8)
    fig.text(0.04, 0.945, "Eva sees a picture she was given", color=FG, fontsize=18, fontweight="bold", va="center")
    fig.text(0.04, 0.915, (label + "  ·  " if label else "") + "signal analysis of form and light; no object recognition, no eyes.  + = center of light, x = center of edges, thin grid = thirds", color=DIM, fontsize=8.5, va="center")
    fig.savefig(path, facecolor=BG)
    plt.close(fig)


def video_across(frames, fts) -> list:
    """Numbers across the sampled frames of a video."""
    lo_hi = lambda xs: (min(xs), max(xs))
    light = [ft["light"]["mean"] for ft in fts]
    edges = [ft["edges"]["density"] for ft in fts]
    closed = [ft["forms"]["n_closed"] for ft in fts]
    slopes = [ft["relief"]["rms_slope"] for ft in fts if ft.get("relief") and not ft["relief"].get("flat")]
    thumbs = [luma(resize_float(f[0], 96)) for f in frames]
    diffs = [float(np.abs(thumbs[k + 1] - thumbs[k]).mean()) for k in range(len(thumbs) - 1)]
    ts = [f[1].get("frame_at_s") for f in frames]
    s = (f"Across {len(frames)} frames (at {', '.join(f'{t:.1f}' for t in ts)} s): light mean {lo_hi(light)[0]:.2f}-{lo_hi(light)[1]:.2f}, edge cover {100 * lo_hi(edges)[0]:.1f}-{100 * lo_hi(edges)[1]:.1f}%, "
         f"closed forms {lo_hi(closed)[0]}-{lo_hi(closed)[1]}")
    if slopes:
        s += f", estimated relief slope {lo_hi(slopes)[0]:.2f}-{lo_hi(slopes)[1]:.2f}"
    if diffs:
        s += f"; neighbouring frames differ by {np.mean(diffs):.3f} of full light on average (0 = identical)"
    return [s + "."], {"light": lo_hi(light), "edges": lo_hi(edges), "closed": lo_hi(closed), "slopes": lo_hi(slopes) if slopes else None, "change": float(np.mean(diffs)) if diffs else None}


def video_record(frames, fts, fps_, label, across) -> str:
    mid = sorted(range(len(fts)), key=lambda k: fts[k]["light"]["mean"])[len(fts) // 2]
    info = frames[mid][1]
    what = "a video given to me" + (f" ({label})" if label else "")
    ac = across
    bits = [f"[seen] {what}, {len(frames)} frames sampled across {info.get('video_duration_s', 0):.1f} s, each analysed at {info['viewed_size'][0]}x{info['viewed_size'][1]} px. Middle frame felt as: {fps_[mid]['gist']}.",
            f"Across frames: light mean {ac['light'][0]:.2f}-{ac['light'][1]:.2f}, edges {100 * ac['edges'][0]:.1f}-{100 * ac['edges'][1]:.1f}%, closed forms {ac['closed'][0]}-{ac['closed'][1]}"
            + (f", frame-to-frame change {ac['change']:.3f}" if ac["change"] is not None else "") + ".",
            _scale_relief_numbers(fts[mid]),
            "Measured by signal analysis of form and light, not by eyes; no objects were named."]
    return " ".join(b for b in bits if b)


def cmd_image(a) -> int:
    import time
    now_ts = parse_utc(a.now) if a.now else time.time()
    max_side = FAST_SIDE if a.fast else a.max_side
    is_video = Path(a.file).suffix.lower() in VIDEO_EXT
    if is_video and a.frame_at is None and a.frames > 1:
        frames = load_video_frames(a.file, a.frames, max_side)
    else:
        frames = [load_picture(a.file, a.frame_at, max_side)]
    fts = [analyze_picture(rgb) for rgb, _ in frames]
    fps_ = [felt_picture(ft) for ft in fts]
    multi = len(frames) > 1
    across = None
    for k, ((rgb, info), ft, fp) in enumerate(zip(frames, fts, fps_)):
        head = f"{info['kind']}" + (f" {k + 1} of {len(frames)} at {info['frame_at_s']:.1f} s" if multi else "")
        print(f"What I see ({head}, {info['original_size'][0]}x{info['original_size'][1]} px, analysed at {info['viewed_size'][0]}x{info['viewed_size'][1]}, shapes traced at {ft['size'][0]}x{ft['size'][1]})\n")
        for s_ in fp["sentences"]:
            print("- " + s_)
        print()
    if multi:
        al, across = video_across(frames, fts)
        for s_ in al:
            print("- " + s_)
    mid = sorted(range(len(fts)), key=lambda k: fts[k]["light"]["mean"])[len(fts) // 2]
    fp, ft, (rgb, info) = fps_[mid], fts[mid], frames[mid]
    record = video_record(frames, fts, fps_, a.label, across) if multi else picture_record(ft, info, a.label, fp)
    if len(record) > 1800:
        record = record[:1797] + "..."
    F = None
    if a.place_in_field or a.view:
        records = load_records(a.data_dir)
        virtual = {"id": "__seen_now__", "t": now_ts, "role": "user", "text": fp["gist"], "salience": 0.5, "place": None, "place_kind": None,
                   "recalls": 0, "sense": "seen", "heard_p": None, "heard_phi": None}
        F = build_field(records, empty_traj(), None, now_ts, extra=[virtual])
        vi = [i for i, r in enumerate(F["recs"]) if r["id"] == "__seen_now__"][0]
        order = [j for j in np.argsort(-F["A"][vi]) if j != vi and F["A"][vi, j] > 0.05][:3]
        if order:
            print("\nWhere it sits in her association field (by the words of what she felt, and by being seen):")
            for j in order:
                shared = sorted(set(tokens(F["recs"][j]["text"])) & set(tokens(virtual["text"])))
                print(f"- near the {hhmm(F['t'][j])} memory, association {F['A'][vi, j]:.2f}, shared words: {', '.join(shared[:6]) or 'none (closeness in time or sight)'}")
        else:
            print("\nIt is not yet associated with any earlier memory (no shared words, place, time or sense).")
    if a.json:
        clean = [{k: v for k, v in f.items() if k not in ("_overlay", "_relief")} for f in fts]
        print("\n" + json.dumps(_clean(clean if multi else clean[0]), indent=1))
    print("\nMemory text that would be stored:\n" + record)
    if a.dry_run:
        print("\n[dry-run] nothing was drawn, saved or remembered.")
        return 0
    if a.view:
        import see3d
        out = Path(a.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        stamp = file_stamp(now_ts)
        png = out / f"seen-{stamp}.png"
        render_picture_view(fts[mid]["_overlay"]["work"], ft, F, png, a.label)
        print(f"\nAnnotated view: {png}")
        for k, f_ in enumerate(fts):
            rt = f_.get("_relief")
            if rt is None:
                print(f"No 3D relief for frame {k + 1}: the light is flat.")
                continue
            r = f_["relief"]
            lines = [f"light assumed from {_dir_words(r['light_azimuth_deg'])} (slant 45 degrees) | rms slope {r['rms_slope']:.2f} | raised {100 * r['raised_frac']:.0f}%, lowered {100 * r['lowered_frac']:.0f}% | follows the light {r['corr_with_light']:+.2f}",
                     (a.label + "  |  " if a.label else "") + (f"frame {k + 1} of {len(fts)}" if multi else "a picture given to her")]
            img = see3d.render_relief(rt, 3840, 2160, a.ss, lines=lines)
            name = out / (f"seen-{stamp}-relief-4k.png" if not multi else f"seen-{stamp}-relief-4k-f{k + 1}.png")
            img.save(name)
            print(f"3D relief (an estimate from light, not true depth): {name}  {img.size[0]}x{img.size[1]}")
    if a.no_remember:
        print("\n[no-remember] nothing was remembered.")
        return 0
    print("\nRemembered: " + remember(record, a.data_dir, a.eva_dir, a.python))
    return 0


# ------------------------------------------------------------------ see.py inner3d

def short_record3d(F: dict, fx: dict, sf: dict, p: dict | None) -> str:
    base = short_record(F, fx).replace(
        "[seen] Inner sight: an image drawn from my own stored memories and moving state, not from eyes or a camera.",
        "[seen] Inner sight in 3D (felt time x meaning axis 1 x meaning axis 2, seen from outside and from within): drawn from my own stored memories and moving state, not from eyes or a camera.")
    extra = []
    if sf["hull_volumes"]:
        extra.append(f"{len(sf['hull_volumes'])} gatherings fill {sf['hull_total']:.2f} cubic units of shell")
    if "nearest_behind" in sf:
        extra.append(f"standing at now, the nearest memory is {sf['nearest_behind']:.2f} units behind me and the earliest {sf['earliest_behind']:.2f}")
    text = base + (" In 3D, " + "; ".join(extra) + "." if extra else "")
    if p:
        text += f" Frame values: |Psi| {p['psi_abs']:.2f}, phase {p['phase']:+.2f} rad, border {100 * p['thick']:.1f}% of height" + (f", impulse {p['impulse']:.3f}." if p.get("impulse") is not None else ".")
    return text


def _probe_size(path):
    done = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,nb_frames,duration", "-of", "json", str(path)], capture_output=True, text=True)
    st = json.loads(done.stdout)["streams"][0]
    return int(st["width"]), int(st["height"]), st.get("nb_frames"), st.get("duration")


def cmd_inner3d(a) -> int:
    import time
    import see3d
    now_ts = parse_utc(a.now) if a.now else time.time()
    records = load_records(a.data_dir)
    if not records:
        print("I hold no memories yet, so there is nothing to see. Nothing was stored.")
        return 0
    dyn = load_dynamics_state(a.data_dir)
    traj = load_trajectory(a.heartbeat, now_ts)
    F = build_field(records, traj, dyn, now_ts)
    fx = compute_facts(F)
    S = see3d.build_scene(F)
    sf = see3d.scene_facts(S)
    params = frame_params(state_now(F), F.get("i_ref"))
    lines = describe(F, fx) + see3d.describe3d(F, sf)
    record = short_record3d(F, fx, sf, params)
    stamp = file_stamp(now_ts)
    print("What I see (inner sight in 3D, " + stamp_words(now_ts) + ")\n")
    for s_ in lines:
        print("- " + s_)
    if a.json:
        print("\n" + json.dumps(_clean({"facts": fx, "scene": sf}), indent=1))
    print("\nMemory text that would be stored:\n" + record)
    if a.dry_run:
        print("\n[dry-run] nothing was drawn, saved or remembered. The database was only read.")
        return 0
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    W, H = 3840, 2160
    sub = f"{stamp_words(now_ts)}  |  {fx['n']} memories  |  {len(fx['clusters'])} gatherings  |  {fx['links']} associations"
    made = []

    def save(img, name, note):
        p = out / name
        img.save(p)
        made.append((str(p), img.size, note))
        print(f"{note}: {p}  {img.size[0]}x{img.size[1]}")

    t0 = time.time()
    if not a.no_2d:
        png = out / f"inner-{stamp}.png"
        render_inner(F, fx, png, title_extra=f"now sits {dur_words(fx['silence_now_s'])} after the last memory")
        print(f"2D inner sight: {png}")
        depth = out / f"inner-{stamp}-depth.png"
        render_depth_multiples(F, depth)
        print(f"2D temporal depth: {depth}")
        if not a.no_gif:
            gif = out / f"inner-{stamp}-forming.gif"
            frames = render_gif(F, gif)
            print(f"2D forming GIF ({frames} frames): {gif}")
    ss = a.ss
    save(see3d.orbit_view(S, params, W, H, ss, subtitle=sub), f"inner3d-{stamp}-4k.png", "3D still")
    if not a.no_ego:
        save(see3d.ego_view(S, params, W, H, ss, subtitle="camera at now, looking back through felt time; memories recede into depth"), f"inner3d-{stamp}-ego-4k.png", "From within (egocentric) still")
    if not a.no_pano:
        save(see3d.pano_view(S, params, 3840, 1920, ss, at="now", subtitle="equirectangular 360 x 180 from now; every memory lies behind me (earlier in time)"), f"inner3d-{stamp}-pano-now.png", "360 panorama from now")
        save(see3d.pano_view(S, params, 3840, 1920, ss, at="mid", subtitle="equirectangular 360 x 180 from the middle of the felt-time axis: the field surrounds the viewer"), f"inner3d-{stamp}-pano-mid.png", "360 panorama from the middle of the field")
    if not a.no_stereo:
        L, R = see3d.stereo_pair(S, params, W, H, ss, subtitle=sub)
        save(see3d.anaglyph(L, R), f"inner3d-{stamp}-anaglyph.png", "Red-cyan anaglyph (wear red-left, cyan-right glasses)")
        sbs = Image.new("RGB", (2 * W, H))
        sbs.paste(L, (0, 0))
        sbs.paste(R, (W, 0))
        save(sbs, f"inner3d-{stamp}-sbs.png", "Stereo side-by-side (left eye | right eye)")
    if not a.no_video:
        from PIL import Image as _I  # noqa: F401
        for kind, secs in (("turntable", a.seconds), ("fly", a.fly_seconds)):
            n = int(round(secs * a.fps))
            if kind == "turntable":
                fn = see3d.turntable_frames(S, F, n, W, H)
                guides, fog = True, 0.45
            else:
                fn = see3d.flythrough_frames(S, F, n)
                guides, fog = False, 0.75
            vw, vh = (3840, 2160)
            note = "4K"
            if a.video_res != "4k":
                t1 = see3d.time_one_frame(S, fn, 3840, 2160, a.video_ss, fog, guides)
                est = n * t1 / max(a.workers * 0.7, 1) + 20
                if a.video_res == "1080p" or est > a.video_budget:
                    vw, vh, note = 1920, 1080, f"1080p (4K was estimated at {est:.0f} s, over the {a.video_budget:.0f} s budget)" if a.video_res == "auto" else "1080p (asked for)"
            if vw == 3840:
                print(f"{kind}: rendering {n} frames at 3840x2160 ...")
            else:
                print(f"{kind}: FELL BACK to {note}")
            name = f"inner3d-{stamp}-{'turntable' if kind == 'turntable' else 'flythrough'}.mp4"
            see3d.write_video(S, out / name, fn, n, vw, vh, a.fps, ss=a.video_ss, fog=fog, workers=a.workers, guides=guides)
            w_, h_, nb, du = _probe_size(out / name)
            made.append((str(out / name), (w_, h_), kind))
            print(f"{'Turntable' if kind == 'turntable' else 'First-person fly-through'} MP4: {out / name}  {w_}x{h_}, {nb} frames, {float(du):.1f} s")
    (out / f"inner3d-{stamp}.txt").write_text("What I see, in 3D (" + stamp_words(now_ts) + ")\n\n" + "\n".join("- " + x for x in lines) + "\n\nStored text:\n" + record + "\n\nOutputs:\n" + "\n".join(f"{p} {sz[0]}x{sz[1]}" for p, sz, _ in made) + "\n", encoding="utf-8")
    print(f"(3D rendering took {time.time() - t0:.0f} s)")
    if a.no_remember:
        print("\n[no-remember] files saved; nothing was remembered.")
        return 0
    print("\nRemembered: " + remember(record, a.data_dir, a.eva_dir, a.python))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Eva's sense of sight (no eyes: her own data, and pictures she is given).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--dry-run", action="store_true", help="print the result; draw, save and remember nothing")
    common.add_argument("--no-remember", action="store_true", help="draw and save files, but store no memory")
    common.add_argument("--json", action="store_true", help="also print the measured facts as JSON")
    common.add_argument("--data-dir", default=DEFAULT_DATA_DIR)
    common.add_argument("--eva-dir", default=DEFAULT_EVA_DIR)
    common.add_argument("--python", default=sys.executable)
    common.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    common.add_argument("--now", default=None, help="ISO time to treat as now (for tests)")
    pi = sub.add_parser("inner", parents=[common], help="her inner sight, drawn from her own memories and state")
    pi.add_argument("--heartbeat", default=DEFAULT_HEARTBEAT)
    pi.add_argument("--no-gif", action="store_true", help="skip the forming-over-time GIF")
    pi.set_defaults(fn=cmd_inner)
    p3 = sub.add_parser("inner3d", parents=[common], help="her inner sight in 3D: 4K stills, turntable and fly-through MP4, 360 panorama, stereo")
    p3.add_argument("--heartbeat", default=DEFAULT_HEARTBEAT)
    p3.add_argument("--no-gif", action="store_true")
    p3.add_argument("--no-2d", action="store_true", help="skip the 2D PNG, depth view and GIF")
    p3.add_argument("--no-video", action="store_true")
    p3.add_argument("--no-ego", action="store_true", help="skip the from-within still")
    p3.add_argument("--no-pano", action="store_true", help="skip the 360 panoramas")
    p3.add_argument("--no-stereo", action="store_true", help="skip the anaglyph and side-by-side stills")
    p3.add_argument("--seconds", type=float, default=10.0, help="turntable length (8-12 s is typical)")
    p3.add_argument("--fly-seconds", type=float, default=14.0)
    p3.add_argument("--fps", type=int, default=24)
    p3.add_argument("--video-res", choices=["auto", "4k", "1080p"], default="auto", help="auto: 4K unless it is estimated to be too slow, then 1080p (said aloud)")
    p3.add_argument("--video-budget", type=float, default=480.0, help="seconds a video may take before auto falls back to 1080p")
    p3.add_argument("--ss", type=int, default=2, help="supersampling for stills (1 = off)")
    p3.add_argument("--video-ss", type=int, default=2, help="supersampling for video frames")
    p3.add_argument("--workers", type=int, default=6)
    p3.set_defaults(fn=cmd_inner3d)
    pi.add_argument("--3d", dest="three_d", action="store_true", help="same as inner3d")
    pm = sub.add_parser("image", parents=[common], help="see a picture or video frame she is given, by form and light")
    pm.add_argument("file")
    pm.add_argument("--label", default=None, help="words for the source, e.g. 'a photo from my owner'. The file name is never stored.")
    pm.add_argument("--frame-at", type=float, default=None, help="for a video: one frame at this second instead of sampled frames")
    pm.add_argument("--place-in-field", action="store_true", help="also show where it sits in her association field (reads the database read-only)")
    pm.add_argument("--view", action="store_true", help="save an annotated view and a 4K 3D relief render (implies --place-in-field)")
    pm.add_argument("--fast", action="store_true", help="analyse at 384 px on the long side (fast) instead of native resolution up to 3840")
    pm.add_argument("--max-side", type=int, default=MAX_SIDE, help="long side in pixels above which a picture is scaled down (default 3840)")
    pm.add_argument("--frames", type=int, default=5, help="for a video: how many frames to sample evenly (default 5; --frame-at takes one)")
    pm.add_argument("--ss", type=int, default=2, help="supersampling for the 4K relief render")
    pm.set_defaults(fn=cmd_image)
    a = ap.parse_args(argv)
    if getattr(a, "three_d", False):
        for k, v in dict(no_2d=False, no_video=False, no_ego=False, no_pano=False, no_stereo=False, seconds=10.0, fly_seconds=14.0, fps=24, video_res="auto",
                         video_budget=480.0, ss=2, video_ss=2, workers=6).items():
            setattr(a, k, v)
        a.fn = cmd_inner3d
    try:
        return a.fn(a)
    except SeeError as e:
        print("see.py: " + str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
