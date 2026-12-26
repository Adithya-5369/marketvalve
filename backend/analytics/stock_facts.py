"""Plain figures about one stock, computed from its daily bars. Facts only: no labels, no prediction."""

from __future__ import annotations

import pandas as pd

from marketdata import calc

NEAR_PCT = 3.0       # "near" the 52-week high or low
UNUSUAL_VOLUME = 2.0  # times the usual volume, the same limit as the Volume Spike pattern


def price_stats(df: pd.DataFrame) -> dict:
    """52-week range, average volume and price returns."""
    close = df["Close"].astype(float).dropna()
    last_day = close.index[-1]
    year = df[df.index > last_day - pd.DateOffset(years=1)]

    def change_since(offset) -> float | None:
        before = close[close.index <= last_day - offset]
        return calc.compute_change(float(close.iloc[-1]), float(before.iloc[-1]))[1] if len(before) else None

    return {
        "high_52w": round(float(year["High"].max()), 2), "low_52w": round(float(year["Low"].min()), 2),
        "avg_volume_20d": calc.to_int(df["Volume"].tail(20).mean()),
        "returns": {"1w": change_since(pd.DateOffset(weeks=1)), "1mo": change_since(pd.DateOffset(months=1)),
                    "3mo": change_since(pd.DateOffset(months=3)), "1y": change_since(pd.DateOffset(years=1))},
    }


def _from_level(last: float, level) -> float | None:
    """How far the last close is above (+) or below (-) a level, in percent."""
    return calc.compute_change(last, calc.to_float(level))[1]


def facts(df: pd.DataFrame) -> dict:
    """Figures for one scanner row. `df` has daily bars without empty closes, oldest first."""
    close = df["Close"].astype(float)
    last = float(close.iloc[-1])
    stats = price_stats(df)
    earlier = df.iloc[:-1].tail(20)  # the 20 sessions before the latest one
    usual_volume = calc.to_float(earlier["Volume"].mean())
    volume = calc.to_float(df["Volume"].iloc[-1])
    previous = close.shift(1)
    true_range = pd.concat([df["High"], previous], axis=1).max(axis=1) - pd.concat([df["Low"], previous], axis=1).min(axis=1)
    usual_range = calc.to_float((true_range / previous * 100).iloc[:-1].tail(20).mean())
    return {
        "change_pct": _from_level(last, close.iloc[-2]) if len(close) > 1 else None,
        "volume_ratio": round(volume / usual_volume, 1) if volume and usual_volume else None,
        "high_52w": stats["high_52w"], "low_52w": stats["low_52w"],
        "from_high_pct": _from_level(last, stats["high_52w"]), "from_low_pct": _from_level(last, stats["low_52w"]),
        "high_20d": round(float(earlier["High"].max()), 2), "low_20d": round(float(earlier["Low"].min()), 2),
        "from_sma50_pct": _from_level(last, close.tail(50).mean()) if len(close) >= 50 else None,
        "from_sma200_pct": _from_level(last, close.tail(200).mean()) if len(close) >= 200 else None,
        "usual_range_pct": round(usual_range, 2) if usual_range is not None else None,
        "returns": stats["returns"],
    }


def breadth(rows: list[dict]) -> dict:
    """How many of the scanned stocks rose, trade above their averages, or sit near a yearly high or low."""
    def count(key, test):
        return sum(1 for r in rows if r[key] is not None and test(r[key]))

    return {
        "stocks": len(rows),
        "up": count("change_pct", lambda v: v > 0), "down": count("change_pct", lambda v: v < 0),
        "above_sma50": count("from_sma50_pct", lambda v: v > 0),
        "above_sma200": count("from_sma200_pct", lambda v: v > 0),
        "with_sma200": count("from_sma200_pct", lambda v: True),
        "near_high": count("from_high_pct", lambda v: v >= -NEAR_PCT),
        "near_low": count("from_low_pct", lambda v: v <= NEAR_PCT),
        "unusual_volume": count("volume_ratio", lambda v: v > UNUSUAL_VOLUME),
        "near_pct": NEAR_PCT,
    }
