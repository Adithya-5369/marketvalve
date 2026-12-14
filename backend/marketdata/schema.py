"""Canonical market-data contracts shared by REST endpoints and AI tools.

Every quote carries provenance (source), timing (exchange_timestamp vs
retrieved_at) and an explicit freshness label so that nothing delayed or
cached is ever presented as real-time.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Freshness(str, Enum):
    LIVE = "live"              # market open, exchange data younger than LIVE_MAX_AGE
    DELAYED = "delayed"        # market open, but data is older / from a delayed source
    END_OF_DAY = "end_of_day"  # market closed, value reflects the last completed session
    STALE = "stale"            # provider failing, last good cached value being served
    UNAVAILABLE = "unavailable"


class SessionStatus(str, Enum):
    OPEN = "open"
    PRE_OPEN = "pre_open"
    CLOSED = "closed"
    UNKNOWN = "unknown"


class Quote(BaseModel):
    symbol: str
    exchange: str = "NSE"
    name: Optional[str] = None
    isin: Optional[str] = None
    currency: str = "INR"
    asset_class: str = "equity"

    last_price: Optional[float] = None
    previous_close: Optional[float] = None
    change: Optional[float] = None
    change_pct: Optional[float] = None
    open: Optional[float] = None
    high: Optional[float] = None
    low: Optional[float] = None
    # Official close of the session the data belongs to; None while trading.
    session_close: Optional[float] = None
    volume: Optional[int] = None
    volume_as_of: Optional[str] = None  # date the volume figure refers to

    session_date: Optional[str] = None          # YYYY-MM-DD the prices belong to
    exchange_timestamp: Optional[datetime] = None
    retrieved_at: datetime
    source: str
    freshness: Freshness
    market_status: SessionStatus = SessionStatus.UNKNOWN
    quality_flags: list[str] = Field(default_factory=list)

    def legacy_dict(self) -> dict:
        """Superset of the pre-2.0 /quote response, so old clients keep working."""
        d = self.model_dump(mode="json")
        d.update({
            "status": "success" if self.last_price is not None else "error",
            "price": self.last_price,
            "close": self.session_close or 0,
        })
        return d


class IndexQuote(BaseModel):
    name: str
    last: Optional[float]
    previous_close: Optional[float]
    change: Optional[float]
    change_pct: Optional[float]
    exchange_timestamp: Optional[datetime] = None
    source: str
    freshness: Freshness


class Candle(BaseModel):
    date: str
    open: Optional[float]
    high: Optional[float]
    low: Optional[float]
    close: Optional[float]
    volume: Optional[int]
    complete: bool = True  # False for the in-progress session candle
