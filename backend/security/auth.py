"""Firebase ID-token verification and per-identity rate limiting.

Verification uses Google's public signing certs (no service account, no paid
plan). Mode is controlled by MV_AUTH_MODE:
  off       - never verify (local development only)
  optional  - verify when an Authorization header is present, reject invalid
              tokens, allow anonymous callers (migration default)
  required  - every protected endpoint needs a valid token
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Optional

from fastapi import HTTPException, Request

from marketdata.resilience import TTLCache

logger = logging.getLogger(__name__)

CERTS_URL = "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
_certs_cache = TTLCache(max_entries=4)


@dataclass(frozen=True)
class Identity:
    uid: Optional[str]
    key: str          # rate-limit key: uid or client address
    verified: bool


def auth_mode() -> str:
    m = os.getenv("MV_AUTH_MODE", "optional").strip().lower()
    return m if m in ("off", "optional", "required") else "optional"


def _project_id() -> str:
    # Project IDs are public identifiers; fall back to the frontend's variable
    # so one .env can serve both in local development.
    return (os.getenv("FIREBASE_PROJECT_ID") or os.getenv("NEXT_PUBLIC_FIREBASE_PROJECT_ID") or "").strip()


def _fetch_certs() -> dict:
    import requests

    r = requests.get(CERTS_URL, timeout=10)
    r.raise_for_status()
    return r.json()


def verify_firebase_token(token: str, *, certs: dict | None = None, project_id: str | None = None,
                          now: float | None = None) -> dict:
    """Return verified claims or raise ValueError."""
    from google.auth import jwt

    project_id = project_id or _project_id()
    if not project_id:
        raise ValueError("FIREBASE_PROJECT_ID is not configured")
    certs = certs or _certs_cache.get_or_load("certs", _fetch_certs, ttl=3600).value
    claims = jwt.decode(token, certs=certs, audience=project_id)  # checks signature, exp, aud
    if claims.get("iss") != f"https://securetoken.google.com/{project_id}":
        raise ValueError("bad issuer")
    sub = claims.get("sub")
    if not sub or not isinstance(sub, str) or len(sub) > 128:
        raise ValueError("bad subject")
    auth_time = claims.get("auth_time")
    if auth_time is not None and auth_time > (now or time.time()) + 300:
        raise ValueError("auth_time in the future")
    return claims


def client_address(request: Request) -> str:
    """Client address for anonymous rate limiting.

    The left-most X-Forwarded-For entries are client-controlled and must not
    be trusted. Each trusted proxy appends the address it saw, so with
    MV_TRUSTED_PROXY_HOPS=N the real client is the N-th entry from the right.
    N=0 (default when not behind a proxy) ignores the header entirely.
    """
    try:
        hops = int(os.getenv("MV_TRUSTED_PROXY_HOPS", "1"))
    except ValueError:
        hops = 1
    fwd = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if hops > 0 and len(fwd) >= hops:
        return fwd[-hops][:64]
    return request.client.host if request.client else "unknown"


def identify(request: Request, *, require_verified: bool = False) -> Identity:
    """Resolve the caller. require_verified=True demands a valid Firebase token
    unless MV_AUTH_MODE=off (local development)."""
    mode = auth_mode()
    header = request.headers.get("authorization", "")
    token = header[7:].strip() if header.lower().startswith("bearer ") else ""
    if mode != "off" and token:
        try:
            claims = verify_firebase_token(token)
        except Exception as e:  # noqa: BLE001
            logger.info("rejected token: %s", type(e).__name__)
            raise HTTPException(status_code=401, detail="Invalid or expired session. Please sign in again.")
        return Identity(uid=claims["sub"], key=f"uid:{claims['sub']}", verified=True)
    if mode == "required" or (require_verified and mode != "off"):
        raise HTTPException(status_code=401, detail="Sign-in required.")
    return Identity(uid=None, key=f"ip:{client_address(request)}", verified=False)


class RateLimiter:
    """Sliding-window limiter, in-process. Good for a single instance; a
    multi-instance deployment needs a shared store (see docs/SCALABILITY.md)."""

    def __init__(self, limit: int, window_seconds: float, clock=time.monotonic, max_keys: int = 20_000):
        self.limit = limit
        self.window = window_seconds
        self.max_keys = max_keys
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()
        self._clock = clock

    def check(self, key: str) -> tuple[bool, float]:
        now = self._clock()
        with self._lock:
            q = self._hits.setdefault(key, deque())
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False, self.window - (now - q[0])
            q.append(now)
            if len(self._hits) > self.max_keys:
                self._evict(now)
            return True, 0.0

    def _evict(self, now: float) -> None:
        """Drop keys with no hit inside the window; if still over the hard cap,
        drop the keys whose latest hit is oldest. Caller holds the lock."""
        for k in [k for k, q in self._hits.items() if not q or now - q[-1] >= self.window]:
            del self._hits[k]
        excess = len(self._hits) - self.max_keys
        if excess > 0:
            for k in sorted(self._hits, key=lambda k: self._hits[k][-1])[:excess]:
                del self._hits[k]

    def enforce(self, key: str) -> None:
        ok, retry = self.check(key)
        if not ok:
            raise HTTPException(status_code=429, detail="Too many requests. Please slow down.",
                                headers={"Retry-After": str(int(retry) + 1)})
