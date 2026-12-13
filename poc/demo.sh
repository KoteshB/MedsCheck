#!/bin/bash
# Start or stop the MedsCheck demo (API on port 8000, web app on port 5173).
#
#   ./demo.sh start   run both servers in this terminal (Ctrl+C stops both)
#   ./demo.sh stop    stop them from another terminal
#
# Output goes to the terminal only. No log files are written, so that no
# medicine list is ever saved.

cd "$(dirname "$0")" || exit 1
PID_FILE=".demo.pid"
API_PID=""
WEB_PID=""

# Prints the PID of a running "demo.sh start", if there is one.
running_pid() {
  [ -f "$PID_FILE" ] || return 1
  pid=$(cat "$PID_FILE")
  ps -p "$pid" -o command= 2>/dev/null | grep -q "demo\.sh" || return 1
  echo "$pid"
}

cleanup() {
  trap - INT TERM HUP EXIT
  echo
  echo "Stopping the demo..."
  [ -n "$API_PID" ] && kill "$API_PID" 2>/dev/null
  [ -n "$WEB_PID" ] && kill "$WEB_PID" 2>/dev/null
  wait 2>/dev/null
  rm -f "$PID_FILE"
  echo "Stopped."
}

start() {
  if pid=$(running_pid); then
    echo "The demo is already running (PID $pid). Run: $0 stop"
    exit 1
  fi
  for port in 8000 5173; do
    if lsof -nP -iTCP:$port -sTCP:LISTEN >/dev/null 2>&1; then
      echo "Port $port is in use. Close whatever is using it:"
      lsof -nP -iTCP:$port -sTCP:LISTEN
      exit 1
    fi
  done
  if [ ! -x api/.venv/bin/uvicorn ] || [ ! -x web/node_modules/.bin/vite ]; then
    echo "Packages are not installed. See \"Run\" in poc/README.md."
    exit 1
  fi

  echo $$ > "$PID_FILE"
  trap cleanup EXIT
  trap 'exit 0' INT TERM HUP

  # Keys come from api/.env when it exists (D17); variables set in the shell win.
  ENV_ARGS=""
  if [ -f api/.env ]; then
    ENV_ARGS="--env-file .env"
    echo "Loading settings from api/.env"
  fi
  # shellcheck disable=SC2086
  (cd api && exec .venv/bin/uvicorn main:app --port 8000 --no-access-log $ENV_ARGS) &
  API_PID=$!
  (cd web && exec node_modules/.bin/vite --port 5173 --strictPort) &
  WEB_PID=$!

  echo "Open http://localhost:5173 (press Ctrl+C here to stop)"

  # If either server exits, stop the other one too.
  while kill -0 "$API_PID" 2>/dev/null && kill -0 "$WEB_PID" 2>/dev/null; do
    sleep 1
  done
  echo "A server stopped unexpectedly. See the messages above."
  exit 1
}

stop() {
  if ! pid=$(running_pid); then
    echo "The demo is not running."
    rm -f "$PID_FILE"
    return 0
  fi
  kill "$pid"
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    kill -0 "$pid" 2>/dev/null || { echo "Demo stopped."; return 0; }
    sleep 1
  done
  echo "The demo did not stop (PID $pid)."
  return 1
}

case "$1" in
  start) start ;;
  stop) stop ;;
  *) echo "Usage: $0 start|stop"; exit 1 ;;
esac
