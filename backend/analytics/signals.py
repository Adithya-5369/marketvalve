"""Technical signal definitions and their historical evidence.

One definition per signal, used both to detect it on the latest bar (scanner,
chart, AI) and to measure how the stock behaved after past occurrences.

Every mask is causal: the value on day i uses only data up to and including
day i, so the event study has no look-ahead.

Evidence methodology (shown to users verbatim via METHODOLOGY):
  * Forward return = close-to-close % change from the signal day to h sessions
    later, for h in HORIZONS.
  * Events are thinned so that windows do not overlap (independent samples).
  * Baseline = the stock's average h-day forward return over all days in the
    same history. Edge = event mean - baseline.
  * 95% interval for the edge from a seeded bootstrap (deterministic).
  * Stability: the sign of the edge is compared between the first and second
    half of the history (a crude out-of-sample check).
  * Confidence is capped at "moderate": the sample is one stock, in-sample,
    before costs, and a single regime.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd
import ta as ta_lib

HORIZONS = (5, 20)
MIN_EVENTS = 8
BOOTSTRAP_SAMPLES = 2000

METHODOLOGY = (
    "Event study on this stock's own daily history: forward close-to-close return h sessions after each "
    "past occurrence (non-overlapping), compared with the stock's average h-day return over the same period. "
    "95% bootstrap interval on the difference. In-sample, before costs and taxes, single stock: past "
    "behaviour does not predict future returns."
)


@dataclass(frozen=True)
class SignalDef:
    key: str
    label: str
    direction: str  # bullish | bearish | neutral
    describe: str
    mask: Callable[[pd.DataFrame], pd.Series]


def _rsi(df):
    return ta_lib.momentum.RSIIndicator(close=df["Close"].astype(float), window=14).rsi()


def _macd(df):
    m = ta_lib.trend.MACD(close=df["Close"].astype(float))
    return m.macd(), m.macd_signal()


def _cross_up(a: pd.Series, b: pd.Series) -> pd.Series:
    return (a.shift(1) <= b.shift(1)) & (a > b)


def _cross_down(a: pd.Series, b: pd.Series) -> pd.Series:
    return (a.shift(1) >= b.shift(1)) & (a < b)


def _sma(df, n):
    return df["Close"].astype(float).rolling(n).mean()


def _prior_high(df, n=20):
    return df["High"].astype(float).shift(1).rolling(n).max()


def _prior_low(df, n=20):
    return df["Low"].astype(float).shift(1).rolling(n).min()


def _prior_avg_vol(df, n=20):
    return df["Volume"].astype(float).shift(1).rolling(n).mean()


SIGNALS: list[SignalDef] = [
    SignalDef("rsi_oversold", "RSI Oversold", "bullish", "RSI(14) crossed below 30",
              lambda df: _cross_down(_rsi(df), pd.Series(30.0, index=df.index))),
    SignalDef("rsi_overbought", "RSI Overbought", "bearish", "RSI(14) crossed above 70",
              lambda df: _cross_up(_rsi(df), pd.Series(70.0, index=df.index))),
    SignalDef("macd_bull", "MACD Bullish Cross", "bullish", "MACD crossed above its signal line",
              lambda df: _cross_up(*_macd(df))),
    SignalDef("macd_bear", "MACD Bearish Cross", "bearish", "MACD crossed below its signal line",
              lambda df: _cross_down(*_macd(df))),
    SignalDef("golden_cross", "Golden Cross", "bullish", "20-day SMA crossed above 50-day SMA",
              lambda df: _cross_up(_sma(df, 20), _sma(df, 50))),
    SignalDef("death_cross", "Death Cross", "bearish", "20-day SMA crossed below 50-day SMA",
              lambda df: _cross_down(_sma(df, 20), _sma(df, 50))),
    SignalDef("breakout", "Breakout", "bullish", "Close above the prior 20-day high",
              lambda df: df["Close"].astype(float) > _prior_high(df)),
    SignalDef("breakdown", "Breakdown", "bearish", "Close below the prior 20-day low",
              lambda df: df["Close"].astype(float) < _prior_low(df)),
    SignalDef("volume_spike", "Volume Spike", "neutral", "Volume above 2x the prior 20-day average",
              lambda df: df["Volume"].astype(float) > 2 * _prior_avg_vol(df)),
]
SIGNAL_BY_KEY = {s.key: s for s in SIGNALS}

# What a pattern says in plain words. Descriptions of the past only, so they can
# be shown when the directional_signals flag is off.
MEANINGS = {
    "rsi_oversold": "The price fell quickly over the last few weeks. Some stocks recover after this, others keep falling.",
    "rsi_overbought": "The price rose quickly over the last few weeks. Some stocks pause after this, others keep rising.",
    "macd_bull": "The recent trend turned up compared with the weeks before. This often reverses when a price moves sideways.",
    "macd_bear": "The recent trend turned down compared with the weeks before. This often reverses when a price moves sideways.",
    "golden_cross": "The average price of the last 20 sessions moved above that of the last 50. "
                    "It appears late, after part of the rise has already happened.",
    "death_cross": "The average price of the last 20 sessions moved below that of the last 50. "
                   "It appears late, after part of the fall has already happened.",
    "breakout": "The price closed above every price of the previous 20 sessions. Some of these moves go on, others fall back within days.",
    "breakdown": "The price closed below every price of the previous 20 sessions. Some of these moves go on, others recover within days.",
    "volume_spike": "More than twice the usual number of shares changed hands. It shows unusual interest, but not in which direction.",
}


def masks(df: pd.DataFrame) -> dict[str, pd.Series]:
    return {s.key: s.mask(df).fillna(False).astype(bool) for s in SIGNALS}


def latest_signals(df: pd.DataFrame) -> list[SignalDef]:
    if len(df) < 51:
        return []
    return [SIGNAL_BY_KEY[k] for k, m in masks(df).items() if bool(m.iloc[-1])]


def _thin(idx: np.ndarray, gap: int) -> np.ndarray:
    """Keep events at least `gap` sessions apart (non-overlapping windows)."""
    kept, last = [], -10**9
    for i in idx:
        if i - last >= gap:
            kept.append(i)
            last = i
    return np.array(kept, dtype=int)


def _bootstrap_ci(events: np.ndarray, baseline: float, rng: np.random.Generator) -> tuple[float, float]:
    samples = rng.choice(events, size=(BOOTSTRAP_SAMPLES, len(events)), replace=True).mean(axis=1) - baseline
    return float(np.percentile(samples, 2.5)), float(np.percentile(samples, 97.5))


def _confidence(n: int, ci: tuple[float, float] | None, stable: bool | None, expected_sign: int) -> str:
    if n < MIN_EVENTS or ci is None:
        return "insufficient evidence"
    lo, hi = ci
    excludes_zero = lo > 0 or hi < 0
    agrees = expected_sign == 0 or (lo > 0 and expected_sign > 0) or (hi < 0 and expected_sign < 0)
    if excludes_zero and agrees and stable and n >= 20:
        return "moderate evidence"
    if excludes_zero and agrees:
        return "weak evidence"
    if excludes_zero and not agrees:
        return "contradicting evidence"
    return "no measurable edge"


def evidence(df: pd.DataFrame, signal_key: str, horizons=HORIZONS) -> dict:
    """Historical behaviour after past occurrences of a signal on this stock."""
    sig = SIGNAL_BY_KEY[signal_key]
    close = df["Close"].astype(float).to_numpy()
    mask = sig.mask(df).fillna(False).to_numpy(dtype=bool)
    expected = {"bullish": 1, "bearish": -1}.get(sig.direction, 0)
    rng = np.random.default_rng(12345)
    out = {"signal": sig.label, "direction": sig.direction, "definition": sig.describe,
           "history_sessions": int(len(close)), "horizons": {}}
    for h in horizons:
        n_days = len(close)
        if n_days <= h + 51:
            out["horizons"][f"{h}d"] = {"events": 0, "confidence": "insufficient evidence"}
            continue
        fwd = (close[h:] / close[:-h] - 1) * 100  # fwd[i] = return from day i to i+h
        valid = np.arange(50, n_days - h)          # skip indicator warm-up
        baseline = float(np.mean(fwd[valid]))
        ev_idx = _thin(np.intersect1d(np.flatnonzero(mask), valid), gap=h)
        ev = fwd[ev_idx] if len(ev_idx) else np.array([])
        n = int(len(ev))
        res: dict = {"events": n, "baseline_avg_return_pct": round(baseline, 2)}
        if n:
            res.update({
                "avg_return_pct": round(float(ev.mean()), 2),
                "median_return_pct": round(float(np.median(ev)), 2),
                "positive_pct": round(float((ev > 0).mean() * 100), 1),
                "edge_vs_baseline_pct": round(float(ev.mean() - baseline), 2),
            })
        ci, stable = None, None
        if n >= MIN_EVENTS:
            ci = _bootstrap_ci(ev, baseline, rng)
            res["edge_ci95_pct"] = [round(ci[0], 2), round(ci[1], 2)]
            mid = valid[len(valid) // 2]
            first, second = ev[ev_idx < mid], ev[ev_idx >= mid]
            if len(first) >= 3 and len(second) >= 3:
                stable = bool(np.sign(first.mean() - baseline) == np.sign(second.mean() - baseline))
                res["stable_across_halves"] = stable
        res["confidence"] = _confidence(n, ci, stable, expected)
        out["horizons"][f"{h}d"] = res
    return out


def summarize_evidence(ev: dict) -> str:
    parts = []
    for h, r in ev["horizons"].items():
        if not r.get("events"):
            parts.append(f"{h}: no past occurrences")
            continue
        txt = (f"{h}: {r['events']} past cases, avg {r['avg_return_pct']:+.2f}% vs stock baseline "
               f"{r['baseline_avg_return_pct']:+.2f}%")
        if "edge_ci95_pct" in r:
            lo, hi = r["edge_ci95_pct"]
            txt += f" (edge 95% CI {lo:+.2f}% to {hi:+.2f}%)"
        parts.append(f"{txt} → {r['confidence']}")
    return "; ".join(parts)
