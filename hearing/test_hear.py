"""Checks for hear.py. Every run uses --dry-run or the library directly. Nothing is remembered."""
import hashlib, json, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
EVA_HOME = os.environ.get("EVA_HOME") or os.path.join(os.path.expanduser("~"), "eva")
EVA_REPO = os.environ.get("EVA_REPO") or os.path.join(EVA_HOME, "repo")
if not os.path.isdir(os.path.join(EVA_REPO, "eva")):
    EVA_REPO = os.path.dirname(HERE)  # run from inside the repo checkout
HEAR_PY = os.path.join(HERE, "hear.py")
sys.path.insert(0, HERE)
sys.path.insert(0, EVA_REPO)
# Isolation: point the default data dir at an empty scratch dir, so no test can touch a real
# memory database (a running heartbeat changes that one all the time).
import atexit, shutil, tempfile
SCRATCH_DATA = tempfile.mkdtemp(prefix="hear-test-data-")
atexit.register(shutil.rmtree, SCRATCH_DATA, True)
os.environ["EVA_DATA_DIR"] = SCRATCH_DATA
import hear
from eva.memory.place import extract_stated_place
from eva.memory.temporal import SALIENCE_KEYWORDS, DEFAULT_SALIENCE, salience_for
from eva.dynamics.reconstructed import _POSITIVE, _NEGATIVE

# Synthetic samples are generated on demand into a directory outside the repo (never committed).
S = (os.environ.get("EVA_HEARING_SAMPLES") or os.path.join(EVA_HOME, "hearing-samples")).rstrip("/") + "/"
if not os.path.exists(S + "long_mixed.wav") or not os.path.exists(S + "video_audio.webm"):
    subprocess.run([sys.executable, os.path.join(HERE, "gen_samples.py"), S], check=True, stdout=subprocess.DEVNULL)
# Dry runs must not create or change a memory database: the scratch dir must stay free of one.
DB = os.path.join(SCRATCH_DATA, "memory.sqlite")
def sha(): return hashlib.sha256(open(DB, "rb").read()).hexdigest() if os.path.exists(DB) else "no-db"
before = sha()
fails = []
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (" " + detail if detail else ""))
    if not cond: fails.append(name)

def get(f, **k): return hear.hear(S + f, **k)
r = get("tone220.wav"); o = r["overall"]
check("220 Hz tone: dominant within 5 Hz", abs(o["dominant_hz"] - 220) < 5, f"{o['dominant_hz']:.1f}")
check("220 Hz tone: pitch median within 3 Hz", abs(o["pitch"]["median_hz"] - 220) < 3, f"{o['pitch']['median_hz']:.1f}")
check("220 Hz tone at 0.5 amplitude: RMS = -9.03 dBFS +-0.3", abs(o["rms_dbfs"] + 9.03) < 0.3, f"{o['rms_dbfs']:.2f}")
check("220 Hz tone: flatness < 0.01 (tonal)", o["flatness"] < 0.01, f"{o['flatness']:.4f}")
check("220 Hz tone: no pulse", o["rhythm"]["pulse_strength"] < 0.1)
r = get("tone1000_quiet.wav"); o = r["overall"]
check("1 kHz tone at -30 dB re 0.5: RMS = -39.03 +-0.3", abs(o["rms_dbfs"] + 39.03) < 0.3, f"{o['rms_dbfs']:.2f}")
check("1 kHz tone: pitch 1000 +-5", abs(o["pitch"]["median_hz"] - 1000) < 5, f"{o['pitch']['median_hz']:.1f}")
o = get("tone40_sub.wav")["overall"]
check("40 Hz tone: sub-bass band dominates", o["bands"]["sub-bass"] > 0.9, f"{o['bands']['sub-bass']:.2f}")
o = get("tone4000.wav")["overall"]
check("4 kHz tone: presence band dominates, dominant ~4000", o["bands"]["presence"] > 0.9 and abs(o["dominant_hz"] - 4000) < 10)
o = get("noise_white.wav")["overall"]
check("white noise: flatness > 0.8", o["flatness"] > 0.8, f"{o['flatness']:.3f}")
check("white noise: no steady pitch", (o["pitch"]["voiced_fraction"] or 0) < 0.1)
check("white noise: no steady pulse", o["rhythm"]["pulse_strength"] < 0.25, f"{o['rhythm']['pulse_strength']:.2f}")
o = get("beat120.wav")["overall"]
check("120 BPM beat: BPM within 3", abs(o["rhythm"]["bpm"] - 120) < 3, f"{o['rhythm']['bpm']:.1f}")
check("120 BPM beat: pulse strength > 0.6", o["rhythm"]["pulse_strength"] > 0.6, f"{o['rhythm']['pulse_strength']:.2f}")
check("120 BPM beat: dominant ~70 Hz", abs(o["dominant_hz"] - 70) < 8, f"{o['dominant_hz']:.1f}")
o = get("silence.wav")["overall"]
check("digital silence: flagged silent, silence 100%", o["silent"] and o["silence_fraction"] == 1.0)
for ext in ["mp3", "m4a", "ogg", "opus", "flac"]:
    o = get("tone220." + ext)["overall"]
    check("decode ." + ext, abs(o["dominant_hz"] - 220) < 5 and abs(o["rms_dbfs"] + 9) < 1.0)
for ext in ["mp4", "mov", "mkv", "webm"]:
    r = get("video_audio." + ext)
    check("video ." + ext + " (audio track used)", r["kind"] == "video" and abs(r["overall"]["rhythm"]["bpm"] - 120) < 3)
r = get("video_noaudio.mp4")
check("video without audio track: heard=False, clean", r["heard"] is False and "no audio track" in r["reason"])
# segments
r = get("long_mixed.wav", segment_seconds=30)
segs = r["segments"]
check("long file: 7 segments of 30 s", len(segs) == 7, str(len(segs)))
check("segments: noise at 60-120 s is flat", segs[2]["flatness"] > 0.8 and segs[3]["flatness"] > 0.8)
check("segments: silence at 120-150 s", segs[4]["silent"])
check("segments: beat at 150-210 s ~100 BPM", all(abs(s["rhythm"]["bpm"] - 100) < 3 for s in segs[5:]))
check("segments: 220 Hz tone in first two", all(abs(s["dominant_hz"] - 220) < 5 for s in segs[:2]))
check("stored view capped at 10", len(r["stored_segments"]) <= 10)
# honesty guards on every text
words = set(w for w, _ in SALIENCE_KEYWORDS) | set(_POSITIVE) | set(_NEGATIVE)
texts = []
for f in ["tone220.wav", "noise_white.wav", "beat120.wav", "silence.wav", "long_mixed.wav", "video_audio.mp4"]:
    rr = get(f)
    texts.append(hear.record_content(rr, None))
    texts.append(hear.record_content(rr, "a voice memo"))
hit = [w for t in texts for w in words if re.search(r"\b" + re.escape(w) + r"\b", t.lower())]
check("record text has no salience keyword or sentiment word", not hit, str(sorted(set(hit))))
check("every record starts with [heard]", all(t.startswith("[heard] ") for t in texts))
check("no record is read as a stated place", all(extract_stated_place(t) is None for t in texts))
check("default salience for records stays", all(salience_for(t) == DEFAULT_SALIENCE for t in texts), str(DEFAULT_SALIENCE))
check("file name never in record", all("tone220" not in t and "samples" not in t for t in texts))
# coupling proposal bounded
for f in ["tone220.wav", "noise_white.wav", "beat120.wav", "silence.wav"]:
    c = get(f)["coupling_proposal"]
    check("coupling bounded " + f, 0 <= c["max_relative_change"] <= 0.03 and not c["applied"], f"max {c['max_relative_change']:.4f}")
# CLI dry run end to end, plus errors
for args, code in [([S + "tone220.wav", "--dry-run"], 0), ([S + "video_noaudio.mp4", "--dry-run"], 0), ([S + "garbage.wav", "--dry-run"], 2), ([S + "empty.wav", "--dry-run"], 2), ([S + "nope.wav", "--dry-run"], 2)]:
    p = subprocess.run([sys.executable, HEAR_PY] + args, capture_output=True, text=True)
    check("CLI " + args[0].split("/")[-1] + " exit " + str(code), p.returncode == code, str(p.returncode))
check("CLI dry-run prints a record", "[heard]" in subprocess.run([sys.executable, HEAR_PY, S + "tone220.wav", "--dry-run"], capture_output=True, text=True).stdout)
check("memory.sqlite untouched by the whole test run", sha() == before)
import os

# ---- PR 26 hearing coupling (real-path checks use a throwaway data dir, never Eva's) ----
import math, tempfile, shutil
def dry(f, *extra):
    return subprocess.run([sys.executable, HEAR_PY, S + f, "--dry-run", *extra], capture_output=True, text=True)
o = dry("tone1000_quiet.wav").stdout
check("dry-run prints the p and phi it would send", "--heard-p 0.3493 --heard-phi 1.1588" in o, o.strip().splitlines()[-2] if o else "")
c = hear.coupling_inputs(get("tone220.wav")["overall"])
check("220 Hz is an octave of 440: phi 0", abs(c["phi"]) < 1e-9)
c = hear.coupling_inputs(get("tone440_short.wav")["overall"])
check("440 Hz: phi 0 (not 2*pi)", abs(c["phi"]) < 1e-9, f"{c['phi']:.5f}")
for f in ["noise_white.wav", "tone4000.wav", "beat120.wav"]:
    c = hear.coupling_inputs(get(f)["overall"])
    check("no pitch found -> phi 0: " + f, c["phi"] == 0.0 and "no pitch" in c["phi_source"])
for f, lo, hi in [("tone220.wav", 0.84, 0.86), ("tone1000_quiet.wav", 0.34, 0.36)]:
    p = hear.coupling_inputs(get(f)["overall"])["p"]
    check("p mapping in range: " + f, lo <= p <= hi and 0 <= p <= 1, f"{p:.4f}")
check("p is 0 at or below -60 dBFS and 1 at 0 dBFS",
      hear.coupling_inputs({"rms_dbfs": -60.0})["p"] == 0.0 and hear.coupling_inputs({"rms_dbfs": 0.0})["p"] == 1.0
      and hear.coupling_inputs({"rms_dbfs": -90.0})["p"] == 0.0 and hear.coupling_inputs({"rms_dbfs": 3.0})["p"] == 1.0)
tmp = tempfile.mkdtemp(prefix="hear-test-")
try:
    p = subprocess.run([sys.executable, HEAR_PY, S + "tone1000_quiet.wav", "--data-dir", tmp], capture_output=True, text=True)
    check("real path on scratch dir: hearing=applied", p.returncode == 0 and "hearing=applied" in p.stdout and "place=not stated" in p.stdout, p.stdout.strip().splitlines()[-1])
    audit = open(os.path.join(tmp, "audit.jsonl")).read() if os.path.exists(os.path.join(tmp, "audit.jsonl")) else ""
    check("scratch audit carries heard_p and heard_phi", '"heard_p": 0.3493' in audit and '"heard_phi": 1.1587' in audit)
    n0 = len([l for l in audit.splitlines() if '"remember"' in l])
    for f in ["silence.wav", "video_noaudio.mp4"]:
        p = subprocess.run([sys.executable, HEAR_PY, S + f, "--data-dir", tmp], capture_output=True, text=True)
        check("nothing stored for " + f, p.returncode == 0 and "Nothing was remembered" in p.stdout)
    audit = open(os.path.join(tmp, "audit.jsonl")).read()
    check("scratch remember count unchanged after silent / no-audio files", len([l for l in audit.splitlines() if '"remember"' in l]) == n0 == 1)
    before_tmp = sorted(os.listdir(tmp))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
check("memory.sqlite untouched by the coupling tests", sha() == before)
print("FAILED:" if fails else "ALL PASSED", fails)
sys.exit(1 if fails else 0)
