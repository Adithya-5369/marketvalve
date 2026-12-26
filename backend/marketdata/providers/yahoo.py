"""Yahoo Finance adapter (via yfinance).

COMPLIANCE NOTE: yfinance uses Yahoo's public website endpoints; Yahoo's terms
restrict use to personal, non-commercial purposes. See docs/DATA_SOURCES.md.

Prices are requested with auto_adjust=False: 'Close' is then split-adjusted
but NOT dividend-adjusted, which matches the prices the exchange displays. The
dividend-adjusted series is exposed separately as 'Adj Close'.
"""

from __future__ import annotations

import logging
import threading

import pandas as pd

from ..resilience import CircuitBreaker, retry_call

logger = logging.getLogger(__name__)

breaker = CircuitBreaker("yahoo", failure_threshold=5, reset_after=60)
# yf.download collects results in module-level state, so two downloads running
# at once overwrite each other and return empty frames.
_download_lock = threading.Lock()


class YahooUnavailable(RuntimeError):
    pass


def _check_enabled() -> None:
    import features  # backend/features.py

    if not features.enabled("restricted_data_sources"):
        raise YahooUnavailable("Yahoo Finance disabled: personal-use-only source (MV_DEPLOYMENT_MODE=public)")


def to_yahoo_symbol(symbol: str) -> str:
    s = symbol.upper().strip()
    if s.startswith("^") or s.endswith(".NS") or s.endswith(".BO"):
        return s
    return f"{s}.NS"


def history(symbol: str, period: str = "3mo", interval: str = "1d") -> pd.DataFrame:
    import yfinance as yf  # local import keeps module importable in tests

    _check_enabled()
    ysym = to_yahoo_symbol(symbol)

    def _fetch() -> pd.DataFrame:
        return yf.Ticker(ysym).history(period=period, interval=interval, auto_adjust=False)

    # An unknown symbol yields an empty frame. That is not a provider failure,
    # so it must not trip the breaker (otherwise bogus symbols could take the
    # provider offline for every user).
    df = breaker.call(lambda: retry_call(_fetch, attempts=2))
    if df is None or df.empty:
        raise YahooUnavailable(f"no history for {ysym}")
    return df


def batch_bars(symbols: list[str], period: str = "5d", interval: str = "1d") -> dict[str, pd.DataFrame]:
    """Bars for many symbols, downloaded with a small fixed number of workers."""
    import yfinance as yf

    _check_enabled()
    ysyms = [to_yahoo_symbol(s) for s in symbols]

    def _fetch():
        return yf.download(ysyms, period=period, interval=interval, group_by="ticker", auto_adjust=False,
                           threads=4, progress=False)

    with _download_lock:
        raw = breaker.call(lambda: retry_call(_fetch, attempts=2))
    out: dict[str, pd.DataFrame] = {}
    if raw is None or raw.empty:
        return out
    for sym, ysym in zip(symbols, ysyms):
        try:
            df = raw[ysym].dropna(subset=["Close"])
        except KeyError:
            continue
        if not df.empty:
            out[sym] = df
    return out


def search_profile(query: str) -> dict | None:
    """Name, sector and industry of the NSE share that best matches a symbol or ISIN."""
    import yfinance as yf

    _check_enabled()
    quotes = breaker.call(lambda: yf.Search(query, max_results=5, news_count=0).quotes)
    for q in quotes or []:
        symbol = str(q.get("symbol", ""))
        if symbol.endswith(".NS") and q.get("quoteType") in ("EQUITY", "ETF"):
            return {"symbol": symbol[:-3], "name": q.get("longname") or q.get("shortname") or symbol[:-3],
                    "sector": q.get("sector"), "industry": (q.get("industry") or "").replace("\ufffd", " - ") or None}
    return None


def search_nse_equities(query: str, limit: int = 8) -> list[dict]:
    """Company-name search, limited to NSE-listed shares."""
    import yfinance as yf

    _check_enabled()
    quotes = breaker.call(lambda: yf.Search(query, max_results=20, news_count=0).quotes)
    out = []
    for q in quotes or []:
        symbol = str(q.get("symbol", ""))
        if symbol.endswith(".NS") and q.get("quoteType") == "EQUITY":
            out.append({"symbol": symbol[:-3], "name": q.get("longname") or q.get("shortname") or symbol[:-3]})
    return out[:limit]
