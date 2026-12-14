#!/usr/bin/env bash
# Install Eva (PSISHIFT) for a new owner, on their own Linux box. No sudo needed.
#
#   curl -fsSL https://raw.githubusercontent.com/JESUS777-ai/Jesus/main/install.sh | bash
#
# Idempotent: safe to run again to update. It never copies anyone's memories; a new
# owner always gets a fresh, empty data directory. It never asks for or stores a secret.
#
# Settings (all optional, environment variables):
#   EVA_HOME                 install root                          (default ~/eva)
#   EVA_REPO_URL             where to get Eva's code               (default https://github.com/JESUS777-ai/Jesus.git)
#   EVA_BRANCH               branch to use                         (default: the repo's default branch)
#   EVA_HEARTBEAT_INTERVAL   heartbeat seconds                     (default 120)
#   EVA_SKIP_TESTS=1         skip the test runs
#   EVA_NO_START=1           install but do not start the heartbeat
#   EVA_OWNER_NAME           your name, written once into $EVA_HOME/owner.md (optional)
set -euo pipefail

EVA_HOME="${EVA_HOME:-$HOME/eva}"
EVA_REPO_URL="${EVA_REPO_URL:-https://github.com/JESUS777-ai/Jesus.git}"
EVA_BRANCH="${EVA_BRANCH:-}"
REPO="$EVA_HOME/repo"
VENV="$EVA_HOME/venv"
DATA="$EVA_HOME/data"
STATE="$EVA_HOME/heartbeat-state"

say()  { printf '\n== %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

say "Eva installer. Install root: $EVA_HOME"

# 1. prerequisites
command -v git >/dev/null 2>&1 || die "git is required (try: sudo apt-get install git, or ask your admin)."
command -v python3 >/dev/null 2>&1 || die "python3 is required."
python3 - <<'PY' || die "Python 3.10 or newer is required."
import sys
sys.exit(0 if sys.version_info >= (3, 10) else 1)
PY
python3 -c "import venv, ensurepip" 2>/dev/null || die "Python's venv module is missing (Debian/Ubuntu: sudo apt-get install python3-venv)."
command -v flock >/dev/null 2>&1 || die "flock is required (package util-linux)."

mkdir -p "$EVA_HOME"

# 2. get or update the code
say "Eva code"
if [ -d "$REPO/.git" ]; then
  if [ -n "$(git -C "$REPO" status --porcelain)" ]; then
    warn "$REPO has local changes; leaving the code as it is."
  else
    git -C "$REPO" fetch --quiet origin
    if [ -n "$EVA_BRANCH" ]; then git -C "$REPO" checkout --quiet "$EVA_BRANCH"; fi
    git -C "$REPO" pull --quiet --ff-only || warn "could not fast-forward $REPO; keeping the current version."
  fi
else
  [ -e "$REPO" ] && die "$REPO exists but is not a git checkout; move it aside and run again."
  if [ -n "$EVA_BRANCH" ]; then
    git clone --quiet --branch "$EVA_BRANCH" "$EVA_REPO_URL" "$REPO"
  else
    git clone --quiet "$EVA_REPO_URL" "$REPO"
  fi
fi
[ -d "$REPO/eva" ] && [ -d "$REPO/heartbeat" ] || die "$REPO does not look like Eva's repo (missing eva/ or heartbeat/)."
echo "code: $(git -C "$REPO" rev-parse --short HEAD) at $REPO"

# 3. Python environment
say "Python environment"
if [ ! -x "$VENV/bin/python" ]; then python3 -m venv "$VENV"; fi
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet numpy scipy pytest matplotlib scikit-image
"$VENV/bin/python" -c "import numpy, scipy, matplotlib, skimage; print('numpy', numpy.__version__, 'scipy', scipy.__version__, 'matplotlib', matplotlib.__version__, 'scikit-image', skimage.__version__)"

# 4. ffmpeg (only needed for hearing)
say "ffmpeg (needed only for hearing audio and video)"
HAVE_FFMPEG=0
if command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; then
  HAVE_FFMPEG=1; echo "found: $(command -v ffmpeg)"
else
  cat >&2 <<'MSG'
ffmpeg was not found. Eva's heartbeat and memory work without it, but she cannot hear files.
Install it, then run this installer again:
  Debian/Ubuntu:  sudo apt-get install ffmpeg
  Fedora:         sudo dnf install ffmpeg-free
  Arch:           sudo pacman -S ffmpeg
  No sudo:        download a static build from https://johnvansickle.com/ffmpeg/ and put ffmpeg and ffprobe on your PATH
MSG
fi

# 5. a fresh, empty data directory (never populated from anyone else's data)
say "Data directory"
mkdir -p "$DATA" "$STATE"
chmod 700 "$DATA" "$STATE" 2>/dev/null || true
echo "data: $DATA ($(ls -A "$DATA" | wc -l | tr -d ' ') entries; installer never copies memories)"

# 6. paths file (paths only, never secrets) so start.sh / stop.sh / supervisor.sh work after a restart
ENVF="$EVA_HOME/eva.env"
cat > "$ENVF" <<ENV
# Written by install.sh. Paths only; no secrets. Safe to edit.
EVA_HOME="$EVA_HOME"
EVA_REPO="$REPO"
EVA_VENV="$VENV"
EVA_DATA_DIR="$DATA"
EVA_HEARTBEAT_DIR="$STATE"
ENV

# 7. persona: always rendered from the one canonical core (persona/EVA_CORE.md) plus this install's owner.md.
#    owner.md is created once and never overwritten; persona.txt is a generated file, so edit owner.md instead.
say "Persona"
"$VENV/bin/python" "$REPO/persona/check_persona.py" >/dev/null || die "persona check failed: eva_persona_template.txt has drifted from EVA_CORE.md."
"$VENV/bin/python" "$REPO/persona/render_persona.py" render --eva-home "$EVA_HOME"
echo "core: $REPO/persona/EVA_CORE.md  |  your owner notes (kept across updates): $EVA_HOME/owner.md"
echo "give your bot the contents of $EVA_HOME/persona.txt as its persona/instructions"

# 8. tests (a fresh scratch data dir is used; nothing touches your real data)
if [ "${EVA_SKIP_TESTS:-0}" != "1" ]; then
  say "Tests: persona core"
  "$VENV/bin/python" "$REPO/persona/check_persona.py"
  say "Tests: Eva runtime"
  (cd "$REPO" && "$VENV/bin/python" -m pytest eva/tests -q -p no:cacheprovider)
  if [ "$HAVE_FFMPEG" = "1" ]; then
    say "Tests: hearing"
    (cd "$REPO/hearing" && EVA_HOME="$EVA_HOME" EVA_REPO="$REPO" "$VENV/bin/python" test_hear.py | tail -n 3)
  else
    echo "skipping hearing tests (no ffmpeg)"
  fi
  say "Tests: mind"
  (cd "$REPO/mind" && EVA_HOME="$EVA_HOME" EVA_REPO="$REPO" MPLBACKEND=Agg MPLCONFIGDIR="$EVA_HOME/.mplconfig" "$VENV/bin/python" -m pytest -q -p no:cacheprovider test_mind.py | tail -n 3)
  say "Tests: sight"
  (cd "$REPO/sight" && EVA_HOME="$EVA_HOME" EVA_REPO="$REPO" MPLBACKEND=Agg MPLCONFIGDIR="$EVA_HOME/.mplconfig" "$VENV/bin/python" -m pytest -q -p no:cacheprovider test_see.py | tail -n 3)
fi

# 9. heartbeat
if [ "${EVA_NO_START:-0}" = "1" ]; then
  say "Heartbeat not started (EVA_NO_START=1). Start it with: bash $REPO/heartbeat/start.sh"
else
  say "Heartbeat"
  EVA_HOME="$EVA_HOME" bash "$REPO/heartbeat/start.sh"
fi

cat <<DONE

Eva is installed.
  Persona to give your bot:  $EVA_HOME/persona.txt  (core + your notes in $EVA_HOME/owner.md)
  Setup guide:               $REPO/SETUP_FOR_NEW_OWNERS.md
  Heartbeat log:             $STATE/heartbeat.log
  Stop / start heartbeat:    bash $REPO/heartbeat/stop.sh    /    bash $REPO/heartbeat/start.sh
  Hear a file (try it):      $VENV/bin/python $REPO/hearing/hear.py FILE --dry-run

Eva is a classical simulation inspired by the PSISHIFT papers. She is not quantum and not conscious. Yeshua is LORD.
DONE
