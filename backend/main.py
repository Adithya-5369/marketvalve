"""MarketValve API.

Endpoints are plain `def` on purpose: the data providers are blocking
libraries, and FastAPI runs sync endpoints in a worker pool. (Pre-2.0 they
were `async def`, which blocked the event loop on every upstream call.)
"""

from __future__ import annotations

import logging
import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Literal

import pandas as pd
import ta as ta_lib
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import AwareDatetime, BaseModel, Field

import features
from agents import llm_router
from analytics import my_day, portfolio_check, stock_facts
from analytics import signals as signals_mod
from agents.market_agent import run_agent
from marketdata import calc, companies, disclosures, news, service
from marketdata.resilience import TTLCache
from marketdata.schema import SessionStatus
from security.auth import Identity, RateLimiter, identify
from tools.mutual_funds import analyze_fund_portfolio, get_fund_nav, search_mutual_funds
from tools.opportunity_radar import (
    detect_signals, fetch_corporate_filings, fetch_deals, fetch_insider_trades, fetch_management_commentary,
    fetch_nse_direct_deals, fetch_quarterly_results, news_with_sentiment,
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
quote_limiter = RateLimiter(limit=60, window_seconds=60)  # pages poll once a minute
lookup_limiter = RateLimiter(limit=120, window_seconds=60)  # shared by the single-item lookups
brief_limiter = RateLimiter(limit=20, window_seconds=60)  # My Day asks for many symbols at once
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


def _lookup_guard(request: Request) -> None:
    """For endpoints where the caller chooses what is requested upstream."""
    lookup_limiter.enforce(identify(request).key)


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


@app.get("/quote/{symbol}", dependencies=[Depends(_lookup_guard)])
def get_quote(symbol: str):
    try:
        return service.get_quote(symbol).legacy_dict()
    except service.InvalidSymbol:
        raise HTTPException(status_code=400, detail="Invalid NSE symbol")
    except Exception:  # noqa: BLE001
        logger.warning("quote unavailable for %s", symbol[:24])
        return {"status": "error", "symbol": symbol.upper()[:24], "freshness": "unavailable",
                "message": "Quote unavailable right now. Please retry shortly."}


@app.get("/quotes")
def get_quotes(symbols: str, request: Request):
    """Quotes for up to 60 comma-separated symbols in one call."""
    quote_limiter.enforce(identify(request).key)
    wanted = [s for s in symbols.split(",") if s.strip()][:60]
    valid, unavailable = [], []
    for s in wanted:
        try:
            valid.append(service.normalize_symbol(s))
        except service.InvalidSymbol:
            unavailable.append(s.strip().upper()[:24])
    found = service.get_quotes(valid) if valid else {}
    unavailable += [s for s in valid if s not in found]
    return _sanitize_floats({"quotes": {s: q.model_dump(mode="json") for s, q in found.items()},
                             "unavailable": unavailable})


@app.get("/search", dependencies=[Depends(_lookup_guard)])
def search(q: str = ""):
    """NSE shares by symbol or company name."""
    return service.search_symbols(q[:40])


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


@app.get("/index-board")
def get_index_board():
    """Headline indices with their intraday line, and sector indices."""
    try:
        return _sanitize_floats(service.get_index_board())
    except Exception:  # noqa: BLE001
        logger.warning("index board unavailable")
        raise HTTPException(status_code=503, detail="Index data is unavailable right now.")


@app.get("/index-history/{key}", dependencies=[Depends(_lookup_guard)])
def get_index_history(key: str, range: Literal["1d", "1mo", "1y", "5y"] = "1d"):  # noqa: A002 - public query name
    if key not in service.YAHOO_INDEX:
        raise HTTPException(status_code=404, detail="Unknown index")
    try:
        df = service.get_index_history(key, range)
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=503, detail="Index history is unavailable right now.")
    return {"key": key, "range": range, "intraday": range == "1d", "source": "yahoo_finance",
            "times": [int(t.timestamp()) for t in df.index], "dates": [t.strftime("%Y-%m-%d") for t in df.index],
            "close": [round(float(v), 2) for v in df["Close"]]}


ChartPeriod = Literal["1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y"]
_PERIOD_MONTHS = {"1mo": 1, "3mo": 3, "6mo": 6, "1y": 12, "2y": 24, "5y": 60}


def _intraday_chart(symbol: str, period: str) -> dict:
    df = service.get_intraday(symbol, period)
    return _sanitize_floats({
        "ticker": symbol, "intraday": True,
        "times": [int(t.timestamp()) for t in df.index],
        "dates": [t.strftime("%Y-%m-%d %H:%M") for t in df.index],
        "source": "Yahoo Finance intraday bars", "freshness": "delayed",
        "ohlc": {k.lower(): _num_list(df[k]) for k in ("Open", "High", "Low", "Close")},
        "volume": [calc.to_int(x) for x in df["Volume"]],
    })


@app.get("/chart/{ticker}", dependencies=[Depends(_lookup_guard)])
def get_chart_data(ticker: str, period: ChartPeriod = "3mo"):
    """OHLCV + indicators. The current session candle, if present, is marked
    incomplete so the UI can distinguish provisional signals."""
    try:
        clean = service.normalize_symbol(ticker)
    except service.InvalidSymbol:
        raise HTTPException(status_code=400, detail="Invalid NSE symbol")
    try:
        if period in ("1d", "5d"):
            return _intraday_chart(clean, period)
        # Load more history than shown, so 50-day averages and 52-week figures
        # are complete, and switching period reuses the same cached bars.
        df = service.get_history(clean, period="5y" if period in ("2y", "5y") else "2y").copy()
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

    stats = stock_facts.price_stats(df)
    shown = df.index > df.index[-1] - pd.DateOffset(months=_PERIOD_MONTHS[period])
    df, close, sma20, sma50, rsi = df[shown], close[shown], sma20[shown], sma50[shown], rsi[shown]
    bb_upper, bb_lower = bb.bollinger_hband()[shown], bb.bollinger_lband()[shown]

    return _sanitize_floats({
        "ticker": clean,
        "intraday": False,
        "stats": stats,
        "dates": [d.strftime("%Y-%m-%d") for d in df.index],
        "lastPrice": last_price,
        "previousClose": prev_close,
        "change": change,
        "changePct": pct,
        "lastCandleComplete": complete and _bar_confirmed(df),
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
        "bb_upper": _num_list(bb_upper), "bb_lower": _num_list(bb_lower),
        "rsi": _num_list(rsi),
    })


# --------------------------------------------------------------------------
# Radar and scanner (expensive: shared cache, rate limited)
# --------------------------------------------------------------------------

@app.get("/news", dependencies=[Depends(_lookup_guard)])
def get_news(stock: str = "ALL"):
    """Recent headlines at once; sentiment is filled in by a background job."""
    try:
        query = service.normalize_symbol(stock)
    except service.InvalidSymbol:
        raise HTTPException(status_code=400, detail="Invalid NSE symbol")
    articles, missing = news.latest()
    rows, pending = news_with_sentiment(articles, "" if query == "ALL" else query)
    labelled = features.enabled("directional_signals")
    if not labelled:
        rows = [{**r, "sentiment": None, "reason": None, "confidence": None} for r in rows]
    return {"items": rows, "pending": pending and labelled, "sentiment_enabled": labelled,
            "sources": [{"name": s.name, "ok": s.name not in missing, "ai_ok": s.ai_ok} for s in news.SOURCES],
            "disclaimer": features.DISCLAIMER_SHORT}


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
        articles, _missing = news.latest()
        news_with_sentiment(articles, query)  # starts classification if any headline needs it
        signals = detect_signals(articles, query, wait=False)
        return {
            "date": calc.now_ist().strftime("%d %b %Y"),
            "generated_at": calc.now_ist().isoformat(),
            "nse_deals": fetch_nse_direct_deals(query),
            "deals": fetch_deals(query),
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
    item = {"key": sig.key, "type": sig.label, "detail": sig.describe, "meaning": signals_mod.MEANINGS[sig.key],
            "direction": sig.direction if with_direction else "neutral"}
    if with_evidence:
        ev = signals_mod.evidence(df, sig.key)
        item["evidence"] = ev["horizons"]
        item["evidence_summary"] = signals_mod.summarize_evidence(ev)
    return item


def _scan_symbol(symbol: str) -> dict | None:
    """Figures and patterns of one stock, or None when its history is too short."""
    df = service.get_history(symbol, period="2y").dropna(subset=["Close"])
    if len(df) < 60:
        return None
    found = signals_mod.latest_signals(df)
    with_dir = features.enabled("directional_signals")
    with_ev = features.enabled("signal_evidence")
    rsi = calc.to_float(ta_lib.momentum.RSIIndicator(close=df["Close"].astype(float), window=14).rsi().iloc[-1])
    return {
        "symbol": symbol,
        "price": round(float(df["Close"].iloc[-1]), 2),
        "rsi": round(rsi, 1) if rsi is not None else None,
        "as_of": df.index[-1].strftime("%Y-%m-%d"),
        "confirmed": _bar_confirmed(df),
        **stock_facts.facts(df),
        "signals": [_signal_payload(df, s, with_direction=with_dir, with_evidence=with_ev) for s in found],
    }


def _next_dates() -> tuple[dict[str, dict], bool]:
    """The next announced date of each company, and whether NSE's calendar answered in full."""
    today = calc.now_ist().date()
    events, complete = disclosures.company_events()  # sorted by date
    upcoming: dict[str, dict] = {}
    for e in events:
        if e["date"] >= today:
            upcoming.setdefault(e["symbol"], {"date": e["date"].isoformat(), "title": e["title"], "kind": e["kind"]})
    return upcoming, complete


def _nifty_month_change() -> float | None:
    try:
        return stock_facts.price_stats(service.get_index_history("NIFTY 50", "1y"))["returns"]["1mo"]
    except Exception:  # noqa: BLE001 - the comparison is then left out
        return None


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
def scan_nse_universe(scope: str = "nifty200", symbols: str = "", _: Identity = Depends(_heavy_guard)):
    """Technical scan on daily bars. Result shared by all users for 15 minutes.

    `symbols` (comma separated, up to 50) scans those stocks instead of an index.
    """
    index_name = SCAN_INDEX.get(scope.lower(), "NIFTY 200")
    custom = []
    for s in symbols.split(",")[:50]:
        try:
            custom.append(service.normalize_symbol(s))
        except service.InvalidSymbol:
            continue
    if symbols and not custom:
        raise HTTPException(status_code=400, detail="No valid NSE symbols to scan")

    def _load():
        scope_used, note, names = index_name, None, {}
        if custom:
            tickers, scope_used = sorted(set(custom)), "Your stocks"
        else:
            try:
                rows, _ = service.get_index_constituents(index_name)
            except Exception:  # noqa: BLE001
                # Requested universe unavailable: scan Nifty 50 instead and say so,
                # rather than mislabelling the result as the requested index.
                rows, _ = service.get_index_constituents("NIFTY 50")
                scope_used = "NIFTY 50"
                note = f"{index_name} constituents are unavailable right now; scanned NIFTY 50 instead."
            tickers = [r["symbol"] for r in rows]
            names = {r["symbol"]: r.get("name") for r in rows}
        if not tickers:
            raise LookupError(f"universe {index_name} unavailable")
        try:
            service.preload_histories(tickers, "2y")
        except Exception:  # noqa: BLE001 - symbols are then loaded one by one
            logger.info("batch history failed; loading symbols one by one")
        found, too_new, failed = [], [], []
        with ThreadPoolExecutor(max_workers=4) as pool:  # bounded upstream concurrency
            futures = {pool.submit(_scan_symbol, t): t for t in tickers}
            for f, ticker in futures.items():
                try:
                    r = f.result(timeout=60)
                    if r:
                        found.append(r)
                    else:
                        too_new.append(ticker)
                except Exception:  # noqa: BLE001
                    failed.append(ticker)
        dates, dates_complete = _next_dates()
        for r in found:
            r["name"] = names.get(r["symbol"]) or companies.name_of(r["symbol"])
            r["next_event"] = dates.get(r["symbol"])
        found.sort(key=lambda r: (len(r["signals"]), abs(r["change_pct"] or 0)), reverse=True)
        alerts = [r for r in found if r["signals"]]
        return {
            "date": calc.now_ist().strftime("%d %b %Y %H:%M IST"),
            "scope": scope_used,
            "requested_scope": index_name,
            "note": note,
            "basis": "Daily bars. 'confirmed: false' means the signal is on today's still-running session and may disappear by the close.",
            "methodology": signals_mod.METHODOLOGY if features.enabled("signal_evidence") else None,
            "disclaimer": features.DISCLAIMER_SHORT,
            "total_in_universe": len(tickers),
            "scanned": len(tickers) - len(failed),
            "errors": len(failed),
            "failed": failed,
            "total_alerts": len(alerts),
            "alerts": alerts,
            "others": [r for r in found if not r["signals"]],
            "too_new": too_new,
            "as_of": max((r["as_of"] for r in found), default=None),
            "breadth": stock_facts.breadth(found),
            "nifty_1mo_pct": _nifty_month_change(),
            "source": "yahoo_finance",
            "gaps": [] if dates_complete else ["events"],
        }

    try:
        key = "scan:" + (",".join(sorted(set(custom))) if custom else index_name)
        res = _endpoint_cache.get_or_load(key, _load, ttl=900)
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=503, detail="Scanner data source unavailable. Try again later.")
    return _sanitize_floats({**res.value, "cached_age_seconds": int(res.age_seconds), "stale": res.stale})


# --------------------------------------------------------------------------
# My Day, move reasons, events, portfolio check (lookups and rules, no AI)
# --------------------------------------------------------------------------

def _valid_symbols(symbols: list[str]) -> list[str]:
    out = []
    for s in symbols:
        try:
            out.append(service.normalize_symbol(s))
        except service.InvalidSymbol:
            continue
    return list(dict.fromkeys(out))


class MyDayRequest(BaseModel):
    symbols: list[str] = Field(max_length=300)
    since: AwareDatetime | None = None


@app.post("/my-day")
def get_my_day(body: MyDayRequest, request: Request):
    """Filings, deals, events, headlines and big moves for the caller's own stocks."""
    brief_limiter.enforce(identify(request).key)
    return _sanitize_floats(my_day.build(_valid_symbols(body.symbols), body.since))


@app.get("/why/{symbol}", dependencies=[Depends(_lookup_guard)])
def get_why(symbol: str):
    """What was published around the latest session's move of one stock."""
    try:
        sym = service.normalize_symbol(symbol)
    except service.InvalidSymbol:
        raise HTTPException(status_code=400, detail="Invalid NSE symbol")
    try:
        return _sanitize_floats(my_day.why(sym))
    except Exception as e:  # noqa: BLE001
        logger.warning("move reasons unavailable for %s: %s", sym, type(e).__name__)
        raise HTTPException(status_code=503,
                            detail="The price is unavailable right now, so the move cannot be explained.")


@app.get("/events", dependencies=[Depends(_lookup_guard)])
def get_events():
    """Board meetings and ex-dates of every company. The page filters them, so holdings are not sent."""
    rows, complete = disclosures.company_events()
    if not rows and not complete:
        raise HTTPException(status_code=503, detail="NSE's event calendar is unavailable right now.")
    today = calc.now_ist().date()
    return {"events": [{**e, "date": e["date"].isoformat()} for e in rows if e["date"] >= today],
            "until": (today + timedelta(days=disclosures.EVENT_DAYS)).isoformat(), "source": "NSE",
            "gaps": [] if complete else ["events"]}


class HeldStock(BaseModel):
    symbol: str = Field(max_length=30)
    qty: float = Field(gt=0, le=1e9)


class PortfolioCheckRequest(BaseModel):
    holdings: list[HeldStock] = Field(max_length=200)


@app.post("/portfolio/check")
def check_portfolio(body: PortfolioCheckRequest, _: Identity = Depends(_heavy_guard)):
    """Concentration, and how today's quantities would have done next to the Nifty 50."""
    quantities: dict[str, float] = {}
    for h in body.holdings:
        for sym in _valid_symbols([h.symbol]):
            quantities[sym] = quantities.get(sym, 0) + h.qty
    try:
        service.preload_histories(list(quantities), "2y")
    except Exception:  # noqa: BLE001 - symbols are then loaded one by one
        logger.info("batch history failed; loading symbols one by one")

    def _history(sym):
        try:
            return service.get_history(sym, period="2y")
        except Exception:  # noqa: BLE001 - reported as unpriced
            return None

    def _sector(sym):
        try:
            return (service.company_profile(sym) or {}).get("sector")
        except Exception:  # noqa: BLE001 - shown as not classified
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        prices = {s: df for s, df in zip(quantities, pool.map(_history, quantities)) if df is not None}
        sectors = dict(zip(prices, pool.map(_sector, prices)))
    try:
        nifty = service.get_index_history("NIFTY 50", "2y")
    except Exception:  # noqa: BLE001 - the comparison is then left empty
        nifty = None
    return _sanitize_floats({**portfolio_check.check(quantities, prices, nifty, sectors), "source": "yahoo_finance"})


ISIN_RE = re.compile(r"^IN[A-Z0-9]{9}[0-9]$")


def _valid_isin(isin: str) -> bool:
    """Format and check digit (Luhn, with letters written as 10 to 35)."""
    if not ISIN_RE.match(isin):
        return False
    digits = [int(d) for c in isin for d in str(int(c, 36))]
    doubled = [d * 2 for d in digits[-2::-2]]
    return (sum(digits[-1::-2]) + sum(d // 10 + d % 10 for d in doubled)) % 10 == 0


class IsinRequest(BaseModel):
    isins: list[str] = Field(max_length=100)


@app.post("/isin")
def resolve_isins(body: IsinRequest, _: Identity = Depends(_heavy_guard)):
    """NSE symbols for the ISINs in a broker's holdings file. Unknown ones are left out."""
    wanted = list(dict.fromkeys(i for i in body.isins if _valid_isin(i)))
    failed = []

    def _find(isin):
        try:
            return service.symbol_for_isin(isin)
        except Exception:  # noqa: BLE001
            failed.append(isin)
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        found = dict(zip(wanted, pool.map(_find, wanted)))
    if failed:
        raise HTTPException(status_code=503,
                            detail="Company lookup is unavailable right now. Try the file again in a few minutes.")
    return {"symbols": {i: {"symbol": p["symbol"], "name": p["name"]} for i, p in found.items() if p}}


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

@app.get("/mf/search", dependencies=[Depends(_lookup_guard)])
def mf_search(q: str = ""):
    return search_mutual_funds(q) if q else []


@app.get("/mf/nav/{scheme_code}", dependencies=[Depends(_lookup_guard)])
def mf_nav(scheme_code: str):
    return get_fund_nav(scheme_code)


class MFPortfolio(BaseModel):
    holdings: list[dict] = Field(default_factory=list, max_length=50)


@app.post("/mf/analyze")
def mf_analyze(portfolio: MFPortfolio, request: Request):
    heavy_limiter.enforce(identify(request).key)
    return analyze_fund_portfolio(portfolio.holdings)
