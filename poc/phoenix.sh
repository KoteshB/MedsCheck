#!/bin/bash
# Start Phoenix, which shows the traces sent by api/trace_pairs.py (D21). Ctrl+C stops it.
# Runs on this computer only. Its usage reporting and its assistant are off.
# Traces stay in poc/.phoenix/data. Delete that folder to remove them.

cd "$(dirname "$0")" || exit 1
if [ ! -x .phoenix/bin/phoenix ]; then
  echo "Installing Phoenix into poc/.phoenix (about 750 MB, once)..."
  python3 -m venv .phoenix && .phoenix/bin/pip install -q "arize-phoenix==23.0.0" || exit 1
fi
export PHOENIX_HOST=127.0.0.1 PHOENIX_PORT=6006 PHOENIX_WORKING_DIR="$PWD/.phoenix/data"
export PHOENIX_TELEMETRY_ENABLED=false PHOENIX_DISABLE_AGENT_ASSISTANT=true PHOENIX_ALLOW_EXTERNAL_RESOURCES=false
mkdir -p "$PHOENIX_WORKING_DIR"
exec .phoenix/bin/phoenix serve
