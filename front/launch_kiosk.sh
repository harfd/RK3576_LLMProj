#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR=/home/kickpi/work/RK3576_LLMProj/front
PORT="${RK_FRONT_PORT:-8090}"
URL="http://127.0.0.1:${PORT}"
PID_FILE="${ROOT_DIR}/.front_backend.pid"
CHROMIUM_LOG="${ROOT_DIR}/runtime_logs/chromium.log"
CLEANED_UP=0

cd "$ROOT_DIR"

mkdir -p "${ROOT_DIR}/runtime_logs"

cleanup() {
  if [[ "$CLEANED_UP" -eq 1 ]]; then
    return
  fi
  CLEANED_UP=1
  "$ROOT_DIR/stop_front.sh" >/dev/null 2>&1 || true
}

trap cleanup EXIT INT TERM

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 未安装，无法启动控制台"
  exit 1
fi

if ! command -v chromium >/dev/null 2>&1; then
  echo "chromium 未安装，无法启动全屏控制台"
  exit 1
fi

if [[ -f "$PID_FILE" ]]; then
  OLD_PID="$(cat "$PID_FILE" || true)"
  if [[ -n "$OLD_PID" ]] && kill -0 "$OLD_PID" >/dev/null 2>&1; then
    echo "后端已在运行，pid=${OLD_PID}"
  else
    rm -f "$PID_FILE"
  fi
fi

if [[ ! -f "$PID_FILE" ]]; then
  nohup "$ROOT_DIR/run_front.sh" > "$ROOT_DIR/front_backend.log" 2>&1 &
  echo $! > "$PID_FILE"
  sleep 2
fi

if [[ -z "${DISPLAY:-}" && -S /tmp/.X11-unix/X0 ]]; then
  export DISPLAY=:0
fi

if [[ -z "${DISPLAY:-}" && -z "${WAYLAND_DISPLAY:-}" ]]; then
  echo "检测不到图形会话环境，后端已启动。"
  echo "请在板端桌面环境中打开浏览器访问: ${URL}"
  exit 0
fi

chromium \
  --kiosk \
  --app="$URL" \
  --no-first-run \
  --disable-pinch \
  --overscroll-history-navigation=0 \
  --disable-gpu \
  --disable-accelerated-video-decode \
  --disable-features=VaapiVideoDecoder,AcceleratedVideoDecodeLinuxGL,UseChromeOSDirectVideoDecoder \
  > "$CHROMIUM_LOG" 2>&1

exit $?
