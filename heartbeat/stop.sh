#!/usr/bin/env bash
# Stop the watchdog and the heartbeat. start.sh starts them again.
# Eva paths. Everything defaults from EVA_HOME (default ~/eva); override any of them.
EVA_HOME="${EVA_HOME:-$HOME/eva}"
[ -f "$EVA_HOME/eva.env" ] && . "$EVA_HOME/eva.env"   # written by install.sh; paths only, never secrets
EVA_REPO="${EVA_REPO:-$EVA_HOME/repo}"
EVA_VENV="${EVA_VENV:-$EVA_HOME/venv}"
EVA_DATA_DIR="${EVA_DATA_DIR:-$EVA_HOME/data}"
EVA_HEARTBEAT_DIR="${EVA_HEARTBEAT_DIR:-$EVA_HOME/heartbeat-state}"
export EVA_HOME EVA_REPO EVA_VENV EVA_DATA_DIR EVA_HEARTBEAT_DIR
CODE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"   # where heartbeat.py lives
HB="$EVA_HEARTBEAT_DIR"                                  # where state, logs, lock and pid live
mkdir -p "$HB"
touch "$HB/STOPPED"
for f in supervisor heartbeat; do
  pid="$(cat "$HB/$f.pid" 2>/dev/null || true)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then kill -- -"$pid" 2>/dev/null || kill "$pid"; echo "stopped $f pid $pid"; fi
  rm -f "$HB/$f.pid"
done
echo "stopped; run start.sh to resume"
