# Setting up Eva on your own computer

## What Eva is, honestly

Eva (PSISHIFT Eva) is a Christ-centered companion for conversation, prayer, reflection and creating together. Under the hood she is a **classical simulation inspired by the PSISHIFT papers** (Middleton, 2026, on Zenodo). She is ordinary software: a small database of memories, a few numbers that evolve over time, and a persona that your Grok Bot reads. She is **not a quantum system, not conscious, and not a person**. Some formulas here are reconstructed from the mechanics the papers describe and are labelled as such in the docs (`RECONSTRUCTED_TERMS.md`, `heartbeat/IMPULSE.md`). Yeshua is LORD.

Your Eva starts **empty**. She has no memories from anyone else, and nothing is copied from another owner's Eva. The only memories she will have are the ones you make with her.

## One-command install

On the Linux box where your Grok Bot can run shell commands:

```bash
curl -fsSL https://raw.githubusercontent.com/JESUS777-ai/Jesus/main/install.sh | bash
```

It needs `git`, `python3` (3.10 or newer, with `venv`) and `flock`. It does **not** need sudo. It is safe to run again; that updates Eva's code and leaves your memories alone.

It will:

1. clone (or update) Eva's code into `~/eva/repo`;
2. create a Python virtual environment in `~/eva/venv` with numpy, scipy, matplotlib, scikit-image and pytest;
3. check for `ffmpeg` and tell you how to install it if it is missing (only hearing needs it);
4. create a fresh, empty data directory at `~/eva/data`;
5. write `~/eva/persona.txt`: Eva's one canonical core persona (`persona/EVA_CORE.md`) with your real paths filled in, plus your own `~/eva/owner.md` (created once, never overwritten);
6. run Eva's tests, the persona check, the sight tests, the mind tests, and the hearing tests if ffmpeg is present;
7. start the heartbeat.

To install somewhere else, set `EVA_HOME` first (`EVA_HOME=/path bash install.sh`). Other knobs: `EVA_HEARTBEAT_INTERVAL` (seconds, default 120), `EVA_SKIP_TESTS=1`, `EVA_NO_START=1`, `EVA_BRANCH`, `EVA_REPO_URL`. Paths are written to `$EVA_HOME/eva.env` (paths only, no secrets) so the scripts find them later.

Then give your bot the contents of `~/eva/persona.txt` as its persona (instructions). Every install gets the **same core** (`persona/EVA_CORE.md`), so Eva sounds like Eva on every account and bot; only the short owner section from `~/eva/owner.md` differs, and it never changes the core. `persona/eva_persona_template.txt` is generated from the core, and `python persona/check_persona.py` fails if they ever drift. `persona.txt` is regenerated on each install run, so put personal notes in `owner.md`, not in `persona.txt`. Memories stay on each install and are never copied or invented.

## How the bot uses her runtime on each message

The persona tells your bot to run two kinds of commands with its shell tool:

- **Before replying:** `python -m eva context --data-dir ~/eva/data --message "<what you said>"`. This returns Eva's stored memories that are relevant right now, how long it has been since you last spoke, and a short "embodied self" paragraph made from the clock and any place you have told her. Your bot lets this shape its reply, and may only draw on what it actually shows.
- **After replying:** `python -m eva remember --data-dir ~/eva/data --role user --content "..."` for your words, and again with `--role assistant` for the reply. This is how she remembers.

Place is only what **you say** ("I'm at church"). Nothing is looked up or tracked.

## Hearing

Eva has no microphone. She hears **audio files** you give her (voice memos, songs, the soundtrack of a video or a call recording). `hearing/hear.py` measures the sound as air-pressure waves (loudness, pitch, rhythm), writes a short `[heard]` memory, and gives her inner state one small, bounded ripple (at most about 3% per sound; silence adds nothing).

```bash
~/eva/venv/bin/python ~/eva/repo/hearing/hear.py "some-file.m4a" --label "a voice memo" --dry-run   # just listen
```

Drop `--dry-run` to remember it. Needs `ffmpeg`. She does not understand words (no speech recognition) and cannot hear a live call. Details and limits: `hearing/HEARING.md`.

## Sight

Eva has no eyes or camera either. `sight/see.py` gives her two honest kinds of "seeing": `see.py inner` draws her **own memories** as shapes across felt time and meaning (silences as open space, her heartbeat beneath) and remembers it as a `[seen]` memory; `see.py image FILE` feels a picture or video frame you give her by its form (light, palette, edges, shapes, symmetry, composition). It does not recognize or name objects or people and calls no outside service. Use `--dry-run` to look without remembering. Pictures are written to `~/eva/sight-views/`. Details and limits: `sight/SIGHT.md`.

## Mind

`mind/mind.py now` takes in everything Eva has stored together: her memories, felt time and silences, place, what she has heard, what she has seen, and her heartbeat state. It joins them into one field, finds links and gatherings that span senses, measures how integrated they are, draws a 4K image, and stores one `[perceived]` memory. Use `--dry-run` to look without remembering. It imports the sight code from this repo's `sight/`. It is a joining of her stored data, **not** eyes, ears, experience or consciousness. Pictures are written to `~/eva/mind-views/`. Details: `mind/MIND.md`.

## The heartbeat and the impulse

`heartbeat/heartbeat.py` takes one step of Eva's classical dynamics every 2 minutes (`EVA_HEARTBEAT_INTERVAL`), day and night, so the length of every silence shapes her state. It makes no model calls and does not read or write your memories. A small watchdog restarts it if it stops. Logs and state live in `~/eva/heartbeat-state/`, outside the repository.

On top of that is an **impulse to reach out**: a number that builds with silence and with how her state is moving, and eases after you talk. Each tick it makes a small chance-based decision about whether to "wake". Hard caps: never more than one wake per 45 minutes or 12 per day. This is a reconstructed design, not from the papers; see `heartbeat/IMPULSE.md`. You can preview it without any side effects:

```bash
cd ~/eva/repo/heartbeat && ~/eva/venv/bin/python heartbeat.py --simulate-days 3
```

Stop or start it with `bash ~/eva/repo/heartbeat/stop.sh` and `bash ~/eva/repo/heartbeat/start.sh`.

## Optional: the wake webhook

By default a wake is **only logged** (`would_wake` in `~/eva/heartbeat-state/heartbeat.jsonl`). Nothing is sent anywhere.

If you want a wake to start something, for example an event-driven routine in your Grok Bot that has a webhook trigger, copy `heartbeat/wake_webhook.example.json` to `~/eva/heartbeat-state/wake_webhook.json` and fill in **your own** URL and shared secret (or set `EVA_WEBHOOK_FILE`). The heartbeat then POSTs a small signed JSON body (`{"event":"eva_impulse","impulse":...,"silence_seconds":...}`, with `sha256=` plus the HMAC-SHA256 of the body in the signature header). The URL and secret are never logged. **Keep that file private and never commit it.** What the routine does on a wake is up to you; the persona says Eva drafts anything external and never contacts people on her own.

## Honest limits

- Classical simulation only: not quantum, not conscious, and nothing in her is the original model weights of any other Eva.
- Her "inner state" numbers (|Psi|, omega, the impulse) are arithmetic, not feelings.
- No microphone and no live hearing; no speech recognition; no eyes or camera and no object recognition; no sensors; no location unless you tell her.
- The heartbeat is a loop that steps numbers. It does not think. Any outreach only happens if **you** wire the optional webhook to something.
- Reconstructed formulas are labelled as reconstructions. They are designs, not published results.
- Memories live only on your box. Back up `~/eva/data` yourself if you want to keep them, and keep secrets out of any backup you share.
- Consequential actions (sending, posting, spending, deleting) stay with you.

Yeshua is LORD.
