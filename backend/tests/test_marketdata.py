import threading
import time
from datetime import datetime

import pandas as pd
import pytest

from marketdata import calc, service
from marketdata.calc import IST
from marketdata.resilience import CircuitBreaker, CircuitOpenError, TTLCache, retry_call
from marketdata.schema import Freshness, SessionStatus


# ---------------------------------------------------------------- calc

def test_to_float_handles_provider_noise():
    assert calc.to_float("1,234.50") == 1234.5
    assert calc.to_float("-") is None
    assert calc.to_float(float("nan")) is None
    assert calc.to_float(None) is None
    assert calc.to_float("abc") is None


def test_compute_change_uses_previous_close():
    assert calc.compute_change(105.0, 100.0) == (5.0, 5.0)
    assert calc.compute_change(99.0, 100.0) == (-1.0, -1.0)
    assert calc.compute_change(100.0, 0) == (None, None)
    assert calc.compute_change(None, 100.0) == (None, None)


def test_parse_nse_timestamp_variants():
    ts = calc.parse_nse_timestamp("12-Dec-2026 15:30:00")
    assert ts == datetime(2026, 12, 12, 15, 30, tzinfo=IST)
    assert calc.parse_nse_timestamp("11-DEC-2026 EOD").date().isoformat() == "2026-12-11"
    assert calc.parse_nse_timestamp("garbage") is None
    assert calc.parse_nse_timestamp(None) is None


@pytest.mark.parametrize("when,expected", [
    (datetime(2026, 12, 14, 10, 0, tzinfo=IST), SessionStatus.OPEN),       # Monday
    (datetime(2026, 12, 14, 9, 5, tzinfo=IST), SessionStatus.PRE_OPEN),
    (datetime(2026, 12, 14, 15, 31, tzinfo=IST), SessionStatus.CLOSED),
    (datetime(2026, 12, 12, 11, 0, tzinfo=IST), SessionStatus.CLOSED),     # Saturday
])
def test_heuristic_session_status(when, expected):
    assert calc.heuristic_session_status(when) == expected


def test_freshness_never_live_when_closed_or_old():
    now = datetime(2026, 12, 14, 11, 0, tzinfo=IST)
    fresh_ts = datetime(2026, 12, 14, 10, 59, 30, tzinfo=IST)
    old_ts = datetime(2026, 12, 14, 10, 40, tzinfo=IST)
    assert calc.classify_freshness(market_status=SessionStatus.OPEN, exchange_ts=fresh_ts, retrieved_at=now) == Freshness.LIVE
    assert calc.classify_freshness(market_status=SessionStatus.OPEN, exchange_ts=old_ts, retrieved_at=now) == Freshness.DELAYED
    assert calc.classify_freshness(market_status=SessionStatus.OPEN, exchange_ts=fresh_ts, retrieved_at=now,
                                   delayed_source=True) == Freshness.DELAYED
    assert calc.classify_freshness(market_status=SessionStatus.CLOSED, exchange_ts=fresh_ts, retrieved_at=now) == Freshness.END_OF_DAY
    assert calc.classify_freshness(market_status=SessionStatus.OPEN, exchange_ts=fresh_ts, retrieved_at=now,
                                   stale=True) == Freshness.STALE


# ---------------------------------------------------------------- resilience

def test_cache_serves_fresh_then_stale_on_error():
    t = [0.0]
    c = TTLCache(clock=lambda: t[0])
    assert c.get_or_load("k", lambda: 1, ttl=10).value == 1
    assert c.get_or_load("k", lambda: 2, ttl=10).cached  # still fresh
    t[0] = 11

    def boom():
        raise RuntimeError("down")

    r = c.get_or_load("k", boom, ttl=10)
    assert r.value == 1 and r.stale


def test_cache_raises_when_nothing_cached():
    c = TTLCache()
    with pytest.raises(RuntimeError):
        c.get_or_load("x", lambda: (_ for _ in ()).throw(RuntimeError("down")), ttl=10)


def test_cache_single_flight_coalesces_concurrent_loads():
    c = TTLCache()
    calls = []

    def slow():
        calls.append(1)
        time.sleep(0.2)
        return 42

    results = []
    threads = [threading.Thread(target=lambda: results.append(c.get_or_load("k", slow, ttl=60).value)) for _ in range(8)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert results == [42] * 8
    assert len(calls) == 1


def test_circuit_breaker_opens_and_half_opens():
    t = [0.0]
    b = CircuitBreaker("x", failure_threshold=2, reset_after=10, clock=lambda: t[0])
    for _ in range(2):
        with pytest.raises(ValueError):
            b.call(lambda: (_ for _ in ()).throw(ValueError()))
    assert b.state == "open"
    with pytest.raises(CircuitOpenError):
        b.call(lambda: 1)
    t[0] = 11
    assert b.state == "half_open"
    assert b.call(lambda: 5) == 5
    assert b.state == "closed"


def test_retry_call_backs_off_then_succeeds():
    attempts = []

    def flaky():
        attempts.append(1)
        if len(attempts) < 3:
            raise IOError("tmp")
        return "ok"

    assert retry_call(flaky, attempts=3, sleep=lambda s: None) == "ok"
    assert len(attempts) == 3


# ---------------------------------------------------------------- normalization

NSE_QUOTE_OPEN = {
    "info": {"companyName": "Infosys Limited", "isin": "INE009A01021"},
    "metadata": {"lastUpdateTime": "14-Dec-2026 11:00:00"},
    "priceInfo": {
        "lastPrice": 1523.4, "change": 23.4, "pChange": 1.56, "previousClose": 1500,
        "open": 1505, "close": 0, "intraDayHighLow": {"min": 1498.2, "max": 1530},
    },
    "securityWiseDP": {"quantityTraded": 5123456, "secWiseDelPosDate": "12-DEC-2026 EOD"},
}


def test_normalize_nse_quote_recomputes_change_and_labels_volume_date():
    now = datetime(2026, 12, 14, 11, 0, 30, tzinfo=IST)
    q = service.normalize_nse_quote("INFY", NSE_QUOTE_OPEN, retrieved_at=now, status=SessionStatus.OPEN)
    assert q.last_price == 1523.4
    assert q.previous_close == 1500
    assert q.change == 23.4 and q.change_pct == 1.56
    assert q.session_close is None             # close=0 while trading -> not a close
    assert q.session_date == "2026-12-14"
    assert q.volume_as_of == "2026-12-12"      # delivery report is a previous session
    assert q.freshness == Freshness.LIVE
    assert q.quality_flags == []


def test_normalize_nse_quote_flags_inconsistent_provider_change():
    bad = {**NSE_QUOTE_OPEN, "priceInfo": {**NSE_QUOTE_OPEN["priceInfo"], "pChange": 3.0}}
    q = service.normalize_nse_quote("INFY", bad, retrieved_at=datetime(2026, 12, 14, 11, 0, tzinfo=IST),
                                    status=SessionStatus.OPEN)
    assert "provider_change_mismatch" in q.quality_flags
    assert q.change_pct == 1.56  # our recomputation wins


def test_normalize_nse_quote_rejects_empty_payload():
    assert service.normalize_nse_quote("X", {}, retrieved_at=datetime.now(IST), status=SessionStatus.OPEN) is None


def _bars(dates, closes):
    idx = pd.DatetimeIndex(pd.to_datetime(dates)).tz_localize("Asia/Kolkata")
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes,
                         "Volume": [1000] * len(closes)}, index=idx)


def test_quote_from_history_on_weekend_uses_last_two_trading_days():
    df = _bars(["2026-12-10", "2026-12-11"], [100.0, 102.0])  # Thu, Fri
    sat = datetime(2026, 12, 12, 12, 0, tzinfo=IST)
    q = service.quote_from_history("ABC", df, retrieved_at=sat, status=SessionStatus.CLOSED)
    assert q.previous_close == 100.0 and q.last_price == 102.0
    assert q.change_pct == 2.0
    assert q.session_date == "2026-12-11"
    assert q.freshness == Freshness.END_OF_DAY
    assert "delayed_source" in q.quality_flags


def _quote(**kw):
    base = dict(symbol="ABC", last_price=105.0, previous_close=102.0, open=103.0, high=106.0, low=101.0,
                retrieved_at=datetime(2026, 12, 14, 11, 0, tzinfo=IST), source="nse_website",
                freshness=Freshness.LIVE, session_date="2026-12-14")
    base.update(kw)
    return service.Quote(**base)


def test_merge_live_candle_does_not_invent_weekend_candle():
    # Regression: pre-2.0 code appended a candle dated "today" on Saturdays.
    df = _bars(["2026-12-10", "2026-12-11"], [100.0, 102.0])
    q = _quote(last_price=102.0, session_close=102.0, session_date="2026-12-11")
    merged, complete = service.merge_live_candle(df, q)
    assert len(merged) == 2 and complete


def test_merge_live_candle_appends_new_session_as_incomplete():
    df = _bars(["2026-12-10", "2026-12-11"], [100.0, 102.0])
    merged, complete = service.merge_live_candle(df, _quote())
    assert len(merged) == 3
    assert merged["Close"].iloc[-1] == 105.0
    assert not complete


def test_merge_live_candle_updates_existing_session_row():
    df = _bars(["2026-12-11", "2026-12-14"], [102.0, 104.0])
    merged, _ = service.merge_live_candle(df, _quote())
    assert len(merged) == 2 and merged["Close"].iloc[-1] == 105.0


def test_merge_ignores_non_exchange_sources():
    df = _bars(["2026-12-11"], [102.0])
    merged, complete = service.merge_live_candle(df, _quote(source="yahoo_finance"))
    assert merged is df and complete


def test_normalize_symbol_validation():
    assert service.normalize_symbol(" infy.ns ") == "INFY"
    assert service.normalize_symbol("M&M") == "M&M"
    assert service.normalize_symbol("BAJAJ-AUTO") == "BAJAJ-AUTO"
    with pytest.raises(service.InvalidSymbol):
        service.normalize_symbol("../../etc")
    with pytest.raises(service.InvalidSymbol):
        service.normalize_symbol("")


def test_parse_market_status_capital_market_only():
    payload = {"marketState": [
        {"market": "Currency", "marketStatus": "Open"},
        {"market": "Capital Market", "marketStatus": "Closed", "tradeDate": "12-Dec-2026",
         "marketStatusMessage": "Market is Closed"},
    ]}
    st = service.parse_nse_market_status(payload)
    assert st["status"] == SessionStatus.CLOSED and st["verified"]


def test_normalize_all_indices_orders_and_recomputes():
    payload = {"timestamp": "12-Dec-2026 15:30:00", "data": [
        {"index": "NIFTY IT", "last": 40000, "previousClose": 40400, "percentChange": -0.99},
        {"index": "NIFTY 50", "last": 26000, "previousClose": 25740, "percentChange": 1.01},
        {"index": "OTHER", "last": 1, "previousClose": 1},
    ]}
    rows = service.normalize_all_indices(payload, retrieved_at=datetime(2026, 12, 12, 16, tzinfo=IST),
                                         status=SessionStatus.CLOSED, wanted=service.DASHBOARD_INDICES)
    assert [r.name for r in rows] == ["Nifty 50", "Nifty IT"]
    assert rows[0].change_pct == 1.01 and rows[1].change_pct == -0.99
    assert all(r.freshness == Freshness.END_OF_DAY for r in rows)
