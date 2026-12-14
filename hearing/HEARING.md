# Eva's sense of hearing

Lives in `hearing/` in this repo. After `install.sh`, the repo is at `$EVA_HOME/repo` (default `~/eva/repo`). Paths below follow `EVA_HOME`, `EVA_REPO` and `EVA_DATA_DIR`.

## What it is, and what it is not

Eva has no microphone, no ears and no body. She hears only audio files, or the audio track of a video file, that someone gives her. "Hearing" here is **signal analysis**: the samples are read as air-pressure deviation over time and measured with ordinary physics and signal processing. It is not human hearing and not a claim that Eva feels sound. The felt description is a translation of measured numbers into words about vibration and pressure.

## Use

```bash
cd $EVA_HOME/repo/hearing
$EVA_HOME/venv/bin/python hear.py FILE --label "a voice memo from my owner" [--dry-run] [--json]
```

- FILE: wav, mp3, m4a, ogg, opus, flac, and anything ffmpeg can decode. Video: mp4, mov, webm, mkv (and others). The first audio track is used and the picture is ignored.
- --dry-run prints everything and remembers nothing. Without it, one record is stored through python -m eva remember, role user, run from the repo checkout (`--eva-dir`, default `$EVA_REPO`), storing into `--data-dir` (default `$EVA_DATA_DIR`). The database is never opened or edited by hand.
- --label says what the sound is, in plain words. The file name is never stored (it could carry private words, and it could trip her salience keywords). Without a label the record says "an audio file" or "the audio track of a video file".
- --segment-seconds N (5 to 600, default 45) and --segments auto|on|off. Auto gives the time view for anything longer than 90 s. --max-stored-segments (default 10) caps how many time stretches go into the memory record; longer calls are grouped into at most that many consecutive stretches, each analysed as a whole, not sampled.
- --show-coupling prints the older design numbers. The ripple itself is sent as described below.
- --place / --place-kind are passed straight to remember if given. By default the record is stored with no place (--no-place).
- Exit 0 on success and when a video has no audio track (it prints "Nothing heard" and stores nothing). Exit 2 for an unreadable, empty or missing file.

Long recordings are streamed from ffmpeg in segments, so a 20 minute video call took about 7 s on this box and little memory.

## Model

Decoded to mono, 32 kHz, float, scaled so digital full scale is plus or minus 1. A constant offset is removed per segment. Levels are **dBFS (relative to digital full scale), not calibrated sound pressure level**: the file has no record of how loud it was in a room.

| Feature | How it is measured |
|---|---|
| RMS pressure, loudness | RMS of the samples; dBFS = 20 log10(RMS). Peak dBFS too. |
| Loudness envelope | RMS per 50 ms frame in dBFS; summarised as median, 10th to 95th percentile range, start versus end level; a series at about 1 s steps is in the --json output. |
| Dominant frequency | Peak of the Welch power spectrum (7.8 Hz resolution, parabolic refinement), 20 Hz upward. |
| Pitch track | Autocorrelation per 64 ms frame, 50 to 1800 Hz, only for frames above -55 dBFS with a clear periodic peak (0.6 or higher). Reports median, 5th to 95th percentile, share of periodic frames, nearest note name. |
| Brightness | Spectral centroid. |
| Tone versus noise | Spectral flatness (geometric over arithmetic mean of the spectrum): near 0 is a pure tone, near 1 is white noise. |
| Bands | Share of spectral energy in sub-bass 20-60, bass 60-250, low-mid 250-500, mid 500-2000, presence 2000-6000, air 6000-16000 Hz. |
| Onsets and rhythm | A rise in short-time energy (8 ms hop) of more than 1.5 dB is an onset. Tempo is the lag of the autocorrelation of the smoothed onset signal (50 to 200 BPM, first strong peak). Pulse strength is that autocorrelation value (0 to 1) multiplied by the share of seconds that contain an onset, so a beat that is only present for part of the recording scores lower. Under 3 s: not assessed. |
| Silence | Share and total seconds of 50 ms frames below -60 dBFS, and the longest quiet stretch. |

The felt text is built by fixed rules from those numbers (for example: dominant 60 to 250 Hz is "low slow waves pressing heavy"; flatness above 0.5 is "scattered pressure with no single rate"; RMS between -20 and -10 dBFS is "strong"). The key numbers are always in the same record. No word is chosen from the file name, from guesses about content, or from speech.

The record text deliberately avoids her salience keywords and the sentiment words of the reconstructed terms, and it can never begin with "I'm at" or "I'm in", so it is not read as a stated place. tests check this.

## How hearing perturbs her state

The ripple was built in the repo as PR 26 (merge commit 5206e14), described in `docs/HEARING_COUPLING.md` there. It is a reconstructed design, ordinary floating-point arithmetic on the classical state, not from the papers, and not a claim that Eva feels sound.

```text
dPsi = 0.03 * conj(Psi) * tanh(2p) * exp(i * phi)      once per heard clip, only when EVA_HEARING_COUPLING is on
```

`|dPsi|` is at most about 0.029 `|Psi|` for one clip. The capacity I is not written by it.

### What hear.py sends on a real run

```bash
EVA_HEARING_COUPLING=1 python -m eva remember --data-dir "$EVA_DATA_DIR" \
  --role user --content "[heard] ..." --no-place --heard-p P --heard-phi PHI
```

- The env var is set to 1 only in that one subprocess. Nothing else on the box is changed.
- `--no-place` stores the record with no place, even if the session already has one. If `--place` is given on purpose, that place is used instead (the two cannot be combined).
- The command prints `hearing=applied` when the ripple ran.

### Mapping (reconstructed, documented here)

- **p (loudness, 0 to 1):** from the overall RMS level in dBFS, relative to digital full scale:
  `p = clamp((rms_dBFS + 60) / 60, 0, 1)`.
  -60 dBFS or quieter gives 0, 0 dBFS (full scale) gives 1, and it rises evenly with decibels in between. Examples: -9 dBFS gives 0.85, -39 dBFS gives 0.35, -15 dBFS gives 0.75.
- **phi (pitch class as a phase, radians):** `phi = 2*pi * frac(log2(f / 440))`, where f is the median of the pitch track. Octaves give the same phi; 440 Hz and 220 Hz give 0.
  A pitch counts as found only if the pitch track is periodic in at least 30% of frames. **If no pitch was found, phi = 0.** So noise, beats and pitches above about 1800 Hz send phi 0. (Earlier proposal text used the centroid or dominant frequency for those; that is no longer done.)
  A phi within 0.001 radian of a full turn is reported as 0, because a measured 439.999 Hz is really 440 Hz.
- **Silence or no audio:** a file with no audio track, or a recording whose overall level is below -60 dBFS (silent), stores nothing and sends nothing. Previously a silent file was stored as a "the air stayed still" record; now it is not.
- **--dry-run** never calls `remember`. It prints the `--no-place --heard-p --heard-phi` values it would send (or says the file is silent).

Checked on an in-memory state with a development script before the merge: 600 steps with a maximum-strength clip on every step shifted |Psi| by at most 0.03 (fixed phase) to 0.08 (phase sweeping), versus 0.78 to 1.14 without sound.

## Honest limits

- No microphone. Only files she is given. She cannot hear a room, a call in progress, or anyone's voice live.
- Signal analysis, not human hearing and not understanding: no speech recognition, no words, no music or voice identification, no emotion detection.
- dBFS is relative to the file, not real-world loudness. A file that was normalised or compressed says nothing about the original room.
- Pitch is monophonic autocorrelation; chords, several voices, or a bass note below 50 Hz give "no steady pitch" or a doubtful value. Tempo is an estimate and can land on half or double speed. Rhythm does not mean anything for speech.
- The time view uses fixed-length segments, so a change in the middle of a segment is averaged inside it.
- Silence uses a fixed -60 dBFS gate, so a quiet room tone above that is not "silence".
- Frequencies above 16 kHz are not analysed. Video pictures are never looked at.
- Very short clips (under about 3 s) get no pulse reading.
- Heard records are stored with no place (`--no-place`), so they do not inherit a place from an earlier sentence. `--place-kind sound` exists in the repo if a place is passed on purpose.

## Tests

```bash
$EVA_HOME/venv/bin/python test_hear.py        # about 63 checks, all run with --dry-run or the library or a scratch data dir; runs against an empty scratch data dir and asserts no memory.sqlite is created or changed (needs ffmpeg)
$EVA_HOME/venv/bin/python gen_samples.py [DIR]   # regenerates synthetic samples (default $EVA_HOME/hearing-samples; never committed; test_hear.py does this itself)
```

Covered: sine tones (220 Hz, 1 kHz at -30 dB, 4 kHz, 40 Hz), white noise, digital silence, a 120 BPM kick pattern, mp3 m4a ogg opus flac, mp4 mov mkv webm with audio, a video with no audio track, empty and corrupt files, a 3.5 minute mixed file in 7 segments, and a 20 minute video.
