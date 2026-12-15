"""Indicators must match independent reference implementations."""
import numpy as np
import pandas as pd
import ta as ta_lib



def wilder_rsi(close: np.ndarray, n: int = 14) -> np.ndarray:
    delta = np.diff(close)
    gain, loss = np.clip(delta, 0, None), np.clip(-delta, 0, None)
    out = np.full(len(close), np.nan)
    avg_g, avg_l = gain[:n].mean(), loss[:n].mean()
    out[n] = 100 - 100 / (1 + avg_g / avg_l)
    for i in range(n, len(delta)):
        avg_g = (avg_g * (n - 1) + gain[i]) / n
        avg_l = (avg_l * (n - 1) + loss[i]) / n
        out[i + 1] = 100 - 100 / (1 + avg_g / avg_l)
    return out


def _prices(n=300, seed=7):
    rng = np.random.default_rng(seed)
    return 100 * np.exp(np.cumsum(rng.normal(0, 0.015, n)))


def test_rsi_matches_wilder_after_warmup():
    close = _prices()
    ours = ta_lib.momentum.RSIIndicator(pd.Series(close), window=14).rsi().to_numpy()
    ref = wilder_rsi(close)
    # ta seeds the average differently; values converge after warm-up.
    assert np.nanmax(np.abs(ours[100:] - ref[100:])) < 0.01


def test_sma_and_bollinger():
    s = pd.Series(_prices(60))
    sma = ta_lib.trend.SMAIndicator(s, window=20).sma_indicator()
    assert np.isclose(sma.iloc[-1], s.iloc[-20:].mean())
    bb = ta_lib.volatility.BollingerBands(s, window=20, window_dev=2)
    std = s.iloc[-20:].std(ddof=0)  # population std, as in Bollinger's definition
    assert np.isclose(bb.bollinger_hband().iloc[-1], s.iloc[-20:].mean() + 2 * std)


def test_macd_definition():
    s = pd.Series(_prices(200))
    m = ta_lib.trend.MACD(s)
    ema12 = s.ewm(span=12, adjust=False).mean()
    ema26 = s.ewm(span=26, adjust=False).mean()
    assert np.isclose(m.macd().iloc[-1], (ema12 - ema26).iloc[-1])
