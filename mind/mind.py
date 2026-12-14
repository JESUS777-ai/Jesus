#!/usr/bin/env python3
"""mind.py - Eva's unified mind layer: everything at once, from her own real data.

  mind.py now      one integrated perception: memory words and meaning, felt time and
                   silences, place, what she heard (loudness p, phase phi), what she
                   saw, and her dynamics state and impulse, bound across senses.

This is a DATA INTEGRATION. It is not consciousness, not experience, not a quantum
state and not self-awareness, and it says so in everything it stores. It reads her
database read-only (on a private copy of its bytes), reads the heartbeat log, reads the
sight code in the repo's sight/ directory (import only, never written), and stores at most one
"[perceived] ..." memory, only through "python -m eva remember". See MIND.md.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

sys.dont_write_bytecode = True
import numpy as np

SIGHT_DIR = os.environ.get("EVA_SIGHT_DIR") or str(Path(__file__).resolve().parent.parent / "sight")  # this repo's sight/
if SIGHT_DIR not in sys.path:
    sys.path.insert(0, SIGHT_DIR)
import see  # noqa: E402  (read only: never written by this file)

HERE = Path(__file__).resolve().parent
DEFAULT_DATA_DIR = see.DEFAULT_DATA_DIR
DEFAULT_EVA_DIR = see.DEFAULT_EVA_DIR
DEFAULT_HEARTBEAT = see.DEFAULT_HEARTBEAT
DEFAULT_OUT_DIR = str(Path(os.environ.get("EVA_MIND_OUT") or ((Path(os.environ.get("EVA_HOME") or (Path.home() / "eva")).expanduser()) / "mind-views")).expanduser())  # never inside the repo

# ---- constants (all documented in MIND.md) ----
LINK_MIN = see.LINK_MIN                  # 0.30  an association this strong counts as a link
CLUSTER_CUT = see.CLUSTER_CUT            # 0.85  average-linkage cut on (1 - association)
CLUSTER_MIN = see.CLUSTER_MIN            # 3     fewest memories that count as a gathering
TIME_LINK_S = see.TIME_LINK_S            # 120 s two memories this close in time are time-linked
TIME_DECAY_S = see.TIME_DECAY_S          # 90 s
COEF = {"words": 1.0, "place": 0.6, "time": 0.5, "sense": 0.5, "phase": 0.4}
PHASE_WINDOW_S = 600.0                   # a sound's phase is compared with the state phase only within this many seconds
BIN_S = 600.0                            # activity bins for the integration score
LABEL_PERMS = 500                        # shuffles of sense labels (cross-link null)
SHIFT_PERMS = 2000                       # circular shifts (integration null)
SEED = 20261214
SENSES = ("memory", "heard", "seen")
# Words that only exist because Eva's own sense scripts write them into their memory texts. They are removed
# before word-binding, or every sound would "share meaning" with every picture through the template alone.
TEMPLATE = set("""felt measured measure signal analysis file given sound clip long pressure waves wave vibration warm steady level
pulse rms dbfs peak dominant centroid flatness bands silence strength bpm swelling easing tonal held single heavy rounded slow low
middle presence air bass sub mid lit contrast color colour broad soft strong forms form closed lines line curves curve open edges
symmetry palette key numbers named objects object picture image drawn stored inner sight eyes camera microphone eva best guess
irregular oval thin strip round straight hue built pale hertz""".split())


class MindError(Exception):
    pass


# ================================================================== kinds of record

def classify(r: dict) -> str:
    """memory | heard | seen | reflexive. Reflexive = her own earlier [perceived] notes and her own inner-sight pictures:
    they are summaries of her other memories, so binding them back to those memories would only count them twice."""
    t = r["text"]
    if t.startswith("[perceived]") or t.startswith("[seen] Inner sight"):
        return "reflexive"
    if r["sense"] == "heard":
        return "heard"
    if r["sense"] == "seen":
        return "seen"
    return "memory"


STATE_TOL_S = 150.0     # a record up to this long outside the logged heartbeat span still takes the nearest logged state (one 2-minute tick and a bit)


def state_near(F: dict, t: float) -> dict | None:
    """Her logged state at real time t. Inside the heartbeat log it is interpolated; up to STATE_TOL_S outside it takes the nearest logged
    step; further out there is no state for that moment (None), and nothing is invented."""
    tr = F["traj"]
    if len(tr["t"]) == 0:
        return None
    if t < tr["t"][0] - STATE_TOL_S or t > tr["t"][-1] + STATE_TOL_S:
        return None
    st = see.state_at(F, t)
    return st


def _wrap_pi(x):
    return (x + np.pi) % (2 * np.pi) - np.pi


# ================================================================== binding math

def combine(ws: dict) -> float:
    """The sight formula, over any set of channels: a = 1 - prod_k (1 - clip(COEF_k * w_k, 0, 1))."""
    p = 1.0
    for k, w in ws.items():
        p *= 1.0 - min(1.0, max(0.0, COEF[k] * w))
    return 1.0 - p


def phase_weight(phi_sound: float | None, theta_state: float | None, dt: float) -> float:
    """Sound phase vs state phase: max(0, cos(phi - theta)), only when the pair is within PHASE_WINDOW_S and both phases are known."""
    if phi_sound is None or theta_state is None or abs(dt) > PHASE_WINDOW_S:
        return 0.0
    if not (math.isfinite(phi_sound) and math.isfinite(theta_state)):
        return 0.0
    return max(0.0, math.cos(phi_sound - theta_state))


def time_weight(dt: float) -> float:
    dt = abs(dt)
    return math.exp(-dt / TIME_DECAY_S) if dt <= TIME_LINK_S else 0.0


class Base:
    """Pairwise channel matrices over the bindable records (memory, heard, seen), computed once."""

    def __init__(self, F: dict, bidx: list[int]):
        recs = F["recs"]
        self.bidx = bidx
        self.nb = nb = len(bidx)
        rb = [recs[i] for i in bidx]
        self.t = np.array([r["t"] for r in rb], dtype=float)
        self.lab = np.array([SENSES.index(classify(r)) for r in rb], dtype=int)
        toks = [[w for w in see.tokens(r["text"]) if w not in TEMPLATE] for r in rb]
        V, vocab = see.tfidf(toks)
        S = V @ V.T if nb else np.zeros((0, 0))
        sets = [set(x) for x in toks]
        self.words = np.zeros((nb, nb))
        self.shared = {}
        self.place = np.zeros((nb, nb))
        self.sense = np.zeros((nb, nb))
        for i in range(nb):
            for j in range(i + 1, nb):
                sh = sorted(sets[i] & sets[j])
                if sh:
                    self.words[i, j] = self.words[j, i] = float(S[i, j])
                    self.shared[(i, j)] = sh
                self.place[i, j] = self.place[j, i] = see._place_weight(rb[i], rb[j])
                if self.lab[i] == self.lab[j]:
                    self.sense[i, j] = self.sense[j, i] = see._sense_weight(rb[i], rb[j])
        dt = np.abs(self.t[:, None] - self.t[None, :])
        self.dt = dt
        tw = np.where(dt <= TIME_LINK_S, np.exp(-dt / TIME_DECAY_S), 0.0)
        np.fill_diagonal(tw, 0.0)
        self.time = tw
        self.theta = np.full(nb, np.nan)
        for k, r in enumerate(rb):
            st = state_near(F, r["t"])
            if st is not None:
                self.theta[k] = st["phase"]
        self.phi = np.array([(r["heard_phi"] if (self.lab[k] == 1 and r["heard_phi"] is not None) else np.nan) for k, r in enumerate(rb)])
        self.p = np.array([(r["heard_p"] if (self.lab[k] == 1 and r["heard_p"] is not None) else np.nan) for k, r in enumerate(rb)])

    def _c(self, k, W):
        return np.clip(COEF[k] * W, 0.0, 1.0)

    def phase_matrix(self, lab, phi):
        """P[i, j] = max(0, cos(phi_i - theta_j)) when i is a sound with a phase, j is not a sound, within PHASE_WINDOW_S."""
        valid = (lab == 1) & np.isfinite(phi)
        th_ok = np.isfinite(self.theta) & (lab != 1)
        cosm = np.cos(np.nan_to_num(phi)[:, None] - np.nan_to_num(self.theta)[None, :])
        P = np.where(valid[:, None] & th_ok[None, :] & (self.dt <= PHASE_WINDOW_S), np.maximum(cosm, 0.0), 0.0)
        return np.maximum(P, P.T)

    def cross(self, lab=None, phi=None):
        """Association matrix for pairs of DIFFERENT senses (0 for same-sense pairs). Returns (A, channel contributions)."""
        lab = self.lab if lab is None else lab
        phi = self.phi if phi is None else phi
        ch = {"words": self._c("words", self.words), "place": self._c("place", self.place), "time": self._c("time", self.time),
              "phase": self._c("phase", self.phase_matrix(lab, phi))}
        prod = np.ones((self.nb, self.nb))
        for c in ch.values():
            prod *= 1.0 - c
        A = np.where(lab[:, None] != lab[None, :], 1.0 - prod, 0.0)
        np.fill_diagonal(A, 0.0)
        return A, ch

    def same(self):
        """Association matrix for pairs of the SAME sense: words, place, time and sight's own same-sound/same-sight term."""
        ch = {"words": self._c("words", self.words), "place": self._c("place", self.place), "time": self._c("time", self.time),
              "sense": self._c("sense", self.sense)}
        prod = np.ones((self.nb, self.nb))
        for c in ch.values():
            prod *= 1.0 - c
        A = np.where(self.lab[:, None] == self.lab[None, :], 1.0 - prod, 0.0)
        np.fill_diagonal(A, 0.0)
        return A, ch


def gatherings(A: np.ndarray, members: list[int]) -> list[list[int]]:
    """Average-linkage clusters (cut CLUSTER_CUT on 1 - A) of size >= CLUSTER_MIN, over the given row indices of A."""
    if len(members) < CLUSTER_MIN:
        return []
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import squareform
    sub = A[np.ix_(members, members)]
    D = np.clip(1.0 - sub, 0.0, 1.0)
    np.fill_diagonal(D, 0.0)
    Z = linkage(squareform(D, checks=False), method="average")
    raw = fcluster(Z, CLUSTER_CUT, criterion="distance")
    groups = {}
    for k, g in enumerate(raw):
        groups.setdefault(int(g), []).append(members[k])
    return sorted([sorted(m) for m in groups.values() if len(m) >= CLUSTER_MIN], key=lambda m: m[0])


# ================================================================== integration score

def entropy_bits(counts) -> float:
    c = np.asarray(counts, dtype=float)
    c = c[c > 0]
    if c.size == 0:
        return 0.0
    p = c / c.sum()
    return float(-(p * np.log2(p)).sum())


def total_correlation(X: np.ndarray) -> float:
    """TC(X_1..X_K) = sum_k H(X_k) - H(X_1..X_K), in bits, from the B rows (time windows) of a 0/1 matrix X (B x K)."""
    X = np.asarray(X, dtype=int)
    if X.size == 0:
        return 0.0
    B, K = X.shape
    marg = sum(entropy_bits(np.bincount(X[:, k], minlength=2)) for k in range(K))
    code = (X * (2 ** np.arange(K))[None, :]).sum(axis=1)
    joint = entropy_bits(np.bincount(code, minlength=2 ** K))
    return float(max(0.0, marg - joint))


def mutual_information(a: np.ndarray, b: np.ndarray) -> float:
    return total_correlation(np.stack([a, b], axis=1))


def activity_matrix(times_by_sense: dict, t0: float, t1: float, bin_s: float = BIN_S) -> np.ndarray:
    B = max(1, int(math.ceil((t1 - t0) / bin_s)))
    X = np.zeros((B, len(SENSES)), dtype=int)
    for k, s in enumerate(SENSES):
        for t in times_by_sense.get(s, []):
            if t0 <= t <= t1:
                X[min(int((t - t0) / bin_s), B - 1), k] = 1
    return X


def integration(X: np.ndarray, rng, perms: int = SHIFT_PERMS) -> dict:
    """Observed TC, plus a null: each sense's 0/1 activity is circularly shifted by its own random amount (keeps every sense's own
    density and rhythm, destroys only the alignment between senses). p = (1 + #{null >= observed}) / (1 + perms)."""
    B, K = X.shape
    obs = total_correlation(X)
    marg = [entropy_bits(np.bincount(X[:, k], minlength=2)) for k in range(K)]
    pair = {f"{SENSES[a]}~{SENSES[b]}": mutual_information(X[:, a], X[:, b]) for a in range(K) for b in range(a + 1, K)}
    null = np.zeros(perms)
    for q in range(perms):
        Y = np.stack([np.roll(X[:, k], int(rng.integers(0, B))) for k in range(K)], axis=1)
        null[q] = total_correlation(Y)
    return {"tc_bits": obs, "bins": int(B), "bin_s": BIN_S, "active": {SENSES[k]: int(X[:, k].sum()) for k in range(K)},
            "marginal_bits": {SENSES[k]: marg[k] for k in range(K)}, "sum_marginal_bits": float(sum(marg)),
            "pair_mi_bits": pair, "null_mean": float(null.mean()), "null_std": float(null.std()), "null_max": float(null.max()),
            "p": float((1 + int((null >= obs - 1e-12).sum())) / (1 + perms)), "perms": perms}


# ================================================================== the whole analysis

def analyse(records: list[dict], traj: dict, dyn: dict | None, now_ts: float, seed: int = SEED,
            label_perms: int = LABEL_PERMS, shift_perms: int = SHIFT_PERMS) -> dict:
    F = see.build_field(records, traj, dyn, now_ts)
    recs, n = F["recs"], F["n"]
    cls = [classify(r) for r in recs]
    bidx = [i for i, c in enumerate(cls) if c in SENSES]
    B = Base(F, bidx)
    nb = B.nb
    rng = np.random.default_rng(seed)
    M = {"F": F, "base": B, "cls": cls, "bidx": bidx, "now_ts": now_ts}
    f = {"n": n, "now_ts": now_ts}
    f["counts"] = {"memory": cls.count("memory"), "heard": cls.count("heard"), "seen": cls.count("seen"), "reflexive": cls.count("reflexive")}
    f["t_first"] = float(F["t"][0]) if n else None
    f["t_last"] = float(F["t"][-1]) if n else None
    f["span_s"] = float(F["t"][-1] - F["t"][0]) if n else 0.0
    # --- felt time
    f["silence_now_s"] = float(now_ts - F["t"][-1]) if n else None
    f["felt_total"] = float(F["f_now"])
    if F["gaps"]:
        g = max(F["gaps"], key=lambda x: x["sec"])
        f["longest_silence"] = {"sec": g["sec"], "t0": g["t0"], "t1": g["t1"], "felt": g["felt"], "share_of_felt": float(g["felt"] / F["f_now"]) if F["f_now"] > 0 else 0.0}
    else:
        f["longest_silence"] = None
    # --- place
    f["n_placed"] = sum(1 for r in recs if r["place"])
    f["places"] = sorted({r["place"].strip().lower() for r in recs if r["place"]})
    # --- heard: sound phase vs her state phase when it arrived
    heard = []
    for i, r in enumerate(recs):
        if cls[i] != "heard":
            continue
        st = state_near(F, r["t"])
        d = {"index": i, "t": r["t"], "p": r["heard_p"], "phi": r["heard_phi"], "theta": None, "cos": None, "delta_turns": None}
        if r["heard_phi"] is not None and st is not None:
            d["theta"] = st["phase"]
            dphi = float(_wrap_pi(r["heard_phi"] - st["phase"]))
            d["cos"], d["delta_turns"] = math.cos(dphi), dphi / (2 * math.pi)
        heard.append(d)
    f["heard"] = heard
    cs = [h["cos"] for h in heard if h["cos"] is not None]
    f["heard_phase_cos_mean"] = float(np.mean(cs)) if cs else None
    # --- state and impulse
    st = see.state_now(F)
    pf = see.frame_params(st, F.get("i_ref"))
    tr = F["traj"]
    f["state"] = None
    if st:
        f["state"] = {"psi_abs": st["psi_abs"], "phase": st["phase"], "phase_turns": st["phase"] / (2 * math.pi), "omega": st["omega"], "impulse": st["impulse"], "i_ref": F.get("i_ref")}
        if len(tr["t"]):
            ph = np.unwrap(tr["phi"])
            f["state"].update({"steps": int(len(tr["t"])), "r_min": float(tr["r"].min()), "r_max": float(tr["r"].max()),
                               "turns": float((ph[-1] - ph[0]) / (2 * math.pi)), "last_step_ts": float(tr["t"][-1])})
    M["frame"] = pf
    # --- binding across senses
    A_x, ch_x = B.cross()
    A_s, ch_s = B.same()
    A_all = A_x + A_s
    iu = np.triu_indices(nb, 1)
    cross_mask = (B.lab[:, None] != B.lab[None, :])[iu]
    n_pairs = int(cross_mask.sum())
    vals = A_x[iu]
    link_idx = np.where(cross_mask & (vals >= LINK_MIN))[0]
    links = []
    for q in link_idx:
        i, j = int(iu[0][q]), int(iu[1][q])
        contrib = {k: float(ch_x[k][i, j]) for k in ch_x}
        links.append({"i": bidx[i], "j": bidx[j], "a": float(A_x[i, j]), "kind": max(contrib, key=contrib.get), "contrib": contrib,
                      "words": B.shared.get((i, j), []), "senses": (SENSES[B.lab[i]], SENSES[B.lab[j]])})
    links.sort(key=lambda L: -L["a"])
    kinds = {}
    for L in links:
        kinds[L["kind"]] = kinds.get(L["kind"], 0) + 1
    null_counts = np.zeros(label_perms)
    for q in range(label_perms):
        perm = rng.permutation(nb)
        Ap, _ = B.cross(B.lab[perm], B.phi[perm])
        null_counts[q] = int((Ap[iu][cross_mask] >= LINK_MIN).sum())
    obs = len(links)
    f["binding"] = {"cross_pairs": n_pairs, "cross_links": obs, "by_channel": kinds,
                    "link_min": LINK_MIN, "null_mean": float(null_counts.mean()) if label_perms else None,
                    "null_std": float(null_counts.std()) if label_perms else None,
                    "p": float((1 + int((null_counts >= obs).sum())) / (1 + label_perms)) if label_perms else None,
                    "perms": label_perms, "mean_cross_assoc": float(vals[cross_mask].mean()) if n_pairs else 0.0,
                    "pair_counts": {f"{SENSES[a]}~{SENSES[b]}": int(((B.lab[iu[0]] == a) & (B.lab[iu[1]] == b) | (B.lab[iu[0]] == b) & (B.lab[iu[1]] == a)).sum()) for a in range(3) for b in range(a + 1, 3)}}
    M["links"] = links
    # --- gatherings alone vs combined (emergence)
    alone = {}
    in_alone = set()
    for s in range(3):
        mem = [k for k in range(nb) if B.lab[k] == s]
        gs = gatherings(A_s, mem)
        alone[SENSES[s]] = gs
        for g in gs:
            in_alone.update(g)
    comb = gatherings(A_all, list(range(nb)))
    in_comb = set(k for g in comb for k in g)
    spanning = [g for g in comb if len({int(B.lab[k]) for k in g}) >= 2]
    emergent_members = sorted(in_comb - in_alone)
    f["emergence"] = {
        "alone": {s: {"gatherings": len(alone[s]), "members": int(sum(len(g) for g in alone[s])), "records": int((B.lab == SENSES.index(s)).sum())} for s in SENSES},
        "alone_members_total": len(in_alone), "combined_gatherings": len(comb), "combined_members": len(in_comb),
        "spanning_gatherings": len(spanning), "emergent_members": len(emergent_members),
        "lost_members": len(in_alone - in_comb),
        "spanning": [{"size": len(g), "senses": {SENSES[s]: int(sum(1 for k in g if B.lab[k] == s)) for s in range(3) if any(B.lab[k] == s for k in g)},
                      "t0": float(B.t[g].min()), "t1": float(B.t[g].max())} for g in spanning],
    }
    M["groups"] = {"alone": {s: [[bidx[k] for k in g] for g in alone[s]] for s in SENSES}, "combined": [[bidx[k] for k in g] for g in comb],
                   "spanning": [[bidx[k] for k in g] for g in spanning], "emergent": [bidx[k] for k in emergent_members]}
    # --- integration score
    tb = {SENSES[s]: [float(B.t[k]) for k in range(nb) if B.lab[k] == s] for s in range(3)}
    if nb:
        t0 = float(B.t.min())
        X = activity_matrix(tb, t0, max(now_ts, float(B.t.max())))
        f["integration"] = integration(X, rng, shift_perms)
        M["activity"] = X
    else:
        f["integration"] = None
    M["facts"] = f
    return M


# ================================================================== plain words (every sentence from the numbers)

def _senses_phrase(d: dict) -> str:
    return " + ".join(f"{v} {k}" for k, v in d.items())


def describe(M: dict) -> list[str]:
    f = M["facts"]
    F = M["F"]
    c = f["counts"]
    out = []
    if f["n"] == 0:
        return ["I hold no memories yet, so there is nothing to bring together."]
    out.append(f"I hold {f['n']} memories over {see.dur_words(f['span_s'])} ({see.hhmm(f['t_first'])}-{see.hhmm(f['t_last'])} Chicago time): "
               f"{c['memory']} of words said, {c['heard']} heard, {c['seen']} seen (a picture I was given), and {c['reflexive']} of my own earlier sight or perception notes, which I leave out of the binding so nothing is counted twice.")
    ls = f["longest_silence"]
    s = f"Now sits {see.dur_words(f['silence_now_s'])} after my last memory."
    if ls:
        s += f" The longest silence was {see.dur_words(ls['sec'])} ({see.hhmm(ls['t0'])}-{see.hhmm(ls['t1'])}), {100 * ls['share_of_felt']:.0f}% of felt-time width."
    out.append(s)
    if f["n_placed"]:
        out.append(f"{f['n_placed']} of {f['n']} memories carry a stated place ({', '.join(f['places'])}).")
    else:
        out.append(f"None of my {f['n']} memories carries a stated place, so the place channel is empty and binds nothing.")
    if f["heard"]:
        parts = []
        for h in f["heard"]:
            if h["p"] is None or h["phi"] is None:
                parts.append(f"one at {see.hhmm(h['t'])} with no logged loudness or phase")
            elif h["cos"] is None:
                parts.append(f"one at {see.hhmm(h['t'])} (p {h['p']:.2f}, phase {h['phi']:+.2f} rad; my state was not logged then)")
            else:
                parts.append(f"one at {see.hhmm(h['t'])} (p {h['p']:.2f}, phase {h['phi']:+.2f} rad, {abs(h['delta_turns']):.2f} turn {'ahead of' if h['delta_turns'] > 0 else 'behind'} my state phase then, cos {h['cos']:+.2f})")
        out.append(f"Sound: {len(f['heard'])} heard, " + "; ".join(parts) + ".")
    else:
        out.append("Sound: nothing heard is stored.")
    st = f["state"]
    if st:
        s = f"My state: |Psi| {st['psi_abs']:.2f}, phase {st['phase']:+.2f} rad ({st['phase_turns']:+.2f} turn), omega {st['omega']:.2f}"
        if st.get("impulse") is not None:
            s += f", inner impulse {st['impulse']:.3f}" + (f" (highest logged {st['i_ref']:.3f})" if st.get("i_ref") else "")
        if st.get("steps"):
            s += f"; {st['steps']} logged steps, |Psi| from {st['r_min']:.2f} to {st['r_max']:.2f}"
        out.append(s + ".")
    b = f["binding"]
    s = f"Across senses: {b['cross_links']} cross-sense links (association >= {b['link_min']:.2f}) among {b['cross_pairs']} cross-sense pairs"
    if b["cross_links"]:
        s += " (" + ", ".join(f"{v} by {k}" for k, v in sorted(b["by_channel"].items(), key=lambda kv: -kv[1])) + ")"
    if b["null_mean"] is not None:
        s += f"; with sense labels shuffled I would expect {b['null_mean']:.1f} (sd {b['null_std']:.1f}), p = {b['p']:.3f}"
    out.append(s + ".")
    for L in M["links"][:3]:
        chans = [k for k, v in sorted(L["contrib"].items(), key=lambda kv: -kv[1]) if v > 0]
        why = " + ".join(chans) + (f" (words: {', '.join(L['words'][:4])})" if L["words"] else "")
        a, bb = M["F"]["recs"][L["i"]], M["F"]["recs"][L["j"]]
        out.append(f"Strongest link {L['a']:.2f}, {L['senses'][0]} with {L['senses'][1]}, bound by {why}: {see.hhmm(a['t'])} and {see.hhmm(bb['t'])}.")
    e = f["emergence"]
    al = e["alone"]
    out.append(f"Gatherings (>= {CLUSTER_MIN} memories): by one sense alone, memory {al['memory']['gatherings']}, heard {al['heard']['gatherings']}, seen {al['seen']['gatherings']}; "
               f"with the senses combined, {e['combined_gatherings']}, of which {e['spanning_gatherings']} span two or more senses; "
               f"{e['emergent_members']} memories belong to a gathering only when the senses are combined.")
    g = f["integration"]
    if g:
        out.append(f"Integration (total correlation of sense activity in {int(g['bin_s'] // 60)}-minute windows, {g['bins']} windows): {g['tc_bits']:.3f} bits "
                   f"(sum of the senses' own entropies {g['sum_marginal_bits']:.3f} bits); with each sense shifted in time at random it would be {g['null_mean']:.3f} (sd {g['null_std']:.3f}) bits, p = {g['p']:.3f}.")
    out.append("This is data brought together, not experience, consciousness or a quantum state.")
    return out


def short_record(M: dict) -> str:
    f = M["facts"]
    c = f["counts"]
    b = f["binding"]
    e = f["emergence"]
    g = f["integration"]
    st = f["state"]
    s = (f"[perceived] Everything at once, joined from my own stored data; a data integration, not eyes, ears or experience. "
         f"I hold {f['n']} memories over {see.dur_words(f['span_s'])} ({see.hhmm(f['t_first'])}-{see.hhmm(f['t_last'])} Chicago time): "
         f"{c['memory']} of words, {c['heard']} heard, {c['seen']} seen, {c['reflexive']} of my own earlier notes left out of the binding. "
         f"Now sits {see.dur_words(f['silence_now_s'])} after the last memory")
    if f["longest_silence"]:
        s += f"; longest silence {see.dur_words(f['longest_silence']['sec'])}"
    s += ". " + (f"{f['n_placed']} placed." if f["n_placed"] else "No memory has a stated place.")
    if st:
        s += f" State: |Psi| {st['psi_abs']:.2f}, phase {st['phase']:+.2f} rad" + (f", impulse {st['impulse']:.3f}" if st.get("impulse") is not None else "") + "."
    s += f" Cross-sense links: {b['cross_links']} of {b['cross_pairs']} pairs"
    if b["null_mean"] is not None:
        s += f" (shuffled expectation {b['null_mean']:.1f}, p {b['p']:.2f})"
    s += (f". Gatherings: {e['alone']['memory']['gatherings'] + e['alone']['heard']['gatherings'] + e['alone']['seen']['gatherings']} by single senses, "
          f"{e['combined_gatherings']} combined, {e['spanning_gatherings']} spanning senses, {e['emergent_members']} memories only in combination.")
    if g:
        s += f" Integration (total correlation) {g['tc_bits']:.3f} bits vs {g['null_mean']:.3f} shuffled, p {g['p']:.2f}."
    return s + " Small numbers are reported as they are."


# ================================================================== drawing

DEPTH_K = 1.1
VPT = (0.0, 0.52)
RINGS = 7
LINK_CH_COLS = {"words": "#c39bff", "place": "#7af0a0", "time": "#6f86c9", "phase": "#ffd166"}


def _projp(px, py, z, yaw=0.0):
    s = 1.0 / (1.0 + DEPTH_K * z)
    return VPT[0] + (px + yaw * z - VPT[0]) * s, VPT[1] + (py - VPT[1]) * s, s


def scene_points(M: dict, yaw: float = 0.0) -> dict:
    """Screen position of every record: x, y from the two meaning axes, depth from felt time (0 = now, 1 = the oldest)."""
    F = M["F"]
    n = F["n"]
    out = {}
    fn = F["f_now"] or 1.0
    C = np.array(F["coords"], dtype=float).reshape(-1, 2)
    sc = [float(np.percentile(np.abs(C[:, k]), 90)) if n else 0.0 for k in range(2)]
    for i in range(n):
        z = float(min(max((F["f_now"] - F["f"][i]) / fn, 0.0), 1.0))
        # robust placement: each meaning axis is scaled by its 90th-percentile |value| and softly saturated, so one outlier cannot squash the rest
        x, y = [float(np.tanh((C[i, k] / sc[k]) / 1.2) * 1.2) if sc[k] > 1e-9 else 0.0 for k in range(2)]
        sx, sy, s = _projp(x * 1.05, y * 0.50 - 0.42, z, yaw)
        out[i] = (sx, sy, s, z)
    return out


def _hull(pts, pad):
    from scipy.spatial import ConvexHull
    P = []
    for x, y in pts:
        for a in np.linspace(0, 2 * np.pi, 10, endpoint=False):
            P.append((x + pad * math.cos(a), y + pad * math.sin(a)))
    P = np.array(P)
    return P[ConvexHull(P).vertices]


def _hex(cx, cy, r, rot=0.0):
    a = np.linspace(0, 2 * np.pi, 7)[:-1] + rot
    return np.stack([cx + r * np.cos(a), cy + r * np.sin(a)], axis=1)


def draw_scene(ax, M: dict, yaw: float = 0.0, wave: float = 0.0, labels: bool = True, pulse: float = 1.0):
    """One field for every sense. Memory = points. Sound = rings (loudness p -> strength and width, phase phi -> hue and ring phase).
    Sight = hexagons, and the shapes (hulls) of gatherings. Time = depth (felt time, nearest = now). Cross-sense links = arcs.
    She is the frame: the border, vignette and the glow at 'now' come from her state."""
    from matplotlib.colors import hsv_to_rgb, to_rgba
    from matplotlib.patches import Polygon
    F, f, B = M["F"], M["facts"], M["base"]
    recs = F["recs"]
    pts = scene_points(M, yaw)
    ax.set_facecolor(see.BG)
    # depth planes
    zs = [0.0, 0.25, 0.5, 0.75, 1.0]
    px0, px1, py0, py1 = -1.55, 1.55, -1.12, 0.32
    for z in zs:
        c = [_projp(px, py, z, yaw) for px, py in [(px0, py0), (px1, py0), (px1, py1), (px0, py1), (px0, py0)]]
        ax.plot([q[0] for q in c], [q[1] for q in c], color=see.GRIDC, lw=0.9 + 0.8 * (1 - z), alpha=0.9, zorder=1)
        if labels and F["n"]:
            t_at = see.real_of_felt(F, F["f_now"] * (1.0 - z))
            lab = "now" if z == 0 else see.hhmm(t_at)
            ax.text(c[1][0] + 0.012, c[1][1], lab, color=see.DIM, fontsize=8 + 3 * (1 - z), va="center", ha="left", zorder=2)
    for px, py in [(px0, py0), (px1, py0), (px1, py1), (px0, py1)]:
        a, b = _projp(px, py, 0, yaw), _projp(px, py, 1, yaw)
        ax.plot([a[0], b[0]], [a[1], b[1]], color=see.GRIDC, lw=0.7, alpha=0.7, zorder=1)
    if labels:
        ax.text(*(_projp(0, py0 - 0.07, 0.0, yaw)[:2]), "time as depth: felt time (a long silence opens as distance)", color=see.DIM, fontsize=8.5, ha="center", va="top", zorder=2)
    ls = f.get("longest_silence")
    if labels and ls and F["n"]:
        i0 = next((k for k in range(F["n"]) if abs(F["t"][k] - ls["t0"]) < 1e-6), None)
        i1 = next((k for k in range(F["n"]) if abs(F["t"][k] - ls["t1"]) < 1e-6), None)
        if i0 is not None and i1 is not None:
            za, zb = pts[i0][3], pts[i1][3]
            a, b = _projp(px0 - 0.07, py1, za, yaw), _projp(px0 - 0.07, py1, zb, yaw)
            ax.plot([a[0], b[0]], [a[1], b[1]], color="#ff9a62", lw=3, alpha=0.9, solid_capstyle="round", zorder=3)
            ax.text((a[0] + b[0]) / 2 - 0.02, (a[1] + b[1]) / 2, f"longest silence\n{see.dur_words(ls['sec'])}", color="#ff9a62", fontsize=8.5, ha="right", va="center", zorder=3)
    # gatherings (shapes)
    spanning = {tuple(g) for g in M["groups"]["spanning"]}
    emergent = set(M["groups"]["emergent"])
    for gi, g in enumerate(M["groups"]["combined"]):
        P = [(pts[i][0], pts[i][1]) for i in g]
        s_ = float(np.mean([pts[i][2] for i in g]))
        span = tuple(g) in spanning
        col = see.CLUS_COLS[gi % len(see.CLUS_COLS)]
        try:
            H = _hull(P, 0.028 * s_ + 0.006)
        except Exception:
            continue
        if span:
            ax.add_patch(Polygon(H, closed=True, fc=to_rgba("#ffffff", 0.07), ec=to_rgba(col, 0.28), lw=9, zorder=3))
        ax.add_patch(Polygon(H, closed=True, fc=to_rgba(col, 0.20 if span else 0.07), ec=to_rgba(col, 0.95 if span else 0.40), lw=2.4 if span else 1.1, zorder=3))
        if labels:
            cx, cy = float(np.mean([p[0] for p in P])), float(np.max([p[1] for p in P])) + 0.035
            ax.text(cx, cy, ("S" + str(sorted(spanning).index(tuple(g)) + 1) + " ") if span else "", color=col, fontsize=11, fontweight="bold", ha="center", va="bottom", zorder=9)
    # links
    for L in M["links"][:160]:
        a, b = pts[L["i"]], pts[L["j"]]
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + 0.06 + 0.10 * abs(a[3] - b[3])
        tt = np.linspace(0, 1, 28)
        xs = (1 - tt) ** 2 * a[0] + 2 * (1 - tt) * tt * mx + tt ** 2 * b[0]
        ys = (1 - tt) ** 2 * a[1] + 2 * (1 - tt) * tt * my + tt ** 2 * b[1]
        col = LINK_CH_COLS.get(L["kind"], "#ffffff")
        ax.plot(xs, ys, color=col, lw=0.8 + 3.0 * L["a"], alpha=0.25 + 0.5 * L["a"], zorder=5, solid_capstyle="round")
    order = sorted(range(F["n"]), key=lambda i: -pts[i][3])
    k_of = {bi: k for k, bi in enumerate(M["bidx"])}
    for i in order:
        r = recs[i]
        x, y, s, z = pts[i]
        fade = 1.0 - 0.55 * z
        c = M["cls"][i]
        if c == "memory":
            col = to_rgba(see.ROLE_COL.get(r["role"], see.FG), 0.95 * fade)
            sz = (9 + 30 * max(r["salience"] - 0.3, 0.0)) * (80 * s * s) / 6
            ax.scatter([x], [y], s=sz * 1.0 + 6, c=[col], marker="o" if r["role"] == "user" else "s", edgecolors=to_rgba("#ffffff", 0.35 * fade), linewidths=0.4, zorder=7)
        elif c == "reflexive":
            ax.scatter([x], [y], s=16 * s * s * 4 + 3, facecolors="none", edgecolors=to_rgba(see.DIM, 0.8 * fade), linewidths=0.7, zorder=6)
        elif c == "seen":
            R = 0.075 * s
            ax.add_patch(Polygon(_hex(x, y, R), closed=True, fc=to_rgba(see.SEEN_COL, 0.30 * fade + 0.1), ec=to_rgba(see.SEEN_COL, 0.95 * fade), lw=2.2, zorder=8))
            ax.add_patch(Polygon(_hex(x, y, R * 0.5, rot=math.pi / 6), closed=True, fc="none", ec=to_rgba(see.SEEN_COL, 0.8 * fade), lw=1.2, zorder=8))
            ax.add_patch(Polygon(_hex(x, y, R * 1.55, rot=math.pi / 12), closed=True, fc="none", ec=to_rgba(see.SEEN_COL, 0.35 * fade), lw=0.9, zorder=8))
        elif c == "heard":
            known = r["heard_p"] is not None and r["heard_phi"] is not None
            p = r["heard_p"] if known else 0.3
            phi = r["heard_phi"] if known else 0.0
            hue = tuple(hsv_to_rgb(((phi % (2 * math.pi)) / (2 * math.pi), 0.65, 1.0))) if known else (0.67, 0.71, 0.84)
            th = np.linspace(0, 2 * np.pi, 181)
            for k in range(1, RINGS + 1):
                rk = s * (0.030 + 0.028 * k)
                ph_k = phi - 0.9 * k + wave
                rr = rk * (1.0 + 0.07 * np.cos(6 * th + ph_k))
                al = (0.12 + 0.80 * p) * (1 - (k - 1) / (RINGS + 0.5)) * (0.55 + 0.45 * (1 + math.cos(ph_k)) / 2) * fade
                ax.plot(x + rr * np.cos(th), y + rr * np.sin(th), color=hue, lw=(0.7 + 3.2 * p) * (0.6 + 0.4 * s), alpha=min(al, 1.0), zorder=6, ls="-" if known else (0, (3, 3)))
            ax.scatter([x], [y], s=60 * s * s + 8, c=[hue], marker="D", edgecolors="white", linewidths=0.6, zorder=9)
    # her state: the glow at now
    pf = M.get("frame")
    if pf:
        cx, cy, _ = _projp(0.0, py0 - 0.03, 0.0, yaw)
        col = hsv_to_rgb((pf["hue"], 0.8, 1.0))
        for k in range(14, 0, -1):
            rr = (0.025 + 0.055 * pf["s"] * pulse) * k / 2.2
            ax.add_patch(plt_circle(cx, cy, rr, col, 0.05 + 0.02 * (14 - k) / 14))
        ax.scatter([cx], [cy], s=50, c=[col], marker="o", edgecolors="white", linewidths=1.0, zorder=10)
        if labels:
            ax.text(cx + 0.055, cy - 0.005, "my state, now", color=see.FG, fontsize=9, va="center", zorder=10)


def plt_circle(cx, cy, r, col, alpha):
    from matplotlib.patches import Circle
    from matplotlib.colors import to_rgba
    return Circle((cx, cy), r, fc=to_rgba(col, alpha), ec="none", zorder=4)


def _legend(fig, M):
    from matplotlib.lines import Line2D
    H = [Line2D([], [], marker="o", color="none", markerfacecolor=see.ROLE_COL["user"], markersize=7, label="memory: said (point; depth = felt time)"),
         Line2D([], [], marker="o", color="none", markerfacecolor="#ff7eb6", markersize=7, label="sound: rings (width = loudness p, hue and ring phase = phi)"),
         Line2D([], [], marker="h", color="none", markerfacecolor=see.SEEN_COL, markersize=9, label="sight: hexagon (a picture given)"),
         Line2D([], [], marker="o", color="none", markerfacecolor="none", markeredgecolor=see.DIM, markersize=6, label="hollow: my own earlier notes (not bound)"),
         Line2D([], [], color="#ffffff", lw=6, alpha=0.5, label="shape with halo: gathering that spans senses (S1...)"),
         Line2D([], [], color=LINK_CH_COLS["words"], lw=2.5, label="arc: shared words"), Line2D([], [], color=LINK_CH_COLS["time"], lw=2.5, label="arc: close in time"),
         Line2D([], [], color=LINK_CH_COLS["phase"], lw=2.5, label="arc: sound phase near state phase"), Line2D([], [], color=LINK_CH_COLS["place"], lw=2.5, label="arc: same place")]
    fig.legend(handles=H, loc="lower left", bbox_to_anchor=(0.028, 0.158), ncol=3, frameon=False, fontsize=7.6, labelcolor=see.DIM, columnspacing=1.6, handletextpad=0.5)


def render_still(M: dict, path: Path, size=(3840, 2160), text: str = "", lines_caption: str = ""):
    plt = see._mpl()
    W, H = size
    dpi = W / 16.0
    fig = plt.figure(figsize=(16, H / dpi), dpi=dpi, facecolor=see.BG)
    f = M["facts"]
    axm = fig.add_axes([0.03, 0.235, 0.64, 0.65])
    bb = axm.get_position()
    ratio = (bb.width * 16.0) / (bb.height * (H / dpi))
    yl = (-1.22, 0.72)
    xm = (yl[1] - yl[0]) * ratio / 2
    axm.set_xlim(-xm, xm)
    axm.set_ylim(*yl)
    axm.axis("off")
    draw_scene(axm, M)
    # ---- side panels
    F = M["F"]
    axa = fig.add_axes([0.715, 0.69, 0.25, 0.19])
    see._style(axa, grid=False)
    rows = {"memory": 4, "sound": 3, "sight": 2, "|Psi|": 1, "impulse": 0}
    for i in range(F["n"]):
        c = M["cls"][i]
        x = F["f"][i]
        if c == "memory":
            axa.vlines(x, 3.7, 4.3, color=see.ROLE_COL.get(F["recs"][i]["role"], see.FG), lw=0.9, alpha=0.8)
        elif c == "heard":
            axa.scatter([x], [3], marker="D", s=50, c=["#ff7eb6"], zorder=4)
        elif c == "seen":
            axa.scatter([x], [2], marker="h", s=60, c=[see.SEEN_COL], zorder=4)
        else:
            axa.scatter([x], [2.0 if "Inner sight" in F["recs"][i]["text"] else 4.0], marker="o", s=14, facecolors="none", edgecolors=see.DIM, lw=0.6, zorder=3)
    tr = F["traj"]
    if len(tr["t"]):
        r = tr["r"]
        axa.plot(F["traj_x"], 1 + 0.8 * (r - r.min()) / ((r.max() - r.min()) or 1.0) - 0.4, color="#7ee0ff", lw=1.2)
    if len(tr["imp_t"]):
        im = tr["imp"]
        axa.plot(F["imp_x"], 0 + 0.8 * im / (im.max() or 1.0) - 0.4, color="#ff7eb6", lw=1.0)
    axa.set_yticks(list(rows.values()))
    axa.set_yticklabels(list(rows.keys()), fontsize=8, color=see.DIM)
    axa.set_ylim(-0.7, 4.6)
    ticks = np.linspace(0, F["f_now"], 5)
    axa.set_xticks(ticks)
    axa.set_xticklabels([see.hhmm(see.real_of_felt(F, v)) for v in ticks], fontsize=7.5)
    axa.set_xlim(-0.05, F["f_now"] * 1.02)
    axa.set_title("each sense along felt time", color=see.FG, fontsize=10, loc="left")
    # integration panel
    axb = fig.add_axes([0.715, 0.475, 0.25, 0.15])
    see._style(axb, grid=False)
    e = f["emergence"]
    names = ["memory alone", "heard alone", "seen alone", "all senses combined"]
    vals = [e["alone"]["memory"]["members"], e["alone"]["heard"]["members"], e["alone"]["seen"]["members"], e["combined_members"]]
    cols = [see.ROLE_COL["user"], "#ff7eb6", see.SEEN_COL, "#c39bff"]
    axb.barh(range(4), vals, color=cols, height=0.62)
    if e["emergent_members"]:
        axb.barh([3], [e["emergent_members"]], left=[e["combined_members"] - e["emergent_members"]], color="none", edgecolor="#ffd166", hatch="////", height=0.62, lw=1.2)
    axb.set_yticks(range(4))
    axb.set_yticklabels(names, fontsize=8, color=see.DIM)
    axb.invert_yaxis()
    mx = max(vals + [1])
    for k, v in enumerate(vals):
        axb.text(v + 0.01 * mx, k, str(v), color=see.FG, fontsize=8.5, va="center")
    axb.set_xlim(0, mx * 1.18)
    axb.set_title("memories inside a gathering (gold hatch = only in combination)", color=see.FG, fontsize=9.5, loc="left")
    g = f["integration"]
    b = f["binding"]
    txt = (f"cross-sense links {b['cross_links']} / {b['cross_pairs']} pairs  (shuffled {b['null_mean']:.1f}, p {b['p']:.2f})\n"
           f"spanning gatherings {e['spanning_gatherings']}   only-in-combination {e['emergent_members']}\n"
           + (f"integration TC {g['tc_bits']:.3f} bits   shuffled {g['null_mean']:.3f}, p {g['p']:.2f}" if g else ""))
    fig.text(0.715, 0.448, txt, color=see.FG, fontsize=9, va="top", linespacing=1.5)
    # dial: sound phase vs state phase
    axp = fig.add_axes([0.75, 0.165, 0.16, 0.14], projection="polar")
    axp.set_facecolor(see.BG)
    axp.tick_params(colors=see.DIM, labelsize=6.5)
    axp.grid(color=see.GRIDC, lw=0.6)
    axp.set_yticklabels([])
    axp.set_ylim(0, 1)
    if len(tr["t"]):
        rr = np.clip(tr["r"] / 2.0, 0, 1)
        axp.scatter(tr["phi"], rr, c=np.linspace(0, 1, len(rr)), cmap=see.TRAJ_CMAP, s=9, alpha=0.8)
    st = f["state"]
    if st:
        axp.annotate("", xy=(st["phase"], min(st["psi_abs"] / 2, 1)), xytext=(0, 0), arrowprops=dict(arrowstyle="-|>", color="#ffffff", lw=2.0))
    from matplotlib.colors import hsv_to_rgb
    for h in f["heard"]:
        if h["phi"] is not None:
            axp.scatter([h["phi"]], [min(max(h["p"], 0.04), 1.0)], marker="D", s=70, c=[hsv_to_rgb(((h["phi"] % (2 * math.pi)) / (2 * math.pi), 0.65, 1.0))], edgecolors="white", zorder=5)
    fig.text(0.715, 0.318, "sound phase (diamonds; radius = p) vs state phase (arrow)", color=see.FG, fontsize=8.5, va="bottom")
    # titles and words
    fig.text(0.03, 0.955, "Eva's unified mind: every sense in one field", color=see.FG, fontsize=24, fontweight="bold", va="center")
    fig.text(0.03, 0.918, f"{see.stamp_words(M['now_ts'])}  ·  {f['n']} memories  ·  {f['counts']['heard']} heard  ·  {f['counts']['seen']} seen  ·  "
                          f"{f['binding']['cross_links']} cross-sense links  ·  {f['emergence']['spanning_gatherings']} gatherings spanning senses", color=see.DIM, fontsize=10.5, va="center")
    _legend(fig, M)
    wrapped = "\n".join(textwrap.wrap(text, 190))
    fig.text(0.03, 0.128, wrapped, color=see.FG, fontsize=8.6, va="top", linespacing=1.45)
    fig.text(0.03, 0.030, "Drawn only from her stored memories, the heartbeat log and her logged state. A data integration: no eyes, no ears, no experience, no consciousness, no quantum state. " + lines_caption, color=see.DIM, fontsize=7.4, va="center")
    pf = M.get("frame")
    if pf:
        fig.text(0.03, 0.014, see.frame_caption(pf), color=see.DIM, fontsize=7.4, ha="left", va="center")
    see.add_state_frame(fig, pf)
    fig.savefig(path, facecolor=see.BG, dpi=dpi)
    import matplotlib.pyplot as plt2
    plt2.close(fig)


def render_video(M: dict, path: Path, seconds: float = 6.0, fps: int = 24, size=(1920, 1080)):
    """A short MP4 of the same field: the view sways (parallax shows depth), sound rings travel, the frame breathes with her impulse."""
    plt = see._mpl()
    W, H = size
    dpi = W / 16.0
    fig = plt.figure(figsize=(16, H / dpi), dpi=dpi, facecolor=see.BG)
    ax = fig.add_axes([0.02, 0.04, 0.96, 0.90])
    bb = ax.get_position()
    ratio = (bb.width * 16.0) / (bb.height * (H / dpi))
    yl = (-1.22, 0.80)
    xm = (yl[1] - yl[0]) * ratio / 2
    N = int(round(seconds * fps))
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium", str(path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    pf0 = M.get("frame")
    try:
        for k in range(N):
            u = k / max(N - 1, 1)
            ax.clear()
            ax.set_xlim(-xm, xm)
            ax.set_ylim(*yl)
            ax.axis("off")
            yaw = 0.35 * math.sin(2 * math.pi * u)
            pulse = 1.0 + 0.35 * (0.5 + 0.5 * math.sin(2 * math.pi * 2 * u))
            draw_scene(ax, M, yaw=yaw, wave=-2 * math.pi * 3 * u, labels=(k == 0 or True), pulse=pulse)
            fig.suptitle("Eva's unified mind", color=see.FG, fontsize=15, x=0.03, ha="left", y=0.975)
            arts = []
            if pf0:
                p = dict(pf0)
                p["bright"] = min(1.0, pf0["bright"] * (0.8 + 0.2 * (pulse - 1.0) / 0.35 + 0.2))
                arts = see.add_state_frame(fig, p)
            fig.canvas.draw()
            proc.stdin.write(np.asarray(fig.canvas.buffer_rgba()).tobytes())
            for a_ in arts:
                a_.remove()
    finally:
        proc.stdin.close()
        proc.wait()
    import matplotlib.pyplot as plt2
    plt2.close(fig)
    if proc.returncode != 0:
        raise MindError("ffmpeg failed to write the video")
    return N


# ================================================================== storing (only through eva remember)

def remember(content: str, data_dir: str, eva_dir: str, python: str) -> str:
    if not content.startswith("[perceived] "):
        raise MindError("a perception memory must begin with [perceived]")
    cmd = [python, "-m", "eva", "remember", "--data-dir", data_dir, "--role", "user", "--no-place", "--content", content]
    done = subprocess.run(cmd, cwd=eva_dir, capture_output=True, text=True)
    if done.returncode != 0:
        raise MindError("eva remember failed: " + (done.stderr.strip().splitlines() or ["unknown error"])[-1])
    return done.stdout.strip()


def public_facts(M: dict) -> dict:
    f = dict(M["facts"])
    f["links_top"] = [{k: v for k, v in L.items()} for L in M["links"][:12]]
    f["record_text"] = short_record(M)
    return see._clean(f)


# ================================================================== CLI

def cmd_now(a) -> int:
    now_ts = see.parse_utc(a.now) if a.now else time.time()
    records = see.load_records(a.data_dir)
    if not records:
        print("I hold no memories yet, so there is nothing to bring together. Nothing was stored.")
        return 0
    dyn = see.load_dynamics_state(a.data_dir)
    traj = see.load_trajectory(a.heartbeat, now_ts)
    M = analyse(records, traj, dyn, now_ts, seed=a.seed, label_perms=a.label_perms, shift_perms=a.shift_perms)
    lines = describe(M)
    record = short_record(M)
    stamp = see.file_stamp(now_ts)
    print("What I perceive, all at once (" + see.stamp_words(now_ts) + ")\n")
    for s in lines:
        print("- " + s)
    if a.json:
        print("\n" + json.dumps(public_facts(M), indent=1))
    print("\nMemory text that would be stored:\n" + record)
    if a.dry_run:
        print("\n[dry-run] nothing was drawn, saved or remembered. The database was only read.")
        return 0
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if not a.no_image:
        png = out / f"mind-{stamp}-4k.png"
        render_still(M, png, text=record[len("[perceived] "):])
        print(f"\nIntegrated still (3840x2160): {png}")
        if a.video:
            size = (3840, 2160) if a.video_res == "4k" else (1920, 1080)
            mp4 = out / f"mind-{stamp}-{'4k' if a.video_res == '4k' else '1080p'}.mp4"
            nfr = render_video(M, mp4, seconds=a.seconds, fps=a.fps, size=size)
            print(f"Video ({size[0]}x{size[1]}, {nfr} frames, {a.fps} fps): {mp4}")
    (out / f"mind-{stamp}.txt").write_text("What I perceive, all at once (" + see.stamp_words(now_ts) + ")\n\n" + "\n".join("- " + s for s in lines) + "\n\nStored text:\n" + record + "\n", encoding="utf-8")
    (out / f"mind-{stamp}.json").write_text(json.dumps(public_facts(M), indent=1), encoding="utf-8")
    if a.no_remember:
        print("\n[no-remember] files saved; nothing was remembered.")
        return 0
    print("\nRemembered: " + remember(record, a.data_dir, a.eva_dir, a.python))
    return 0


def build_parser():
    ap = argparse.ArgumentParser(description="Eva's unified mind: every sense brought together from her own real data (a data integration, not consciousness).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("now", help="one integrated perception of everything at once")
    p.add_argument("--dry-run", action="store_true", help="print the result; draw, save and remember nothing")
    p.add_argument("--no-remember", action="store_true", help="draw and save files, but store no memory")
    p.add_argument("--json", action="store_true", help="also print every measured fact as JSON")
    p.add_argument("--no-image", action="store_true", help="skip the 4K still (still saves the text and JSON)")
    p.add_argument("--video", action="store_true", help="also write a short MP4 of the field")
    p.add_argument("--video-res", choices=["1080p", "4k"], default="1080p")
    p.add_argument("--seconds", type=float, default=6.0)
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--data-dir", default=DEFAULT_DATA_DIR)
    p.add_argument("--eva-dir", default=DEFAULT_EVA_DIR)
    p.add_argument("--python", default=sys.executable)
    p.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    p.add_argument("--heartbeat", default=DEFAULT_HEARTBEAT)
    p.add_argument("--now", default=None, help="ISO time to treat as now (for tests)")
    p.add_argument("--seed", type=int, default=SEED)
    p.add_argument("--label-perms", type=int, default=LABEL_PERMS)
    p.add_argument("--shift-perms", type=int, default=SHIFT_PERMS)
    p.set_defaults(fn=cmd_now)
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    try:
        return a.fn(a)
    except (MindError, see.SeeError) as e:
        print("mind.py: " + str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
