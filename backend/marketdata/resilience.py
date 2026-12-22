"""Resilience primitives for upstream data providers.

- TTLCache with stale-while-error: serve the last good value (flagged stale)
  when the provider fails, instead of returning nothing.
- Request coalescing (single-flight): concurrent callers asking for the same
  key share one upstream request.
- CircuitBreaker: stop hammering a provider that keeps failing.
- retry_call: bounded retries with exponential backoff and jitter.

All primitives are thread-safe because FastAPI runs sync endpoints in a
thread pool.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Generic, TypeVar

T = TypeVar("T")
logger = logging.getLogger(__name__)


@dataclass
class CacheEntry(Generic[T]):
    value: T
    stored_at: float  # time.monotonic()
    wall_time: float  # time.time(), for reporting age to users

    def age(self, now: float | None = None) -> float:
        return (now if now is not None else time.monotonic()) - self.stored_at


class CacheResult(Generic[T]):
    """Value plus whether it came from a fresh fetch or a stale fallback."""

    __slots__ = ("value", "stale", "age_seconds", "cached")

    def __init__(self, value: T, *, stale: bool, age_seconds: float, cached: bool):
        self.value = value
        self.stale = stale
        self.age_seconds = age_seconds
        self.cached = cached


class CircuitOpenError(RuntimeError):
    pass


class CircuitBreaker:
    """Classic three-state breaker (closed -> open -> half-open)."""

    def __init__(self, name: str, failure_threshold: int = 5, reset_after: float = 60.0,
                 clock: Callable[[], float] = time.monotonic):
        self.name = name
        self.failure_threshold = failure_threshold
        self.reset_after = reset_after
        self._clock = clock
        self._failures = 0
        self._opened_at: float | None = None
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        with self._lock:
            return self._state_locked()

    def _state_locked(self) -> str:
        if self._opened_at is None:
            return "closed"
        if self._clock() - self._opened_at >= self.reset_after:
            return "half_open"
        return "open"

    def allow(self) -> bool:
        with self._lock:
            return self._state_locked() != "open"

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            state = self._state_locked()
            if state == "half_open" or self._failures >= self.failure_threshold:
                self._opened_at = self._clock()

    def call(self, fn: Callable[[], T]) -> T:
        if not self.allow():
            raise CircuitOpenError(f"circuit '{self.name}' is open")
        try:
            result = fn()
        except Exception:
            self.record_failure()
            raise
        self.record_success()
        return result


def retry_call(fn: Callable[[], T], *, attempts: int = 3, base_delay: float = 0.4,
               max_delay: float = 4.0, retry_on: tuple[type[BaseException], ...] = (Exception,),
               sleep: Callable[[float], None] = time.sleep) -> T:
    """Call fn with exponential backoff + full jitter. Re-raises the last error."""
    last: BaseException | None = None
    for i in range(attempts):
        try:
            return fn()
        except CircuitOpenError:
            raise  # never retry into an open circuit
        except retry_on as e:  # type: ignore[misc]
            last = e
            if i == attempts - 1:
                break
            delay = min(max_delay, base_delay * (2 ** i))
            sleep(random.uniform(0, delay))
    assert last is not None
    raise last


class TTLCache:
    """In-process cache with TTL, stale fallback and single-flight loading.

    get_or_load(key, loader, ttl, refresh_window=0):
      * fresh entry (age < ttl)  -> returned without calling loader
      * age < ttl + refresh_window -> returned at once while one background
                                     thread refreshes it, so users do not wait
      * otherwise                 -> loader() is called once even if many
                                     threads ask concurrently
      * loader raises             -> last good value returned with stale=True
                                     if younger than max_stale, else re-raise
    """

    def __init__(self, max_entries: int = 2048, max_stale: float = 24 * 3600,
                 clock: Callable[[], float] = time.monotonic):
        self._data: dict[str, CacheEntry[Any]] = {}
        self._lock = threading.Lock()
        self._inflight: dict[str, threading.Event] = {}
        self._max_entries = max_entries
        self._max_stale = max_stale
        self._clock = clock
        self.hits = 0
        self.misses = 0
        self.stale_served = 0

    def peek(self, key: str) -> CacheEntry[Any] | None:
        with self._lock:
            return self._data.get(key)

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            if len(self._data) >= self._max_entries and key not in self._data:
                # Evict the oldest entry (cheap O(n) is fine at this size).
                oldest = min(self._data, key=lambda k: self._data[k].stored_at)
                self._data.pop(oldest, None)
            self._data[key] = CacheEntry(value, self._clock(), time.time())

    def _refresh_in_background(self, key: str, loader: Callable[[], Any], event: threading.Event) -> None:
        try:
            self.set(key, loader())
        except Exception:  # noqa: BLE001 - keep the old value; it expires on its own
            logger.info("background refresh failed for %s", key)
        finally:
            with self._lock:
                self._inflight.pop(key, None)
            event.set()

    def get_or_load(self, key: str, loader: Callable[[], T], ttl: float,
                    refresh_window: float = 0.0) -> CacheResult[T]:
        while True:
            with self._lock:
                entry = self._data.get(key)
                now = self._clock()
                if entry is not None and entry.age(now) < ttl:
                    self.hits += 1
                    return CacheResult(entry.value, stale=False, age_seconds=entry.age(now), cached=True)
                waiter = self._inflight.get(key)
                if entry is not None and entry.age(now) < ttl + refresh_window:
                    self.hits += 1
                    if waiter is None:
                        event = threading.Event()
                        self._inflight[key] = event
                        threading.Thread(target=self._refresh_in_background, args=(key, loader, event),
                                         daemon=True).start()
                    return CacheResult(entry.value, stale=False, age_seconds=entry.age(now), cached=True)
                if waiter is None:
                    # We become the leader for this key.
                    event = threading.Event()
                    self._inflight[key] = event
                    self.misses += 1
                    break
            # Another thread is loading the same key: wait, then re-check.
            waiter.wait(timeout=30)

        try:
            value = loader()
        except Exception:
            with self._lock:
                entry = self._data.get(key)
                if entry is not None and entry.age(self._clock()) < self._max_stale:
                    self.stale_served += 1
                    return CacheResult(entry.value, stale=True, age_seconds=entry.age(self._clock()), cached=True)
            raise
        else:
            self.set(key, value)
            return CacheResult(value, stale=False, age_seconds=0.0, cached=False)
        finally:
            with self._lock:
                ev = self._inflight.pop(key, None)
            if ev is not None:
                ev.set()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"entries": len(self._data), "hits": self.hits, "misses": self.misses,
                    "stale_served": self.stale_served}
