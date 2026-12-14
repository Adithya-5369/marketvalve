"""Pure, deterministic helpers: time zones, session state, freshness, changes.

Nothing in here performs I/O, so it is fully unit-tested. The LLM never does
arithmetic on prices; every derived number comes from these functions.
"""

from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from .schema import Freshness, SessionStatus

IST = timezone(timedelta(hours=5, minutes=30))

# NSE equity cash segment (normal market). Pre-open 09:00-09:15.
PRE_OPEN_START = time(9, 0)
MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)

LIVE_MAX_AGE_SECONDS = 120
CHANGE_TOLERANCE_PCT = 0.05  # provider %change vs recomputed %change


def now_ist() -> datetime:
    return datetime.now(IST)


def to_float(x) -> Optional[float]:
    """Parse provider numbers ("1,234.50", "-", None, NaN) into finite floats."""
    if x is None:
        return None
    if isinstance(x, str):
        x = x.replace(",", "").strip()
        if x in ("", "-", "--", "NA", "N/A"):
            return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def to_int(x) -> Optional[int]:
    v = to_float(x)
    return int(v) if v is not None else None


_NSE_TS_FORMATS = ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y")


def parse_nse_timestamp(s: Optional[str]) -> Optional[datetime]:
    """NSE timestamps look like '12-Dec-2026 15:30:00' (IST, no zone)."""
    if not s or not isinstance(s, str):
        return None
    s = s.strip()
    # NSE sometimes upper-cases the month ("12-DEC-2026 EOD").
    s = s.replace(" EOD", "")
    for fmt in _NSE_TS_FORMATS:
        try:
            return datetime.strptime(s.title(), fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    return None


def heuristic_session_status(at: datetime) -> SessionStatus:
    """Weekday/time heuristic. Cannot see exchange holidays -> callers must
    prefer the exchange's own status and flag results from this function."""
    at = at.astimezone(IST)
    if at.weekday() >= 5:
        return SessionStatus.CLOSED
    t = at.time()
    if PRE_OPEN_START <= t < MARKET_OPEN:
        return SessionStatus.PRE_OPEN
    if MARKET_OPEN <= t <= MARKET_CLOSE:
        return SessionStatus.OPEN
    return SessionStatus.CLOSED


def compute_change(last: Optional[float], prev_close: Optional[float]) -> tuple[Optional[float], Optional[float]]:
    """Absolute and percentage change vs previous session close."""
    if last is None or prev_close is None or prev_close <= 0:
        return None, None
    change = last - prev_close
    return round(change, 2), round(change / prev_close * 100, 2)


def classify_freshness(*, market_status: SessionStatus, exchange_ts: Optional[datetime],
                       retrieved_at: datetime, delayed_source: bool = False,
                       stale: bool = False) -> Freshness:
    if stale:
        return Freshness.STALE
    if market_status in (SessionStatus.OPEN, SessionStatus.PRE_OPEN):
        if delayed_source or exchange_ts is None:
            return Freshness.DELAYED
        age = (retrieved_at - exchange_ts).total_seconds()
        return Freshness.LIVE if age <= LIVE_MAX_AGE_SECONDS else Freshness.DELAYED
    if market_status == SessionStatus.CLOSED:
        return Freshness.END_OF_DAY
    return Freshness.DELAYED


def change_mismatch(provider_pct: Optional[float], computed_pct: Optional[float]) -> bool:
    if provider_pct is None or computed_pct is None:
        return False
    return abs(provider_pct - computed_pct) > CHANGE_TOLERANCE_PCT


def session_date_of(ts: Optional[datetime]) -> Optional[date]:
    return ts.astimezone(IST).date() if ts else None
