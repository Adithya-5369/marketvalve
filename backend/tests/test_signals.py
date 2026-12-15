import numpy as np
import pandas as pd
import pytest

from analytics import signals as S


def _df(close, vol=None):
    n = len(close)
    idx = pd.date_range("2024-01-01", periods=n, freq="B")
    close = np.asarray(close, dtype=float)
    return pd.DataFrame({"Open": close, "High": close * 1.001, "Low": close * 0.999, "Close": close,
                         "Volume": vol if vol is not None else np.full(n, 1000.0)}, index=idx)


def _walk(n=600, seed=3, drift=0.0):
    rng = np.random.default_rng(seed)
    return 100 * np.exp(np.cumsum(rng.normal(drift, 0.015, n)))


def test_masks_are_causal():
    df = _df(_walk())
    m1 = S.masks(df)
    df2 = df.copy()
    df2.iloc[500:, df2.columns.get_loc("Close")] *= 1.5
    m2 = S.masks(df2)
    for k in m1:
        assert (m1[k].iloc[:500] == m2[k].iloc[:500]).all(), k


def test_breakout_uses_prior_high_only():
    close = [100.0] * 30 + [101.0]
    df = _df(close)
    assert bool(S.SIGNAL_BY_KEY["breakout"].mask(df).iloc[-1])
    assert not bool(S.SIGNAL_BY_KEY["breakout"].mask(df).iloc[-2])


def test_volume_spike_vs_prior_average():
    vol = np.full(40, 1000.0)
    vol[-1] = 2500
    df = _df(np.linspace(100, 110, 40), vol)
    assert [s.key for s in S.latest_signals(_df(np.r_[np.linspace(100, 110, 60)], np.r_[np.full(59, 1000.0), 2500]))].count("volume_spike") == 1


def test_evidence_forward_returns_match_manual():
    close = _walk(400)
    df = _df(close)
    ev = S.evidence(df, "breakout", horizons=(5,))
    r = ev["horizons"]["5d"]
    mask = S.SIGNAL_BY_KEY["breakout"].mask(df).fillna(False).to_numpy()
    idx = [i for i in range(50, len(close) - 5) if mask[i]]
    kept, last = [], -10**9
    for i in idx:
        if i - last >= 5:
            kept.append(i); last = i
    manual = np.mean([(close[i + 5] / close[i] - 1) * 100 for i in kept])
    assert r["events"] == len(kept)
    assert r["avg_return_pct"] == pytest.approx(round(manual, 2), abs=0.01)


def test_random_walk_rarely_claims_moderate_evidence():
    # On driftless random walks, signals have no real edge.
    labels = [S.evidence(_df(_walk(750, seed=s)), "macd_bull")["horizons"]["20d"]["confidence"] for s in range(20)]
    assert labels.count("moderate evidence") <= 2


def test_insufficient_history():
    ev = S.evidence(_df(_walk(60)), "golden_cross")
    assert all(h["confidence"] == "insufficient evidence" for h in ev["horizons"].values())


def test_confidence_rules():
    assert S._confidence(5, (1, 2), True, 1) == "insufficient evidence"
    assert S._confidence(25, (0.5, 2), True, 1) == "moderate evidence"
    assert S._confidence(12, (0.5, 2), None, 1) == "weak evidence"
    assert S._confidence(25, (-2, -0.5), True, 1) == "contradicting evidence"
    assert S._confidence(25, (-1, 1), True, 1) == "no measurable edge"


def test_evidence_is_deterministic():
    df = _df(_walk(700))
    assert S.evidence(df, "rsi_oversold") == S.evidence(df, "rsi_oversold")
