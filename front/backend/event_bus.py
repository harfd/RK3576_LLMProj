from __future__ import annotations

from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
from queue import Queue
from threading import Lock
from typing import Any


class EventBus:
    def __init__(self, history_limit: int = 500) -> None:
        self._history: deque[dict[str, Any]] = deque(maxlen=history_limit)
        self._subscribers: list[Queue] = []
        self._lock = Lock()

    def publish(self, event: dict[str, Any]) -> dict[str, Any]:
        payload = deepcopy(event)
        payload.setdefault("timestamp", datetime.now(timezone.utc).isoformat())

        with self._lock:
            self._history.append(payload)
            for subscriber in list(self._subscribers):
                subscriber.put(payload)

        return payload

    def subscribe(self) -> tuple[Queue, list[dict[str, Any]]]:
        queue: Queue = Queue()
        with self._lock:
            self._subscribers.append(queue)
            history = list(self._history)
        return queue, history

    def unsubscribe(self, queue: Queue) -> None:
        with self._lock:
            if queue in self._subscribers:
                self._subscribers.remove(queue)
