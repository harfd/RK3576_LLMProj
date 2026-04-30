#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR=/home/kickpi/work/RK3576_LLMProj/front
PYTHON_BIN="$ROOT_DIR/.venv/bin/python"
HOST="${RK_FRONT_HOST:-0.0.0.0}"
PORT="${RK_FRONT_PORT:-8090}"

if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN=python3
fi

cd "$ROOT_DIR"
exec "$PYTHON_BIN" -m uvicorn backend.app:app --host "$HOST" --port "$PORT" --app-dir "$ROOT_DIR"
