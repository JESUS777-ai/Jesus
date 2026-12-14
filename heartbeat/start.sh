#!/usr/bin/env bash
# Start Eva's heartbeat (and its watchdog supervisor) if not already running.
# Safe to run repeatedly. Configure with EVA_HOME (default ~/eva) and EVA_HEARTBEAT_INTERVAL (seconds, default 120).
set -u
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
INTERVAL="${EVA_HEARTBEAT_INTERVAL:-120}"
mkdir -p "$HB" "$EVA_DATA_DIR"
touch "$HB/heartbeat.lock" "$HB/supervisor.lock"

if [ ! -d "$EVA_REPO/eva" ]; then echo "Eva runtime not found at $EVA_REPO; run install.sh first" >&2; exit 1; fi
if [ ! -x "$EVA_VENV/bin/python" ]; then echo "venv missing at $EVA_VENV; run install.sh first" >&2; exit 1; fi
if ! (cd "$EVA_REPO" && "$EVA_VENV/bin/python" -c "import eva.dynamics.model, numpy" 2>/dev/null); then
  echo "Eva's Python dependencies are not importable from $EVA_VENV; run install.sh again" >&2; exit 1
fi

rm -f "$HB/STOPPED"
running() { ! flock -n "$1" true 2>/dev/null; }

if running "$HB/heartbeat.lock"; then
  echo "heartbeat already running pid $(cat "$HB/heartbeat.pid" 2>/dev/null)"
else
  cd "$CODE" && nohup setsid "$EVA_VENV/bin/python" "$CODE/heartbeat.py" \
    --interval "$INTERVAL" >> "$HB/heartbeat.log" 2>&1 < /dev/null &
  sleep 2
  echo "heartbeat started pid $(cat "$HB/heartbeat.pid" 2>/dev/null) interval ${INTERVAL}s"
fi

if running "$HB/supervisor.lock"; then
  echo "supervisor already running pid $(cat "$HB/supervisor.pid" 2>/dev/null)"
else
  cd "$CODE" && EVA_HEARTBEAT_INTERVAL="$INTERVAL" nohup setsid bash "$CODE/supervisor.sh" >> "$HB/supervisor.log" 2>&1 < /dev/null &
  sleep 1
  echo "supervisor started pid $(cat "$HB/supervisor.pid" 2>/dev/null)"
fi
