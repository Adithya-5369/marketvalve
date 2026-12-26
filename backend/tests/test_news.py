"""Headlines from several sources: parsing, filtering, failures and AI limits (no network)."""
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

import main
from marketdata import calc, news, service
from marketdata.calc import IST
from rag import vector_store
from tools import new_rag, opportunity_radar as radar

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=IST)
FRESH = "Sat, 26 Dec 2026 10:00:00 +0530"
client = TestClient(main.app)


def feed(*items):
    rows = "".join(f"<item><title><![CDATA[{t}]]></title><link>{link}</link><pubDate><![CDATA[{at}]]></pubDate></item>"
                   for t, link, at in items)
    return f"<rss><channel>{rows}</channel></rss>"


@pytest.fixture(autouse=True)
def web(monkeypatch):
    service.cache._data.clear()
    news._last_good.clear()
    main.lookup_limiter._hits.clear()
    radar._classify_attempts._data.clear()
    monkeypatch.setattr(calc, "now_ist", lambda: NOW)
    monkeypatch.setattr(radar, "_load_sentiment_cache", dict)
    monkeypatch.setattr(radar, "_save_sentiment_cache", lambda results: None)
    monkeypatch.setattr(radar, "_analyze_sentiment_batch", lambda titles: [])
    monkeypatch.setattr(news, "SOURCES", (
        news.Source("Open", ("https://open/a",), ai_ok=True),
        news.Source("Closed", ("https://closed/a",), ai_ok=False),
    ))
    pages = {"https://open/a": feed(("Open story", "https://o/1", FRESH)),
             "https://closed/a": feed(("Closed story", "https://c/1", FRESH))}

    class Answer:
        def __init__(self, text):
            self.content = (text or "").encode()
            self.ok = text is not None

        def raise_for_status(self):
            if not self.ok:
                raise RuntimeError("503")

    monkeypatch.setattr(news.requests, "get", lambda url, **k: Answer(pages[url]))
    yield pages
    service.cache._data.clear()


def test_headlines_of_all_sources_are_merged_newest_first_in_one_time_zone(web):
    web["https://open/a"] = feed(("Older", "https://o/1", "Sat, 26 Dec 2026 04:00:00 GMT"))  # 09:30 IST
    articles, missing = news.latest()
    assert [(a["title"], a["source"]) for a in articles] == [("Closed story", "Closed"), ("Older", "Open")]
    assert articles[1]["date"] == "2026-12-26T09:30:00+05:30" and missing == []


@pytest.mark.parametrize("text, expected", [
    ("24 Dec, 2026 +0530", "2026-12-24"),
    ("Thu, 24 Dec 2026 18:20:00", "2026-12-24T18:20:00+05:30"),
    ("26 Dec 2026 20:00:05 +0530", "2026-12-26T20:00:05+05:30"),
])
def test_dates_of_indian_regulators_are_read(text, expected):
    assert news._published(text) == expected


@pytest.mark.parametrize("text", ["", "soon", "99 Dec, 2026"])
def test_an_unreadable_date_is_not_guessed(text):
    assert news._published(text) == ""


def test_old_and_repeated_headlines_are_left_out(web):
    web["https://open/a"] = feed(
        ("Sensex up", "https://o/blog", FRESH), ("Sensex down", "https://o/blog", FRESH),
        ("closed STORY", "https://o/2", FRESH), ("Old", "https://o/3", "Mon, 21 Dec 2026 10:00:00 +0530"))
    assert sorted(a["title"] for a in news.latest()[0]) == ["Sensex up", "closed STORY"]


def test_a_failed_source_is_named_and_keeps_its_last_headlines(web):
    assert news.latest()[1] == []
    service.cache._data.clear()
    web["https://closed/a"] = None
    articles, missing = news.latest()
    assert missing == ["Closed"] and "Closed story" in [a["title"] for a in articles]


def test_an_empty_feed_counts_as_not_answering(web):
    web["https://open/a"] = feed()
    assert news.latest()[1] == ["Open"]


def test_no_source_answers(web):
    web.update({url: None for url in web})
    assert news.latest() == ([], ["Open", "Closed"])
    r = client.get("/news").json()
    assert r["items"] == [] and [s["ok"] for s in r["sources"]] == [False, False]


def test_only_useful_regulator_notices_are_kept():
    base = "https://www.sebi.gov.in/"
    assert news._sebi_notice("Key decisions", base + "media-and-notifications/press-releases/dec-2026/x.html")
    assert news._sebi_notice("Framework", base + "legal/circulars/dec-2026/x.html")
    assert not news._sebi_notice("Order in the matter of X", base + "enforcement/orders/dec-2026/x.html")
    assert news._rbi_notice("RBI imposes monetary penalty on ABC Bank", "")
    assert not news._rbi_notice("Auction of State Government Securities", "")


def test_restricted_headlines_are_shown_but_never_reach_an_ai_model(web, monkeypatch):
    class Now:
        def __init__(self, target, args, daemon):
            self.start = lambda: target(*args)

    asked, indexed = [], []
    monkeypatch.setattr(radar, "_analyze_sentiment_batch", lambda titles: asked.extend(titles) or [])
    articles, _ = news.latest()  # cached before threads are replaced everywhere
    monkeypatch.setattr(radar.threading, "Thread", Now)
    r = client.get("/news").json()
    assert {i["title"] for i in r["items"]} == {"Open story", "Closed story"}
    radar.detect_signals(articles, "ALL")
    assert set(asked) == {"Open story"}

    monkeypatch.setattr(vector_store, "_embeddings", lambda: None)
    monkeypatch.setattr(vector_store.FAISS, "from_documents", lambda docs, emb: indexed.extend(docs))
    vector_store._build()
    assert [d.metadata["title"] for d in indexed] == ["Open story"]


def test_a_tone_stored_earlier_is_not_shown_on_a_restricted_headline(monkeypatch):
    tone = {"sentiment": "Bullish", "confidence": 9, "reason": "x"}
    monkeypatch.setattr(radar, "_load_sentiment_cache", lambda: {"Open story": tone, "Closed story": tone})
    tones = {i["title"]: i["sentiment"] for i in client.get("/news").json()["items"]}
    assert tones == {"Open story": "Bullish", "Closed story": None}


def test_the_assistant_is_told_when_the_news_search_fails(monkeypatch):
    def down():
        raise LookupError("no headlines to index")
    monkeypatch.setattr(new_rag, "get_vector_store", down)
    assert "unavailable" in new_rag.news_rag.invoke("TCS")


def test_the_assistant_sees_the_publisher_and_silent_sources(web, monkeypatch):
    web["https://open/a"] = None
    doc = vector_store.Document(page_content="TCS wins order\nDetails", metadata={
        "title": "TCS wins order", "link": "https://o/1", "date": "2026-12-26T10:00:00+05:30", "source": "Open"})
    store = type("Store", (), {"similarity_search": lambda self, query, k: [doc]})()
    monkeypatch.setattr(new_rag, "get_vector_store", lambda: store)
    text = new_rag.news_rag.invoke("TCS")
    assert "Source: Open" in text and "Open did not answer" in text and "Closed" not in text
