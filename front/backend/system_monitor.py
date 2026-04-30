from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .event_bus import EventBus


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SystemMonitor:
    def __init__(self, event_bus: EventBus, interval_seconds: float = 1.0) -> None:
        self._bus = event_bus
        self._interval_seconds = interval_seconds
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._prev_cpu_total: int | None = None
        self._prev_cpu_idle: int | None = None
        self._latest = self._collect_metrics()

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return

            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=2.0)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._latest)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            metrics = self._collect_metrics()
            with self._lock:
                self._latest = metrics

            self._bus.publish({"type": "system_metrics", "metrics": metrics})
            self._stop_event.wait(self._interval_seconds)

    def _collect_metrics(self) -> dict[str, Any]:
        return {
            "timestamp": utc_now(),
            "cpu": self._collect_cpu_metrics(),
            "memory": self._collect_memory_metrics(),
        }

    def _collect_cpu_metrics(self) -> dict[str, Any]:
        try:
            cpu_line = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0]
            parts = cpu_line.split()
            values = [int(item) for item in parts[1:]]
            idle = values[3] + values[4]
            total = sum(values)

            if self._prev_cpu_total is None or self._prev_cpu_idle is None:
                usage_percent = 0.0
            else:
                total_delta = max(total - self._prev_cpu_total, 1)
                idle_delta = max(idle - self._prev_cpu_idle, 0)
                usage_percent = max(0.0, min(100.0, (1.0 - idle_delta / total_delta) * 100.0))

            self._prev_cpu_total = total
            self._prev_cpu_idle = idle

            return {"available": True, "usage_percent": round(usage_percent, 1)}
        except Exception as exc:
            return {"available": False, "usage_percent": None, "message": str(exc)}

    def _collect_memory_metrics(self) -> dict[str, Any]:
        try:
            info: dict[str, int] = {}
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                key, value = line.split(":", 1)
                info[key] = int(value.strip().split()[0])

            total_kb = info["MemTotal"]
            available_kb = info.get("MemAvailable", info.get("MemFree", 0))
            used_kb = max(total_kb - available_kb, 0)
            usage_percent = (used_kb / total_kb) * 100 if total_kb else 0.0

            return {
                "available": True,
                "usage_percent": round(usage_percent, 1),
                "total_mb": round(total_kb / 1024, 1),
                "used_mb": round(used_kb / 1024, 1),
                "available_mb": round(available_kb / 1024, 1),
            }
        except Exception as exc:
            return {"available": False, "usage_percent": None, "message": str(exc)}
