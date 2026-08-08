#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
echo "Edit .env and set REPLICATE_API_TOKEN, then this server runs on :${PORT:-8000}"
uvicorn app.main:app --reload --host 0.0.0.0 --port "${PORT:-8000}"
