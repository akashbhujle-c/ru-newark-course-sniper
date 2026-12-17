#!/bin/bash
# Double-click in Finder (or run ./start-mac.command) to start Course Sniper on macOS/Linux.
cd "$(dirname "$0")"
set -e
PY=$(command -v python3 || command -v python)
if [ -z "$PY" ]; then echo "Python 3.10+ is required: https://www.python.org/downloads/"; read -r; exit 1; fi
[ -f .env ] || cp .env.example .env
if [ ! -d .venv ]; then echo "First run: creating virtual environment…"; "$PY" -m venv .venv; fi
source .venv/bin/activate
pip install -q --upgrade pip >/dev/null
pip install -q -r backend/requirements.txt
if [ ! -f frontend/dist/index.html ]; then
  if command -v npm >/dev/null; then (cd frontend && npm install && npm run build); else echo "frontend/dist missing and npm not found"; fi
fi
cd backend && python run.py
