"""Cache TTL (memori + disk) dan rate limiter thread-safe.

Cache menyimpan waktu pengambilan asli sehingga UI dapat membedakan
"data baru diambil" dan "data dari cache".
"""
from __future__ import annotations

import hashlib
import pickle
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from config.settings import CACHE_DIR, TZ


@dataclass
class CacheEntry:
    value: Any
    fetched_at: datetime        # waktu data diambil dari API (Asia/Jakarta)
    from_cache: bool            # True bila dilayani dari cache


class TTLCache:
    """Cache dua lapis: memori proses dan file pickle di disk."""

    def __init__(self, directory: Path = CACHE_DIR, use_disk: bool = True):
        self.directory = Path(directory)
        self.use_disk = use_disk
        self._mem: dict[str, tuple[float, datetime, Any]] = {}
        self._lock = threading.Lock()
        if use_disk:
            self.directory.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def make_key(*parts: Any) -> str:
        raw = "|".join(str(p) for p in parts)
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def _path(self, key: str) -> Path:
        return self.directory / f"{key}.pkl"

    def get(self, key: str, ttl: float) -> CacheEntry | None:
        now = time.time()
        with self._lock:
            item = self._mem.get(key)
        if item is None and self.use_disk:
            p = self._path(key)
            if p.exists():
                try:
                    with p.open("rb") as fh:
                        item = pickle.load(fh)
                    with self._lock:
                        self._mem[key] = item
                except Exception:
                    item = None
        if item is None:
            return None
        stored_ts, fetched_at, value = item
        if now - stored_ts > ttl:
            return None
        return CacheEntry(value=value, fetched_at=fetched_at, from_cache=True)

    def age(self, key: str) -> float | None:
        with self._lock:
            item = self._mem.get(key)
        if item is None:
            return None
        return time.time() - item[0]

    def set(self, key: str, value: Any, fetched_at: datetime | None = None) -> CacheEntry:
        fetched_at = fetched_at or datetime.now(TZ)
        item = (time.time(), fetched_at, value)
        with self._lock:
            self._mem[key] = item
        if self.use_disk:
            try:
                with self._path(key).open("wb") as fh:
                    pickle.dump(item, fh)
            except Exception:
                pass
        return CacheEntry(value=value, fetched_at=fetched_at, from_cache=False)

    def get_or_fetch(self, key: str, ttl: float, fetch: Callable[[], Any], force: bool = False) -> CacheEntry:
        if not force:
            hit = self.get(key, ttl)
            if hit is not None:
                return hit
        value = fetch()
        return self.set(key, value)

    def clear(self) -> None:
        with self._lock:
            self._mem.clear()
        if self.use_disk:
            for p in self.directory.glob("*.pkl"):
                try:
                    p.unlink()
                except OSError:
                    pass


class RateLimiter:
    """Sliding-window limiter: maksimal `max_calls` per `period` detik."""

    def __init__(self, max_calls: int, period: float = 60.0, sleep: Callable[[float], None] = time.sleep):
        self.max_calls = max_calls
        self.period = period
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()
        self._sleep = sleep

    def acquire(self) -> float:
        """Blokir sampai slot tersedia. Mengembalikan lama menunggu (detik)."""
        waited = 0.0
        while True:
            with self._lock:
                now = time.monotonic()
                while self._calls and now - self._calls[0] >= self.period:
                    self._calls.popleft()
                if len(self._calls) < self.max_calls:
                    self._calls.append(now)
                    return waited
                wait = self.period - (now - self._calls[0]) + 0.01
            self._sleep(wait)
            waited += wait

    @property
    def used(self) -> int:
        with self._lock:
            now = time.monotonic()
            return sum(1 for t in self._calls if now - t < self.period)


# Instance global yang dibagi seluruh service
GLOBAL_CACHE = TTLCache()
