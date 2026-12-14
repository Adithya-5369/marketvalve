"""
Mutual Fund Intelligence for MarketValve.

Data: mfapi.in (free, no key), which republishes AMFI daily NAVs.

Returns methodology (matches common Indian industry practice):
  * Trailing periods are measured by calendar date, not by row count. The
    start NAV is the last NAV published on or before (latest NAV date - period).
  * Periods < 1 year: absolute return. Periods >= 1 year: CAGR using the actual
    number of days between the two NAV dates.
  * If no NAV exists within 7 days of the target start date (fund too young or
    data gap) the period is reported as unavailable, never extrapolated.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Optional

import requests as req
from langchain_core.tools import tool

from marketdata.resilience import TTLCache

logger = logging.getLogger(__name__)

MFAPI = "https://api.mfapi.in/mf"
_cache = TTLCache(max_entries=2048)
NAV_TTL = 3600.0       # AMFI publishes NAVs once per business day
SEARCH_TTL = 6 * 3600.0
MAX_GAP_DAYS = 7

PERIODS = {  # label -> (days, annualise)
    "1W": (7, False), "1M": (30, False), "3M": (91, False), "6M": (182, False),
    "1Y": (365, True), "3Y": (3 * 365, True), "5Y": (5 * 365, True),
}


def _parse_nav_series(raw: list[dict]) -> list[tuple[date, float]]:
    """mfapi rows ('dd-mm-yyyy', 'nav') -> ascending [(date, nav)] without bad rows."""
    out: dict[date, float] = {}
    for row in raw or []:
        try:
            d = datetime.strptime(row["date"], "%d-%m-%Y").date()
            v = float(row["nav"])
        except (KeyError, TypeError, ValueError):
            continue
        if v > 0:
            out[d] = v
    return sorted(out.items())


def _nav_on_or_before(series: list[tuple[date, float]], target: date) -> Optional[tuple[date, float]]:
    lo, hi, best = 0, len(series) - 1, None
    while lo <= hi:
        mid = (lo + hi) // 2
        if series[mid][0] <= target:
            best = series[mid]
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def trailing_returns(series: list[tuple[date, float]]) -> dict[str, Optional[float]]:
    if not series:
        return {k: None for k in PERIODS}
    end_d, end_nav = series[-1]
    out: dict[str, Optional[float]] = {}
    for label, (days, annualise) in PERIODS.items():
        target = end_d - timedelta(days=days)
        start = _nav_on_or_before(series, target)
        if start is None or (target - start[0]).days > MAX_GAP_DAYS:
            out[label] = None
            continue
        start_d, start_nav = start
        span = (end_d - start_d).days
        if span <= 0:
            out[label] = None
            continue
        growth = end_nav / start_nav
        ret = (growth ** (365.0 / span) - 1) if annualise else (growth - 1)
        out[label] = round(ret * 100, 2)
    return out


def _http_json(url: str, params: dict | None = None):
    r = req.get(url, params=params, timeout=10)
    r.raise_for_status()
    return r.json()


def search_mutual_funds(query: str) -> list:
    """Search mutual fund schemes by name (cached, shared across users)."""
    q = (query or "").strip()[:80]
    if len(q) < 2:
        return []
    try:
        res = _cache.get_or_load(f"search:{q.lower()}", lambda: _http_json(f"{MFAPI}/search", {"q": q}), SEARCH_TTL)
        return list(res.value)[:15]
    except Exception:
        logger.exception("mfapi search failed")
        return []


def _load_scheme(scheme_code: str) -> dict:
    return _http_json(f"{MFAPI}/{scheme_code}")


def get_fund_nav(scheme_code: str) -> dict:
    """Current NAV and trailing returns for a scheme."""
    code = str(scheme_code).strip()
    if not code.isdigit() or len(code) > 8:
        return {"status": "error", "message": "Invalid scheme code"}
    try:
        res = _cache.get_or_load(f"scheme:{code}", lambda: _load_scheme(code), NAV_TTL)
        data = res.value
        meta = data.get("meta", {}) or {}
        series = _parse_nav_series(data.get("data", []))
        if not series:
            return {"status": "error", "message": "Scheme not found"}
        nav_date, current_nav = series[-1]
        return {
            "status": "success",
            "scheme_code": code,
            "scheme_name": meta.get("scheme_name", ""),
            "fund_house": meta.get("fund_house", ""),
            "scheme_type": meta.get("scheme_type", ""),
            "scheme_category": meta.get("scheme_category", ""),
            "isin_growth": meta.get("isin_growth"),
            "current_nav": current_nav,
            "nav_date": nav_date.strftime("%d-%m-%Y"),
            "returns": {k: v for k, v in trailing_returns(series).items() if v is not None},
            "returns_basis": "Absolute for periods under 1Y, CAGR for 1Y and above; by NAV date.",
            "source": "mfapi.in (AMFI NAV data)",
            "stale": res.stale,
        }
    except Exception:
        logger.exception("Failed to fetch mutual fund NAV data")
        return {"status": "error", "message": "Unable to fetch fund data at the moment"}


def analyze_fund_portfolio(holdings: list) -> dict:
    """holdings: [{"scheme_code": "...", "invested": ..., "units": ...}, ...]"""
    total_invested = 0.0
    total_current = 0.0
    fund_details = []
    unavailable = []

    for h in holdings[:50]:
        code = str(h.get("scheme_code", ""))
        try:
            invested = float(h.get("invested", 0) or 0)
            units = float(h.get("units", 0) or 0)
        except (TypeError, ValueError):
            unavailable.append(code)
            continue

        nav_info = get_fund_nav(code)
        if nav_info.get("status") != "success":
            unavailable.append(code)
            continue
        current = units * nav_info["current_nav"]
        pnl = current - invested
        total_invested += invested
        total_current += current
        fund_details.append({
            "scheme_name": nav_info["scheme_name"],
            "scheme_code": code,
            "fund_house": nav_info["fund_house"],
            "category": nav_info["scheme_category"],
            "invested": round(invested, 2),
            "current_value": round(current, 2),
            "nav": nav_info["current_nav"],
            "nav_date": nav_info["nav_date"],
            "units": units,
            "pnl": round(pnl, 2),
            "pnl_pct": round(pnl / invested * 100, 2) if invested > 0 else None,
            "returns": nav_info.get("returns", {}),
        })

    total_pnl = total_current - total_invested
    return {
        "total_invested": round(total_invested, 2),
        "total_current": round(total_current, 2),
        "total_pnl": round(total_pnl, 2),
        "total_pnl_pct": round(total_pnl / total_invested * 100, 2) if total_invested > 0 else None,
        "funds": fund_details,
        "count": len(fund_details),
        "unavailable": unavailable,
    }


def _prefer_direct_growth(results: list[dict]) -> list[dict]:
    def score(r: dict) -> int:
        name = str(r.get("schemeName", "")).lower()
        return (2 if "direct" in name else 0) + (1 if "growth" in name else 0) - (3 if "idcw" in name or "dividend" in name else 0)
    return sorted(results, key=score, reverse=True)


@tool
def mutual_fund_lookup(query: str) -> str:
    """Look up Indian mutual fund schemes by name (e.g. 'parag parikh flexi cap',
    'nifty 50 index fund', 'hdfc mid cap') and return their latest NAV and
    trailing returns computed from official AMFI NAV history.
    Use this whenever the user asks about a mutual fund, compares funds, or asks
    about fund returns. It does NOT rank or recommend funds."""
    results = _prefer_direct_growth(search_mutual_funds(query))[:4]
    if not results:
        return f"No mutual fund schemes matched '{query}'. Ask the user for a more specific scheme name."
    lines = [f"Mutual fund lookup for '{query}' (data: mfapi.in / AMFI NAVs):"]
    for r in results:
        info = get_fund_nav(str(r.get("schemeCode", "")))
        if info.get("status") != "success":
            continue
        rets = info["returns"]
        ret_txt = ", ".join(f"{k}: {v:+.2f}%" for k, v in rets.items()) or "insufficient history"
        lines.append(
            f"- {info['scheme_name']} | {info['scheme_category']} | NAV ₹{info['current_nav']:.4f} as of {info['nav_date']} | {ret_txt}"
        )
    lines.append("Returns are historical (absolute <1Y, CAGR >=1Y) and do not predict future performance.")
    return "\n".join(lines)
