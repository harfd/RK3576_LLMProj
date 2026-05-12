#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FRONT_ROOT="${PROJECT_ROOT}/front"
RUNTIME_ROOT="${FRONT_ROOT}/runtime_logs"
FRONT_PID_FILE="${FRONT_ROOT}/.front_backend.pid"
FRONT_LOG="${FRONT_ROOT}/front_backend.log"
CHROMIUM_LOG="${RUNTIME_ROOT}/chromium.log"
PORT="${RK_FRONT_PORT:-8090}"
UI_URL="http://127.0.0.1:${PORT}"
PERF_SCRIPT="${PROJECT_ROOT}/llm/rknn-llm/scripts/fix_freq_rk3576.sh"
OPEN_UI="${RK_OPEN_UI:-0}"

log() {
  printf '[start] %s\n' "$*"
}

warn() {
  printf '[start] warning: %s\n' "$*" >&2
}

require_cmd() {
  local cmd="$1"
  if ! command -v "$cmd" >/dev/null 2>&1; then
    printf '[start] error: 缺少命令 %s\n' "$cmd" >&2
    exit 1
  fi
}

usage() {
  cat <<'EOF'
Usage: ./start.sh [--ui] [--no-ui]

Options:
  --ui     启动完成后自动拉起前端页面
  --no-ui  只启动后端与各模块，不自动打开页面

Env:
  RK_OPEN_UI=1  等价于 --ui
EOF
}

parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --ui)
        OPEN_UI=1
        ;;
      --no-ui)
        OPEN_UI=0
        ;;
      -h|--help)
        usage
        exit 0
        ;;
      *)
        printf '[start] error: 未知参数 %s\n' "$1" >&2
        usage >&2
        exit 1
        ;;
    esac
    shift
  done
}

run_perf_mode() {
  local shell_bin="/bin/bash"

  if [[ "${RK_SKIP_PERF:-0}" == "1" ]]; then
    log "已按 RK_SKIP_PERF=1 跳过高性能模式"
    return
  fi

  if [[ ! -f "$PERF_SCRIPT" ]]; then
    warn "找不到高性能脚本: $PERF_SCRIPT"
    return
  fi

  if [[ ! -e /sys/class/devfreq/27700000.npu/governor ]]; then
    warn "当前环境不像 RK3576 目标板，跳过高性能模式"
    return
  fi

  if [[ -x /system/bin/sh ]]; then
    shell_bin="/system/bin/sh"
  fi

  log "开启 RK3576 高性能模式..."
  if [[ -w /sys/class/devfreq/27700000.npu/governor ]]; then
    "$shell_bin" "$PERF_SCRIPT"
    return
  fi

  if command -v sudo >/dev/null 2>&1; then
    if sudo -n "$shell_bin" "$PERF_SCRIPT"; then
      return
    fi
    warn "sudo -n 执行高性能脚本失败，请先配置该脚本的 NOPASSWD sudo 权限"
    return
  fi

  warn "没有 /sys 写权限且未安装 sudo，跳过高性能模式"
}

start_front_backend() {
  mkdir -p "$RUNTIME_ROOT"

  if [[ -f "$FRONT_PID_FILE" ]]; then
    local old_pid
    old_pid="$(cat "$FRONT_PID_FILE" || true)"
    if [[ -n "$old_pid" ]] && kill -0 "$old_pid" >/dev/null 2>&1; then
      log "前端后端已在运行，pid=${old_pid}"
      return
    fi
    rm -f "$FRONT_PID_FILE"
  fi

  log "启动前端后端服务..."
  nohup "$FRONT_ROOT/run_front.sh" > "$FRONT_LOG" 2>&1 &
  echo $! > "$FRONT_PID_FILE"
}

wait_frontend_ready() {
  local attempt

  log "等待前端后端就绪..."
  for attempt in $(seq 1 40); do
    if curl -fsS "${UI_URL}/healthz" >/dev/null 2>&1; then
      log "前端后端已就绪: ${UI_URL}"
      return
    fi
    sleep 1
  done

  warn "等待前端后端超时，请检查日志: ${FRONT_LOG}"
  exit 1
}

api_post() {
  local path="$1"
  curl -fsS -X POST "${UI_URL}${path}" >/dev/null
}

start_service_step() {
  local service="$1"
  local warmup="$2"

  log "启动 ${service}..."
  api_post "/api/services/${service}/start"
  sleep "$warmup"
}

open_frontend_page() {
  if [[ -z "${DISPLAY:-}" && -S /tmp/.X11-unix/X0 ]]; then
    export DISPLAY=:0
  fi

  if [[ -z "${DISPLAY:-}" && -z "${WAYLAND_DISPLAY:-}" ]]; then
    log "未检测到图形会话，前端已启动，请手动打开: ${UI_URL}"
    return
  fi

  if ! command -v chromium >/dev/null 2>&1; then
    warn "未安装 chromium，请手动打开: ${UI_URL}"
    return
  fi

  if pgrep -af "chromium.*${UI_URL}" >/dev/null 2>&1; then
    log "前端页面似乎已打开，跳过重复拉起"
    return
  fi

  log "拉起前端页面..."
  nohup chromium \
    --kiosk \
    --app="${UI_URL}" \
    --no-first-run \
    --disable-pinch \
    --overscroll-history-navigation=0 \
    --disable-gpu \
    --disable-accelerated-video-decode \
    --disable-features=VaapiVideoDecoder,AcceleratedVideoDecodeLinuxGL,UseChromeOSDirectVideoDecoder \
    > "$CHROMIUM_LOG" 2>&1 &
}

main() {
  parse_args "$@"
  require_cmd curl

  run_perf_mode
  start_front_backend
  wait_frontend_ready

  start_service_step "tts" "2"
  start_service_step "llm" "10"
  start_service_step "voice" "1.5"

  if [[ "$OPEN_UI" == "1" ]]; then
    open_frontend_page
  else
    log "已跳过前端页面拉起，如需打开请使用 ./start.sh --ui"
  fi

  log "启动完成"
  log "页面地址: ${UI_URL}"
  log "前端日志: ${FRONT_LOG}"
}

main "$@"
