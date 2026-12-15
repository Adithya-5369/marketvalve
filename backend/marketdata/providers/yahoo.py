"""Yahoo Finance adapter (via yfinance).

COMPLIANCE NOTE: yfinance uses Yahoo's public website endpoints; Yahoo's terms
restrict use to personal, non-commercial purposes. See docs/DATA_SOURCES.md.

Prices are requested with auto_adjust=False: 'Close' is then split-adjusted
but NOT dividend-adjusted, which matches the prices the exchange displays. The
dividend-adjusted series is exposed separately as 'Adj Close'.
"""

from __future__ import annotations

import logging

import pandas as pd

from ..resilience import CircuitBreaker, retry_call

logger = logging.getLogger(__name__)

breaker = CircuitBreaker("yahoo", failure_threshold=5, reset_after=60)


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


def batch_daily(symbols: list[str], period: str = "5d") -> dict[str, pd.DataFrame]:
    """Daily bars for many symbols in one upstream request."""
    import yfinance as yf

    _check_enabled()
    ysyms = [to_yahoo_symbol(s) for s in symbols]

    def _fetch():
        return yf.download(ysyms, period=period, interval="1d", group_by="ticker", auto_adjust=False,
                           threads=False, progress=False)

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
