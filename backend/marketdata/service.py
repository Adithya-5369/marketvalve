"""Unified market-data service.

Single entry point used by both the REST API and the AI tools, so the
dashboard, charts, portfolio and chat all see the same validated numbers.

Provider order for quotes: NSE website JSON (if enabled) -> Yahoo daily bars.
Shared caches mean N users asking for the same symbol cause one upstream call.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Optional

import pandas as pd

from . import calc
from .calc import IST
from .providers import nse, yahoo
from .resilience import TTLCache
from .schema import Freshness, IndexQuote, Quote, SessionStatus

logger = logging.getLogger(__name__)

cache = TTLCache(max_entries=4096)

QUOTE_TTL_OPEN = 15.0      # seconds, while the market is open
QUOTE_TTL_CLOSED = 600.0   # after hours nothing changes
STATUS_TTL = 60.0
HISTORY_TTL = 900.0

SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9&\-]{0,19}$")


class InvalidSymbol(ValueError):
    pass


def normalize_symbol(symbol: str) -> str:
    s = (symbol or "").upper().strip()
    for suffix in (".NS", ".BO", ".BSE"):
        if s.endswith(suffix):
            s = s[: -len(suffix)]
    s = s.replace(" ", "")
    if not SYMBOL_RE.match(s):
        raise InvalidSymbol(f"invalid NSE symbol: {symbol!r}")
    return s


# --------------------------------------------------------------------------
# Market status
# --------------------------------------------------------------------------

def parse_nse_market_status(payload: dict) -> Optional[dict]:
    for entry in payload.get("marketState", []) or []:
        market = str(entry.get("market", ""))
        if market != "Capital Market":
            continue
        text = str(entry.get("marketStatus", "")).strip()
        low = text.lower()
        if "pre" in low and "open" in low:
            status = SessionStatus.PRE_OPEN
        elif low in ("open", "normal market open"):
            status = SessionStatus.OPEN
        elif "close" in low or "halt" in low:
            status = SessionStatus.CLOSED
        else:
            status = SessionStatus.UNKNOWN
        return {
            "status": status,
            "label": text,
            "trade_date": entry.get("tradeDate"),
            "message": entry.get("marketStatusMessage"),
            "source": "nse",
            "verified": True,
        }
    return None


def market_status() -> dict:
    def _load() -> dict:
        try:
            parsed = parse_nse_market_status(nse.client.get_json("/api/marketStatus"))
            if parsed:
                return parsed
        except Exception as e:  # noqa: BLE001 - provider failure -> heuristic
            logger.info("NSE market status unavailable: %s", e)
        st = calc.heuristic_session_status(calc.now_ist())
        return {
            "status": st,
            "label": st.value.replace("_", " ").title(),
            "trade_date": calc.now_ist().strftime("%d-%b-%Y"),
            "message": "Estimated from the clock; exchange holidays are not reflected.",
            "source": "heuristic",
            "verified": False,
        }

    return cache.get_or_load("market_status", _load, STATUS_TTL).value


def _status_enum() -> SessionStatus:
    return market_status()["status"]


# --------------------------------------------------------------------------
# Quotes
# --------------------------------------------------------------------------

def normalize_nse_quote(symbol: str, payload: dict, *, retrieved_at: datetime,
                        status: SessionStatus) -> Optional[Quote]:
    info = payload.get("priceInfo") or {}
    meta = payload.get("info") or {}
    metadata = payload.get("metadata") or {}
    last = calc.to_float(info.get("lastPrice"))
    if last is None or last <= 0:
        return None

    prev = calc.to_float(info.get("previousClose"))
    change, change_pct = calc.compute_change(last, prev)
    flags: list[str] = []
    if calc.change_mismatch(calc.to_float(info.get("pChange")), change_pct):
        flags.append("provider_change_mismatch")

    ts = calc.parse_nse_timestamp(metadata.get("lastUpdateTime"))
    hl = info.get("intraDayHighLow") or {}
    session_close = calc.to_float(info.get("close"))
    if not session_close:  # NSE reports 0 while the session is running
        session_close = None

    # securityWiseDP is the delivery report of a *completed* session; it is not
    # today's running volume. Keep it, but label its date honestly.
    dp = payload.get("securityWiseDP") or {}
    vol = calc.to_int(dp.get("quantityTraded"))
    vol_date = calc.parse_nse_timestamp(dp.get("secWiseDelPosDate"))

    return Quote(
        symbol=symbol,
        name=meta.get("companyName"),
        isin=meta.get("isin"),
        last_price=last,
        previous_close=prev,
        change=change,
        change_pct=change_pct,
        open=calc.to_float(info.get("open")),
        high=calc.to_float(hl.get("max")),
        low=calc.to_float(hl.get("min")),
        session_close=session_close,
        volume=vol,
        volume_as_of=vol_date.date().isoformat() if vol_date else None,
        session_date=ts.date().isoformat() if ts else None,
        exchange_timestamp=ts,
        retrieved_at=retrieved_at,
        source="nse_website",
        freshness=calc.classify_freshness(market_status=status, exchange_ts=ts, retrieved_at=retrieved_at),
        market_status=status,
        quality_flags=flags,
    )


def _r2(v: Optional[float]) -> Optional[float]:
    """Yahoo returns float32 noise (1189.199951...). Exchange prices have 2 dp."""
    return round(v, 2) if v is not None else None


def quote_from_history(symbol: str, df: pd.DataFrame, *, retrieved_at: datetime,
                       status: SessionStatus) -> Optional[Quote]:
    """Build a quote from daily bars. Previous close = prior *trading* row."""
    df = df.dropna(subset=["Close"])
    if df.empty:
        return None
    last_row = df.iloc[-1]
    last_date = df.index[-1]
    last = _r2(calc.to_float(last_row["Close"]))
    prev = _r2(calc.to_float(df["Close"].iloc[-2])) if len(df) > 1 else None
    change, change_pct = calc.compute_change(last, prev)
    session_date = pd.Timestamp(last_date).tz_localize(None).date() if getattr(last_date, "tzinfo", None) else pd.Timestamp(last_date).date()
    today = retrieved_at.astimezone(IST).date()
    in_progress = session_date == today and status in (SessionStatus.OPEN, SessionStatus.PRE_OPEN)
    flags = ["delayed_source"]
    if len(df) < 2:
        flags.append("no_previous_close")
    return Quote(
        symbol=symbol,
        last_price=last,
        previous_close=prev,
        change=change,
        change_pct=change_pct,
        open=_r2(calc.to_float(last_row.get("Open"))),
        high=_r2(calc.to_float(last_row.get("High"))),
        low=_r2(calc.to_float(last_row.get("Low"))),
        session_close=None if in_progress else last,
        volume=calc.to_int(last_row.get("Volume")),
        volume_as_of=session_date.isoformat(),
        session_date=session_date.isoformat(),
        exchange_timestamp=None,
        retrieved_at=retrieved_at,
        source="yahoo_finance",
        freshness=Freshness.DELAYED if in_progress else (
            Freshness.END_OF_DAY if status == SessionStatus.CLOSED else Freshness.DELAYED),
        market_status=status,
        quality_flags=flags,
    )


def _load_quote(symbol: str) -> Quote:
    status = _status_enum()
    now = calc.now_ist()
    try:
        payload = nse.client.get_json("/api/quote-equity", {"symbol": symbol})
        q = normalize_nse_quote(symbol, payload, retrieved_at=now, status=status)
        if q is not None:
            return q
    except Exception as e:  # noqa: BLE001
        logger.info("NSE quote failed for %s: %s", symbol, e)
    df = yahoo.history(symbol, period="5d")
    q = quote_from_history(symbol, df, retrieved_at=now, status=status)
    if q is None:
        raise LookupError(f"no quote for {symbol}")
    return q


def get_quote(symbol: str) -> Quote:
    sym = normalize_symbol(symbol)
    ttl = QUOTE_TTL_OPEN if _status_enum() == SessionStatus.OPEN else QUOTE_TTL_CLOSED
    res = cache.get_or_load(f"quote:{sym}", lambda: _load_quote(sym), ttl)
    q: Quote = res.value
    if res.stale:
        q = q.model_copy(update={"freshness": Freshness.STALE,
                                 "quality_flags": [*q.quality_flags, f"served_from_cache_{int(res.age_seconds)}s"]})
    return q


# --------------------------------------------------------------------------
# Indices and index constituents (one upstream call serves every user)
# --------------------------------------------------------------------------

DASHBOARD_INDICES = {
    "NIFTY 50": "Nifty 50",
    "NIFTY BANK": "Nifty Bank",
    "NIFTY IT": "Nifty IT",
    "NIFTY NEXT 50": "Nifty Next 50",
}


def normalize_all_indices(payload: dict, *, retrieved_at: datetime, status: SessionStatus,
                          wanted: dict[str, str]) -> list[IndexQuote]:
    ts = calc.parse_nse_timestamp(payload.get("timestamp"))
    out: list[IndexQuote] = []
    for item in payload.get("data", []) or []:
        name = item.get("index")
        if name not in wanted:
            continue
        last = calc.to_float(item.get("last"))
        prev = calc.to_float(item.get("previousClose"))
        change, pct = calc.compute_change(last, prev)
        out.append(IndexQuote(
            name=wanted[name], last=last, previous_close=prev, change=change, change_pct=pct,
            exchange_timestamp=ts, source="nse_website",
            freshness=calc.classify_freshness(market_status=status, exchange_ts=ts, retrieved_at=retrieved_at),
        ))
    order = list(wanted.values())
    out.sort(key=lambda q: order.index(q.name))
    return out


def get_indices(wanted: dict[str, str] | None = None) -> tuple[list[IndexQuote], bool]:
    wanted = wanted or DASHBOARD_INDICES
    key = "indices:" + "|".join(sorted(wanted))
    ttl = QUOTE_TTL_OPEN if _status_enum() == SessionStatus.OPEN else QUOTE_TTL_CLOSED

    def _load():
        payload = nse.client.get_json("/api/allIndices")
        rows = normalize_all_indices(payload, retrieved_at=calc.now_ist(), status=_status_enum(), wanted=wanted)
        if not rows:
            raise LookupError("no index rows")
        return rows

    res = cache.get_or_load(key, _load, ttl)
    rows = res.value
    if res.stale:
        rows = [r.model_copy(update={"freshness": Freshness.STALE}) for r in rows]
    return rows, res.stale


def normalize_index_constituents(payload: dict, index_name: str) -> list[dict]:
    ts = calc.parse_nse_timestamp(payload.get("timestamp"))
    rows = []
    for item in payload.get("data", []) or []:
        sym = item.get("symbol")
        if not sym or sym == index_name:
            continue
        last = calc.to_float(item.get("lastPrice"))
        prev = calc.to_float(item.get("previousClose"))
        change, pct = calc.compute_change(last, prev)
        meta = item.get("meta") or {}
        rows.append({
            "symbol": sym,
            "name": meta.get("companyName") or sym,
            "industry": meta.get("industry"),
            "last_price": last,
            "previous_close": prev,
            "change": change,
            "change_pct": pct,
            "volume": calc.to_int(item.get("totalTradedVolume")),
            "exchange_timestamp": ts.isoformat() if ts else None,
            "source": "nse_website",
        })
    return rows


def get_index_constituents(index_name: str) -> tuple[list[dict], bool]:
    ttl = QUOTE_TTL_OPEN if _status_enum() == SessionStatus.OPEN else QUOTE_TTL_CLOSED

    def _load():
        payload = nse.client.get_json("/api/equity-stockIndices", {"index": index_name})
        rows = normalize_index_constituents(payload, index_name)
        if not rows:
            raise LookupError(f"no constituents for {index_name}")
        return rows

    def _load_with_fallback():
        try:
            return _load()
        except Exception as e:  # noqa: BLE001
            if index_name != "NIFTY 50":
                raise
            logger.info("NSE constituents unavailable (%s); using Yahoo batch fallback", e)
            return _constituents_from_yahoo()

    res = cache.get_or_load(f"constituents:{index_name}", _load_with_fallback, ttl)
    return res.value, res.stale


def _constituents_from_yahoo() -> list[dict]:
    from .universe import NIFTY50, NIFTY50_AS_OF

    names = dict(NIFTY50)
    bars = yahoo.batch_daily(list(names))
    now = calc.now_ist()
    status = _status_enum()
    rows = []
    for sym, df in bars.items():
        q = quote_from_history(sym, df, retrieved_at=now, status=status)
        if q is None:
            continue
        rows.append({
            "symbol": sym, "name": names[sym], "industry": None,
            "last_price": q.last_price, "previous_close": q.previous_close,
            "change": q.change, "change_pct": q.change_pct, "volume": q.volume,
            "exchange_timestamp": None, "session_date": q.session_date,
            "source": "yahoo_finance", "freshness": q.freshness.value,
            "universe_as_of": NIFTY50_AS_OF,
        })
    if not rows:
        raise LookupError("no constituents from fallback")
    return rows


# --------------------------------------------------------------------------
# Historical bars + live candle merge
# --------------------------------------------------------------------------

def merge_live_candle(df: pd.DataFrame, q: Quote) -> tuple[pd.DataFrame, bool]:
    """Merge the exchange quote into daily history.

    Rules (fixes the pre-2.0 bug that appended a candle dated *today* even on
    weekends/holidays):
      * The candle date is the quote's own session date, never the wall clock.
      * If history already has that date -> update it in place.
      * If the session date is newer than the last bar -> append it.
      * Older/unknown session date -> leave history untouched.
    Returns (frame, candle_complete).
    """
    if q.source != "nse_website" or not q.session_date or q.last_price is None:
        return df, True
    session = pd.Timestamp(q.session_date)
    idx_dates = [pd.Timestamp(i).tz_localize(None).normalize() if getattr(i, "tzinfo", None) else pd.Timestamp(i).normalize()
                 for i in df.index]
    complete = q.session_close is not None
    close = q.session_close if complete else q.last_price
    o = q.open or close
    h = max(v for v in (q.high, o, close) if v is not None)
    lo = min(v for v in (q.low, o, close) if v is not None)
    df = df.copy()
    if idx_dates and idx_dates[-1] == session:
        i = df.index[-1]
        df.loc[i, ["Open", "High", "Low", "Close"]] = [o, h, lo, close]
        return df, complete
    if not idx_dates or session > idx_dates[-1]:
        tz = getattr(df.index, "tz", None)
        new_idx = session.tz_localize(tz) if tz is not None else session
        vol = q.volume if (q.volume_as_of == q.session_date) else None
        row = pd.DataFrame({"Open": [o], "High": [h], "Low": [lo], "Close": [close],
                            "Volume": [vol if vol is not None else float("nan")]}, index=[new_idx])
        df = pd.concat([df, row])
        return df, complete
    return df, True


def get_history(symbol: str, period: str = "3mo") -> pd.DataFrame:
    sym = normalize_symbol(symbol)
    res = cache.get_or_load(f"hist:{sym}:{period}", lambda: yahoo.history(sym, period=period), HISTORY_TTL)
    return res.value


def cache_stats() -> dict:
    return {
        "cache": cache.stats(),
        "breakers": {"nse": nse.client.breaker.state, "yahoo": yahoo.breaker.state},
        "nse_enabled": nse.enabled(),
    }
