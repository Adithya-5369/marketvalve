"""MarketValve API.

Endpoints are plain `def` on purpose: the data providers are blocking
libraries, and FastAPI runs sync endpoints in a worker pool. (Pre-2.0 they
were `async def`, which blocked the event loop on every upstream call.)
"""

from __future__ import annotations

import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

import ta as ta_lib
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import features
from agents import llm_router
from analytics import signals as signals_mod
from agents.market_agent import run_agent
from marketdata import calc, service
from marketdata.resilience import TTLCache
from marketdata.schema import SessionStatus
from security.auth import Identity, RateLimiter, identify
from tools.mutual_funds import analyze_fund_portfolio, get_fund_nav, search_mutual_funds
from tools.opportunity_radar import (
    detect_signals, fetch_corporate_filings, fetch_insider_trades, fetch_management_commentary,
    fetch_market_news, fetch_nse_direct_deals, fetch_quarterly_results,
)

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("marketvalve")

app = FastAPI(title="MarketValve API", version="2.0.0-dev")

_origins = [o.strip() for o in os.getenv(
    "MV_CORS_ORIGINS", "http://localhost:3000,https://marketvalve.vercel.app").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)

# Abuse/cost controls (per verified uid, else per client address).
chat_limiter = RateLimiter(limit=int(os.getenv("MV_CHAT_PER_10MIN", "15")), window_seconds=600)
chat_daily_limiter = RateLimiter(limit=int(os.getenv("MV_CHAT_PER_DAY", "60")), window_seconds=86400)
heavy_limiter = RateLimiter(limit=10, window_seconds=60)
_endpoint_cache = TTLCache(max_entries=256)


def _sanitize_floats(obj):
    """Recursively replace NaN/Infinity floats with None for JSON safety."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _sanitize_floats(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_floats(v) for v in obj]
    return obj


def _num_list(series) -> list:
    return [calc.to_float(x) for x in series]


# --------------------------------------------------------------------------
# Health
# --------------------------------------------------------------------------

@app.get("/")
def root():
    return {"status": "MarketValve API is running"}


@app.get("/health")
def health():
    return {"status": "ok", "service": "MarketValve API"}


@app.get("/ready")
def ready():
    """Dependency status for monitoring. Contains no user data."""
    return {"data": service.cache_stats(), "llm": llm_router.status()}


@app.get("/features")
def get_features():
    """Feature flags and disclaimer text for the frontend."""
    return features.snapshot()


# --------------------------------------------------------------------------
# Market data
# --------------------------------------------------------------------------

@app.get("/market-status")
def get_market_status():
    st = service.market_status()
    return {
        "is_open": st["status"] in (SessionStatus.OPEN, SessionStatus.PRE_OPEN),
        "status": st["label"],
        "session": st["status"].value,
        "trade_date": st["trade_date"],
        "reason": st["message"] if st["status"] == SessionStatus.CLOSED or not st["verified"] else None,
        "source": st["source"],
        "verified": st["verified"],
        "timestamp": calc.now_ist().isoformat(),
    }


@app.get("/quote/{symbol}")
def get_quote(symbol: str):
    try:
        return service.get_quote(symbol).legacy_dict()
    except service.InvalidSymbol:
        raise HTTPException(status_code=400, detail="Invalid NSE symbol")
    except Exception:  # noqa: BLE001
        logger.warning("quote unavailable for %s", symbol[:24])
        return {"status": "error", "symbol": symbol.upper()[:24], "freshness": "unavailable",
                "message": "Quote unavailable right now. Please retry shortly."}


@app.get("/stocks")
def get_stocks():
    """Nifty 50 constituents (one shared upstream call for all users)."""
    try:
        rows, stale = service.get_index_constituents("NIFTY 50")
    except Exception:  # noqa: BLE001
        logger.warning("Nifty 50 constituents unavailable")
        return []
    out = []
    for r in rows:
        pct = r["change_pct"]
        out.append({
            # 2.0 fields first; legacy keys below must win (old clients read
            # "change" as the percentage string).
            **r, "change_abs": r["change"], "stale": stale,
            "ticker": r["symbol"], "name": r["name"],
            "price": f"{r['last_price']:.2f}" if r["last_price"] is not None else "",
            "change": f"{pct:.2f}" if pct is not None else "",
            "positive": bool(pct is not None and pct >= 0),
        })
    return _sanitize_floats(out)


@app.get("/indices")
def get_indices():
    try:
        rows, stale = service.get_indices()
    except Exception:  # noqa: BLE001
        logger.warning("indices unavailable")
        return []
    return _sanitize_floats([{
        **r.model_dump(mode="json"),
        "change_abs": r.change,
        "stale": stale,
        # legacy keys last so they are not overwritten
        "name": r.name,
        "value": f"{r.last:.2f}" if r.last is not None else "",
        "change": f"{r.change_pct:.2f}" if r.change_pct is not None else "",
        "positive": bool(r.change_pct is not None and r.change_pct >= 0),
    } for r in rows])


ChartPeriod = Literal["1mo", "3mo", "6mo", "1y", "2y", "5y"]


@app.get("/chart/{ticker}")
def get_chart_data(ticker: str, period: ChartPeriod = "3mo"):
    """Daily OHLCV + indicators. The current session candle, if present, is
    marked incomplete so the UI can distinguish provisional signals."""
    try:
        clean = service.normalize_symbol(ticker)
    except service.InvalidSymbol:
        raise HTTPException(status_code=400, detail="Invalid NSE symbol")
    try:
        df = service.get_history(clean, period=period).copy()
    except Exception:  # noqa: BLE001
        logger.warning("history unavailable for %s", clean)
        return {"error": "Price history is unavailable right now."}

    quote = None
    complete = True
    try:
        quote = service.get_quote(clean)
        df, complete = service.merge_live_candle(df, quote)
    except Exception:  # noqa: BLE001
        pass

    close = df["Close"].astype(float)
    sma20 = ta_lib.trend.SMAIndicator(close=close, window=20).sma_indicator()
    sma50 = ta_lib.trend.SMAIndicator(close=close, window=50).sma_indicator()
    bb = ta_lib.volatility.BollingerBands(close=close, window=20)
    rsi = ta_lib.momentum.RSIIndicator(close=close, window=14).rsi()

    if quote is not None and quote.last_price is not None:
        last_price, prev_close = quote.last_price, quote.previous_close
    else:
        valid = close.dropna()
        last_price = float(valid.iloc[-1]) if len(valid) else None
        prev_close = float(valid.iloc[-2]) if len(valid) > 1 else None
    change, pct = calc.compute_change(last_price, prev_close)

    return _sanitize_floats({
        "ticker": clean,
        "dates": [d.strftime("%Y-%m-%d") for d in df.index],
        "lastPrice": last_price,
        "previousClose": prev_close,
        "change": change,
        "changePct": pct,
        "lastCandleComplete": complete,
        "freshness": quote.freshness.value if quote else "end_of_day",
        "asOf": (quote.exchange_timestamp.isoformat() if quote and quote.exchange_timestamp else None),
        "source": "Yahoo Finance daily bars" + (" + NSE current session" if quote and quote.source == "nse_website" else ""),
        "priceBasis": "split-adjusted, not dividend-adjusted",
        "ohlc": {
            "open": _num_list(df["Open"]), "high": _num_list(df["High"]),
            "low": _num_list(df["Low"]), "close": _num_list(close),
        },
        "volume": [calc.to_int(x) for x in df["Volume"]],
        "sma20": _num_list(sma20), "sma50": _num_list(sma50),
        "bb_upper": _num_list(bb.bollinger_hband()), "bb_lower": _num_list(bb.bollinger_lband()),
        "rsi": _num_list(rsi),
    })


# --------------------------------------------------------------------------
# Radar and scanner (expensive: shared cache, rate limited)
# --------------------------------------------------------------------------

def _heavy_guard(request: Request) -> Identity:
    ident = identify(request)
    heavy_limiter.enforce(ident.key)
    return ident


@app.get("/radar")
def get_radar(stock: str = "ALL", _: Identity = Depends(_heavy_guard)):
    if not features.enabled("opportunity_radar"):
        raise HTTPException(status_code=404, detail="Opportunity Radar is disabled in this deployment.")
    query = stock.upper().strip()[:24]
    if query != "ALL":
        try:
            query = service.normalize_symbol(query)
        except service.InvalidSymbol:
            raise HTTPException(status_code=400, detail="Invalid NSE symbol")

    def _load():
        articles = fetch_market_news()
        signals = detect_signals(articles, "" if query == "ALL" else query)
        return {
            "date": calc.now_ist().strftime("%d %b %Y"),
            "generated_at": calc.now_ist().isoformat(),
            "nse_deals": fetch_nse_direct_deals(query),
            "signals": signals,
            "total_signals": len(signals),
            "corporate_filings": fetch_corporate_filings(query),
            "insider_trades": fetch_insider_trades(query),
            "quarterly_results": fetch_quarterly_results(query),
            "management_commentary": fetch_management_commentary(query),
        }

    res = _endpoint_cache.get_or_load(f"radar:{query}", _load, ttl=300)
    return {**res.value, "cached_age_seconds": int(res.age_seconds), "stale": res.stale,
            "disclaimer": features.DISCLAIMER_SHORT}


SCAN_INDEX = {
    "nifty50": "NIFTY 50", "banknifty": "NIFTY BANK", "finnifty": "NIFTY FINANCIAL SERVICES",
    "midcapnifty": "NIFTY MIDCAP 50", "nifty200": "NIFTY 200",
}


def _bar_confirmed(df) -> bool:
    """False when the last daily bar is today's still-running session."""
    last = df.index[-1]
    last_date = (last.tz_convert(calc.IST) if getattr(last, "tzinfo", None) else last).date()
    status = service.market_status()["status"]
    return not (last_date == calc.now_ist().date() and status in (SessionStatus.OPEN, SessionStatus.PRE_OPEN))


def _signal_payload(df, sig, *, with_direction: bool, with_evidence: bool) -> dict:
    item = {"key": sig.key, "type": sig.label, "detail": sig.describe,
            "direction": sig.direction if with_direction else "neutral"}
    if with_evidence:
        ev = signals_mod.evidence(df, sig.key)
        item["evidence"] = ev["horizons"]
        item["evidence_summary"] = signals_mod.summarize_evidence(ev)
    return item


def _scan_symbol(symbol: str) -> dict | None:
    df = service.get_history(symbol, period="2y").dropna(subset=["Close"])
    if len(df) < 60:
        return None
    found = signals_mod.latest_signals(df)
    if not found:
        return None
    with_dir = features.enabled("directional_signals")
    with_ev = features.enabled("signal_evidence")
    rsi = calc.to_float(ta_lib.momentum.RSIIndicator(close=df["Close"].astype(float), window=14).rsi().iloc[-1])
    return {
        "symbol": symbol,
        "price": round(float(df["Close"].iloc[-1]), 2),
        "rsi": round(rsi, 1) if rsi is not None else None,
        "as_of": df.index[-1].strftime("%Y-%m-%d"),
        "confirmed": _bar_confirmed(df),
        "signals": [_signal_payload(df, s, with_direction=with_dir, with_evidence=with_ev) for s in found],
    }


@app.get("/signals/{ticker}")
def get_signals(ticker: str, request: Request):
    """Signals on the latest daily bar of one stock, with historical evidence."""
    heavy_limiter.enforce(identify(request).key)
    try:
        sym = service.normalize_symbol(ticker)
    except service.InvalidSymbol:
        raise HTTPException(status_code=400, detail="Invalid NSE symbol")
    try:
        df = service.get_history(sym, period="2y").dropna(subset=["Close"])
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=503, detail="Price history unavailable")
    with_dir = features.enabled("directional_signals")
    with_ev = features.enabled("signal_evidence")
    return _sanitize_floats({
        "symbol": sym,
        "as_of": df.index[-1].strftime("%Y-%m-%d"),
        "confirmed": _bar_confirmed(df),
        "signals": [_signal_payload(df, s, with_direction=with_dir, with_evidence=with_ev)
                    for s in signals_mod.latest_signals(df)],
        "methodology": signals_mod.METHODOLOGY if with_ev else None,
        "disclaimer": features.DISCLAIMER_SHORT,
    })


@app.get("/scan")
def scan_nse_universe(scope: str = "nifty200", _: Identity = Depends(_heavy_guard)):
    """Technical scan on daily bars. Result shared by all users for 15 minutes."""
    index_name = SCAN_INDEX.get(scope.lower(), "NIFTY 200")

    def _load():
        scope_used, note = index_name, None
        try:
            rows, _ = service.get_index_constituents(index_name)
        except Exception:  # noqa: BLE001
            # Requested universe unavailable: scan Nifty 50 instead and say so,
            # rather than mislabelling the result as the requested index.
            rows, _ = service.get_index_constituents("NIFTY 50")
            scope_used = "NIFTY 50"
            note = f"{index_name} constituents are unavailable right now; scanned NIFTY 50 instead."
        tickers = [r["symbol"] for r in rows]
        if not tickers:
            raise LookupError(f"universe {index_name} unavailable")
        alerts, errors = [], 0
        with ThreadPoolExecutor(max_workers=4) as pool:  # bounded upstream concurrency
            futures = {pool.submit(_scan_symbol, t): t for t in tickers}
            for f in futures:
                try:
                    r = f.result(timeout=60)
                    if r:
                        alerts.append(r)
                except Exception:  # noqa: BLE001
                    errors += 1
        return {
            "date": calc.now_ist().strftime("%d %b %Y %H:%M IST"),
            "scope": scope_used,
            "requested_scope": index_name,
            "note": note,
            "basis": "Daily bars. 'confirmed: false' means the signal is on today's still-running session and may disappear by the close.",
            "methodology": signals_mod.METHODOLOGY if features.enabled("signal_evidence") else None,
            "disclaimer": features.DISCLAIMER_SHORT,
            "total_in_universe": len(tickers),
            "scanned": len(tickers) - errors,
            "errors": errors,
            "total_alerts": len(alerts),
            "alerts": sorted(alerts, key=lambda x: len(x["signals"]), reverse=True),
        }

    try:
        res = _endpoint_cache.get_or_load(f"scan:{index_name}", _load, ttl=900)
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=503, detail="Scanner data source unavailable. Try again later.")
    return _sanitize_floats({**res.value, "cached_age_seconds": int(res.age_seconds), "stale": res.stale})


# --------------------------------------------------------------------------
# AI chat
# --------------------------------------------------------------------------

class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8000)


class Query(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    portfolio: list[dict] = Field(default_factory=list, max_length=100)
    history: list[ChatTurn] = Field(default_factory=list, max_length=40)


@app.post("/chat")
def chat(query: Query, request: Request):
    # The AI chat spends LLM quota: a verified sign-in is required unless
    # auth is switched off for local development (MV_AUTH_MODE=off).
    ident = identify(request, require_verified=True)
    chat_limiter.enforce(ident.key)
    chat_daily_limiter.enforce(ident.key)
    return run_agent(query.message, query.portfolio, [t.model_dump() for t in query.history])


# --------------------------------------------------------------------------
# Mutual funds
# --------------------------------------------------------------------------

@app.get("/mf/search")
def mf_search(q: str = ""):
    return search_mutual_funds(q) if q else []


@app.get("/mf/nav/{scheme_code}")
def mf_nav(scheme_code: str):
    return get_fund_nav(scheme_code)


class MFPortfolio(BaseModel):
    holdings: list[dict] = Field(default_factory=list, max_length=50)


@app.post("/mf/analyze")
def mf_analyze(portfolio: MFPortfolio, request: Request):
    heavy_limiter.enforce(identify(request).key)
    return analyze_fund_portfolio(portfolio.holdings)
