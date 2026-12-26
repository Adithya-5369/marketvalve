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

from . import calc, companies
from .calc import IST
from .providers import nse, yahoo
from .resilience import TTLCache
from .schema import Freshness, IndexQuote, Quote, SessionStatus

logger = logging.getLogger(__name__)

cache = TTLCache(max_entries=4096)
# Symbols the last batch had no data for. Kept apart from `cache` so that
# unknown symbols cannot push real prices out of it.
no_quote_cache = TTLCache(max_entries=4096)
# Company lookups are kept for days, so they have their own space too.
profile_cache = TTLCache(max_entries=4096)
no_profile_cache = TTLCache(max_entries=4096)

QUOTE_TTL_OPEN = 15.0      # seconds, while the market is open
QUOTE_TTL_CLOSED = 600.0   # after hours nothing changes
STATUS_TTL = 60.0
HISTORY_TTL = 900.0
NO_QUOTE_TTL = 60.0        # wait before asking again for a symbol without data
BOARD_TTL_OPEN = 60.0      # Yahoo-backed lists are delayed anyway
REFRESH_WINDOW = 600.0     # serve delayed lists at once and refresh behind them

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


def _recently_without_data(symbol: str) -> bool:
    entry = no_quote_cache.peek(symbol)
    return entry is not None and entry.age() < NO_QUOTE_TTL


def get_quotes(symbols: list[str]) -> dict[str, Quote]:
    """Quotes for many symbols with at most one upstream batch.

    Symbols already cached by get_quote are reused; the rest come from one
    Yahoo download and are labelled delayed or end of day.
    """
    wanted = list(dict.fromkeys(normalize_symbol(s) for s in symbols))
    status = _status_enum()
    ttl = BOARD_TTL_OPEN if status == SessionStatus.OPEN else QUOTE_TTL_CLOSED
    out: dict[str, Quote] = {}
    missing = []
    for sym in wanted:
        entry = cache.peek(f"quote:{sym}")
        if entry is not None and entry.age() < ttl:
            out[sym] = entry.value
        else:
            missing.append(sym)
    if missing:
        bars = {}
        to_fetch = [s for s in missing if not _recently_without_data(s)]
        if to_fetch:
            try:
                bars = yahoo.batch_bars(to_fetch)
                for sym in to_fetch:
                    if sym not in bars:
                        no_quote_cache.set(sym, True)
            except Exception as e:  # noqa: BLE001 - fall through to stale values
                logger.info("batch quotes failed: %s", e)
        now = calc.now_ist()
        for sym in missing:
            q = quote_from_history(sym, bars[sym], retrieved_at=now, status=status) if sym in bars else None
            if q is not None:
                cache.set(f"quote:{sym}", q)
                out[sym] = q
                continue
            entry = cache.peek(f"quote:{sym}")
            if entry is not None:
                out[sym] = entry.value.model_copy(update={"freshness": Freshness.STALE})
    return out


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
        try:
            payload = nse.client.get_json("/api/allIndices")
            rows = normalize_all_indices(payload, retrieved_at=calc.now_ist(), status=_status_enum(), wanted=wanted)
            if rows:
                return rows
        except Exception as e:  # noqa: BLE001
            logger.info("NSE indices unavailable (%s); using Yahoo", e)
        rows = _indices_from_yahoo(wanted)
        if not rows:
            raise LookupError("no index rows")
        return rows

    res = cache.get_or_load(key, _load, ttl)
    rows = res.value
    if res.stale:
        rows = [r.model_copy(update={"freshness": Freshness.STALE}) for r in rows]
    return rows, res.stale


# Yahoo symbols for the indices we show. Used for intraday lines, for Sensex
# (not an NSE index) and as the fallback when NSE is unavailable.
YAHOO_INDEX = {
    "NIFTY 50": "^NSEI", "SENSEX": "^BSESN", "NIFTY BANK": "^NSEBANK", "NIFTY IT": "^CNXIT",
    "NIFTY NEXT 50": "^NSMIDCP", "NIFTY MIDCAP 50": "^NSEMDCP50", "INDIA VIX": "^INDIAVIX",
    "NIFTY AUTO": "^CNXAUTO", "NIFTY PHARMA": "^CNXPHARMA", "NIFTY FMCG": "^CNXFMCG",
    "NIFTY METAL": "^CNXMETAL", "NIFTY ENERGY": "^CNXENERGY", "NIFTY REALTY": "^CNXREALTY",
}
HEADLINE_INDICES = {"NIFTY 50": "Nifty 50", "SENSEX": "Sensex", "NIFTY BANK": "Nifty Bank",
                    "NIFTY MIDCAP 50": "Nifty Midcap 50", "INDIA VIX": "India VIX"}
SECTOR_INDICES = {"NIFTY AUTO": "Auto", "NIFTY BANK": "Bank", "NIFTY ENERGY": "Energy", "NIFTY FMCG": "FMCG",
                  "NIFTY IT": "IT", "NIFTY METAL": "Metal", "NIFTY PHARMA": "Pharma", "NIFTY REALTY": "Realty"}
INDEX_RANGES = {"1d": ("1d", "5m"), "1mo": ("1mo", "1d"), "1y": ("1y", "1d"), "2y": ("2y", "1d"), "5y": ("5y", "1wk")}


def _indices_from_yahoo(wanted: dict[str, str]) -> list[IndexQuote]:
    keys = [k for k in wanted if k in YAHOO_INDEX]
    if not keys:
        return []
    bars = yahoo.batch_bars([YAHOO_INDEX[k] for k in keys])
    now, status = calc.now_ist(), _status_enum()
    rows = []
    for k in keys:
        df = bars.get(YAHOO_INDEX[k])
        q = quote_from_history(k, df, retrieved_at=now, status=status) if df is not None else None
        if q is not None:
            rows.append(IndexQuote(name=wanted[k], last=q.last_price, previous_close=q.previous_close,
                                   change=q.change, change_pct=q.change_pct, source=q.source, freshness=q.freshness))
    return rows


def _intraday_index_lines() -> dict[str, list[float]]:
    """Closing values of the latest session's 5-minute bars."""
    bars = yahoo.batch_bars([YAHOO_INDEX[k] for k in HEADLINE_INDICES], period="1d", interval="5m")
    lines = {k: [round(float(v), 2) for v in bars[YAHOO_INDEX[k]]["Close"].dropna()]
             for k in HEADLINE_INDICES if YAHOO_INDEX[k] in bars}
    if not lines:
        raise LookupError("no intraday index bars")  # never cache an empty result
    return lines


def _load_sensex() -> IndexQuote:
    rows = _indices_from_yahoo({"SENSEX": "Sensex"})
    if not rows:
        raise LookupError("Sensex unavailable")
    return rows[0]


def get_index_board() -> dict:
    """Headline and sector indices for the overview page."""
    headline = {r.name: r for r in get_indices({k: v for k, v in HEADLINE_INDICES.items() if k != "SENSEX"})[0]}
    sectors = get_indices(SECTOR_INDICES)[0]
    ttl = BOARD_TTL_OPEN if _status_enum() == SessionStatus.OPEN else QUOTE_TTL_CLOSED
    try:
        headline["Sensex"] = cache.get_or_load(
            "index:sensex", _load_sensex, ttl, REFRESH_WINDOW).value
    except Exception as e:  # noqa: BLE001
        logger.info("Sensex unavailable: %s", e)
    try:
        lines = cache.get_or_load("index:lines", _intraday_index_lines, 300.0, REFRESH_WINDOW).value
    except Exception as e:  # noqa: BLE001 - no line is shown rather than a made-up one
        logger.info("index lines unavailable: %s", e)
        lines = {}
    return {
        "headline": [{"key": k, **headline[name].model_dump(mode="json"), "line": lines.get(k)}
                     for k, name in HEADLINE_INDICES.items() if name in headline],
        "sectors": [r.model_dump(mode="json") for r in sectors],
    }


def get_index_history(key: str, range_: str) -> pd.DataFrame:
    period, interval = INDEX_RANGES[range_]
    ttl = 120.0 if range_ == "1d" else HISTORY_TTL
    symbol = YAHOO_INDEX[key]
    return cache.get_or_load(f"index-history:{key}:{range_}",
                             lambda: yahoo.history(symbol, period=period, interval=interval).dropna(subset=["Close"]),
                             ttl, REFRESH_WINDOW).value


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
    ttl = BOARD_TTL_OPEN if _status_enum() == SessionStatus.OPEN else QUOTE_TTL_CLOSED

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

    res = cache.get_or_load(f"constituents:{index_name}", _load_with_fallback, ttl, REFRESH_WINDOW)
    return res.value, res.stale


def _constituents_from_yahoo() -> list[dict]:
    from .universe import NIFTY50, NIFTY50_AS_OF

    names = dict(NIFTY50)
    bars = yahoo.batch_bars(list(names))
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


def preload_histories(symbols: list[str], period: str) -> None:
    """Fill the history cache for many symbols with one batched download."""
    missing = []
    for sym in symbols:
        entry = cache.peek(f"hist:{sym}:{period}")
        if entry is None or entry.age() >= HISTORY_TTL:
            missing.append(sym)
    if len(missing) < 2:
        return
    for sym, df in yahoo.batch_bars(missing, period=period).items():
        cache.set(f"hist:{sym}:{period}", df)


def get_intraday(symbol: str, period: str) -> pd.DataFrame:
    sym = normalize_symbol(symbol)
    interval = {"1d": "5m", "5d": "15m"}[period]
    return cache.get_or_load(f"intraday:{sym}:{period}",
                             lambda: yahoo.history(sym, period=period, interval=interval).dropna(subset=["Close"]),
                             120.0, REFRESH_WINDOW).value


def search_symbols(query: str, limit: int = 8) -> list[dict]:
    """NSE shares matching a symbol or company name: Nifty 50 first, then Yahoo search."""
    from .universe import NIFTY50

    q = query.strip().lower()
    if not q:
        return []
    hits = [(s, n) for s, n in NIFTY50 if s.lower().startswith(q)]
    hits += [(s, n) for s, n in NIFTY50 if q in s.lower() or q in n.lower()]
    if len(q) >= 2:
        try:
            found = cache.get_or_load(f"search:{q}", lambda: yahoo.search_nse_equities(q), 24 * 3600.0).value
            hits += [(r["symbol"], r["name"]) for r in found]
        except Exception as e:  # noqa: BLE001
            logger.info("symbol search unavailable: %s", e)
    names: dict[str, str] = {}
    for sym, name in hits:
        names.setdefault(sym, name)
    return [{"symbol": s, "name": n} for s, n in list(names.items())[:limit]]


PROFILE_TTL = 7 * 24 * 3600.0
UNKNOWN_TTL = 3600.0       # wait before asking again for a company that was not found


class _UnknownCompany(LookupError):
    pass


def _find_company(key: str, search) -> dict | None:
    """`search()`, remembered for days when it finds a company and for an hour when it does not."""
    missed = no_profile_cache.peek(key)
    if missed is not None and missed.age() < UNKNOWN_TTL:
        return None

    def _load() -> dict:
        found = search()
        if not found:
            raise _UnknownCompany(key)
        return found

    try:
        return profile_cache.get_or_load(key, _load, PROFILE_TTL).value
    except _UnknownCompany:
        no_profile_cache.set(key, True)
        return None


def company_profile(symbol: str) -> dict | None:
    """Name, sector and industry of an NSE share, or None when Yahoo does not know it."""
    sym = normalize_symbol(symbol)

    def _search() -> dict | None:
        # Yahoo's search finds nothing for symbols with "&", so those go by name.
        found = yahoo.search_profile((companies.name_of(sym) or sym) if "&" in sym else f"{sym}.NS")
        if not found or found["symbol"] != sym:
            return None
        companies.remember(sym, found["name"])
        return found

    return _find_company(f"profile:{sym}", _search)


def symbol_for_isin(isin: str) -> dict | None:
    """The NSE share with this ISIN, or None."""
    return _find_company(f"isin:{isin}", lambda: yahoo.search_profile(isin))


def cache_stats() -> dict:
    return {
        "cache": cache.stats(),
        "breakers": {"nse": nse.client.breaker_states(), "yahoo": yahoo.breaker.state},
        "nse_enabled": nse.enabled(),
    }
