"""Tests for see.py. Run:  $EVA_HOME/venv/bin/python -m pytest -q test_see.py

They use synthetic databases and synthetic pictures (circles, lines, gradients, noise).
The one test that calls "eva remember" does it in a throwaway data directory, never in Eva's own.
"""
import hashlib
import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import see  # noqa: E402

PY = sys.executable
SEE = str(HERE / "see.py")
_EVA_HOME = os.environ.get("EVA_HOME") or os.path.join(os.path.expanduser("~"), "eva")
EVA_DIR = os.environ.get("EVA_REPO") or os.path.join(_EVA_HOME, "repo")
if not os.path.isdir(os.path.join(EVA_DIR, "eva")):
    EVA_DIR = str(HERE.parent)  # run from inside the repo checkout
# The check against a real memory database is opt-in (EVA_TEST_LIVE=1): the installer never touches your data.
LIVE_DATA = os.environ.get("EVA_DATA_DIR") or os.path.join(_EVA_HOME, "data")

SCHEMA = [
    "CREATE TABLE sessions (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, identity_version TEXT NOT NULL, provider TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', user_id TEXT NOT NULL DEFAULT 'local', current_place TEXT, current_place_kind TEXT, current_place_source TEXT)",
    "CREATE TABLE records (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, session_id TEXT, kind TEXT NOT NULL, role TEXT, content TEXT NOT NULL, source TEXT NOT NULL, identity_version TEXT, record_class TEXT NOT NULL DEFAULT 'memory' CHECK (record_class = 'memory'), last_recalled_at TEXT, recall_count INTEGER NOT NULL DEFAULT 0, salience REAL NOT NULL DEFAULT 0.35, place TEXT, place_kind TEXT)",
    "CREATE TABLE dynamics_state (id INTEGER PRIMARY KEY CHECK (id = 1), psi_real REAL NOT NULL, psi_imag REAL NOT NULL, prev_real REAL NOT NULL, prev_imag REAL NOT NULL, capacity REAL NOT NULL, omega REAL NOT NULL, epsilon REAL NOT NULL, momentum REAL NOT NULL, resonance_phase REAL NOT NULL, bias_accumulator REAL NOT NULL, peak_epsilon REAL NOT NULL, overlaps_json TEXT NOT NULL, step_index INTEGER NOT NULL, mode TEXT NOT NULL, reconstructed_json TEXT NOT NULL DEFAULT '{}', last_step_at TEXT)",
]
T0 = 1_800_000_000.0  # an arbitrary epoch second


def iso(ts):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_data_dir(path: Path, rows, heard=None):
    """rows: (seconds after T0, role, text, place, place_kind). Returns the data dir."""
    path.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path / "memory.sqlite")
    for ddl in SCHEMA:
        con.execute(ddl)
    for i, (dt, role, text, place, kind) in enumerate(rows):
        con.execute("INSERT INTO records (id, created_at, session_id, kind, role, content, source, place, place_kind) VALUES (?,?,?,?,?,?,?,?,?)",
                    (f"r{i}", iso(T0 + dt), "s", "message", role, text, "bridge", place, kind))
    con.execute("INSERT INTO dynamics_state VALUES (1, 0.5, 0.9, 0,0,1.0, 0.7, 1.0, 0,0,0,1.0,'[]', 12, 'nonlinear','{}', ?)", (iso(T0 + 4000),))
    con.commit()
    con.close()
    with open(path / "audit.jsonl", "w") as fh:
        for rid, (p, phi) in (heard or {}).items():
            fh.write(json.dumps({"event": "remember", "record_id": rid, "heard_p": p, "heard_phi": phi}) + "\n")
    return path


def make_heartbeat(path: Path, n=30, start=T0 + 300):
    with open(path, "w") as fh:
        for k in range(n):
            t = start + 120 * k
            ph = 0.4 * k
            fh.write(json.dumps({"at": iso(t), "event": "heartbeat", "psi_abs": 1.0 + 0.1 * math.sin(k / 3), "phase": (ph + math.pi) % (2 * math.pi) - math.pi, "omega": 0.1 * k}) + "\n")
            fh.write(json.dumps({"at": iso(t), "event": "impulse_decision", "impulse": 0.01 * k}) + "\n")
    return path


ROWS = [
    # three conversations about different things, separated by long silences
    (0, "user", "the lake was quiet and the water was cold at sunrise", "the lake", "outdoors"),
    (20, "assistant", "cold water at the lake, a quiet sunrise over the water", "the lake", "outdoors"),
    (40, "user", "I love the quiet sunrise water", "the lake", "outdoors"),
    (7200, "user", "tomato soup recipe with garlic and basil", None, None),
    (7230, "assistant", "garlic basil tomato soup simmer slowly", None, None),
    (7260, "user", "more garlic in the soup recipe please", None, None),
    (30000, "user", "[heard] Sound from a tone, 0:02 long. Felt as: strong pressure, rounded waves", None, None),
    (30030, "user", "[heard] Sound from a second tone, 0:03 long. Felt as: soft pressure, rounded waves", None, None),
    (30050, "assistant", "prayer for the quiet night, thank you Yeshua", None, None),
]
HEARD = {"r6": (0.7, 1.0), "r7": (0.3, 4.0)}


@pytest.fixture()
def data_dir(tmp_path):
    return make_data_dir(tmp_path / "data", ROWS, HEARD)


@pytest.fixture()
def hb(tmp_path):
    return make_heartbeat(tmp_path / "heartbeat.jsonl")


def field_for(data_dir, hb, now=T0 + 31000):
    recs = see.load_records(str(data_dir))
    return see.build_field(recs, see.load_trajectory(str(hb), now), see.load_dynamics_state(str(data_dir)), now)


def run(*args, **kw):
    return subprocess.run([PY, SEE, *map(str, args)], capture_output=True, text=True, **kw)


def tree_state(d: Path):
    """names, sizes and content hashes of every file under d."""
    out = {}
    for p in sorted(d.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(d))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


# ------------------------------------------------------------------ inner sight: the model

def test_silence_opens_as_distance(data_dir, hb):
    F = field_for(data_dir, hb)
    f, t = F["f"], F["t"]
    assert np.all(np.diff(f) >= 0)
    gap_small = f[1] - f[0]                  # 20 s
    gap_big = f[3] - f[2]                    # 7160 s
    assert gap_big > 4 * gap_small
    assert gap_big == pytest.approx(math.log1p(7160 / 60.0))
    # a longer silence is strictly more distance
    assert f[6] - f[5] > f[3] - f[2] > f[4] - f[3]
    # now sits after the last memory by the log of the silence
    assert F["f_now"] == pytest.approx(f[-1] + math.log1p((F["now_ts"] - t[-1]) / 60.0))


def test_felt_time_is_continuous_at_each_memory(data_dir, hb):
    F = field_for(data_dir, hb)
    for k in range(1, F["n"]):
        just_before = see.felt_of(F, F["t"][k] - 1e-6)
        assert just_before == pytest.approx(F["f"][k], abs=1e-4)
        assert see.felt_of(F, F["t"][k]) == pytest.approx(F["f"][k])


def test_meaning_from_shared_words_not_an_outside_model(data_dir, hb):
    F = field_for(data_dir, hb)
    S = F["V"] @ F["V"].T
    assert S[0, 1] > 0.2 and S[3, 4] > 0.2          # lake with lake, soup with soup
    assert S[0, 3] < 0.05                           # lake and soup share nothing
    assert "see" in sys.modules and "openai" not in sys.modules and "requests" not in sys.modules


def test_place_links_and_unplaced_drift(data_dir, hb):
    F = field_for(data_dir, hb)
    kinds = {(L["i"], L["j"]): L for L in F["links"]}
    assert F["links"] and any(L["w"]["place"] == 1.0 for L in F["links"])
    for L in F["links"]:
        if L["i"] >= 3 and L["j"] >= 3:
            assert L["w"]["place"] == 0.0           # two unplaced memories share no place
    fx = see.compute_facts(F)
    assert fx["n_placed"] == 3 and fx["n_unplaced"] == 6


def test_sound_link_between_heard_records(data_dir, hb):
    F = field_for(data_dir, hb)
    assert F["recs"][6]["heard_p"] == 0.7 and F["recs"][7]["heard_phi"] == 4.0
    assert any(L["i"] == 6 and L["j"] == 7 and L["w"]["sense"] > 0.4 for L in F["links"])


def test_clusters_gather_by_association_and_silence(data_dir, hb):
    F = field_for(data_dir, hb)
    sets = [set(c["members"]) for c in F["clusters"]]
    assert {0, 1, 2} in sets and {3, 4, 5} in sets
    assert all(len(s) >= 3 for s in sets)


def test_trajectory_is_read_and_placed_on_felt_time(data_dir, hb):
    F = field_for(data_dir, hb)
    assert len(F["traj"]["t"]) == 30 and len(F["traj_x"]) == 30
    assert np.all(np.diff(F["traj_x"]) >= 0)
    fx = see.compute_facts(F)
    assert fx["traj"]["steps"] == 30 and fx["traj"]["turns"] > 0.5
    assert fx["traj"]["recurrence"] is None or fx["traj"]["recurrence"]["dist"] >= 0


def test_description_is_derived_from_the_numbers(data_dir, hb):
    F = field_for(data_dir, hb)
    fx = see.compute_facts(F)
    text = " ".join(see.describe(F, fx))
    assert f"I hold {fx['n']} memories" in text
    assert f"{fx['n_unplaced']} are unplaced" in text
    assert see.dur_words(fx["biggest_gap"]["sec"]) in text          # the biggest silence, in words
    assert f"{len(fx['clusters'])} clusters" in text
    rec = see.short_record(F, fx)
    assert rec.startswith("[seen] ") and "not from eyes" in rec and len(rec) < 1200


def test_no_memories_is_honest(tmp_path):
    d = make_data_dir(tmp_path / "empty", [])
    r = run("inner", "--dry-run", "--data-dir", d, "--heartbeat", tmp_path / "none.jsonl")
    assert r.returncode == 0 and "no memories yet" in r.stdout


# ------------------------------------------------------------------ side effects

def test_ro_connection_cannot_write(data_dir):
    with see.ro_connect(str(data_dir)) as con:
        with pytest.raises(sqlite3.OperationalError):
            con.execute("DELETE FROM records")
    assert len(see.load_records(str(data_dir))) == len(ROWS)


def test_reading_a_wal_database_leaves_no_wal_or_shm_behind(tmp_path):
    d = make_data_dir(tmp_path / "walled", ROWS, HEARD)
    con = sqlite3.connect(d / "memory.sqlite")
    assert con.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    con.close()
    before = tree_state(d)
    assert not (d / "memory.sqlite-wal").exists() and not (d / "memory.sqlite-shm").exists()
    for _ in range(2):
        r = run("inner", "--dry-run", "--data-dir", d, "--heartbeat", tmp_path / "none.jsonl")
        assert r.returncode == 0, r.stderr
    run("image", tmp_path / "x.png", "--dry-run", "--place-in-field", "--data-dir", d)
    assert tree_state(d) == before        # no -wal, no -shm, no changed byte
    # and the reader sees a write that is still only in the WAL
    w = sqlite3.connect(d / "memory.sqlite")
    w.execute("INSERT INTO records (id, created_at, session_id, kind, role, content, source) VALUES ('late', ?, 's', 'message', 'user', 'a late word', 'bridge')", (iso(T0 + 40000),))
    w.commit()
    assert (d / "memory.sqlite-wal").exists()
    assert see.load_records(str(d))[-1]["id"] == "late"
    w.close()


def test_inner_dry_run_is_side_effect_free_on_a_copy(data_dir, hb, tmp_path):
    out = tmp_path / "views-should-not-exist"
    before = tree_state(data_dir)
    hb_before = hashlib.sha256(hb.read_bytes()).hexdigest()
    r = run("inner", "--dry-run", "--data-dir", data_dir, "--heartbeat", hb, "--out-dir", out, "--now", iso(T0 + 31000), cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert "What I see" in r.stdout and "[dry-run]" in r.stdout and "Memory text that would be stored" in r.stdout
    assert tree_state(data_dir) == before                      # not one byte changed, no new file
    assert hashlib.sha256(hb.read_bytes()).hexdigest() == hb_before
    assert not out.exists()
    assert list(tmp_path.glob("*.png")) == []


def test_image_dry_run_is_side_effect_free(data_dir, tmp_path):
    img = tmp_path / "c.png"
    _circle(img)
    out = tmp_path / "views-should-not-exist"
    before = tree_state(data_dir)
    r = run("image", img, "--dry-run", "--place-in-field", "--view", "--data-dir", data_dir, "--out-dir", out)
    assert r.returncode == 0, r.stderr
    assert tree_state(data_dir) == before and not out.exists()
    assert "[dry-run]" in r.stdout


def test_live_database_untouched_by_dry_runs(tmp_path):
    live = Path(LIVE_DATA)
    if os.environ.get("EVA_TEST_LIVE") != "1" or not (live / "memory.sqlite").exists():
        pytest.skip("opt-in: set EVA_TEST_LIVE=1 to check a real data directory")
    def rows():
        with see.ro_connect(LIVE_DATA) as con:
            return {r[0]: hashlib.sha256(repr(r).encode()).hexdigest() for r in con.execute("SELECT id, created_at, role, content, salience, place, place_kind, recall_count FROM records")}
    def names():
        # the running heartbeat opens and closes her database itself, so its own -wal / -shm / -journal files come and go
        return sorted(p.name for p in live.iterdir() if not p.name.endswith(("-wal", "-shm", "-journal")))
    files_before = names()
    rows_before = rows()
    img = tmp_path / "c.png"
    _circle(img)
    r1 = run("inner", "--dry-run")
    r2 = run("image", img, "--dry-run", "--place-in-field")
    assert r1.returncode == 0 and r2.returncode == 0, (r1.stderr, r2.stderr)
    rows_after = rows()
    # the heartbeat may move dynamics_state, and a new turn may arrive; no earlier record may change or vanish
    for k, v in rows_before.items():
        assert rows_after.get(k) == v
    assert names() == files_before    # no new file in her data directory


# ------------------------------------------------------------------ rendering

def test_inner_renders_png_gif_and_depth(data_dir, hb, tmp_path):
    out = tmp_path / "views"
    r = run("inner", "--no-remember", "--data-dir", data_dir, "--heartbeat", hb, "--out-dir", out, "--now", iso(T0 + 31000))
    assert r.returncode == 0, r.stderr
    pngs = sorted(p.name for p in out.glob("inner-*.png"))
    assert any(not n.endswith("-depth.png") for n in pngs) and any(n.endswith("-depth.png") for n in pngs)
    main = [p for p in out.glob("inner-*.png") if not p.name.endswith("-depth.png")][0]
    im = Image.open(main)
    assert im.size[0] >= 1500 and im.size[1] >= 900
    arr = np.asarray(im.convert("RGB")).astype(int)
    assert arr.std() > 10                        # not a blank canvas
    gif = list(out.glob("inner-*-forming.gif"))[0]
    g = Image.open(gif)
    assert g.n_frames >= len(ROWS)
    assert (out / main.name.replace(".png", ".txt")).exists()
    # the database copy was only read
    assert see.load_records(str(data_dir))[0]["id"] == "r0"


def test_stamp_uses_chicago_time():
    ts = see.parse_utc("2026-12-14T08:00:00Z")
    assert see.hhmm(ts) == "02:00" and see.file_stamp(ts) == "20261214-020000"


# ------------------------------------------------------------------ remember goes only through eva

@pytest.mark.skipif(not Path(EVA_DIR, "eva").exists(), reason="eva package not on this machine")
def test_real_run_stores_exactly_one_seen_memory_in_a_throwaway_data_dir(tmp_path):
    d = tmp_path / "eva-data"
    d.mkdir()
    for i, text in enumerate(["the lake was quiet at sunrise", "cold quiet water at sunrise", "soup with garlic"]):
        done = subprocess.run([PY, "-m", "eva", "remember", "--data-dir", str(d), "--role", "user", "--no-place", "--content", text], cwd=EVA_DIR, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
    n0 = len(see.load_records(str(d)))
    out = tmp_path / "views"
    r = run("inner", "--no-gif", "--data-dir", d, "--eva-dir", EVA_DIR, "--heartbeat", tmp_path / "none.jsonl", "--out-dir", out)
    assert r.returncode == 0, r.stderr
    recs = see.load_records(str(d))
    assert len(recs) == n0 + 1
    new = recs[-1]
    assert new["text"].startswith("[seen] Inner sight") and new["place"] is None and new["role"] == "user"
    assert new["heard_p"] is None                       # no heard flags
    assert "Remembered" in r.stdout


# ------------------------------------------------------------------ seeing a given picture

def _circle(path, S=256):
    im = Image.new("RGB", (S, S), (0, 0, 0))
    ImageDraw.Draw(im).ellipse((78, 78, 178, 178), fill=(255, 255, 255))
    im.save(path)


def analyze(path):
    rgb, info = see.load_picture(str(path))
    return see.analyze_picture(rgb), info


def test_circle_is_one_round_symmetric_form(tmp_path):
    p = tmp_path / "c.png"
    _circle(p)
    ft, _ = analyze(p)
    assert ft["forms"]["n_closed"] == 1 and ft["forms"]["closed"][0]["cls"] == "round"
    assert ft["forms"]["closed"][0]["circularity"] > 0.9
    assert ft["symmetry"]["left_right"] > 0.97 and ft["symmetry"]["top_bottom"] > 0.97
    assert abs(ft["composition"]["light_mass"]["x"]) < 0.05 and ft["composition"]["light_mass"]["balance"] > 0.95
    assert ft["forms"]["n_lines"] == 0


def test_off_center_circle_shifts_the_weight(tmp_path):
    p = tmp_path / "c2.png"
    im = Image.new("RGB", (256, 256), (0, 0, 0))
    ImageDraw.Draw(im).ellipse((150, 20, 230, 100), fill=(255, 255, 255))
    im.save(p)
    ft, _ = analyze(p)
    lm = ft["composition"]["light_mass"]
    assert lm["x"] > 0.4 and lm["y"] < -0.4
    assert ft["symmetry"]["left_right"] < 0.5


def test_lines_are_horizontal(tmp_path):
    p = tmp_path / "l.png"
    im = Image.new("RGB", (256, 256), (0, 0, 0))
    d = ImageDraw.Draw(im)
    for y in (60, 128, 196):
        d.line((20, y, 236, y), fill=(255, 255, 255), width=4)
    im.save(p)
    ft, _ = analyze(p)
    assert ft["forms"]["n_lines"] >= 3
    assert all(min(a, 180 - a) < 6 for a in ft["forms"]["line_angles_deg"])
    assert ft["orientation"]["horizontal"] > 0.8 and ft["orientation"]["coherence"] > 0.8


def test_vertical_lines_are_vertical(tmp_path):
    p = tmp_path / "v.png"
    im = Image.new("RGB", (256, 256), (0, 0, 0))
    d = ImageDraw.Draw(im)
    for x in (60, 128, 196):
        d.line((x, 20, x, 236), fill=(255, 255, 255), width=4)
    im.save(p)
    ft, _ = analyze(p)
    assert ft["orientation"]["vertical"] > 0.8


def test_gradient_is_a_smooth_ramp_with_no_forms(tmp_path):
    p = tmp_path / "g.png"
    g = np.tile(np.linspace(0, 1, 256), (256, 1))
    Image.fromarray((np.stack([g, g, g], -1) * 255).astype("uint8")).save(p)
    ft, _ = analyze(p)
    assert ft["ramp"]["r2"] > 0.95 and ft["ramp"]["change_across"] > 0.8
    assert min(ft["ramp"]["toward_deg"], 360 - ft["ramp"]["toward_deg"]) < 10        # brightens toward the right
    assert ft["forms"]["n_closed"] == 0 and ft["forms"]["n_lines"] == 0 and ft["edges"]["density"] < 0.001
    assert ft["symmetry"]["left_right"] < -0.95                                      # light reverses left to right
    assert ft["texture"]["local_std"] < 0.01
    assert any("ramps smoothly" in s for s in see.felt_picture(ft)["sentences"])


def test_noise_is_grainy_and_has_no_stable_form(tmp_path):
    p = tmp_path / "n.png"
    Image.fromarray((np.random.default_rng(3).random((256, 256, 3)) * 255).astype("uint8")).save(p)
    ft, _ = analyze(p)
    assert ft["texture"]["noise_sigma"] > 0.1 and ft["texture"]["spectral_slope"] > -0.6
    assert ft["edges"]["density"] > 0.25 and ft["orientation"]["coherence"] < 0.2
    assert abs(ft["symmetry"]["left_right"]) < 0.1
    words = " ".join(see.felt_picture(ft)["sentences"])
    assert "grainy" in words and "no single form stands out" in words


def test_color_palette_and_names(tmp_path):
    p = tmp_path / "c3.png"
    im = Image.new("RGB", (200, 200), (10, 10, 120))
    ImageDraw.Draw(im).rectangle((0, 0, 99, 199), fill=(220, 40, 30))
    im.save(p)
    ft, _ = analyze(p)
    names = {c["name"] for c in ft["palette"]}
    assert "red" in names and any("blue" in n for n in names)
    assert abs(sum(c["share"] for c in ft["palette"]) - 1.0) < 1e-6
    assert ft["color"]["warm"] > 0.3 and ft["color"]["cool"] > 0.3


def test_bright_vs_dark_light(tmp_path):
    dark, bright = tmp_path / "d.png", tmp_path / "b.png"
    Image.new("RGB", (64, 64), (10, 10, 10)).save(dark)
    Image.new("RGB", (64, 64), (240, 240, 240)).save(bright)
    fd, _ = analyze(dark)
    fb, _ = analyze(bright)
    assert fd["light"]["mean"] < 0.1 < 0.9 < fb["light"]["mean"]
    assert see.felt_picture(fd)["sentences"][0].startswith("Light is very dark")
    assert fd["symmetry"]["left_right"] is None            # a flat field has no symmetry to measure


def test_image_description_names_no_objects_and_no_filename(tmp_path):
    p = tmp_path / "secret-name-face.png"
    _circle(p)
    r = run("image", p, "--dry-run", "--label", "a test circle")
    assert r.returncode == 0, r.stderr
    low = r.stdout.lower()
    for word in ("secret-name", "face", "sun", "moon", "ball", "person", "tree"):
        assert word not in low
    assert "not by eyes; no objects were named" in low
    assert r.stdout.count("[seen]") == 1 and "no-place" not in r.stdout


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="no ffmpeg")
def test_video_frame_is_seen(tmp_path):
    v = tmp_path / "v.mp4"
    done = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=160x160:d=1:r=10", "-vf", "drawbox=x=50:y=50:w=60:h=60:color=white:t=fill", "-pix_fmt", "yuv420p", str(v)], capture_output=True)
    assert done.returncode == 0, done.stderr
    rgb, info = see.load_picture(str(v))
    assert info["kind"] == "video frame"
    ft = see.analyze_picture(rgb)
    assert ft["forms"]["n_closed"] >= 1


def test_transparent_picture_is_flattened_honestly(tmp_path):
    p = tmp_path / "t.png"
    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((16, 16, 48, 48), fill=(255, 255, 255, 255))
    im.save(p)
    rgb, info = see.load_picture(str(p))
    assert info.get("transparency") is True and rgb.shape[2] == 3


def test_bad_inputs_fail_cleanly(tmp_path):
    r = run("image", tmp_path / "missing.png", "--dry-run")
    assert r.returncode == 2 and "no such file" in r.stderr
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not a picture")
    r = run("image", bad, "--dry-run")
    assert r.returncode == 2
