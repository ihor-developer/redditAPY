import copy
import threading
import time
from collections import OrderedDict
from typing import Any


class _CacheEntry:
    __slots__ = ("expires_at", "value")

    def __init__(self, expires_at: float, value: Any):
        self.expires_at = expires_at
        self.value = value


class ResponseCache:
    def __init__(self, ttl_seconds: int = 3600, max_entries: int = 512):
        self._ttl_seconds = max(0, ttl_seconds)
        self._max_entries = max(0, max_entries)
        self._entries: OrderedDict[str, _CacheEntry] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> Any | None:
        if self._ttl_seconds == 0 or self._max_entries == 0:
            return None
        now = time.time()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.expires_at <= now:
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return copy.deepcopy(entry.value)

    def set(self, key: str, value: Any) -> None:
        if self._ttl_seconds == 0 or self._max_entries == 0:
            return
        now = time.time()
        with self._lock:
            self._evict_expired(now)
            self._entries[key] = _CacheEntry(now + self._ttl_seconds, copy.deepcopy(value))
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def info(self) -> dict[str, int | bool]:
        with self._lock:
            self._evict_expired(time.time())
            return {
                "enabled": self._ttl_seconds > 0 and self._max_entries > 0,
                "size": len(self._entries),
                "ttl_seconds": self._ttl_seconds,
                "max_entries": self._max_entries,
            }

    def _evict_expired(self, now: float) -> None:
        expired_keys = [key for key, entry in self._entries.items() if entry.expires_at <= now]
        for key in expired_keys:
            del self._entries[key]
