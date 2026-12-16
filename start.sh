#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
if [ ! -d "$ROOT/backend/.venv" ]; then python3 -m venv "$ROOT/backend/.venv"; fi
REQ_STAMP="$ROOT/backend/.venv/.requirements-installed"
if [ ! -f "$REQ_STAMP" ] || [ "$ROOT/backend/requirements.txt" -nt "$REQ_STAMP" ]; then
  "$ROOT/backend/.venv/bin/pip" install -r "$ROOT/backend/requirements.txt"
  touch "$REQ_STAMP"
fi
if [ ! -d "$ROOT/frontend/node_modules" ]; then (cd "$ROOT/frontend" && npm install); fi
"$ROOT/backend/.venv/bin/uvicorn" app.main:app --app-dir "$ROOT/backend" --host 127.0.0.1 --port 8000 &
API_PID=$!
cleanup(){ kill "$API_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
for _ in $(seq 1 40); do
  if curl -fsS http://127.0.0.1:8000/api/health >/dev/null; then break; fi
  sleep 0.25
done
(cd "$ROOT/frontend" && npm run dev -- --strictPort --open)
