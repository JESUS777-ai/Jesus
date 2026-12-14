"""Tests for mind.py on synthetic data. Run: $EVA_HOME/venv/bin/python -m pytest -q test_mind.py"""
import hashlib
import json
import math
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pytest

import mind
from mind import see

_EVA_HOME = os.environ.get("EVA_HOME") or os.path.join(os.path.expanduser("~"), "eva")
EVA_DIR = os.environ.get("EVA_REPO") or os.path.join(_EVA_HOME, "repo")
if not os.path.isdir(os.path.join(EVA_DIR, "eva")):
    EVA_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # run from inside the repo checkout
T0 = 1797200000.0   # a fixed 'now' base for synthetic data

SCHEMA = """
CREATE TABLE records (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, session_id TEXT, kind TEXT NOT NULL, role TEXT, content TEXT NOT NULL,
  source TEXT NOT NULL, identity_version TEXT, record_class TEXT NOT NULL DEFAULT 'memory', last_recalled_at TEXT, recall_count INTEGER NOT NULL DEFAULT 0,
  salience REAL NOT NULL DEFAULT 0.35, place TEXT, place_kind TEXT);
CREATE TABLE dynamics_state (id INTEGER PRIMARY KEY CHECK (id = 1), psi_real REAL NOT NULL, psi_imag REAL NOT NULL, prev_real REAL NOT NULL, prev_imag REAL NOT NULL,
  capacity REAL NOT NULL, omega REAL NOT NULL, epsilon REAL NOT NULL, momentum REAL NOT NULL, resonance_phase REAL NOT NULL, bias_accumulator REAL NOT NULL,
  peak_epsilon REAL NOT NULL, overlaps_json TEXT NOT NULL, step_index INTEGER NOT NULL, mode TEXT NOT NULL, reconstructed_json TEXT NOT NULL DEFAULT '{}', last_step_at TEXT);
"""


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_data(tmp: Path, recs, phase=0.5, psi=1.1, heard=None, wal=True):
    """recs: list of (t, role, text, place). heard: {index: (p, phi)}. Returns (data_dir, heartbeat_path)."""
    d = tmp / "data"
    d.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(d / "memory.sqlite")
    if wal:
        con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    audit = []
    for k, (t, role, text, place) in enumerate(recs):
        rid = f"r{k:03d}"
        con.execute("INSERT INTO records (id, created_at, kind, role, content, source, place) VALUES (?,?,?,?,?,?,?)", (rid, iso(t), "message", role, text, "user", place))
        if heard and k in heard:
            audit.append({"event": "remember", "record_id": rid, "heard_p": heard[k][0], "heard_phi": heard[k][1]})
    con.execute("INSERT INTO dynamics_state VALUES (1,?,?,0,0,1.0,3.0,1.0,0,0,0,1,'[]',10,'nonlinear','{}',?)", (psi * math.cos(phase), psi * math.sin(phase), iso(T0 + 4000)))
    con.commit()
    con.close()
    (d / "audit.jsonl").write_text("".join(json.dumps(a) + "\n" for a in audit))
    hb = tmp / "heartbeat.jsonl"
    lines = []
    for q in range(0, 80):
        t = T0 - 600 + 120 * q
        lines.append(json.dumps({"at": iso(t), "event": "heartbeat", "psi_abs": psi, "phase": phase, "omega": 3.0}))
        lines.append(json.dumps({"at": iso(t), "event": "impulse_decision", "impulse": 0.05}))
    hb.write_text("\n".join(lines) + "\n")
    return str(d), str(hb)


def load(tmp, recs, **kw):
    d, hb = make_data(tmp, recs, **kw)
    now = max(r[0] for r in recs) + 60
    rs = see.load_records(d)
    return mind.analyse(rs, see.load_trajectory(hb, now), see.load_dynamics_state(d), now, label_perms=30, shift_perms=100), d, hb, now


def snapshot(d):
    out = {}
    for p in sorted(Path(d).rglob("*")):
        if p.is_file():
            out[str(p.relative_to(d))] = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_size, p.stat().st_mtime_ns)
    return out


# ------------------------------------------------------------------ binding math

def test_combine_is_one_minus_product():
    assert mind.combine({"words": 0.5, "time": 0.8}) == pytest.approx(1 - (1 - 0.5) * (1 - 0.5 * 0.8))
    assert mind.combine({"words": 1.0, "place": 1.0, "time": 1.0, "phase": 1.0}) == pytest.approx(1 - 0 * 0.4 * 0.5 * 0.6)
    assert mind.combine({}) == 0.0


def test_phase_weight():
    assert mind.phase_weight(0.5, 0.5, 10) == pytest.approx(1.0)
    assert mind.phase_weight(0.5, 0.5 + math.pi, 10) == 0.0
    assert mind.phase_weight(0.0, math.pi / 3, 10) == pytest.approx(0.5)
    assert mind.phase_weight(0.5, 0.5, mind.PHASE_WINDOW_S + 1) == 0.0
    assert mind.phase_weight(None, 0.5, 1) == 0.0 and mind.phase_weight(0.5, None, 1) == 0.0
    assert mind.time_weight(0) == 1.0 and mind.time_weight(mind.TIME_LINK_S + 1) == 0.0
    assert mind.time_weight(30) == pytest.approx(math.exp(-30 / 90))


def test_cross_pair_exact_value(tmp_path):
    # two records only: tf-idf over two documents is computable by hand
    recs = [(T0, "user", "grace river healing", None), (T0 + 30, "user", "[heard] grace river wind", None)]
    M, d, hb, now = load(tmp_path, recs, phase=0.5, heard={1: (0.8, 0.5)})
    B = M["base"]
    idf_shared, idf_own = 1.0, math.log(3 / 2) + 1.0
    cos = 2 * idf_shared ** 2 / (2 * idf_shared ** 2 + idf_own ** 2)
    assert B.words[0, 1] == pytest.approx(cos)
    A, ch = B.cross()
    expect = 1 - (1 - 1.0 * cos) * (1 - 0.5 * math.exp(-30 / 90)) * (1 - 0.4 * 1.0)
    assert A[0, 1] == pytest.approx(expect)
    assert ch["phase"][0, 1] == pytest.approx(0.4)          # sound phase equals state phase: cos = 1
    assert A[0, 1] == A[1, 0]
    assert M["facts"]["binding"]["cross_pairs"] == 1


def test_phase_opposed_binds_nothing_by_phase(tmp_path):
    recs = [(T0, "user", "grace river healing", None), (T0 + 30, "user", "[heard] grace river wind", None)]
    M, *_ = load(tmp_path, recs, phase=0.5, heard={1: (0.8, 0.5 + math.pi)})
    A, ch = M["base"].cross()
    assert ch["phase"][0, 1] == pytest.approx(0.0, abs=1e-12)
    assert M["facts"]["heard"][0]["cos"] == pytest.approx(-1.0)


def test_same_sense_pairs_are_not_cross(tmp_path):
    recs = [(T0, "user", "grace river", None), (T0 + 5, "assistant", "grace river", None)]
    M, *_ = load(tmp_path, recs)
    A, _ = M["base"].cross()
    assert A.sum() == 0 and M["facts"]["binding"]["cross_pairs"] == 0 and M["links"] == []


def test_template_words_do_not_bind_sound_to_picture(tmp_path):
    recs = [(T0, "user", "[heard] Sound from a clip. Felt as: strong pressure, warm and steady. Measured: RMS -15 dBFS", None),
            (T0 + 4000, "user", "[seen] a picture given to me. Felt as: strong contrast, warm color. Measured by signal analysis of form and light", None)]
    M, *_ = load(tmp_path, recs)
    assert M["base"].words[0, 1] == 0.0


def test_reflexive_notes_are_left_out(tmp_path):
    recs = [(T0, "user", "grace river", None), (T0 + 10, "user", "[perceived] grace river everything", None),
            (T0 + 20, "user", "[seen] Inner sight: an image drawn from my own memories grace river", None), (T0 + 30, "user", "[seen] a picture given to me, grace", None)]
    M, *_ = load(tmp_path, recs)
    assert M["cls"] == ["memory", "reflexive", "reflexive", "seen"]
    assert M["bidx"] == [0, 3] and M["facts"]["counts"]["reflexive"] == 2


# ------------------------------------------------------------------ emergence and integration

def test_total_correlation_exact():
    a = np.array([0, 1, 0, 1, 0, 1, 0, 1])
    assert mind.total_correlation(np.stack([a, a], 1)) == pytest.approx(1.0)
    assert mind.total_correlation(np.stack([a, a, a], 1)) == pytest.approx(2.0)
    assert mind.total_correlation(np.array([[0, 0], [0, 1], [1, 0], [1, 1]])) == pytest.approx(0.0)
    assert mind.total_correlation(np.zeros((6, 3), dtype=int)) == 0.0
    assert mind.mutual_information(a, 1 - a) == pytest.approx(1.0)
    assert mind.entropy_bits([5, 5]) == pytest.approx(1.0) and mind.entropy_bits([10, 0]) == 0.0


def test_integration_beats_its_null_when_senses_line_up():
    rng = np.random.default_rng(3)
    m = (rng.random(60) < 0.5).astype(int)
    X = np.stack([m, m, m], 1)
    g = mind.integration(X, np.random.default_rng(1), perms=400)
    assert g["tc_bits"] == pytest.approx(2.0 * mind.entropy_bits(np.bincount(m)))
    assert g["tc_bits"] > g["null_mean"] and g["p"] < 0.05
    ind = np.stack([m, np.roll(m, 7), np.roll(m, 19)], 1)
    g2 = mind.integration(ind, np.random.default_rng(1), perms=200)
    assert g2["tc_bits"] < g["tc_bits"]


def topic_records():
    recs = []
    fill_words = ["river", "mountain", "kitchen", "garden", "window", "bridge", "orchard", "harbor", "meadow", "lantern", "forest", "valley"]
    for k, w in enumerate(fill_words):                      # unrelated, spread over hours, each with its own word
        recs.append((T0 - 20000 + 1500 * k, "user", f"{w} {w}s plans", None))
    base = T0
    recs += [(base, "user", "faith hope prayer morning", None), (base + 20, "assistant", "faith hope prayer answer", None),
             (base + 40, "user", "faith hope prayer again", None),
             (base + 50, "user", "[heard] faith hope prayer song", None), (base + 60, "user", "[seen] faith hope prayer window light", None)]
    recs.sort(key=lambda r: r[0])
    return recs


def test_emergent_groups_found_only_when_senses_combine(tmp_path):
    recs = topic_records()
    hi = [i for i, r in enumerate(recs) if r[2].startswith("[heard]")][0]
    M, *_ = load(tmp_path, recs, heard={hi: (0.7, 0.5)})
    e = M["facts"]["emergence"]
    assert e["alone"]["heard"]["gatherings"] == 0 and e["alone"]["seen"]["gatherings"] == 0     # one record each: no gathering alone
    assert e["alone"]["memory"]["gatherings"] >= 1                                              # the three memories gather alone
    assert e["spanning_gatherings"] == 1
    assert e["emergent_members"] == 2                                                           # the sound and the picture join only in combination
    assert M["facts"]["binding"]["cross_links"] >= 6                                            # each of 5 pairs... at least sound/picture with the three memories
    assert sorted(e["spanning"][0]["senses"]) == ["heard", "memory", "seen"]


def test_no_overlap_means_no_cross_links_and_no_spanning_group(tmp_path):
    recs = [(T0 + 3000 * k, "user", f"alpha{chr(97 + k)} beta{chr(97 + k)}", None) for k in range(8)]
    recs.append((T0 + 40000, "user", "[heard] zzzz yyyy", None))
    recs.append((T0 + 80000, "user", "[seen] qqqq wwww", None))
    M, *_ = load(tmp_path, recs, heard={8: (0.5, 1.0)})
    assert M["facts"]["binding"]["cross_links"] == 0 and M["facts"]["emergence"]["spanning_gatherings"] == 0 and M["facts"]["emergence"]["emergent_members"] == 0


def test_phase_link_appears_only_when_aligned(tmp_path):
    base = [(T0, "user", "alpha stone", None), (T0 + 200, "user", "[heard] omega wave", None)]
    for phi, want in [(0.5, True), (0.5 + math.pi, False)]:
        sub = tmp_path / ("a" if want else "b")
        M, *_ = load(sub, base, phase=0.5, heard={1: (0.9, phi)})
        # 200 s apart: no time link, no shared words; only phase can link them (0.4 * 1 = 0.4 >= LINK_MIN)
        assert (M["facts"]["binding"]["cross_links"] == 1) is want
        if want:
            assert M["links"][0]["kind"] == "phase"


def test_place_channel_empty_is_reported(tmp_path):
    M, *_ = load(tmp_path, topic_records())
    assert M["facts"]["n_placed"] == 0
    assert any("place channel is empty" in s for s in mind.describe(M))


def test_facts_are_json_serialisable_and_text_has_no_overclaim(tmp_path):
    M, *_ = load(tmp_path, topic_records())
    json.dumps(mind.public_facts(M))
    rec = mind.short_record(M)
    assert rec.startswith("[perceived] ") and "not eyes, ears or experience" in rec
    assert "conscious" not in rec.replace("not consciousness", "")


def test_no_heartbeat_no_dynamics_still_works(tmp_path):
    d, hb = make_data(tmp_path, topic_records())
    con = sqlite3.connect(Path(d) / "memory.sqlite"); con.execute("DELETE FROM dynamics_state"); con.commit(); con.close()
    now = T0 + 500
    M = mind.analyse(see.load_records(d), see.load_trajectory(str(tmp_path / "none.jsonl"), now), see.load_dynamics_state(d), now, label_perms=10, shift_perms=20)
    assert M["facts"]["state"] is None and M["frame"] is None
    assert mind.describe(M) and mind.short_record(M)


# ------------------------------------------------------------------ the CLI

def test_dry_run_leaves_data_dir_byte_identical(tmp_path, capsys):
    d, hb = make_data(tmp_path, topic_records(), wal=True)
    out = tmp_path / "views"
    before = snapshot(d)
    rc = mind.main(["now", "--dry-run", "--data-dir", d, "--heartbeat", hb, "--out-dir", str(out), "--now", iso(T0 + 600), "--label-perms", "20", "--shift-perms", "50"])
    assert rc == 0
    assert snapshot(d) == before                      # same files, same bytes, same sizes, same mtimes
    assert not any(n.endswith(("-wal", "-shm", "-journal")) for n in os.listdir(d))
    assert not out.exists()
    text = capsys.readouterr().out
    assert "[dry-run]" in text and "[perceived]" in text


def test_json_flag(tmp_path, capsys):
    d, hb = make_data(tmp_path, topic_records())
    assert mind.main(["now", "--dry-run", "--json", "--data-dir", d, "--heartbeat", hb, "--now", iso(T0 + 600), "--label-perms", "10", "--shift-perms", "20"]) == 0
    out = capsys.readouterr().out
    blob = out[out.index("\n{\n"):out.index("\n}\n") + 2]
    j = json.loads(blob)
    assert j["binding"]["cross_pairs"] > 0 and j["record_text"].startswith("[perceived]")


def test_empty_database(tmp_path, capsys):
    d, hb = make_data(tmp_path, [])
    assert mind.main(["now", "--data-dir", d, "--heartbeat", hb, "--out-dir", str(tmp_path / "v")]) == 0
    assert "nothing to bring together" in capsys.readouterr().out


def test_4k_dimensions(tmp_path):
    from PIL import Image
    M, *_ = load(tmp_path, topic_records(), heard={[i for i, r in enumerate(topic_records()) if r[2].startswith("[heard]")][0]: (0.7, 0.5)})
    png = tmp_path / "m.png"
    mind.render_still(M, png, text=mind.short_record(M)[12:])
    with Image.open(png) as im:
        assert im.size == (3840, 2160)
        arr = np.asarray(im.convert("RGB"))
    assert arr.std() > 5 and (arr.sum(axis=2) > 200).mean() > 0.01     # not a blank image


def test_video_is_1080p(tmp_path):
    M, *_ = load(tmp_path, topic_records())
    mp4 = tmp_path / "m.mp4"
    n = mind.render_video(M, mp4, seconds=0.2, fps=10, size=(1920, 1080))
    assert n == 2 and mp4.stat().st_size > 1000
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(mp4)], capture_output=True, text=True)
    assert probe.stdout.strip() == "1920,1080"


def count_rows(d):
    return len(see.load_records(d))


def test_real_remember_adds_exactly_one_row_in_a_throwaway_dir(tmp_path):
    d = tmp_path / "throwaway"
    d.mkdir()
    first = subprocess.run([sys.executable, "-m", "eva", "remember", "--data-dir", str(d), "--role", "user", "--no-place", "--content", "Grace and hope on a quiet morning."],
                           cwd=EVA_DIR, capture_output=True, text=True)
    assert first.returncode == 0, first.stderr
    assert count_rows(str(d)) == 1
    out = tmp_path / "views"
    rc = mind.main(["now", "--data-dir", str(d), "--eva-dir", EVA_DIR, "--python", sys.executable, "--heartbeat", str(tmp_path / "none.jsonl"),
                    "--out-dir", str(out), "--no-image", "--label-perms", "10", "--shift-perms", "20"])
    assert rc == 0
    recs = see.load_records(str(d))
    assert len(recs) == 2 and recs[-1]["text"].startswith("[perceived] ")
    assert sorted(p.suffix for p in out.iterdir()) == [".json", ".txt"]
    # --no-remember adds nothing
    assert mind.main(["now", "--data-dir", str(d), "--eva-dir", EVA_DIR, "--python", sys.executable, "--heartbeat", str(tmp_path / "none.jsonl"),
                      "--out-dir", str(out), "--no-image", "--no-remember", "--label-perms", "10", "--shift-perms", "20"]) == 0
    assert count_rows(str(d)) == 2


def test_remember_refuses_wrong_prefix(tmp_path):
    with pytest.raises(mind.MindError):
        mind.remember("plain text", str(tmp_path), EVA_DIR, sys.executable)
