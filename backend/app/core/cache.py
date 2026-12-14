"""Tiny thread-safe TTL cache for analytics results (per-process).
For multi-instance deployments replace with Redis behind the same two methods."""
import threading
import time
from typing import Any, Hashable


class TTLCache:
    def __init__(self, ttl_seconds: int, max_items: int = 256):
        self.ttl, self.max_items = ttl_seconds, max_items
        self._data: dict[Hashable, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: Hashable):
        if self.ttl <= 0:
            return None
        with self._lock:
            item = self._data.get(key)
            if not item:
                return None
            expires, value = item
            if expires < time.monotonic():
                self._data.pop(key, None)
                return None
            return value

    def set(self, key: Hashable, value: Any) -> None:
        if self.ttl <= 0:
            return
        with self._lock:
            if len(self._data) >= self.max_items:
                self._data.pop(min(self._data, key=lambda k: self._data[k][0]))
            self._data[key] = (time.monotonic() + self.ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
