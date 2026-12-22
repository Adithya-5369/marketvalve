"""NSE website JSON adapter.

COMPLIANCE NOTE (see docs/DATA_SOURCES.md): nseindia.com/api/* endpoints are
undocumented website endpoints, not a licensed data feed. This adapter is kept
only to preserve existing behaviour and can be switched off with
MV_ENABLE_NSE_WEBSITE=0. It must not be extended to evade blocking: it reuses a
single session, throttles itself, and backs off via circuit breakers when NSE
refuses requests. Each endpoint has its own breaker: NSE refuses some endpoints
permanently (quote-equity returns 403) and those must not take working ones
(allIndices, marketStatus) offline.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

from ..resilience import CircuitBreaker, retry_call

logger = logging.getLogger(__name__)

BASE = "https://www.nseindia.com"
_HEADERS = {
    "accept": "application/json, text/javascript, */*; q=0.01",
    "accept-language": "en-US,en;q=0.9",
    "referer": f"{BASE}/",
}
MIN_INTERVAL = float(os.getenv("MV_NSE_MIN_INTERVAL", "0.35"))  # seconds between requests
SESSION_TTL = 300.0  # re-warm cookies every 5 minutes


class NSEUnavailable(RuntimeError):
    pass


def enabled() -> bool:
    import features  # backend/features.py

    if not features.enabled("restricted_data_sources"):
        return False
    return os.getenv("MV_ENABLE_NSE_WEBSITE", "1").strip().lower() not in ("0", "false", "no", "off")


class NSEClient:
    def __init__(self) -> None:
        self._session = None
        self._session_born = 0.0
        self._lock = threading.Lock()
        self._last_request = 0.0
        self._breakers: dict[str, CircuitBreaker] = {}
        self._breakers_lock = threading.Lock()

    def _breaker(self, path: str) -> CircuitBreaker:
        with self._breakers_lock:
            if path not in self._breakers:
                self._breakers[path] = CircuitBreaker(f"nse:{path}", failure_threshold=2, reset_after=300)
            return self._breakers[path]

    def breaker_states(self) -> dict[str, str]:
        with self._breakers_lock:
            breakers = dict(self._breakers)
        return {path: b.state for path, b in breakers.items()}

    def _new_session(self):
        from curl_cffi import requests as cffi_requests  # local import: optional dependency

        s = cffi_requests.Session(impersonate="chrome")
        s.get(BASE, headers=_HEADERS, timeout=10)
        return s

    def _throttle(self) -> None:
        wait = self._last_request + MIN_INTERVAL - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def _get_once(self, path: str, params: dict | None) -> Any:
        with self._lock:
            if self._session is None or time.monotonic() - self._session_born > SESSION_TTL:
                self._session = self._new_session()
                self._session_born = time.monotonic()
            self._throttle()
            res = self._session.get(f"{BASE}{path}", params=params, headers=_HEADERS, timeout=12)
            if res.status_code in (401, 403):
                # Cookie expired: drop the session so the next attempt re-warms it.
                self._session = None
            if res.status_code != 200:
                raise NSEUnavailable(f"NSE {path} -> HTTP {res.status_code}")
            try:
                return res.json()
            except ValueError as e:
                raise NSEUnavailable(f"NSE {path} returned non-JSON") from e

    def get_json(self, path: str, params: dict | None = None) -> Any:
        if not enabled():
            raise NSEUnavailable("NSE website adapter disabled by configuration")
        return self._breaker(path).call(lambda: retry_call(lambda: self._get_once(path, params), attempts=2))


client = NSEClient()
