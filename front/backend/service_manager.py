from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from collections import deque
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .config import LOG_HISTORY_LIMIT, RUNTIME_ROOT, SERVICE_DEFINITIONS, START_ORDER, STOP_ORDER
from .event_bus import EventBus
from .log_parser import parse_line


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class ServiceState:
    key: str
    name: str
    script: str
    cwd: str
    warmup_seconds: float
    status: str = "stopped"
    pid: int | None = None
    process: subprocess.Popen[str] | None = None
    started_at: str | None = None
    stopped_at: str | None = None
    last_log_at: str | None = None
    last_error: str | None = None
    exit_code: int | None = None
    logs: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=LOG_HISTORY_LIMIT))
    parser_state: dict[str, Any] = field(default_factory=dict)

    def snapshot(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": self.name,
            "status": self.status,
            "pid": self.pid,
            "started_at": self.started_at,
            "stopped_at": self.stopped_at,
            "last_log_at": self.last_log_at,
            "last_error": self.last_error,
            "exit_code": self.exit_code,
            "uptime_seconds": self._uptime_seconds(),
        }

    def _uptime_seconds(self) -> int:
        if not self.started_at or self.status not in {"starting", "running", "stopping"}:
            return 0

        started = datetime.fromisoformat(self.started_at)
        return max(0, int((datetime.now(timezone.utc) - started).total_seconds()))


class ServiceManager:
    def __init__(self, event_bus: EventBus) -> None:
        self._bus = event_bus
        self._lock = threading.RLock()
        self._bulk_starting = False
        RUNTIME_ROOT.mkdir(parents=True, exist_ok=True)
        self._services = {
            key: ServiceState(
                key=key,
                name=spec["name"],
                script=str(spec["script"]),
                cwd=spec["cwd"],
                warmup_seconds=spec["warmup_seconds"],
            )
            for key, spec in SERVICE_DEFINITIONS.items()
        }

    def start_all(self) -> dict[str, Any]:
        results = {}
        for service in START_ORDER:
            results[service] = self.start_service(service)
            time.sleep(self._services[service].warmup_seconds)
        return {"ok": True, "services": results}

    def start_all_async(self) -> dict[str, Any]:
        with self._lock:
            if self._bulk_starting:
                return {"ok": True, "message": "bulk startup already in progress"}

            self._bulk_starting = True
            threading.Thread(target=self._start_all_worker, daemon=True).start()

        self._bus.publish(
            {
                "type": "bulk_start_progress",
                "service": "system",
                "step": "queued",
                "message": "后台分步启动已开始",
                "order": list(START_ORDER),
            }
        )
        return {"ok": True, "message": "bulk startup started", "order": list(START_ORDER)}

    def stop_all(self) -> dict[str, Any]:
        results = {}
        for service in STOP_ORDER:
            results[service] = self.stop_service(service)
        return {"ok": True, "services": results}

    def restart_all(self) -> dict[str, Any]:
        self.stop_all()
        time.sleep(1.0)
        return self.start_all()

    def start_service(self, service: str) -> dict[str, Any]:
        state = self._require_service(service)

        with self._lock:
            if state.process and state.process.poll() is None:
                return {"ok": True, "service": state.snapshot(), "message": "already running"}

            self._set_status(state, "starting")
            state.last_error = None
            state.exit_code = None
            state.started_at = utc_now()
            state.stopped_at = None
            state.parser_state.clear()

            command = ["bash", state.script]
            process = subprocess.Popen(
                command,
                cwd=state.cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                encoding="utf-8",
                errors="replace",
                start_new_session=True,
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )

            state.process = process
            state.pid = process.pid

            self._publish_system_log(service, f"started with pid={process.pid}")

            threading.Thread(
                target=self._watch_process,
                args=(state,),
                daemon=True,
            ).start()
            threading.Thread(
                target=self._stream_output,
                args=(state, process.stdout, "stdout"),
                daemon=True,
            ).start()
            threading.Thread(
                target=self._stream_output,
                args=(state, process.stderr, "stderr"),
                daemon=True,
            ).start()

            self._set_status(state, "running")
            return {"ok": True, "service": state.snapshot()}

    def stop_service(self, service: str) -> dict[str, Any]:
        state = self._require_service(service)

        with self._lock:
            process = state.process
            if not process or process.poll() is not None:
                self._finalize_if_needed(state)
                return {"ok": True, "service": state.snapshot(), "message": "already stopped"}

            self._set_status(state, "stopping")
            self._publish_system_log(service, f"stopping pid={process.pid}")

        self._terminate_process_group(process.pid, signal.SIGINT)
        if self._wait_for_exit(process, timeout=4.0):
            return {"ok": True, "service": state.snapshot()}

        self._terminate_process_group(process.pid, signal.SIGTERM)
        if self._wait_for_exit(process, timeout=3.0):
            return {"ok": True, "service": state.snapshot()}

        self._terminate_process_group(process.pid, signal.SIGKILL)
        return {"ok": True, "service": state.snapshot(), "message": "forced kill"}

    def restart_service(self, service: str) -> dict[str, Any]:
        self.stop_service(service)
        time.sleep(0.8)
        return self.start_service(service)

    def get_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {name: state.snapshot() for name, state in self._services.items()}

    def get_logs(self, service: str | None = None, limit: int = 200) -> dict[str, Any]:
        with self._lock:
            if service:
                state = self._require_service(service)
                return {"service": service, "logs": list(state.logs)[-limit:]}

            payload = {
                key: list(state.logs)[-limit:]
                for key, state in self._services.items()
            }
            return {"service": None, "logs": payload}

    def _require_service(self, service: str) -> ServiceState:
        try:
            return self._services[service]
        except KeyError as exc:
            raise ValueError(f"unknown service: {service}") from exc

    def _set_status(self, state: ServiceState, status: str) -> None:
        state.status = status
        if status in {"stopped", "error"}:
            state.stopped_at = utc_now()

        self._bus.publish(
            {
                "type": "service_status",
                "service": state.key,
                "status": status,
                "snapshot": state.snapshot(),
            }
        )

    def _watch_process(self, state: ServiceState) -> None:
        process = state.process
        if not process:
            return

        exit_code = process.wait()
        with self._lock:
            state.exit_code = exit_code
            state.pid = None
            state.process = None

            if state.status == "stopping":
                self._set_status(state, "stopped")
            elif exit_code == 0:
                self._set_status(state, "stopped")
            else:
                state.last_error = f"process exited with code {exit_code}"
                self._set_status(state, "error")

    def _stream_output(self, state: ServiceState, stream: Any, stream_name: str) -> None:
        if stream is None:
            return

        try:
            for raw_line in iter(stream.readline, ""):
                line = raw_line.rstrip("\n")
                log_item = {
                    "service": state.key,
                    "stream": stream_name,
                    "text": line,
                    "timestamp": utc_now(),
                }

                with self._lock:
                    state.logs.append(log_item)
                    state.last_log_at = log_item["timestamp"]

                self._append_runtime_log(state.key, stream_name, log_item["timestamp"], line)

                for event in parse_line(state.key, stream_name, raw_line, state.parser_state):
                    payload = deepcopy(event)
                    payload.setdefault("stream", stream_name)
                    if payload["type"] == "error":
                        with self._lock:
                            state.last_error = payload.get("text")
                    self._bus.publish(payload)
        finally:
            stream.close()

    def _publish_system_log(self, service: str, text: str) -> None:
        self._append_runtime_log(service, "system", utc_now(), text)
        self._bus.publish(
            {
                "type": "system_log",
                "service": service,
                "text": text,
            }
        )

    def _wait_for_exit(self, process: subprocess.Popen[str], timeout: float) -> bool:
        try:
            process.wait(timeout=timeout)
            return True
        except subprocess.TimeoutExpired:
            return False

    def _terminate_process_group(self, pid: int, sig: int) -> None:
        try:
            os.killpg(pid, sig)
        except ProcessLookupError:
            return

    def _finalize_if_needed(self, state: ServiceState) -> None:
        if state.process and state.process.poll() is None:
            return
        state.process = None
        state.pid = None
        if state.status not in {"stopped", "error"}:
            self._set_status(state, "stopped")

    def _append_runtime_log(self, service: str, stream_name: str, timestamp: str, text: str) -> None:
        log_path = RUNTIME_ROOT / f"{service}.log"
        with log_path.open("a", encoding="utf-8") as log_file:
            log_file.write(f"[{timestamp}] [{stream_name}] {text}\n")

    def _start_all_worker(self) -> None:
        results: dict[str, Any] = {}
        failure_message: str | None = None

        try:
            total_steps = len(START_ORDER)
            for index, service in enumerate(START_ORDER, start=1):
                self._bus.publish(
                    {
                        "type": "bulk_start_progress",
                        "service": service,
                        "step": "starting",
                        "message": f"正在启动 {service.upper()} ({index}/{total_steps})",
                        "current": index,
                        "total": total_steps,
                    }
                )

                results[service] = self.start_service(service)
                time.sleep(self._services[service].warmup_seconds)

                snapshot = self._services[service].snapshot()
                status = snapshot["status"]
                if status not in {"running", "starting"}:
                    failure_message = f"{service.upper()} 启动失败，当前状态：{status}"
                    self._bus.publish(
                        {
                            "type": "bulk_start_progress",
                            "service": service,
                            "step": "failed",
                            "message": failure_message,
                            "current": index,
                            "total": total_steps,
                        }
                    )
                    break

                self._bus.publish(
                    {
                        "type": "bulk_start_progress",
                        "service": service,
                        "step": "ready",
                        "message": f"{service.upper()} 已启动完成",
                        "current": index,
                        "total": total_steps,
                    }
                )

            if failure_message is None:
                self._bus.publish(
                    {
                        "type": "bulk_start_complete",
                        "service": "system",
                        "ready": True,
                        "message": "三个模块已完成启动，现在可以进行对话",
                        "services": self.get_snapshot(),
                    }
                )
            else:
                self._bus.publish(
                    {
                        "type": "bulk_start_complete",
                        "service": "system",
                        "ready": False,
                        "message": failure_message,
                        "services": self.get_snapshot(),
                    }
                )
        finally:
            with self._lock:
                self._bulk_starting = False
