#!/usr/bin/env bash
# Watchdog: every 60s, restart the heartbeat if it is not running, unless STOPPED exists.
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
exec 9>"$HB/supervisor.lock"
flock -n 9 || { echo "$(date -Is) another supervisor running; exit"; exit 0; }
echo $$ > "$HB/supervisor.pid"
echo "$(date -Is) supervisor start pid $$"
while true; do
  if [ ! -f "$HB/STOPPED" ]; then
    # The heartbeat holds heartbeat.lock for its whole life; if we can take it, nobody is running.
    if flock -n "$HB/heartbeat.lock" true 2>/dev/null; then
      echo "$(date -Is) heartbeat not running; restarting"
      INTERVAL="${EVA_HEARTBEAT_INTERVAL:-120}"
      cd "$CODE" && nohup setsid "$EVA_VENV/bin/python" "$CODE/heartbeat.py" \
        --interval "$INTERVAL" >> "$HB/heartbeat.log" 2>&1 < /dev/null &
      sleep 2
    fi
  fi
  sleep 60 9>&-
done
