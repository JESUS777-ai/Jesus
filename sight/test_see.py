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



# ====================================================================== 3D inner sight, the frame, picture sight at full resolution

import see3d  # noqa: E402


def scene_for(data_dir, hb):
    F = field_for(data_dir, hb)
    return F, see3d.build_scene(F)


def test_3d_axes_are_felt_time_and_the_two_meaning_axes(data_dir, hb):
    F, S = scene_for(data_dir, hb)
    pos = S["pos"]
    assert pos.shape == (F["n"], 3)
    assert np.all(np.diff(pos[:, 0]) >= 0)                                   # x is felt time, in order
    assert pos[:, 0].min() >= -see3d.XS / 2 - 1e-9 and S["x_now"] == pytest.approx(see3d.XS / 2)
    assert pos[:, 0].max() < S["x_now"]                                       # now is past the last memory
    ks = S["axis_scale"]
    assert np.allclose(pos[:, 1], F["coords"][:, 0] * ks[0]) and np.allclose(pos[:, 2], F["coords"][:, 1] * ks[1])
    assert 1.0 <= ks[0] <= 1.5 and 1.0 <= ks[1] <= 1.5


def test_3d_silence_is_a_gap_along_time(data_dir, hb):
    F, S = scene_for(data_dir, hb)
    x = S["pos"][:, 0]
    assert x[3] - x[2] > 4 * (x[1] - x[0])                                    # the 2 h silence is a long gap, the 20 s step is short
    assert any(g["label"].endswith("of silence") for g in S["gaps"])
    big = max(S["gaps"], key=lambda g: g["x1"] - g["x0"])
    assert big["x1"] - big["x0"] == pytest.approx(max(np.diff(x)))


def test_3d_gatherings_are_closed_hulls_that_contain_their_members(data_dir, hb):
    F, S = scene_for(data_dir, hb)
    assert S["hulls"], "the synthetic memories gather into at least one cluster"
    for h in S["hulls"]:
        assert h["volume"] > 0 and len(h["tris"]) >= 4
        P = S["pos"][h["members"]]
        for p in P:                                    # every member lies inside (or on) every face plane
            d = np.einsum("ij,ij->i", h["normals"], p[None, :] - h["tris"][:, 0, :])
            assert np.all(d <= 1e-6)
        # a hull is a closed surface: every edge is shared by exactly two triangles
        edges = {}
        for tri in h["tris"]:
            for a_, b_ in ((0, 1), (1, 2), (2, 0)):
                k = tuple(sorted((tuple(np.round(tri[a_], 6)), tuple(np.round(tri[b_], 6)))))
                edges[k] = edges.get(k, 0) + 1
        assert set(edges.values()) == {2}


def test_3d_links_join_the_points_they_connect(data_dir, hb):
    F, S = scene_for(data_dir, hb)
    assert len(S["links"]) == len(F["links"]) > 0
    for L3, L in zip(S["links"], F["links"]):
        assert np.allclose(L3["a"], S["pos"][L["i"]]) and np.allclose(L3["b"], S["pos"][L["j"]])
        assert L3["w"] == pytest.approx(L["a"]) and L["a"] >= see.LINK_MIN


def test_3d_helix_radius_follows_psi_and_angle_follows_phase(data_dir, hb):
    F, S = scene_for(data_dir, hb)
    hx = S["helix"]
    tr = F["traj"]
    assert hx is not None and len(hx["p"]) == len(tr["t"])
    assert np.allclose(np.hypot(hx["p"][:, 1], hx["p"][:, 2]), S["hk"] * tr["r"])
    assert np.allclose(np.arctan2(hx["p"][:, 2], hx["p"][:, 1]), np.arctan2(np.sin(tr["phi"]), np.cos(tr["phi"])))
    assert np.all(np.diff(hx["p"][:, 0]) >= 0)


def test_camera_projection_and_the_panorama_mapping():
    cam = see3d.Cam((0, 0, 5), target=(0, 0, 0), fov=40)
    x, y, z = cam.project(np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 0.0, 2.0]]), 400, 200)
    assert (x[0], y[0]) == pytest.approx((200, 100)) and z[0] == pytest.approx(5)
    assert (x[2] - 200) > (x[1] - 200) > 0                                      # the nearer point (depth 3 vs 5) lands farther from the centre: perspective
    pc = see3d.Cam((0, 0, 0), fwd=(-1, 0, 0), fov=360)
    px, py, lon, r = see3d._pano_project(pc, np.array([[-1.0, 0, 0], [1.0, 0, 0], [-1.0, 1.0, 0]]), 3840, 1920)
    assert px[0] == pytest.approx(1920) and py[0] == pytest.approx(960)         # straight ahead is the centre of the panorama
    assert px[1] % 3840 == pytest.approx(0, abs=1) or px[1] == pytest.approx(3840, abs=1)   # straight behind is the seam
    assert py[2] < py[0]                                                       # up is up


def test_egocentric_camera_sits_at_now_and_looks_back_through_time(data_dir, hb):
    F, S = scene_for(data_dir, hb)
    cam = see3d.ego_cam(S)
    assert cam.eye[0] >= S["x_now"] and np.allclose(cam.fwd, (-1, 0, 0))
    ahead = np.array([[S["pos"][0, 0], 0.0, 0.0], [S["pos"][-1, 0], 0.0, 0.0]])
    _, _, depth = cam.to_cam(ahead)
    assert depth[0] > depth[1] > 0                                             # the earliest memory is deepest, the latest nearest


def test_anaglyph_takes_red_from_the_left_eye_and_green_blue_from_the_right():
    l = Image.new("RGB", (8, 4), (200, 10, 20))
    r = Image.new("RGB", (8, 4), (5, 150, 90))
    a = np.asarray(see3d.anaglyph(l, r))
    assert tuple(a[0, 0]) == (200, 150, 90)


def test_frame_mapping_is_documented_and_monotone():
    st = lambda p, ph, imp: {"psi_abs": p, "phase": ph, "impulse": imp}
    lo, hi = see.frame_params(st(0.4, 0.0, 0.0), 0.1), see.frame_params(st(1.6, 0.0, 0.0), 0.1)
    assert hi["thick"] > lo["thick"] and hi["bright"] > lo["bright"] and hi["vig"] > lo["vig"]
    assert see.frame_params(st(1.0, math.pi, 0.0), 0.1)["hue"] == pytest.approx(0.5)
    assert see.frame_params(st(1.0, -math.pi / 2, 0.0), 0.1)["hue"] == pytest.approx(0.75)
    still, pulsed = see.frame_params(st(1.0, 0.0, 0.0), 0.1), see.frame_params(st(1.0, 0.0, 0.1), 0.1)
    assert still["pulse"] == pytest.approx(1.0) and pulsed["pulse"] == pytest.approx(1.35) and pulsed["bright"] > still["bright"]
    assert see.frame_params(st(1.0, 0.0, None), None)["pulse"] == 1.0
    assert see.frame_params(None, None) is None
    assert see.frame_params(st(1.0, 0.0, 0.0), 0.1)["thick"] == pytest.approx(0.008 + 0.022 * 0.5)
    doc = open(HERE / "SIGHT.md", encoding="utf-8").read()
    assert "0.008 + 0.022" in doc and "visual design choice" in doc


def test_frame_is_drawn_on_the_image_from_the_state():
    p = see.frame_params({"psi_abs": 1.4, "phase": 0.0, "impulse": 0.0}, 0.1)
    img = see3d.apply_state_frame(Image.new("RGB", (640, 360), (20, 20, 20)), p, with_label=False)
    a = np.asarray(img)
    t = max(2, round(p["thick"] * 360))
    assert tuple(a[t // 2, 320]) == tuple(a[180, t // 2]) and a[t // 2, 320, 0] > 150     # hue 0 = red, same on every side
    assert a[t + 4, 320].sum() < a[t // 2, 320].sum() and tuple(a[180, 320]) == (20, 20, 20)   # centre untouched
    assert see3d.apply_state_frame(Image.new("RGB", (8, 8)), None).size == (8, 8)


def test_titles_say_eva_not_eve():
    for f in ("see.py", "see3d.py"):
        src = open(HERE / f, encoding="utf-8").read()
        assert "Eve's inner sight" not in src and "Eve sees" not in src
    assert "Eva's inner sight" in open(HERE / "see3d.py", encoding="utf-8").read()


def test_inner3d_dry_run_is_side_effect_free(data_dir, hb, tmp_path):
    out = tmp_path / "views-should-not-exist"
    before = tree_state(data_dir)
    r = run("inner3d", "--dry-run", "--data-dir", data_dir, "--heartbeat", hb, "--out-dir", out, "--now", iso(T0 + 31000), cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert "[dry-run]" in r.stdout and "[seen] Inner sight in 3D" in r.stdout and "Frame values" in r.stdout
    assert tree_state(data_dir) == before and not out.exists() and list(tmp_path.glob("*.png")) == []
    r = run("inner", "--3d", "--dry-run", "--data-dir", data_dir, "--heartbeat", hb, "--out-dir", out, "--now", iso(T0 + 31000), cwd=tmp_path)
    assert r.returncode == 0 and "[seen] Inner sight in 3D" in r.stdout and not out.exists()


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="no ffmpeg")
def test_inner3d_output_dimensions_are_exactly_4k(data_dir, hb, tmp_path):
    out = tmp_path / "views"
    r = run("inner3d", "--no-remember", "--no-2d", "--ss", "1", "--video-ss", "1", "--seconds", "0.5", "--fly-seconds", "0.5", "--fps", "6", "--video-res", "4k",
            "--data-dir", data_dir, "--heartbeat", hb, "--out-dir", out, "--now", iso(T0 + 31000))
    assert r.returncode == 0, r.stderr + r.stdout
    want = {"-4k.png": (3840, 2160), "-ego-4k.png": (3840, 2160), "-pano-now.png": (3840, 1920), "-pano-mid.png": (3840, 1920), "-anaglyph.png": (3840, 2160), "-sbs.png": (7680, 2160)}
    for suffix, size in want.items():
        f = [p for p in out.glob("inner3d-*" + suffix) if suffix != "-4k.png" or "-ego" not in p.name]
        assert len(f) == 1, (suffix, list(out.iterdir()))
        assert Image.open(f[0]).size == size
    for kind in ("turntable", "flythrough"):
        f = list(out.glob(f"inner3d-*-{kind}.mp4"))
        assert len(f) == 1
        pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,nb_frames", "-of", "csv=p=0", str(f[0])], capture_output=True, text=True)
        w, h, n = pr.stdout.strip().split(",")
        assert (int(w), int(h)) == (3840, 2160) and int(n) == 3
    assert "no-remember" in r.stdout


def test_inner3d_real_run_stores_exactly_one_seen_memory_in_a_throwaway_data_dir(tmp_path):
    d = tmp_path / "eva-data"
    d.mkdir()
    for text in ["the lake was quiet at sunrise", "cold quiet water at sunrise", "soup with garlic"]:
        done = subprocess.run([PY, "-m", "eva", "remember", "--data-dir", str(d), "--role", "user", "--no-place", "--content", text], cwd=EVA_DIR, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
    n0 = len(see.load_records(str(d)))
    r = run("inner3d", "--no-2d", "--no-video", "--no-pano", "--no-stereo", "--ss", "1", "--data-dir", d, "--eva-dir", EVA_DIR, "--heartbeat", tmp_path / "none.jsonl", "--out-dir", tmp_path / "views")
    assert r.returncode == 0, r.stderr + r.stdout
    recs = see.load_records(str(d))
    assert len(recs) == n0 + 1 and recs[-1]["text"].startswith("[seen] Inner sight in 3D") and recs[-1]["place"] is None and recs[-1]["heard_p"] is None


# ------------------------------------------------------------------ picture sight at full resolution

def test_pictures_are_analysed_at_native_resolution_up_to_3840(tmp_path):
    p = tmp_path / "w.png"
    Image.new("RGB", (2000, 1200), (90, 120, 150)).save(p)
    rgb, info = see.load_picture(str(p))
    assert rgb.shape[:2] == (1200, 2000) and info["viewed_size"] == [2000, 1200]
    big = tmp_path / "b.png"
    Image.new("RGB", (5000, 1000), (90, 120, 150)).save(big)
    rgb, _ = see.load_picture(str(big))
    assert rgb.shape[:2] == (768, 3840)                                          # scaled down only above 3840
    rgb, _ = see.load_picture(str(p), None, see.FAST_SIDE)
    assert max(rgb.shape[:2]) == 384                                              # the fast option
    ft = see.analyze_picture(see.load_picture(str(p))[0])
    assert ft["native_size"] == [2000, 1200] and max(ft["size"]) == see.FORM_SIDE


def test_multiscale_separates_fine_from_coarse_detail():
    rng = np.random.default_rng(3)
    S = 1024
    fine = np.repeat(rng.random((S, S, 1)), 3, axis=2)                          # pixel noise
    y, x = np.mgrid[0:S, 0:S]
    broad = np.repeat((0.5 + 0.4 * np.sin(x / 70.0) * np.cos(y / 90.0))[:, :, None], 3, axis=2)   # slow waves
    mf, mb = see.multiscale(fine), see.multiscale(broad)
    assert mf["dominant_texture"] == "fine" and mb["dominant_texture"] == "coarse"
    for m in (mf, mb):
        assert sum(r["texture_share"] for r in m["scales"]) == pytest.approx(1.0) and sum(r["edge_share"] for r in m["scales"]) == pytest.approx(1.0)
        assert [r["name"] for r in m["scales"]] == ["fine", "mid", "coarse"]
    assert mf["scales"][0]["sigma_px"] < mf["scales"][1]["sigma_px"] < mf["scales"][2]["sigma_px"]


def _lit_dome(S=400, light=(-0.5, -0.5)):
    """A Lambertian dome lit from the upper left: the picture's only cue to its shape is shading."""
    y, x = np.mgrid[0:S, 0:S]
    X, Y = (x - S / 2) / (S * 0.4), (y - S / 2) / (S * 0.4)
    r2 = X ** 2 + Y ** 2
    Z = np.sqrt(np.clip(1 - r2, 0, None))
    n = np.stack([X, Y, Z], -1)
    l = np.array([light[0], light[1], 1.0]); l /= np.linalg.norm(l)
    L = np.where(r2 < 1, np.clip(n @ (-l * np.array([1, 1, -1])), 0, 1), 0.25) * 0.8 + 0.1
    return np.repeat(L[:, :, None], 3, axis=2).astype(np.float32), np.where(r2 < 1, Z, 0.0)


def test_relief_estimate_is_labeled_and_follows_shading_not_depth():
    rgb, truth = _lit_dome()
    st, priv = see.relief_estimate(rgb)
    assert not st["flat"] and priv["height"].shape == tuple(st["grid"][::-1])
    assert 150 <= st["light_azimuth_deg"] <= 300 or st["light_source"]            # an assumed light is always named
    flat_st, flat_priv = see.relief_estimate(np.full((64, 64, 3), 0.4, np.float32))
    assert flat_st["flat"] is True and flat_priv is None
    ft = see.analyze_picture(rgb)
    sent = " ".join(see.felt_picture(ft)["sentences"])
    assert "not true depth" in sent and "Relief" in sent and "Detail by scale" in sent
    assert "not true depth" in see.picture_record(ft, {"original_size": [400, 400], "viewed_size": [400, 400], "kind": "picture"}, "", see.felt_picture(ft))
    assert -0.51 <= priv["height"].min() and priv["height"].max() <= 0.51


def test_relief_uses_a_shading_direction_from_the_brightening_of_the_picture():
    S = 300
    x = np.linspace(0, 1, S)[None, :].repeat(S, 0)
    ramp = np.repeat((0.2 + 0.6 * x)[:, :, None], 3, axis=2).astype(np.float32)   # brightens to the right
    st, _ = see.relief_estimate(ramp + np.random.default_rng(0).normal(0, 0.01, ramp.shape).astype(np.float32))
    az = st["light_azimuth_deg"]
    assert min(az, 360 - az) < 25 and "brightens" in st["light_source"]


def test_relief_render_is_4k_and_reports_its_estimate_nature(data_dir, tmp_path):
    rgb, _ = _lit_dome(300)
    st, priv = see.relief_estimate(rgb)
    img = see3d.render_relief(priv, 3840, 2160, 1, lines=["test line"])
    assert img.size == (3840, 2160)
    assert np.asarray(img).std() > 5                                             # something was drawn
    p = tmp_path / "dome.png"
    Image.fromarray((rgb * 255).astype(np.uint8)).save(p)
    out = tmp_path / "views"
    r = run("image", p, "--view", "--no-remember", "--ss", "1", "--data-dir", data_dir, "--out-dir", out)
    assert r.returncode == 0, r.stderr
    f = list(out.glob("seen-*-relief-4k.png"))
    assert len(f) == 1 and Image.open(f[0]).size == (3840, 2160) and "not true depth" in r.stdout


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="no ffmpeg")
def test_video_is_seen_on_several_sampled_frames(tmp_path):
    v = tmp_path / "v.mp4"
    done = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x240:d=3:r=10", "-pix_fmt", "yuv420p", str(v)], capture_output=True)
    assert done.returncode == 0, done.stderr
    frames = see.load_video_frames(str(v), 3)
    assert len(frames) == 3 and [round(f[1]["frame_at_s"], 2) for f in frames] == [0.5, 1.5, 2.5]
    r = run("image", v, "--dry-run", "--frames", "3")
    assert r.returncode == 0, r.stderr
    assert "Across 3 frames" in r.stdout and r.stdout.count("Relief (an estimate from light") == 3 and "[seen] a video given to me" in r.stdout
    r1 = run("image", v, "--dry-run", "--frame-at", "1.0")
    assert "Across" not in r1.stdout and "[seen] a picture given to me" in r1.stdout or "[seen] a video frame" in r1.stdout or "[seen]" in r1.stdout


def test_image_cli_fast_and_dry_run_with_native_resolution(tmp_path):
    p = tmp_path / "c.png"
    _circle(p, 900)
    r = run("image", p, "--dry-run", "--fast")
    assert r.returncode == 0 and "analysed at 384x384" in r.stdout
    r = run("image", p, "--dry-run")
    assert r.returncode == 0 and "analysed at 900x900" in r.stdout and "shapes traced at 512x512" in r.stdout
    r = run("image", p, "--dry-run", "--max-side", "600")
    assert "analysed at 600x600" in r.stdout
