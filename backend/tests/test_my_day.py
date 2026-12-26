"""My Day, move reasons, events and the portfolio check (no network)."""
from datetime import date, datetime

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import main
from analytics import my_day, portfolio_check
from marketdata import calc, disclosures, news, service
from marketdata.calc import IST
from marketdata.providers import nse, yahoo
from marketdata.schema import Freshness, Quote, SessionStatus
from tools import opportunity_radar as radar

NOW = datetime(2026, 12, 24, 18, 0, tzinfo=IST)  # Thursday evening


def announcement(symbol, desc, at, summary="", **extra):
    return {"symbol": symbol, "sm_name": f"{symbol} Limited", "desc": desc, "an_dt": at, "seq_id": f"{symbol}-{at}",
            "attchmntText": f"{symbol} has informed the Exchange about {desc}", "voiceSummary": summary,
            "attchmntFile": "https://nsearchives.nseindia.in/corporate/x.pdf", "smIndustry": "Banks", **extra}


def quote(symbol, pct, **extra):
    fields = dict(symbol=symbol, last_price=100 + pct, previous_close=100.0, change=pct, change_pct=pct,
                  session_date="2026-12-24", retrieved_at=NOW, source="yahoo_finance",
                  freshness=Freshness.END_OF_DAY, market_status=SessionStatus.CLOSED)
    return Quote(**{**fields, **extra})


def nse_down(path, params=None):
    raise nse.NSEUnavailable("down")


@pytest.fixture(autouse=True)
def stub(monkeypatch):
    for c in (service.cache, service.profile_cache, service.no_profile_cache, main._endpoint_cache):
        c._data.clear()
    for limiter in (main.lookup_limiter, main.heavy_limiter, main.brief_limiter):
        limiter._hits.clear()
    monkeypatch.setattr(calc, "now_ist", lambda: NOW)
    monkeypatch.setattr(service, "market_status", lambda: {
        "status": SessionStatus.CLOSED, "label": "Closed", "trade_date": "24-Dec-2026",
        "message": None, "source": "nse", "verified": True})
    state = {"filings": [], "events": [], "actions": [], "news": [], "silent_news": [], "deals": [], "quotes": {},
             "calls": []}

    def get_json(path, params=None):
        state["calls"].append((path, params))
        if path == "/api/corporate-announcements":
            return state["filings"] if params["from_date"] == "24-12-2026" else []
        if path == "/api/event-calendar":
            return state["events"]
        if path == "/api/corporates-corporateActions":
            return state["actions"]
        raise nse.NSEUnavailable("down")

    monkeypatch.setattr(nse.client, "get_json", get_json)
    monkeypatch.setattr(news, "latest", lambda: (state["news"], state["silent_news"]))
    monkeypatch.setattr(radar, "fetch_deals", lambda query="": state["deals"])
    monkeypatch.setattr(service, "get_quotes", lambda symbols: {s: q for s, q in state["quotes"].items() if s in symbols})
    monkeypatch.setattr(yahoo, "search_profile", lambda query: None)
    return state


client = TestClient(main.app)


def day(symbols, **body):
    r = client.post("/my-day", json={"symbols": symbols, **body})
    assert r.status_code == 200, r.text
    return r.json()


# ---- filings ---------------------------------------------------------------

@pytest.mark.parametrize("desc,text,level", [
    ("Bagging/Receiving of orders/contracts", "", "important"),
    ("Credit Rating- Revision", "", "important"),
    ("General Updates", "", "normal"),
    ("Trading Window", "", "routine"),
    ("Copy of Newspaper Publication", "", "routine"),
    ("Updates", "Transfer of shares to stock option grantees", "routine"),
    ("Shareholders meeting", "", "normal"),
])
def test_filing_importance(desc, text, level):
    assert disclosures.filing_importance(desc, text) == level


def test_summary_keeps_whole_sentences_and_fixes_bad_characters():
    text = ("Infosys Limited�s unit Stater N.V./S.A. has entered a venture. Mr. Rao signed for Rs. 25 crore. "
            + "This sentence is long " * 20 + ".")
    assert disclosures.short_summary(text) == (
        "Infosys Limited's unit Stater N.V./S.A. has entered a venture. Mr. Rao signed for Rs. 25 crore.")


def test_a_day_of_filings_is_requested_once_for_all_users(stub):
    day(["TCS"])
    day(["INFY"])
    asked = [p["from_date"] for path, p in stub["calls"] if path == "/api/corporate-announcements"]
    assert asked and len(asked) == len(set(asked))


# ---- my day ----------------------------------------------------------------

def test_my_day_ranks_what_matters_and_lists_quiet_stocks(stub):
    stub["quotes"] = {"TCS": quote("TCS", -3.1), "INFY": quote("INFY", 0.4), "SBIN": quote("SBIN", 0.2)}
    stub["filings"] = [
        announcement("INFY", "Acquisition", "24-Dec-2026 11:00:00", "Infosys acquired a firm. It paid cash."),
        announcement("SBIN", "Trading Window", "24-Dec-2026 11:00:00"),
        announcement("OTHER", "Acquisition", "24-Dec-2026 11:00:00"),
    ]
    r = day(["TCS", "INFY", "SBIN", "bad$"])
    assert [s["symbol"] for s in r["stocks"]] == ["INFY", "TCS"]
    assert r["quiet"] == ["SBIN"] and r["gaps"] == []
    item = r["stocks"][0]["items"][0]
    assert item["kind"] == "filing" and item["title"] == "Acquisition" and item["source"] == "NSE"
    assert item["detail"] == "Infosys acquired a firm. It paid cash."
    assert item["at"] == "2026-12-24T11:00:00+05:30"
    assert r["stocks"][1]["items"] == [] and r["stocks"][1]["change_pct"] == -3.1


def test_my_day_marks_what_is_new_since_the_last_look(stub):
    stub["quotes"] = {"INFY": quote("INFY", 0.4)}
    stub["filings"] = [announcement("INFY", "Acquisition", "24-Dec-2026 11:00:00"),
                       announcement("INFY", "Credit Rating", "24-Dec-2026 16:00:00")]
    items = day(["INFY"], since="2026-12-24T09:00:00Z")["stocks"][0]["items"]  # 14:30 IST
    assert [(i["title"], i["is_new"]) for i in items] == [("Credit Rating", True), ("Acquisition", False)]


def test_my_day_says_when_a_source_is_missing(stub, monkeypatch):
    monkeypatch.setattr(nse.client, "get_json", nse_down)
    stub["quotes"] = {"INFY": quote("INFY", 0.4)}
    r = day(["INFY", "TCS"])
    assert r["gaps"] == ["filings", "events"]
    assert r["unpriced"] == ["TCS"]


def test_buyer_and_seller_of_one_block_are_one_item():
    day = date(2026, 12, 24)
    deal = {"symbol": "INFY", "type": "Block", "client": "FUND A", "side": "BUY", "qty": 1000.0, "price": 50.0}
    items = my_day._deal_items([(day, deal), (day, {**deal, "client": "FUND B", "side": "SELL"}),
                                (day, {**deal, "client": "FUND C", "qty": 7.0})])
    assert [i["detail"] for i in items] == ["FUND A bought and FUND B sold 1,000 shares at ₹50.00.",
                                            "FUND C bought 7 shares at ₹50.00."]


def test_my_day_includes_deals_news_and_near_events(stub):
    stub["quotes"] = {"INFY": quote("INFY", 0.4)}
    stub["deals"] = [{"symbol": "INFY", "type": "Block", "side": "BUY", "client": "FUND A", "qty": 1000.0,
                      "price": 1500.0, "value": 1500000, "date": "24-Dec-2026"},
                     {"symbol": "INFY", "type": "Block", "side": "BUY", "client": "OLD", "qty": 1.0,
                      "price": 1.0, "value": 1, "date": "10-Dec-2026"}]
    stub["news"] = [{"title": "Infosys wins deal", "desc": "", "link": "https://e.com/a", "source": "ET Markets",
                     "date": "2026-12-24T12:00:00+05:30"},
                    {"title": "Top gainers: Infosys, 8 others", "desc": "", "link": "https://e.com/b",
                     "source": "ET Markets", "date": "2026-12-24T12:00:00+05:30"}]
    stub["events"] = [{"symbol": "INFY", "company": "Infosys Limited", "purpose": "Financial Results",
                       "bm_desc": "Results", "date": "28-Dec-2026"},
                      {"symbol": "INFY", "company": "Infosys Limited", "purpose": "Dividend",
                       "bm_desc": "Dividend", "date": "20-Jan-2027"}]
    s = day(["INFY"])["stocks"][0]
    assert sorted(i["kind"] for i in s["items"]) == ["deal", "event", "news"]
    deal = next(i for i in s["items"] if i["kind"] == "deal")
    assert "FUND A" in deal["detail"] and "bought" in deal["detail"]


def test_a_silent_news_source_is_reported_as_a_gap(stub):
    stub["quotes"] = {"INFY": quote("INFY", 0.4)}
    assert day(["INFY"])["gaps"] == []
    stub["silent_news"] = ["Mint"]
    assert day(["INFY"])["gaps"] == ["news"]


def test_symbol_limits_and_validation():
    assert client.post("/my-day", json={"symbols": ["A"] * 301}).status_code == 422
    assert client.post("/my-day", json={"symbols": ["TCS"], "since": "nonsense"}).status_code == 422
    assert day([])["stocks"] == []


# ---- news matching ---------------------------------------------------------

@pytest.mark.parametrize("symbol,name,text,hit", [
    ("INFY", "Infosys Limited", "Infosys wins a large deal", True),
    ("TCS", "Tata Consultancy Services Limited", "TCS shares slip", True),
    ("LT", "Larsen & Toubro Limited", "Built to last: result season", False),
    ("ITC", "ITC Limited", "Switch to defensives, says broker", False),
    ("SBIN", "State Bank of India", "SBI raises rates", True),
    ("IDEA", "Vodafone Idea Limited", "A good idea for investors", False),
    ("RELIANCE", "Reliance Industries Limited", "Reliance shares rise", True),
])
def test_headline_matching_uses_names_and_whole_words(symbol, name, text, hit):
    assert my_day.names_company(text, symbol, name) is hit


# ---- why did it move -------------------------------------------------------

def history(closes, volumes=None, last="2026-12-24"):
    idx = pd.bdate_range(end=last, periods=len(closes), tz="Asia/Kolkata")
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes,
                         "Volume": volumes or [1000] * len(closes)}, index=idx)


@pytest.fixture
def moved(stub, monkeypatch):
    monkeypatch.setattr(service, "get_quote", lambda s: stub["quotes"][s])
    monkeypatch.setattr(service, "get_history",
                        lambda s, period="2y": history([100.0] * 29 + [96.0], [1000] * 29 + [3000]))
    monkeypatch.setattr(service, "get_index_board", lambda: {
        "headline": [{"key": "NIFTY 50", "name": "Nifty 50", "change_pct": -0.2}],
        "sectors": [{"name": "Bank", "change_pct": -2.4}]})
    monkeypatch.setattr(yahoo, "search_profile", lambda q: {
        "symbol": "INFY", "name": "Infosys Limited", "sector": "Financial Services", "industry": "Banks - Regional"})
    stub["quotes"] = {"INFY": quote("INFY", -4.0)}
    return stub


def test_why_lists_only_events_inside_the_session_window(moved):
    moved["filings"] = [announcement("INFY", "Acquisition", "24-Dec-2026 11:00:00"),
                        announcement("INFY", "Credit Rating", "24-Dec-2026 16:30:00"),  # after the close
                        announcement("INFY", "Trading Window", "24-Dec-2026 10:00:00")]
    r = client.get("/why/INFY").json()
    assert [i["title"] for i in r["reasons"]] == ["Acquisition"]
    assert [i["title"] for i in r["after_close"]] == ["Credit Rating"]
    assert r["change_pct"] == -4.0 and r["volume_ratio"] == 3.0
    assert r["sector"] == {"name": "Bank", "change_pct": -2.4, "shared": True}
    assert r["market"]["change_pct"] == -0.2


def test_why_says_so_when_nothing_explains_the_move(moved, monkeypatch):
    monkeypatch.setattr(yahoo, "search_profile", lambda q: None)
    r = client.get("/why/INFY").json()
    assert r["reasons"] == [] and r["sector"] is None and r["verdict"] == "no_clear_reason"


def test_why_small_move_is_not_explained(moved):
    moved["quotes"] = {"INFY": quote("INFY", 0.3)}
    assert client.get("/why/INFY").json()["verdict"] == "small_move"


def test_why_reports_an_ex_dividend_day(moved):
    moved["actions"] = [{"symbol": "INFY", "comp": "Infosys Limited", "series": "EQ",
                         "subject": "Interim Dividend - Rs 8.50 Per Share", "exDate": "24-Dec-2026",
                         "recDate": "24-Dec-2026"}]
    r = client.get("/why/INFY").json()
    assert r["reasons"][0]["kind"] == "event" and "8.50" in r["reasons"][0]["title"]


def test_why_with_a_missing_source_does_not_claim_there_is_no_reason(moved, monkeypatch):
    monkeypatch.setattr(nse.client, "get_json", nse_down)
    monkeypatch.setattr(yahoo, "search_profile", lambda q: None)
    r = client.get("/why/INFY").json()
    assert r["verdict"] == "incomplete" and "filings" in r["gaps"]


def test_why_validates_the_symbol():
    assert client.get("/why/bad$sym").status_code == 400


# ---- events ----------------------------------------------------------------

def test_events_are_sorted_typed_and_skip_bonds(stub):
    stub["events"] = [{"symbol": "TCS", "company": "TCS Limited", "purpose": "Financial Results/Dividend",
                       "bm_desc": "To consider results", "date": "12-Jan-2027"},
                      {"symbol": "OLD", "company": "Old", "purpose": "Bonus", "bm_desc": "", "date": "01-Dec-2026"}]
    stub["actions"] = [
        {"symbol": "IOC", "comp": "Indian Oil", "series": "EQ", "subject": "Interim Dividend - Rs 3 Per Share",
         "exDate": "30-Dec-2026", "recDate": "30-Dec-2026"},
        {"symbol": "83GS2042", "comp": "GOVERNMENT OF INDIA", "series": "GS", "subject": "Interest Payment",
         "exDate": "30-Dec-2026", "recDate": "30-Dec-2026"}]
    r = client.get("/events").json()
    assert [(e["symbol"], e["kind"], e["date"]) for e in r["events"]] == [
        ("IOC", "dividend", "2026-12-30"), ("TCS", "results", "2027-01-12")]
    assert r["source"] == "NSE" and r["gaps"] == []


def test_events_unavailable_is_an_error_not_an_empty_list(monkeypatch):
    monkeypatch.setattr(nse.client, "get_json", nse_down)
    assert client.get("/events").status_code == 503


# ---- portfolio check -------------------------------------------------------

def test_portfolio_numbers_match_hand_calculation():
    prices = {"A": history([100.0, 110.0, 120.0]), "B": history([200.0, 200.0, 180.0])}
    r = portfolio_check.check({"A": 10, "B": 5}, prices, history([1000.0, 1000.0, 1010.0]),
                              {"A": "Technology", "B": "Energy"})
    # A is worth 1200 and B 900, of 2100 together
    assert [(p["symbol"], p["weight_pct"]) for p in r["positions"]] == [("A", 57.14), ("B", 42.86)]
    assert r["sectors"][0] == {"name": "Technology", "weight_pct": 57.14, "symbols": ["A"]}
    assert r["max_drawdown_pct"] == 0.0  # 2000, 2100, 2100


def test_portfolio_drawdown_and_returns_against_nifty():
    n = 400
    a = history([100.0] * (n - 30) + [150.0] * 10 + [120.0] * 20)
    r = portfolio_check.check({"A": 1}, {"A": a}, history([1000.0] * (n - 30) + [1100.0] * 30), {})
    year = next(x for x in r["returns"] if x["period"] == "1y")
    assert year["portfolio_pct"] == 20.0 and year["nifty_pct"] == 10.0 and year["difference_pct"] == 10.0
    assert r["max_drawdown_pct"] == -20.0
    assert r["sectors"] == [{"name": "Not classified", "weight_pct": 100.0, "symbols": ["A"]}]


def test_portfolio_return_skips_periods_a_share_did_not_trade():
    old, new = history([100.0] * 300 + [110.0]), history([50.0] * 40)
    r = portfolio_check.check({"OLD": 1, "NEW": 1}, {"OLD": old, "NEW": new}, history([1000.0] * 301), {})
    by = {x["period"]: x for x in r["returns"]}
    assert by["1mo"]["portfolio_pct"] is not None
    assert by["1y"]["portfolio_pct"] is None and by["1y"]["missing"] == ["NEW"]


def test_portfolio_flags_concentration():
    prices = {s: history([100.0] * 30) for s in "AB"}
    r = portfolio_check.check({"A": 3, "B": 1}, prices, None, {"A": "Energy", "B": "Energy"})
    assert [f["key"] for f in r["flags"]] == ["single_stock", "single_sector", "few_stocks"]


def test_portfolio_check_endpoint(stub, monkeypatch):
    monkeypatch.setattr(service, "preload_histories", lambda symbols, period: None)

    def get_history(symbol, period="2y"):
        if symbol == "GONE":
            raise LookupError("none")
        return history([100.0] * 60)

    monkeypatch.setattr(service, "get_history", get_history)
    monkeypatch.setattr(service, "get_index_history", lambda key, r: history([1000.0] * 60))
    r = client.post("/portfolio/check", json={"holdings": [
        {"symbol": "TCS", "qty": 1}, {"symbol": "TCS", "qty": 2}, {"symbol": "GONE", "qty": 1}]}).json()
    assert r["positions"][0]["symbol"] == "TCS" and r["positions"][0]["value"] == 300.0
    assert r["unpriced"] == ["GONE"]
    assert client.post("/portfolio/check", json={"holdings": [{"symbol": "TCS", "qty": -1}]}).status_code == 422


# ---- broker import ---------------------------------------------------------

def test_isin_lookup_leaves_out_what_it_cannot_match(monkeypatch):
    known = {"symbol": "INFY", "name": "Infosys Limited", "sector": None, "industry": None}
    monkeypatch.setattr(yahoo, "search_profile", lambda q: known if q == "INE009A01021" else None)
    r = client.post("/isin", json={"isins": ["INE009A01021", "INE000000000", "<script>"]}).json()
    assert r == {"symbols": {"INE009A01021": {"symbol": "INFY", "name": "Infosys Limited"}}}


def test_isin_lookup_reports_an_outage(monkeypatch):
    def down(q):
        raise yahoo.YahooUnavailable("down")

    monkeypatch.setattr(yahoo, "search_profile", down)
    assert client.post("/isin", json={"isins": ["INE009A01021"]}).status_code == 503


def test_isin_with_a_wrong_check_digit_is_not_looked_up(monkeypatch):
    asked = []
    monkeypatch.setattr(yahoo, "search_profile", asked.append)
    assert client.post("/isin", json={"isins": ["INE009A01022", "INE009A01021"]}).json() == {"symbols": {}}
    assert asked == ["INE009A01021"]


def test_unknown_lookups_cannot_push_prices_out_of_the_cache(monkeypatch):
    calls = []
    monkeypatch.setattr(yahoo, "search_profile", calls.append)
    before = set(service.cache._data)
    for _ in range(2):
        assert service.symbol_for_isin("INE009A01021") is None
        assert service.company_profile("MADEUP") is None
    assert len(calls) == 2  # the second round is answered from memory
    assert set(service.cache._data) == before
    assert not service.profile_cache._data


def test_a_company_missed_once_is_found_later(monkeypatch):
    monkeypatch.setattr(yahoo, "search_profile", lambda q: None)
    assert service.symbol_for_isin("INE009A01021") is None
    known = {"symbol": "INFY", "name": "Infosys Limited", "sector": None, "industry": None}
    monkeypatch.setattr(yahoo, "search_profile", lambda q: known)
    monkeypatch.setattr(service, "UNKNOWN_TTL", 0.0)
    assert service.symbol_for_isin("INE009A01021") == known


def test_portfolio_check_looks_up_sectors_only_for_priced_shares(monkeypatch):
    def no_history(*a, **k):
        raise LookupError("no data")

    asked = []
    monkeypatch.setattr(service, "preload_histories", lambda *a: None)
    monkeypatch.setattr(service, "get_history", no_history)
    monkeypatch.setattr(service, "get_index_history", no_history)
    monkeypatch.setattr(service, "company_profile", asked.append)
    r = client.post("/portfolio/check", json={"holdings": [{"symbol": "MADEUP", "qty": 1}]})
    assert r.status_code == 200 and r.json()["positions"] == [] and asked == []
