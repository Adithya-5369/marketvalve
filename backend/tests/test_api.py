"""API contract tests with providers stubbed (no network)."""
from datetime import datetime

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import main
from marketdata import service
from marketdata.calc import IST
from marketdata.schema import Freshness, Quote, SessionStatus


@pytest.fixture(autouse=True)
def stub(monkeypatch):
    service.cache._data.clear()
    main._endpoint_cache._data.clear()
    monkeypatch.setenv("MV_AUTH_MODE", "optional")
    monkeypatch.setattr(service, "market_status", lambda: {
        "status": SessionStatus.CLOSED, "label": "Closed", "trade_date": "11-Dec-2026",
        "message": "Market is Closed", "source": "nse", "verified": True})

    def fake_quote(sym):
        if sym.upper().startswith("DOWN"):
            raise LookupError("down")
        return Quote(symbol=service.normalize_symbol(sym), last_price=102.0, previous_close=100.0, change=2.0,
                     change_pct=2.0, session_close=102.0, session_date="2026-12-11",
                     retrieved_at=datetime(2026, 12, 12, 10, tzinfo=IST), source="nse_website",
                     freshness=Freshness.END_OF_DAY, market_status=SessionStatus.CLOSED)

    monkeypatch.setattr(service, "get_quote", fake_quote)
    idx = pd.date_range("2026-08-01", periods=90, freq="B", tz="Asia/Kolkata")
    closes = [100 + i * 0.1 for i in range(90)]
    hist = pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": [1000] * 90}, index=idx)
    monkeypatch.setattr(service, "get_history", lambda s, period="3mo": hist)
    yield


client = TestClient(main.app)


def test_quote_contract_has_legacy_and_provenance_fields():
    r = client.get("/quote/infy").json()
    assert r["status"] == "success" and r["price"] == 102.0 and r["change_pct"] == 2.0
    assert r["freshness"] == "end_of_day" and r["source"] == "nse_website" and r["previous_close"] == 100.0


def test_quote_invalid_symbol_is_400():
    assert client.get("/quote/bad$sym").status_code == 400


def test_quote_provider_down_is_explicit_unavailable():
    r = client.get("/quote/DOWNCO").json()
    assert r["status"] == "error" and r["freshness"] == "unavailable"


def test_chart_contract():
    r = client.get("/chart/INFY?period=3mo").json()
    n = len(r["dates"])
    assert n == len(r["ohlc"]["close"]) == len(r["rsi"]) == len(r["volume"])
    assert r["changePct"] == 2.0 and r["lastCandleComplete"] is True
    assert r["priceBasis"].startswith("split-adjusted")


def test_chart_rejects_unknown_period():
    assert client.get("/chart/INFY?period=max").status_code == 422


def test_market_status_contract():
    r = client.get("/market-status").json()
    assert r["is_open"] is False and r["verified"] is True and r["session"] == "closed"


def test_chat_validates_input_size():
    assert client.post("/chat", json={"message": ""}).status_code == 422
    assert client.post("/chat", json={"message": "x" * 2001}).status_code == 422
    assert client.post("/chat", json={"message": "hi", "history": [{"role": "system", "content": "x"}]}).status_code == 422


def test_chat_rejects_bad_token(monkeypatch):
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "demo")
    r = client.post("/chat", json={"message": "hi"}, headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401


def test_chat_required_mode_blocks_anonymous(monkeypatch):
    monkeypatch.setenv("MV_AUTH_MODE", "required")
    assert client.post("/chat", json={"message": "hi"}).status_code == 401


def test_chat_optional_mode_requires_sign_in(monkeypatch):
    monkeypatch.setenv("MV_AUTH_MODE", "optional")
    assert client.post("/chat", json={"message": "hi"}).status_code == 401


def test_chat_degrades_gracefully_without_llm(monkeypatch):
    from agents import llm_router
    monkeypatch.setenv("MV_AUTH_MODE", "off")
    for spec in llm_router.PROVIDERS.values():
        monkeypatch.delenv(spec.key_env, raising=False)
    r = client.post("/chat", json={"message": "compare infy and tcs momentum"}).json()
    assert r.get("error") == "llm_unavailable"
    assert "unavailable" in r["response"]
    assert r.get("disclaimer")


def test_chat_fast_path_needs_no_llm(monkeypatch):
    from agents import llm_router
    monkeypatch.setenv("MV_AUTH_MODE", "off")
    for spec in llm_router.PROVIDERS.values():
        monkeypatch.delenv(spec.key_env, raising=False)
    r = client.post("/chat", json={"message": "price of infy"}).json()
    assert r.get("deterministic") is True
    assert r["model_providers"] == []
    assert "INFY" in r["response"]


def test_features_endpoint_reflects_mode(monkeypatch):
    monkeypatch.setenv("MV_DEPLOYMENT_MODE", "public")
    r = client.get("/features").json()
    assert r["mode"] == "public"
    assert r["flags"]["directional_signals"] is False
    assert "SEBI" in r["disclaimer_full"]
    monkeypatch.setenv("MV_DEPLOYMENT_MODE", "private")
    assert client.get("/features").json()["flags"]["directional_signals"] is True


def test_radar_hidden_in_public_mode(monkeypatch):
    monkeypatch.setenv("MV_DEPLOYMENT_MODE", "public")
    assert client.get("/radar").status_code == 404
