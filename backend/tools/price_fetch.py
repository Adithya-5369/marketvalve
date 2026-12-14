"""AI tool: latest quote for an NSE stock or index, via the shared data layer.

Same cache and contract as the REST /quote endpoint, so chat and dashboard
never disagree.
"""

from langchain_core.tools import tool

from marketdata import service

INDEX_ALIASES = {
    "NIFTY": "NIFTY 50", "NIFTY50": "NIFTY 50", "BANKNIFTY": "NIFTY BANK", "NIFTYBANK": "NIFTY BANK",
    "NIFTYIT": "NIFTY IT", "NIFTYPHARMA": "NIFTY PHARMA", "NIFTYMIDCAP": "NIFTY MIDCAP 50",
    "NIFTYNEXT50": "NIFTY NEXT 50", "FINNIFTY": "NIFTY FINANCIAL SERVICES",
}
FRESHNESS_TEXT = {
    "live": "live", "delayed": "delayed", "end_of_day": "end of day (market closed)",
    "stale": "STALE (provider unavailable, last cached value)", "unavailable": "unavailable",
}


def _fmt(v, prefix="₹"):
    return f"{prefix}{v:,.2f}" if isinstance(v, (int, float)) else "n/a"


def _index_text(key: str) -> str | None:
    nse_name = INDEX_ALIASES.get(key)
    if not nse_name:
        return None
    rows, _ = service.get_indices({nse_name: nse_name})
    if not rows:
        return None
    r = rows[0]
    ts = r.exchange_timestamp.strftime("%d %b %Y %H:%M IST") if r.exchange_timestamp else "unknown time"
    return (f"Index: {r.name}\nValue: {r.last:,.2f}\nChange vs previous close: {r.change:+,.2f} ({r.change_pct:+.2f}%)\n"
            f"Previous close: {r.previous_close:,.2f}\nAs of: {ts} | Freshness: {FRESHNESS_TEXT[r.freshness.value]}\n"
            f"Source: NSE")


@tool
def price_fetch(ticker: str) -> str:
    """Latest price, change vs previous close, day range and timestamp for an NSE
    stock (e.g. RELIANCE, TCS, M&M) or index (NIFTY50, BANKNIFTY, NIFTYIT).
    Sensex is a BSE index and is not available from this tool."""
    key = ticker.upper().strip().replace(" ", "").replace(".NS", "")
    try:
        text = _index_text(key)
        if text:
            return text
    except Exception:  # noqa: BLE001
        pass
    try:
        q = service.get_quote(key)
    except service.InvalidSymbol:
        return f"'{ticker}' is not a valid NSE symbol."
    except Exception:  # noqa: BLE001
        return f"Quote for '{ticker}' is unavailable right now (data providers not reachable)."
    as_of = (q.exchange_timestamp.strftime("%d %b %Y %H:%M IST") if q.exchange_timestamp
             else f"session {q.session_date}")
    lines = [
        f"Company: {q.name or q.symbol} ({q.symbol}, NSE)",
        f"Last price: {_fmt(q.last_price)}",
        f"Change vs previous close: {q.change:+,.2f} ({q.change_pct:+.2f}%)" if q.change is not None else "Change: n/a",
        f"Previous close: {_fmt(q.previous_close)} | Open: {_fmt(q.open)} | High: {_fmt(q.high)} | Low: {_fmt(q.low)}",
        f"As of: {as_of} | Freshness: {FRESHNESS_TEXT[q.freshness.value]}",
        f"Source: {'NSE' if q.source == 'nse_website' else 'Yahoo Finance daily bars'}",
    ]
    if q.quality_flags:
        lines.append(f"Data quality flags: {', '.join(q.quality_flags)}")
    return "\n".join(lines)
