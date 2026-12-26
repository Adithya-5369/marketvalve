"""Concentration and past performance of the shares a user holds today.

The app does not know when each share was bought, so returns answer one precise
question: how would today's quantities have done over the period, next to the
Nifty 50? Both sides are price changes without dividends.
"""

from __future__ import annotations

import pandas as pd

PERIODS = (("1mo", pd.DateOffset(months=1)), ("3mo", pd.DateOffset(months=3)),
           ("6mo", pd.DateOffset(months=6)), ("1y", pd.DateOffset(years=1)))
UNCLASSIFIED = "Not classified"
# Common rules of thumb, not advice. They are shown with the result.
SINGLE_STOCK_PCT = 25.0
SINGLE_SECTOR_PCT = 40.0
FEW_STOCKS = 5

METHOD = ("Today's quantities, valued on past closing prices and compared with the Nifty 50 price index. "
          "Dividends, costs and your purchase dates are not included.")


def _closes(df: pd.DataFrame) -> pd.Series:
    s = df["Close"].astype(float).dropna()
    index = pd.DatetimeIndex(s.index)
    s.index = (index.tz_localize(None) if index.tz is not None else index).normalize()
    return s[~s.index.duplicated(keep="last")]


def _pct(end: float, start: float) -> float | None:
    return round((end / start - 1) * 100, 2) if start > 0 else None


def _at(series: pd.Series, day: pd.Timestamp) -> float | None:
    before = series[series.index <= day]
    return float(before.iloc[-1]) if len(before) else None


def check(quantities: dict[str, float], prices: dict[str, pd.DataFrame], nifty: pd.DataFrame | None,
          sectors: dict[str, str | None]) -> dict:
    closes = {s: _closes(df) for s, df in prices.items() if s in quantities}
    closes = {s: c for s, c in closes.items() if len(c)}
    unpriced = [s for s in quantities if s not in closes]
    if not closes:
        return {"positions": [], "sectors": [], "returns": [], "max_drawdown_pct": None, "flags": [],
                "unpriced": unpriced, "as_of": None, "value": None, "method": METHOD}

    values = {s: quantities[s] * float(c.iloc[-1]) for s, c in closes.items()}
    total = sum(values.values())
    ranked = sorted(values, key=lambda s: values[s], reverse=True)
    positions = [{"symbol": s, "value": round(values[s], 2), "weight_pct": round(values[s] / total * 100, 2),
                  "sector": sectors.get(s) or UNCLASSIFIED} for s in ranked]

    by_sector: dict[str, list[str]] = {}
    for s in ranked:
        by_sector.setdefault(sectors.get(s) or UNCLASSIFIED, []).append(s)
    sector_rows = [{"name": name, "weight_pct": round(sum(values[s] for s in held) / total * 100, 2), "symbols": held}
                   for name, held in by_sector.items()]
    sector_rows.sort(key=lambda r: r["weight_pct"], reverse=True)

    last_day = max(c.index[-1] for c in closes.values())
    index = _closes(nifty) if nifty is not None else None
    returns = []
    for period, offset in PERIODS:
        start_day = last_day - offset
        starts = {s: _at(c, start_day) for s, c in closes.items()}
        missing = [s for s in ranked if starts[s] is None]
        mine = None if missing else _pct(total, sum(quantities[s] * starts[s] for s in closes))
        begin = _at(index, start_day) if index is not None else None
        theirs = _pct(float(index.iloc[-1]), begin) if begin else None
        returns.append({"period": period, "portfolio_pct": mine, "nifty_pct": theirs,
                        "difference_pct": round(mine - theirs, 2) if mine is not None and theirs is not None else None,
                        "missing": missing})

    # Only days on which every share already traded, at most one year back.
    first_day = max(max(c.index[0] for c in closes.values()), last_day - pd.DateOffset(years=1))
    frame = pd.DataFrame({s: c * quantities[s] for s, c in closes.items()}).sort_index().ffill()
    line = frame[frame.index >= first_day].dropna().sum(axis=1)
    drawdown = round(float((line / line.cummax() - 1).min()) * 100, 2) + 0.0 if len(line) > 1 else None

    flags = []
    if positions[0]["weight_pct"] > SINGLE_STOCK_PCT:
        flags.append({"key": "single_stock", "text": f"{positions[0]['symbol']} is {positions[0]['weight_pct']:.0f}% of your stocks.",
                      "rule": f"Often called concentrated above {SINGLE_STOCK_PCT:.0f}% in one share."})
    top = next((r for r in sector_rows if r["name"] != UNCLASSIFIED), None)
    if top and top["weight_pct"] > SINGLE_SECTOR_PCT:
        flags.append({"key": "single_sector", "text": f"{top['name']} is {top['weight_pct']:.0f}% of your stocks.",
                      "rule": f"Often called concentrated above {SINGLE_SECTOR_PCT:.0f}% in one sector."})
    if len(positions) < FEW_STOCKS:
        flags.append({"key": "few_stocks", "text": f"You hold {len(positions)} stock{'s' if len(positions) != 1 else ''}.",
                      "rule": f"With fewer than {FEW_STOCKS}, one company's news can move everything."})

    return {"positions": positions, "sectors": sector_rows, "returns": returns, "max_drawdown_pct": drawdown, "flags": flags,
            "unpriced": unpriced, "as_of": last_day.strftime("%Y-%m-%d"), "value": round(total, 2), "method": METHOD}
