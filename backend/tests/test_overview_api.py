"""Batched quotes, index board, search, news and provider isolation (no network)."""
import threading
import time

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import main
from marketdata import service
from marketdata.providers import nse, yahoo
from marketdata.resilience import TTLCache
from marketdata.schema import SessionStatus
from security.auth import RateLimiter
from tools import opportunity_radar as radar


@pytest.fixture(autouse=True)
def stub(monkeypatch):
    service.cache._data.clear()
    service.no_quote_cache._data.clear()
    main.quote_limiter._hits.clear()
    main.lookup_limiter._hits.clear()
    radar._classify_attempts._data.clear()
    main._endpoint_cache._data.clear()
    monkeypatch.setattr(service, "market_status", lambda: {
        "status": SessionStatus.CLOSED, "label": "Closed", "trade_date": "11-Dec-2026",
        "message": None, "source": "nse", "verified": True})
    monkeypatch.setattr(main.heavy_limiter, "enforce", lambda key: None)


client = TestClient(main.app)


def bars(*closes, volume=1000):
    idx = pd.date_range("2026-12-08", periods=len(closes), freq="D", tz="Asia/Kolkata")
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes,
                         "Volume": [volume] * len(closes)}, index=idx)


def nse_down(path, params=None):
    raise nse.NSEUnavailable("down")


def test_quotes_use_one_batch_and_report_missing_symbols(monkeypatch):
    calls = []

    def batch(symbols, **_):
        calls.append(symbols)
        return {"TCS": bars(100.0, 110.0)}

    monkeypatch.setattr(yahoo, "batch_bars", batch)
    r = client.get("/quotes?symbols=TCS,GONE,bad$sym").json()
    assert r["quotes"]["TCS"]["last_price"] == 110.0 and r["quotes"]["TCS"]["change_pct"] == 10.0
    assert sorted(r["unavailable"]) == ["BAD$SYM", "GONE"]
    client.get("/quotes?symbols=TCS")
    assert calls == [["TCS", "GONE"]]  # second request came from the cache


def test_symbols_without_data_are_not_requested_again_at_once(monkeypatch):
    calls = []

    def batch(symbols, **_):
        calls.append(symbols)
        return {}

    monkeypatch.setattr(yahoo, "batch_bars", batch)
    for _ in range(3):
        assert client.get("/quotes?symbols=GONE").json()["unavailable"] == ["GONE"]
    assert calls == [["GONE"]]


def test_failed_batch_does_not_mark_symbols_as_missing(monkeypatch):
    def down(symbols, **_):
        raise yahoo.YahooUnavailable("down")

    monkeypatch.setattr(yahoo, "batch_bars", down)
    assert client.get("/quotes?symbols=TCS").json()["unavailable"] == ["TCS"]
    monkeypatch.setattr(yahoo, "batch_bars", lambda symbols, **_: {"TCS": bars(100.0, 110.0)})
    assert client.get("/quotes?symbols=TCS").json()["quotes"]["TCS"]["last_price"] == 110.0


def test_quotes_are_rate_limited_per_caller(monkeypatch):
    monkeypatch.setattr(main, "quote_limiter", RateLimiter(limit=2, window_seconds=60))
    monkeypatch.setattr(yahoo, "batch_bars", lambda symbols, **_: {})
    codes = [client.get(f"/quotes?symbols=GONE{i}").status_code for i in range(3)]
    assert codes == [200, 200, 429]


def test_refused_nse_endpoint_does_not_block_the_others(monkeypatch):
    c = nse.NSEClient()

    def get_once(path, params):
        if path == "/api/quote-equity":
            raise nse.NSEUnavailable("HTTP 403")
        return {"ok": True}

    monkeypatch.setattr(c, "_get_once", get_once)
    for _ in range(5):
        with pytest.raises(Exception):
            c.get_json("/api/quote-equity")
    assert c.breaker_states()["/api/quote-equity"] == "open"
    assert c.get_json("/api/allIndices") == {"ok": True}


def test_indices_fall_back_to_yahoo(monkeypatch):
    monkeypatch.setattr(nse.client, "get_json", nse_down)
    monkeypatch.setattr(yahoo, "batch_bars", lambda symbols, **_: {s: bars(200.0, 198.0) for s in symbols})
    rows = client.get("/indices").json()
    assert [r["name"] for r in rows] == ["Nifty 50", "Nifty Bank", "Nifty IT", "Nifty Next 50"]
    assert rows[0]["change_pct"] == -1.0 and rows[0]["source"] == "yahoo_finance"


def test_index_board_omits_lines_it_does_not_have(monkeypatch):
    monkeypatch.setattr(nse.client, "get_json", nse_down)

    def batch(symbols, period="5d", interval="1d"):
        return {} if interval == "5m" else {s: bars(200.0, 202.0) for s in symbols}

    monkeypatch.setattr(yahoo, "batch_bars", batch)
    board = client.get("/index-board").json()
    assert {h["name"] for h in board["headline"]} >= {"Nifty 50", "Sensex"}
    assert all(h["line"] is None for h in board["headline"])
    assert service.cache.peek("index:lines") is None


def test_batch_downloads_never_overlap(monkeypatch):
    import yfinance as yf
    running, overlaps = [], []

    def download(symbols, **_):
        overlaps.append(len(running))
        running.append(1)
        time.sleep(0.05)
        running.pop()
        return pd.DataFrame()

    monkeypatch.setattr(yf, "download", download)
    threads = [threading.Thread(target=yahoo.batch_bars, args=(["TCS"],)) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert overlaps == [0, 0, 0, 0]


def test_cache_returns_at_once_and_refreshes_behind():
    now = [0.0]
    cache = TTLCache(clock=lambda: now[0])
    cache.get_or_load("k", lambda: "old", ttl=10)
    now[0] = 15.0
    done = threading.Event()

    def slow():
        done.wait(2)
        return "new"

    assert cache.get_or_load("k", slow, ttl=10, refresh_window=60).value == "old"
    done.set()
    for _ in range(100):
        if cache.peek("k").value == "new":
            break
        time.sleep(0.01)
    assert cache.get_or_load("k", slow, ttl=10, refresh_window=60).value == "new"


def test_search_matches_names_and_survives_provider_failure(monkeypatch):
    def fail(q):
        raise RuntimeError("down")

    monkeypatch.setattr(yahoo, "search_nse_equities", fail)
    assert client.get("/search?q=infos").json() == [{"symbol": "INFY", "name": "Infosys"}]
    assert client.get("/search?q=").json() == []


def test_chart_indicators_are_complete_on_short_periods(monkeypatch):
    closes = [100 + i * 0.1 for i in range(300)]
    idx = pd.date_range("2025-10-01", periods=300, freq="B", tz="Asia/Kolkata")
    df = pd.DataFrame({k: closes for k in ("Open", "High", "Low", "Close")} | {"Volume": [10] * 300}, index=idx)
    monkeypatch.setattr(service, "get_history", lambda s, period="3mo": df)
    monkeypatch.setattr(service, "get_quote", lambda s: (_ for _ in ()).throw(LookupError("down")))
    r = client.get("/chart/TCS?period=1mo").json()
    assert 18 <= len(r["dates"]) <= 24
    assert None not in r["sma50"] and None not in r["rsi"]
    assert r["stats"]["high_52w"] == round(closes[-1], 2)


ARTICLE = {"title": "TCS wins order", "desc": "", "link": "", "date": "2026-12-22T10:00:00+05:30", "source": "ET Markets"}


def test_news_returns_headlines_before_they_are_classified(monkeypatch):
    monkeypatch.setattr(radar, "fetch_market_news", lambda: [ARTICLE])
    monkeypatch.setattr(radar, "_load_sentiment_cache", dict)
    monkeypatch.setattr(radar, "_classify", lambda articles: None)
    r = client.get("/news").json()
    assert r["items"][0]["title"] == "TCS wins order" and r["items"][0]["sentiment"] is None


def test_each_headline_is_sent_for_classification_once(monkeypatch):
    sent = []

    class Now:
        def __init__(self, target, args, daemon):
            self.run = lambda: target(*args)

        def start(self):
            self.run()

    other = {**ARTICLE, "title": "Infosys and TCS results"}
    monkeypatch.setattr(radar, "fetch_market_news", lambda: [ARTICLE, other])
    monkeypatch.setattr(radar, "_load_sentiment_cache", dict)
    monkeypatch.setattr(radar, "_classify", lambda articles: sent.extend(a["title"] for a in articles))
    monkeypatch.setattr(radar.threading, "Thread", Now)
    for stock in ("TCS", "INFOSYS", "ALL"):  # different subsets of the same headlines
        client.get(f"/news?stock={stock}")
    assert sorted(sent) == ["Infosys and TCS results", "TCS wins order"]


def test_news_rejects_text_that_is_not_a_symbol():
    assert client.get("/news", params={"stock": "a b$"}).status_code == 400


@pytest.mark.parametrize("path", [
    "/quote/TCS", "/search?q=tcs", "/chart/TCS", "/index-history/NIFTY 50", "/news", "/mf/search?q=x", "/mf/nav/1",
])
def test_lookups_are_rate_limited_per_caller(monkeypatch, path):
    used_up = RateLimiter(limit=1, window_seconds=60)
    used_up.enforce("ip:testclient")
    monkeypatch.setattr(main, "lookup_limiter", used_up)
    assert client.get(path).status_code == 429


def test_news_lists_a_retitled_live_blog_once(monkeypatch):
    item = "<item><title>{}</title><link>https://example.com/{}</link></item>"
    feed = "<rss>" + item.format("Sensex up", "blog") + item.format("Sensex down", "blog") + item.format("Gold", "gold") + "</rss>"
    monkeypatch.setattr(radar, "NEWS_FEEDS", ["https://example.com/rss"])
    monkeypatch.setattr(radar.requests, "get", lambda *a, **k: type("R", (), {"content": feed.encode()}))
    assert [a["title"] for a in radar._load_market_news()] == ["Sensex up", "Gold"]


def test_todays_candle_is_incomplete_while_the_market_is_open(monkeypatch):
    today = main.calc.now_ist().replace(hour=0, minute=0, second=0, microsecond=0)
    df = bars(100.0, 101.0)
    df.index = pd.DatetimeIndex([today - pd.Timedelta(days=1), today])
    assert main._bar_confirmed(df) is True  # the stub reports a closed market
    monkeypatch.setattr(service, "market_status", lambda: {"status": SessionStatus.OPEN})
    assert main._bar_confirmed(df) is False


def test_news_hides_sentiment_in_public_mode(monkeypatch):
    monkeypatch.setenv("MV_DEPLOYMENT_MODE", "public")
    monkeypatch.setattr(radar, "fetch_market_news", lambda: [ARTICLE])
    monkeypatch.setattr(radar, "_load_sentiment_cache",
                        lambda: {"TCS wins order": {"sentiment": "Bullish", "confidence": 9, "reason": "order"}})
    r = client.get("/news").json()
    assert r["sentiment_enabled"] is False
    assert r["items"][0]["sentiment"] is None and r["items"][0]["reason"] is None


def test_headline_sentiment_never_uses_a_paid_provider(monkeypatch):
    from agents import llm_router
    monkeypatch.setenv("MV_LLM_ORDER", "sarvam")
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    monkeypatch.setattr(llm_router, "_client", lambda *a: pytest.fail("paid provider called"))
    with pytest.raises(llm_router.NoProviderAvailable):
        radar._sentiment_invoke([])


def test_scan_accepts_a_custom_list(monkeypatch):
    seen = []
    monkeypatch.setattr(service, "preload_histories", lambda symbols, period: seen.extend(symbols))
    monkeypatch.setattr(main, "_scan_symbol", lambda s: None)
    r = client.get("/scan?symbols=tcs,IRCTC").json()
    assert r["scope"] == "Your stocks" and seen == ["IRCTC", "TCS"]
    assert client.get("/scan?symbols=$$").status_code == 400
