#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
if [ ! -d "$ROOT/backend/.venv" ]; then python3 -m venv "$ROOT/backend/.venv"; fi
"$ROOT/backend/.venv/bin/pip" install -r "$ROOT/backend/requirements.txt"
if [ ! -d "$ROOT/frontend/node_modules" ]; then (cd "$ROOT/frontend" && npm install); fi
"$ROOT/backend/.venv/bin/uvicorn" app.main:app --app-dir "$ROOT/backend" --host 127.0.0.1 --port 8000 &
API_PID=$!
cleanup(){ kill "$API_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
open "http://127.0.0.1:5173" 2>/dev/null || true
(cd "$ROOT/frontend" && npm run dev)
