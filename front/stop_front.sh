#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR=/home/kickpi/work/RK3576_LLMProj/front
PID_FILE="${ROOT_DIR}/.front_backend.pid"

if [[ -f "$PID_FILE" ]]; then
  PID="$(cat "$PID_FILE" || true)"
  if [[ -n "$PID" ]] && kill -0 "$PID" >/dev/null 2>&1; then
    kill "$PID"
    echo "已停止前端后端服务 pid=${PID}"
  fi
  rm -f "$PID_FILE"
fi

pkill -f "uvicorn backend.app:app" >/dev/null 2>&1 || true
