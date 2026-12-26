"""Scanner figures, market summary and response (no network)."""
from datetime import date

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import main
from analytics import signals, stock_facts
from marketdata import calc, disclosures, service
from marketdata.schema import SessionStatus

client = TestClient(main.app)


def bars(close, volume=None, end="2026-12-24"):
    close = np.asarray(close, dtype=float)
    return pd.DataFrame({"Open": close, "High": close * 1.01, "Low": close * 0.99, "Close": close,
                         "Volume": np.full(len(close), 1000.0) if volume is None else np.asarray(volume, dtype=float)},
                        index=pd.bdate_range(end=end, periods=len(close), tz="Asia/Kolkata"))


@pytest.fixture(autouse=True)
def stub(monkeypatch):
    for c in (service.cache, main._endpoint_cache):
        c._data.clear()
    main.heavy_limiter._hits.clear()
    monkeypatch.setattr(service, "market_status", lambda: {"status": SessionStatus.CLOSED})
    monkeypatch.setattr(service, "preload_histories", lambda symbols, period: None)
    monkeypatch.setattr(service, "get_index_history", lambda key, r: bars(np.linspace(100, 100, 250)))
    monkeypatch.setattr(disclosures, "company_events", lambda: ([], True))
    monkeypatch.setattr(calc, "now_ist", lambda: pd.Timestamp("2026-12-24 18:00", tz="Asia/Kolkata").to_pydatetime())


def test_facts_match_a_hand_calculation():
    close = [100.0] * 249 + [110.0]
    f = stock_facts.facts(bars(close, [1000.0] * 249 + [2500.0]))
    assert f["change_pct"] == 10.0 and f["volume_ratio"] == 2.5
    assert f["high_52w"] == 111.1 and f["low_52w"] == 99.0
    assert f["from_high_pct"] == round((110 / 111.1 - 1) * 100, 2)
    assert (f["high_20d"], f["low_20d"]) == (101.0, 99.0)  # the latest session is not part of its own range
    assert f["from_sma50_pct"] == round((110 / 100.2 - 1) * 100, 2)
    assert f["from_sma200_pct"] == round((110 / 100.05 - 1) * 100, 2)
    assert f["usual_range_pct"] == 2.0  # high 1% above and low 1% below, on every earlier day


def test_facts_say_nothing_when_the_data_is_missing():
    f = stock_facts.facts(bars([100.0] * 80, [0.0] * 80))
    assert f["volume_ratio"] is None and f["from_sma200_pct"] is None and f["returns"]["1y"] is None
    assert f["from_sma50_pct"] == 0.0


def test_breadth_counts_only_known_values():
    row = dict(change_pct=1.0, from_sma50_pct=2.0, from_sma200_pct=None, from_high_pct=-3.0, from_low_pct=40.0, volume_ratio=2.0)
    b = stock_facts.breadth([row, {**row, "change_pct": -1.0, "from_sma50_pct": -1.0, "from_sma200_pct": 5.0,
                                   "from_high_pct": -40.0, "from_low_pct": 1.0, "volume_ratio": 2.1}])
    assert (b["stocks"], b["up"], b["down"], b["above_sma50"]) == (2, 1, 1, 1)
    assert (b["above_sma200"], b["with_sma200"], b["near_high"], b["near_low"], b["unusual_volume"]) == (1, 1, 1, 1, 1)


def test_every_pattern_has_a_plain_meaning():
    assert set(signals.MEANINGS) == {s.key for s in signals.SIGNALS}


def test_scan_lists_patterns_first_and_keeps_the_other_stocks(monkeypatch):
    history = {"AAA": bars([100.0] * 250), "BBB": bars([100.0] * 249 + [110.0]), "NEW": bars([100.0] * 20)}

    def get_history(symbol, period):
        if symbol not in history:
            raise LookupError("no data")
        return history[symbol]

    monkeypatch.setattr(service, "get_history", get_history)
    meeting = {"symbol": "BBB", "title": "Board meeting: Financial Results", "kind": "results"}
    monkeypatch.setattr(disclosures, "company_events", lambda: (
        [{**meeting, "date": date(2026, 12, 22)}, {**meeting, "date": date(2027, 1, 8)}], False))
    r = client.get("/scan?symbols=AAA,BBB,NEW,GONE").json()
    assert [a["symbol"] for a in r["alerts"]] == ["BBB"] and [o["symbol"] for o in r["others"]] == ["AAA"]
    assert r["too_new"] == ["NEW"] and r["failed"] == ["GONE"] and r["scanned"] == 3
    assert r["alerts"][0]["next_event"]["date"] == "2027-01-08"  # a past date is not "next"
    assert r["others"][0]["next_event"] is None and r["gaps"] == ["events"]
    assert r["as_of"] == "2026-12-24" and r["breadth"]["up"] == 1 and r["nifty_1mo_pct"] == 0.0
    assert all(s["meaning"] for s in r["alerts"][0]["signals"])


def test_scan_works_without_the_nifty_comparison(monkeypatch):
    def down(*a):
        raise LookupError("down")

    monkeypatch.setattr(service, "get_history", lambda s, period: bars([100.0] * 250))
    monkeypatch.setattr(service, "get_index_history", down)
    r = client.get("/scan?symbols=AAA").json()
    assert r["nifty_1mo_pct"] is None and len(r["others"]) == 1
