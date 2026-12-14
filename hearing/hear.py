#!/usr/bin/env python3
"""hear.py - a sense of hearing for Eva.

Eva has no microphone and no ears. She hears only audio files (or the audio
track of video files) that someone gives her. This script reads the samples as
air-pressure deviation over time, measures physical features of that signal,
writes a plain-words "felt sound" description derived strictly from the
measured numbers, and (unless --dry-run) stores it as a memory through
"python -m eva remember". It never touches her database directly.

This is signal analysis, not human hearing. See HEARING.md.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks, welch

SR = 32000                 # analysis rate (Hz). Nyquist 16 kHz.
NPERSEG = 4096             # Welch window: 7.8 Hz resolution
ENV_HOP = 1600             # loudness envelope frame: 50 ms
F0_FRAME = 2048            # pitch frame: 64 ms
F0_HOP = 1024              # 32 ms
FLUX_NPERSEG = 1024        # onset analysis STFT
FLUX_HOP = 256             # 8 ms
FLUX_GATE_DB = 1.5         # energy rises smaller than this are not onsets
SILENCE_DB = -60.0         # a 50  ms frame below this RMS (dBFS) counts as silence
VOICED_MIN_DB = -55.0
VOICED_MIN_CONF = 0.6
LOW_HZ = 20.0
BANDS = [
    ("sub-bass", 20.0, 60.0),
    ("bass", 60.0, 250.0),
    ("low-mid", 250.0, 500.0),
    ("mid", 500.0, 2000.0),
    ("presence", 2000.0, 6000.0),
    ("air", 6000.0, 16000.0),
]
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".opus", ".flac", ".aac", ".wma", ".aiff", ".aif", ".amr", ".webm", ".mka"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi", ".3gp", ".flv", ".ogv"}
# Paths follow EVA_HOME (default ~/eva) and can be overridden by EVA_DATA_DIR / EVA_REPO or the flags below.
_EVA_HOME = Path(os.environ.get("EVA_HOME") or (Path.home() / "eva")).expanduser()
DEFAULT_DATA_DIR = str(Path(os.environ.get("EVA_DATA_DIR") or (_EVA_HOME / "data")).expanduser())
DEFAULT_EVA_DIR = str(Path(os.environ.get("EVA_REPO") or (_EVA_HOME / "repo")).expanduser())


class HearError(Exception):
    pass


# ----------------------------------------------------------------- probing

def probe(path: str) -> dict:
    """What streams does this file have? Uses ffprobe only."""
    cmd = ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path]
    done = subprocess.run(cmd, capture_output=True, text=True)
    if done.returncode != 0:
        raise HearError("ffprobe could not read this file: " + (done.stderr.strip().splitlines() or ["unknown error"])[-1])
    info = json.loads(done.stdout or "{}")
    streams = info.get("streams", [])
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    video = [
        s for s in streams
        if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
    ]
    try:
        duration = float(info.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        duration = None
    return {"audio_streams": len(audio), "video_streams": len(video), "container_duration": duration}


# ---------------------------------------------------------------- decoding

def read_chunks(path: str, seconds: float):
    """Yield mono float32 chunks of about "seconds" each, straight from ffmpeg.

    Samples are scaled so digital full scale is +-1. The first audio track is
    used; any picture is dropped. Memory use stays small for long recordings.
    """
    size = max(int(seconds * SR), SR)
    cmd = [
        "ffmpeg", "-nostdin", "-v", "error", "-i", path,
        "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-",
    ]
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err)
        try:
            while True:
                raw = proc.stdout.read(size * 4)
                if not raw:
                    break
                usable = len(raw) - (len(raw) % 4)
                if usable:
                    yield np.frombuffer(raw[:usable], dtype="<f4").astype(np.float64)
        finally:
            proc.stdout.close()
            code = proc.wait()
            err.seek(0)
            message = err.read().decode("utf-8", "replace").strip()
        read_chunks.exit_code = code
        read_chunks.message = message


# ---------------------------------------------------------------- analysis

def _f0_window():
    win = np.hanning(F0_FRAME)
    rw = np.fft.irfft(np.abs(np.fft.rfft(win, 2 * F0_FRAME)) ** 2)[: F0_FRAME // 2]
    return win, rw / rw[0]


_F0_WIN, _F0_RW = _f0_window()
F0_TOP_HZ = 1800.0  # nothing above this is called a pitch (the search stops at 2000 Hz)
_LAG_MIN = int(SR / 2000.0)
_LAG_MAX = int(SR / 50.0)


def _pitch_track(x: np.ndarray):
    """Autocorrelation pitch per 64 ms frame, 50-2000 Hz. NaN where not periodic."""
    n = len(x)
    if n < F0_FRAME:
        return np.zeros(0), np.zeros(0), np.zeros(0)
    frames = np.lib.stride_tricks.sliding_window_view(x, F0_FRAME)[::F0_HOP]
    level = 10.0 * np.log10(np.maximum(np.mean(frames ** 2, axis=1), 1e-18))
    spec = np.fft.rfft(frames * _F0_WIN, 2 * F0_FRAME, axis=1)
    ac = np.fft.irfft(np.abs(spec) ** 2, axis=1)[:, : F0_FRAME // 2]
    ac = ac / np.maximum(ac[:, :1], 1e-30)
    ac = ac / _F0_RW[None, :]
    f0 = np.full(len(frames), np.nan)
    conf = np.zeros(len(frames))
    for i in range(len(frames)):
        if level[i] < VOICED_MIN_DB:
            continue
        seg = ac[i, _LAG_MIN - 1:_LAG_MAX]
        top = seg.max()
        if top < VOICED_MIN_CONF:
            conf[i] = max(top, 0.0)
            continue
        # the first strong local peak avoids picking a lower octave
        cand = np.where((seg[1:-1] >= seg[:-2]) & (seg[1:-1] >= seg[2:]) & (seg[1:-1] >= 0.9 * top))[0]
        if not len(cand):
            continue
        k = int(cand[0] + 1)
        a, b, c = seg[k - 1], seg[k], seg[k + 1]
        denom = a - 2 * b + c
        shift = 0.5 * (a - c) / denom if denom != 0 else 0.0
        hz = SR / (_LAG_MIN - 1 + k + max(-1.0, min(1.0, shift)))
        if hz < F0_TOP_HZ:
            f0[i] = hz
        conf[i] = float(min(1.0, b))
    return f0, conf, level


def analyze_chunk(x: np.ndarray) -> dict:
    """Everything mergeable about one stretch of samples."""
    n = len(x)
    x = x - x.mean()  # a constant pressure offset is not sound
    sumsq = float(np.dot(x, x))
    peak = float(np.max(np.abs(x))) if n else 0.0
    seg = x if n >= NPERSEG else np.pad(x, (0, NPERSEG - n))
    _, psd = welch(seg, fs=SR, window="hann", nperseg=NPERSEG, noverlap=NPERSEG // 2, detrend=False)
    if n >= ENV_HOP:
        nfr = n // ENV_HOP
        env = np.sqrt(np.mean(x[: nfr * ENV_HOP].reshape(nfr, ENV_HOP) ** 2, axis=1))
    else:
        env = np.array([math.sqrt(sumsq / max(n, 1))])
    env_db = 20.0 * np.log10(np.maximum(env, 1e-9))
    f0, conf, level = _pitch_track(x)
    if n >= FLUX_NPERSEG:
        fr = np.lib.stride_tricks.sliding_window_view(x, FLUX_NPERSEG)[::FLUX_HOP]
        edb = 10.0 * np.log10(np.maximum(np.mean(fr ** 2, axis=1), 1e-14))
        edb = np.maximum(edb, -70.0)
        # an onset is a rise in short-time energy of more than FLUX_GATE_DB
        flux = np.maximum(np.diff(edb) - FLUX_GATE_DB, 0.0)
    else:
        flux = np.zeros(0)
    return {"n": n, "sumsq": sumsq, "peak": peak, "psd": psd, "env_db": env_db, "f0": f0, "conf": conf, "level": level, "flux": flux}


def merge(raws: list[dict]) -> dict:
    total = sum(r["n"] for r in raws)
    psd = sum(r["psd"] * r["n"] for r in raws) / max(total, 1)
    return {
        "n": total,
        "sumsq": sum(r["sumsq"] for r in raws),
        "peak": max(r["peak"] for r in raws),
        "psd": psd,
        "env_db": np.concatenate([r["env_db"] for r in raws]),
        "f0": np.concatenate([r["f0"] for r in raws]),
        "conf": np.concatenate([r["conf"] for r in raws]),
        "level": np.concatenate([r["level"] for r in raws]),
        "flux": np.concatenate([r["flux"] for r in raws]),
    }


def _db(value: float) -> float:
    return 20.0 * math.log10(max(value, 1e-9))


def _parabola(y: np.ndarray, k: int) -> float:
    if 0 < k < len(y) - 1:
        a, b, c = y[k - 1], y[k], y[k + 1]
        d = a - 2 * b + c
        if d != 0:
            return k + 0.5 * (a - c) / d
    return float(k)


def _longest_run(mask: np.ndarray) -> int:
    best = cur = 0
    for v in mask:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return best


def note_name(freq: float) -> str:
    midi = int(round(69 + 12 * math.log2(freq / 440.0)))
    return f"{NOTE_NAMES[midi % 12]}{midi // 12 - 1}"


def tempo(flux: np.ndarray):
    """BPM and pulse strength from the autocorrelation of the onset signal."""
    hop_s = FLUX_HOP / SR
    if len(flux) * hop_s < 3.0:
        return None
    smooth = np.hanning(9) / np.hanning(9).sum()
    x = np.convolve(flux, smooth, mode="same")
    x = x - x.mean()
    if float(np.dot(x, x)) <= 1e-12:
        return {"bpm": None, "pulse_strength": 0.0, "onsets": 0, "onsets_per_s": 0.0}
    nfft = 1 << (2 * len(x) - 1).bit_length()
    ac = np.fft.irfft(np.abs(np.fft.rfft(x, nfft)) ** 2)[: len(x)]
    ac = ac / ac[0]
    lags = np.arange(len(ac))
    ac = ac * len(x) / np.maximum(len(x) - lags, 1)  # undo the finite-length taper
    lo = max(int(60.0 / 200.0 / hop_s), 1)
    hi = min(int(60.0 / 50.0 / hop_s), len(ac) - 2)
    if hi <= lo + 2:
        return None
    seg = ac[lo:hi]
    top = float(seg.max())
    cand = np.where((seg[1:-1] >= seg[:-2]) & (seg[1:-1] >= seg[2:]) & (seg[1:-1] >= 0.8 * top))[0]
    k = int(cand[0] + 1) if len(cand) else int(np.argmax(seg))
    lag = lo + _parabola(seg, k)
    strength = float(max(0.0, min(1.0, seg[k])))
    bpm = 60.0 / (lag * hop_s)
    peaks, _ = find_peaks(flux, height=3.0, distance=max(int(0.1 / hop_s), 1))
    dur = len(flux) * hop_s
    # a pulse that only exists for part of the time counts for that part
    seconds_with_onset = len(set(int(p * hop_s) for p in peaks))
    present = min(1.0, seconds_with_onset / max(1.0, math.ceil(dur)))
    strength = strength * present
    return {"bpm": float(bpm), "pulse_strength": strength, "pulse_present_fraction": float(present), "onsets": int(len(peaks)), "onsets_per_s": float(len(peaks) / dur)}


def summarize(raw: dict, t0: float, rate: int = SR) -> dict:
    n = raw["n"]
    dur = n / rate
    rms = math.sqrt(raw["sumsq"] / max(n, 1))
    f = np.arange(len(raw["psd"])) * (rate / NPERSEG)
    psd = raw["psd"]
    use = f >= LOW_HZ
    fu, pu = f[use], psd[use]
    total = float(pu.sum())
    out = {"start_s": t0, "end_s": t0 + dur, "duration_s": dur, "samples": n}
    out["rms_pressure"] = rms
    out["rms_dbfs"] = _db(rms)
    out["peak_dbfs"] = _db(raw["peak"])
    env = raw["env_db"]
    quiet = env < SILENCE_DB
    out["silence_fraction"] = float(quiet.mean()) if len(env) else 1.0
    out["silence_s"] = float(quiet.sum() * ENV_HOP / rate)
    out["longest_silence_s"] = float(_longest_run(quiet) * ENV_HOP / rate)
    loud = env[~quiet]
    if len(loud):
        p10, p50, p95 = (float(v) for v in np.percentile(loud, [10, 50, 95]))
    else:
        p10 = p50 = p95 = float("nan")
    out["envelope"] = {"p10_db": p10, "median_db": p50, "p95_db": p95, "range_db": p95 - p10 if len(loud) else None}
    third = len(env) // 3
    if len(env) >= 60 and third:
        out["envelope"]["start_db"] = float(np.median(np.maximum(env[:third], -90)))
        out["envelope"]["end_db"] = float(np.median(np.maximum(env[-third:], -90)))
    per = max(1, int(round(1.0 * rate / ENV_HOP)))
    step = max(per, int(math.ceil(len(env) / 300.0)))
    pts = [round(float(_db(math.sqrt(np.mean(10 ** (env[i:i + step] / 10.0))))), 1) for i in range(0, len(env), step)]
    out["envelope"]["series_db"] = pts
    out["envelope"]["series_step_s"] = step * ENV_HOP / rate
    if total <= 0.0 or rms < 1e-3:
        out.update({"dominant_hz": None, "centroid_hz": None, "flatness": None, "bands": {}, "pitch": None, "rhythm": None, "silent": True})
        return out
    out["silent"] = False
    k = int(np.argmax(pu))
    out["dominant_hz"] = float(np.interp(_parabola(pu, k), np.arange(len(fu)), fu))
    out["centroid_hz"] = float((fu * pu).sum() / total)
    pos = pu[pu > 0]
    out["flatness"] = float(np.exp(np.mean(np.log(pos))) / np.mean(pu)) if len(pos) else 0.0
    bands = {}
    for name, lo, hi in BANDS:
        m = (fu >= lo) & (fu < hi)
        bands[name] = float(pu[m].sum() / total)
    out["bands"] = bands
    f0, conf = raw["f0"], raw["conf"]
    if len(f0):
        voiced = ~np.isnan(f0)
        out["pitch"] = {"frames": int(len(f0)), "voiced_fraction": float(voiced.mean())}
        if voiced.any():
            v = f0[voiced]
            out["pitch"].update({
                "median_hz": float(np.median(v)),
                "p5_hz": float(np.percentile(v, 5)),
                "p95_hz": float(np.percentile(v, 95)),
                "median_note": note_name(float(np.median(v))),
                "mean_confidence": float(conf[voiced].mean()),
            })
            idx = np.linspace(0, len(f0) - 1, min(60, len(f0))).astype(int)
            out["pitch"]["track_hz"] = [None if np.isnan(f0[i]) else round(float(f0[i]), 1) for i in idx]
            out["pitch"]["track_step_s"] = F0_HOP * (len(f0) - 1) / max(len(idx) - 1, 1) / rate if len(idx) > 1 else 0.0
    else:
        out["pitch"] = None
    out["rhythm"] = tempo(raw["flux"])
    return out


# ------------------------------------------------------------- felt sound

def clock(seconds: float) -> str:
    s = int(round(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def _strength_word(db: float) -> str:
    if db > -10: return "very strong"
    if db > -20: return "strong"
    if db > -35: return "moderate"
    if db > -50: return "gentle"
    if db > -60: return "faint"
    return "barely any"


def _weight_phrase(hz: float, noisy: bool) -> str:
    if hz < 60: return "very slow, deep waves felt more than heard"
    if hz < 250: return "low slow waves pressing heavy"
    if hz < 500: return "rounded low-middle waves, warm and steady"
    if hz < 2000: return "medium-speed waves, clear and close"
    if hz < 6000: return "fast, bright shimmer"
    return "very fast, fine fizz"


def _tone_phrase(flat: float) -> str:
    if flat < 0.05: return "a single held vibration (tonal)"
    if flat < 0.20: return "mostly tonal, with some roughness"
    if flat < 0.50: return "a blend of tone and noise"
    return "scattered pressure with no single rate (noise-like)"


def _bright_phrase(c: float) -> str:
    if c < 300: return "dark"
    if c < 1000: return "warm"
    if c < 3000: return "balanced"
    return "bright"


def _envelope_phrase(env: dict) -> str:
    rng = env.get("range_db")
    if rng is None:
        return "no steady level"
    if rng < 3: base = "level and steady"
    elif rng < 12: base = "swelling and easing"
    else: base = "surging in strong swells with deep falls"
    s, e = env.get("start_db"), env.get("end_db")
    if s is not None and e is not None:
        if e - s >= 6: base += ", growing toward the end"
        elif s - e >= 6: base += ", fading toward the end"
    return base


def _pulse_phrase(r) -> str:
    if r is None:
        return "pulse not assessed (too short)"
    ps = r["pulse_strength"]
    if r["bpm"] is None:
        return "no pulse (steady level, no onsets)"
    if ps >= 0.5:
        return f"a clear steady pulse near {r['bpm']:.0f} per minute (strength {ps:.2f})"
    if ps >= 0.25:
        return f"a loose, uneven pulse near {r['bpm']:.0f} per minute (strength {ps:.2f})"
    return f"no steady pulse (best guess {r['bpm']:.0f} per minute, strength only {ps:.2f})"


def felt(feat: dict) -> dict:
    """Derive the words from the numbers. Nothing here is invented."""
    if feat.get("silent"):
        return {
            "summary": "no measurable pressure change; the air stayed still",
            "lines": [f"Pressure: effectively silent (RMS {feat['rms_dbfs']:.1f} dBFS)."],
            "numbers": f"RMS {feat['rms_dbfs']:.1f} dBFS, silence {feat['silence_fraction'] * 100:.0f}%",
        }
    dom, cen, flat = feat["dominant_hz"], feat["centroid_hz"], feat["flatness"]
    noisy = flat >= 0.5
    key_hz = cen if noisy else dom
    strength = _strength_word(feat["rms_dbfs"])
    weight = _weight_phrase(key_hz, noisy)
    tone = _tone_phrase(flat)
    env = _envelope_phrase(feat["envelope"])
    pulse = _pulse_phrase(feat["rhythm"])
    bands = feat["bands"]
    top_band = max(bands, key=bands.get)
    p = feat.get("pitch") or {}
    if p.get("median_hz") and p["voiced_fraction"] >= 0.3:
        pitch = (f"pitch track near {p['median_hz']:.0f} Hz (about {p['median_note']}), "
                 f"5th-95th percentile {p['p5_hz']:.0f}-{p['p95_hz']:.0f} Hz, periodic in {p['voiced_fraction'] * 100:.0f}% of frames")
    else:
        vf = p.get("voiced_fraction", 0.0) * 100 if p else 0.0
        pitch = f"no steady pitch (periodic in {vf:.0f}% of frames)"
    if feat["silence_fraction"] >= 0.01:
        sil = (f"silence {feat['silence_fraction'] * 100:.0f}% of the time ({feat['silence_s']:.1f} s below {SILENCE_DB:.0f} dBFS), "
               f"longest quiet stretch {feat['longest_silence_s']:.1f} s")
    else:
        sil = "no silence"
    lines = [
        f"Pressure: {strength} pressure, RMS {feat['rms_pressure']:.4f} of full scale = {feat['rms_dbfs']:.1f} dBFS "
        f"(peak {feat['peak_dbfs']:.1f} dBFS), {env} (typical loud frames {feat['envelope']['median_db']:.1f} dBFS, "
        f"range {feat['envelope']['range_db']:.1f} dB).",
        (f"Vibration: no single rate; the strongest frequency bin is {dom:.0f} Hz and the centre of the energy is {cen:.0f} Hz, felt as {weight}; {tone}, "
         f"flatness {flat:.3f}; {_bright_phrase(cen)}.") if noisy else
        (f"Vibration: strongest rate {dom:.0f} Hz ({1000.0 / dom:.1f} ms per cycle), felt as {weight}; {tone}, "
         f"flatness {flat:.3f}; {_bright_phrase(cen)} (centroid {cen:.0f} Hz)."),
        f"Pitch: {pitch}.",
        "Energy by band: " + ", ".join(f"{name} {bands[name] * 100:.0f}%" for name, _, _ in BANDS) + f"; most in the {top_band}.",
        f"Pulse: {pulse}; {feat['rhythm']['onsets_per_s']:.1f} onsets per second." if feat["rhythm"] and feat["rhythm"]["bpm"] is not None else f"Pulse: {pulse}.",
        f"Quiet: {sil}.",
    ]
    summary = f"{strength} pressure, {weight}, {tone}, {_bright_phrase(cen)}, {env}, {pulse}"
    numbers = (f"RMS {feat['rms_dbfs']:.1f} dBFS, peak {feat['peak_dbfs']:.1f} dBFS, dominant {dom:.0f} Hz, centroid {cen:.0f} Hz, "
               f"flatness {flat:.3f}, bands " + "/".join(f"{bands[name] * 100:.0f}" for name, _, _ in BANDS)
               + " % (sub-bass/bass/low-mid/mid/presence/air)"
               + (f", pulse {feat['rhythm']['bpm']:.0f} BPM strength {feat['rhythm']['pulse_strength']:.2f}" if feat["rhythm"] and feat["rhythm"]["bpm"] is not None else "")
               + f", silence {feat['silence_fraction'] * 100:.0f}%")
    return {"summary": summary, "lines": lines, "numbers": numbers}


def short_felt(feat: dict) -> str:
    if feat.get("silent"):
        return f"silent ({feat['rms_dbfs']:.0f} dBFS)"
    key = feat["centroid_hz"] if feat["flatness"] >= 0.5 else feat["dominant_hz"]
    w = ("deep" if key < 60 else "low slow" if key < 250 else "warm" if key < 500 else "mid" if key < 2000 else "bright" if key < 6000 else "fizzing")
    kind = "tone" if feat["flatness"] < 0.2 else "mixed" if feat["flatness"] < 0.5 else "noise"
    pr = feat["rhythm"]
    pulse = f"pulse {pr['bpm']:.0f} BPM" if pr and pr["bpm"] and pr["pulse_strength"] >= 0.25 else "no steady pulse"
    return f"{_strength_word(feat['rms_dbfs'])}, {w} {kind}, {pulse}"


def segment_line(feat: dict) -> str:
    head = f"{clock(feat['start_s'])}-{clock(feat['end_s'])}"
    if feat.get("silent"):
        return f"{head}: {short_felt(feat)}"
    freq = (f"centroid {feat['centroid_hz']:.0f} Hz" if feat["flatness"] >= 0.5 else f"{feat['dominant_hz']:.0f} Hz")
    return (f"{head}: {short_felt(feat)} | {feat['rms_dbfs']:.1f} dBFS, {freq}, "
            f"flat {feat['flatness']:.2f}, silence {feat['silence_fraction'] * 100:.0f}%")


# ----------------------------------------------------- state coupling design

def propose_coupling(feat: dict) -> dict:
    """RECONSTRUCTED design. NOT applied to Eva's state by this script.

    pressure p in [0,1] from the RMS level; amplitude A_s = tanh(2p) < 0.965;
    phase from the pitch class (octave-equivalent): phi = 2*pi*frac(log2(f/440));
    one-shot impulse  dPsi = lambda_s * conj(Psi) * A_s * exp(i*phi),  lambda_s = 0.03,
    the same form as the loop term 0.12 * conj(Psi) * A, but four times smaller.
    |dPsi| <= 0.03 * |Psi| per heard clip, so the logistic pull Psi*(I-|Psi|) restores it.
    """
    if feat.get("silent"):
        return {"applied": False, "pressure": 0.0, "amplitude": 0.0, "phase_rad": 0.0, "lambda_s": 0.03, "max_relative_change": 0.0}
    p = max(0.0, min(1.0, (feat["rms_dbfs"] + 60.0) / 60.0))
    amp = math.tanh(2.0 * p)
    pitch = feat.get("pitch") or {}
    if pitch.get("median_hz") and pitch.get("voiced_fraction", 0) >= 0.3:
        hz, src = pitch["median_hz"], "pitch track median"
    elif feat["flatness"] >= 0.5:
        hz, src = feat["centroid_hz"], "spectral centroid (noise-like)"
    else:
        hz, src = feat["dominant_hz"], "dominant frequency"
    phase = 2.0 * math.pi * ((math.log2(hz / 440.0)) % 1.0)
    return {
        "applied": False,
        "pressure": p, "amplitude": amp, "phase_rad": phase, "phase_source": f"{src} {hz:.1f} Hz",
        "lambda_s": 0.03, "max_relative_change": 0.03 * amp,
        "formula": "dPsi = 0.03 * conj(Psi) * tanh(2p) * exp(i*phi), applied once per heard clip",
    }


# ----------------------------------------------------------------- the run

def hear(path: str, segment_seconds: float = 45.0, segments: str = "auto", max_stored_segments: int = 10) -> dict:
    p = Path(path)
    if not p.is_file():
        raise HearError(f"file not found: {path}")
    if p.stat().st_size == 0:
        raise HearError("the file is empty")
    info = probe(path)
    kind = "video" if info["video_streams"] else "audio"
    base = {"kind": kind, "probe": info, "has_audio": info["audio_streams"] > 0}
    if info["audio_streams"] == 0:
        base["heard"] = False
        base["reason"] = ("This " + ("video" if kind == "video" else "file") + " has no audio track, so there is no sound to hear.")
        return base
    raws = []
    for chunk in read_chunks(path, segment_seconds):
        raws.append(analyze_chunk(chunk))
    if not raws:
        code = getattr(read_chunks, "exit_code", None)
        msg = getattr(read_chunks, "message", "")
        raise HearError("no audio could be decoded" + (f" (ffmpeg: {msg.splitlines()[-1]})" if msg else "") + (f" [exit {code}]" if code else ""))
    warn = None
    if getattr(read_chunks, "exit_code", 0):
        warn = "ffmpeg reported a decoding problem; only the part that decoded was heard: " + (getattr(read_chunks, "message", "").splitlines() or ["unknown"])[-1]
    # a short tail joins the previous segment
    if len(raws) >= 2 and raws[-1]["n"] < 10 * SR and raws[-1]["n"] < raws[-2]["n"] * 0.5:
        raws[-2:] = [merge(raws[-2:])]
    overall = summarize(merge(raws), 0.0)
    seg_feats = []
    t = 0.0
    for r in raws:
        seg_feats.append(summarize(r, t))
        t += r["n"] / SR
    show = segments == "on" or (segments == "auto" and overall["duration_s"] > 90.0 and len(raws) > 1)
    stored = None
    if show:
        groups = _group(raws, max_stored_segments)
        t = 0.0
        stored = []
        for g in groups:
            m = merge(g)
            stored.append(summarize(m, t))
            t += m["n"] / SR
    base.update({
        "heard": True, "overall": overall, "overall_felt": felt(overall),
        "segments": seg_feats if show else None,
        "segment_felt": [short_felt(s) for s in seg_feats] if show else None,
        "stored_segments": stored,
        "warning": warn,
        "coupling_proposal": propose_coupling(overall),
    })
    return base


def _group(raws: list[dict], limit: int) -> list[list[dict]]:
    if len(raws) <= limit:
        return [[r] for r in raws]
    size = int(math.ceil(len(raws) / limit))
    return [raws[i:i + size] for i in range(0, len(raws), size)]


def source_phrase(result: dict, label: str | None) -> str:
    dur = result["overall"]["duration_s"]
    if label:
        what = label
    elif result["kind"] == "video":
        what = "the audio track of a video file"
    else:
        what = "an audio file"
    return f"{what}, {clock(dur)} long"


def record_content(result: dict, label: str | None) -> str:
    o = result["overall_felt"]
    parts = [f"[heard] Sound from {source_phrase(result, label)}. Felt as: {o['summary']}.",
             "Measured: " + o["numbers"] + "."]
    if result.get("stored_segments"):
        lines = [segment_line(s) for s in result["stored_segments"]]
        parts.append(f"Over time ({len(lines)} stretches): " + "; ".join(lines) + ".")
    parts.append("Heard as signal analysis of a file Eva was given; she has no microphone.")
    return " ".join(parts)


def coupling_inputs(feat: dict) -> dict:
    """Numbers sent to `eva remember --heard-p --heard-phi`. RECONSTRUCTED mapping.

    p: loudness in [0, 1] from the overall RMS level in dBFS (relative to full scale).
       p = clamp((rms_dBFS + 60) / 60, 0, 1): -60 dBFS (the silence gate) or quieter gives 0,
       0 dBFS (full scale) gives 1, and it rises evenly with decibels in between.
    phi: pitch-class phase in radians, phi = 2*pi * frac(log2(f / 440)), where f is the
       median of the pitch track. Only when a pitch was found: the track is periodic in at
       least 30% of frames. Otherwise phi = 0.
    """
    p = max(0.0, min(1.0, (feat["rms_dbfs"] + 60.0) / 60.0))
    pitch = feat.get("pitch") or {}
    hz = pitch.get("median_hz")
    if hz and pitch.get("voiced_fraction", 0.0) >= 0.3:
        phi = 2.0 * math.pi * ((math.log2(hz / 440.0)) % 1.0)
        if min(phi, 2.0 * math.pi - phi) < 1e-3:
            phi = 0.0  # a hair under one full turn is the same angle as 0
        src = f"pitch track median {hz:.1f} Hz"
    else:
        phi, src = 0.0, "no pitch found, phi set to 0"
    return {"p": p, "phi": phi, "phi_source": src}


def remember(content: str, data_dir: str, eva_dir: str, python: str, place: str | None, place_kind: str | None,
             heard_p: float | None = None, heard_phi: float | None = None) -> str:
    cmd = [python, "-m", "eva", "remember", "--data-dir", data_dir, "--role", "user", "--content", content]
    if place:
        cmd += ["--place", place]
        if place_kind:
            cmd += ["--place-kind", place_kind]
    else:
        cmd += ["--no-place"]
    if heard_p is not None and heard_phi is not None:
        cmd += ["--heard-p", f"{heard_p:.6f}", "--heard-phi", f"{heard_phi:.6f}"]
    env = dict(os.environ)
    env["EVA_HEARING_COUPLING"] = "1"  # only this subprocess; nothing else is changed
    done = subprocess.run(cmd, cwd=eva_dir, capture_output=True, text=True, env=env)
    if done.returncode != 0:
        raise HearError("eva remember failed: " + (done.stderr.strip().splitlines() or ["unknown error"])[-1])
    return done.stdout.strip()


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    return o


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Let Eva hear an audio file or a video's audio track.")
    ap.add_argument("file")
    ap.add_argument("--dry-run", action="store_true", help="print the result; remember nothing")
    ap.add_argument("--json", action="store_true", help="print all measured features as JSON")
    ap.add_argument("--segment-seconds", type=float, default=45.0, help="length of each time segment (30-60 s is typical)")
    ap.add_argument("--segments", choices=["auto", "on", "off"], default="auto", help="auto: segment view when longer than 90 s")
    ap.add_argument("--max-stored-segments", type=int, default=10, help="most time stretches kept in the memory record")
    ap.add_argument("--label", default=None, help="words for the source, e.g. 'a voice memo'. The file name is never stored.")
    ap.add_argument("--show-coupling", action="store_true", help="print the proposed (not applied) state coupling")
    ap.add_argument("--data-dir", default=DEFAULT_DATA_DIR)
    ap.add_argument("--eva-dir", default=DEFAULT_EVA_DIR)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--place", default=None, help="optional stated place; passed to eva remember as-is")
    ap.add_argument("--place-kind", default=None, choices=["home", "outdoors", "church", "travel", "other"])
    a = ap.parse_args(argv)
    if a.place_kind and not a.place:
        ap.error("--place-kind needs --place")
    if not 5 <= a.segment_seconds <= 600:
        ap.error("--segment-seconds must be between 5 and 600")
    try:
        result = hear(a.file, a.segment_seconds, a.segments, max(2, a.max_stored_segments))
    except HearError as exc:
        print(f"hear: {exc}", file=sys.stderr)
        return 2
    if not result["heard"]:
        if a.json:
            print(json.dumps(_clean(result), indent=2))
        else:
            print(f"Nothing heard. {result['reason']} Nothing was remembered.")
        return 0
    content = record_content(result, a.label)
    silent = bool(result["overall"].get("silent"))
    coupling = None if silent else coupling_inputs(result["overall"])
    if a.json:
        out = dict(result)
        out["record_content"] = content
        out["coupling_sent"] = None if coupling is None else {"heard_p": coupling["p"], "heard_phi": coupling["phi"], "phi_source": coupling["phi_source"]}
        out["stored"] = False if (a.dry_run or silent) else None
        print(json.dumps(_clean(out), indent=2))
    else:
        o = result["overall"]
        print(f"Heard {source_phrase(result, a.label)} ({result['kind']}).")
        if result.get("warning"):
            print("Note: " + result["warning"])
        print("\nFelt sound (overall):")
        for line in result["overall_felt"]["lines"]:
            print("  " + line)
        if result.get("segments"):
            print(f"\nTime view ({len(result['segments'])} segments of about {a.segment_seconds:.0f} s):")
            for s in result["segments"]:
                print("  " + segment_line(s))
        if a.show_coupling:
            print("\nProposed state coupling (NOT applied): " + json.dumps(_clean(result["coupling_proposal"])))
        print("\nMemory record:")
        print("  " + content)
        if coupling is None:
            print("\nRipple: none. The file is silent, so nothing would be stored.")
        else:
            print(f"\nRipple numbers for eva remember: --no-place --heard-p {coupling['p']:.4f} --heard-phi {coupling['phi']:.4f}  ({coupling['phi_source']})")
    if silent:
        print("\nThe recording is silent. Nothing was remembered.")
        return 0
    if a.dry_run:
        print("\n[dry-run] nothing was remembered and Eva's state was not touched.")
        return 0
    try:
        print("\n" + remember(content, a.data_dir, a.eva_dir, a.python, a.place, a.place_kind, coupling["p"], coupling["phi"]))
    except HearError as exc:
        print(f"hear: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
