#!/bin/sh
# Fast local smoke; does not claim to test pgvector.
set -eu
PY=${PYTHON_BIN:-python3}
"$PY" -m uvicorn app:app --host 127.0.0.1 --port 8190 --log-level warning &
PID=$!
trap 'kill "$PID" 2>/dev/null || true' EXIT HUP INT TERM
curl -fsS --retry 18 --retry-all-errors --retry-delay 1 --max-time 2 http://127.0.0.1:8190/health >/dev/null
"$PY" verify.py
