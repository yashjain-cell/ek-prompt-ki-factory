#!/usr/bin/env sh
set -e
cd "$(dirname "$0")/.."
python3 -m venv .venv 2>/dev/null || python -m venv .venv
PY=.venv/bin/python; [ -x "$PY" ] || PY=.venv/Scripts/python
"$PY" -m pip install -q -e ".[dev]"
[ -f .env ] || cp .env.example .env
[ -f models.json ] || cp models.example.json models.json
if command -v npm >/dev/null; then (cd frontend && npm install --silent && npm run build); else echo "npm not found: dashboard not built (API still works)"; fi
echo "Setup done. Edit .env and models.json, then: $PY -m factoryx  (dashboard + API on http://127.0.0.1:8700)"
