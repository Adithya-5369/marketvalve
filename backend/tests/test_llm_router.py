"""LLM routing: provider order, private-context filter, daily budget, 429 cool-down.

No network: provider clients are replaced with stubs.
"""

import pytest

import features
from agents import fast_path, llm_router


class _Resp:
    def __init__(self, text):
        self.content = text
        self.tool_calls = []


class _RateLimit(Exception):
    status_code = 429


@pytest.fixture(autouse=True)
def clean_router(monkeypatch):
    for spec in llm_router.PROVIDERS.values():
        monkeypatch.delenv(spec.key_env, raising=False)
        monkeypatch.delenv(f"{spec.name.upper()}_DAILY_REQUESTS", raising=False)
    monkeypatch.delenv("MV_LLM_ORDER", raising=False)
    for u in llm_router._usage.values():
        u.update(day="", count=0, cooldown_until=0.0, rate_limited=0)
    for b in llm_router._breakers.values():
        b.reset() if hasattr(b, "reset") else None
    llm_router._clients.clear()
    yield
    llm_router._clients.clear()


def _stub(monkeypatch, behaviour):
    """behaviour: name -> callable(messages) returning a response or raising."""
    calls = []

    class _Client:
        def __init__(self, name):
            self.name = name

        def invoke(self, messages):
            calls.append(self.name)
            return behaviour[self.name](messages)

    monkeypatch.setattr(llm_router, "_client", lambda spec, with_tools, tools: _Client(spec.name))
    return calls


def test_no_keys_raises_no_provider():
    with pytest.raises(llm_router.NoProviderAvailable):
        llm_router.invoke([], private_context=False)


def test_order_and_fallthrough_on_error(monkeypatch):
    monkeypatch.setenv("MV_LLM_ORDER", "groq,sarvam")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setenv("SARVAM_API_KEY", "x")

    def boom(_):
        raise RuntimeError("down")

    calls = _stub(monkeypatch, {"groq": boom, "sarvam": lambda m: _Resp("ok")})
    used = []
    r = llm_router.invoke([], private_context=False, on_provider=used.append)
    assert r.content == "ok"
    assert calls == ["groq", "sarvam"]
    assert used == ["sarvam"]


def test_sarvam_is_asked_first_by_default(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    calls = _stub(monkeypatch, {"groq": lambda m: _Resp("groq"), "sarvam": lambda m: _Resp("sarvam")})
    assert llm_router.invoke([], private_context=False).content == "sarvam"
    assert calls == ["sarvam"]


def test_empty_answer_falls_through_to_next_provider(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    calls = _stub(monkeypatch, {"sarvam": lambda m: _Resp("  "), "groq": lambda m: _Resp("ok")})
    used = []
    assert llm_router.invoke([], private_context=False, on_provider=used.append).content == "ok"
    assert calls == ["sarvam", "groq"]
    assert used == ["groq"]


def test_tool_call_without_text_is_a_valid_answer(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    asked = _Resp("")
    asked.tool_calls = [{"name": "price_fetch", "args": {}, "id": "1"}]
    _stub(monkeypatch, {"sarvam": lambda m: asked})
    assert llm_router.invoke([], private_context=False) is asked


def test_sarvam_reasoning_is_off(monkeypatch):
    # Its reasoning can use the whole output limit and leave the answer empty.
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    client = llm_router._client(llm_router.PROVIDERS["sarvam"], False, None)
    assert client.extra_body == {"reasoning_effort": None}


def test_private_context_skips_training_providers(monkeypatch):
    monkeypatch.setenv("MV_LLM_ORDER", "openrouter,groq")
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    monkeypatch.setenv("OPENROUTER_MODEL", "some/model:free")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    calls = _stub(monkeypatch, {"openrouter": lambda m: _Resp("or"), "groq": lambda m: _Resp("groq")})
    assert llm_router.invoke([], private_context=True).content == "groq"
    assert calls == ["groq"]
    assert llm_router.invoke([], private_context=False).content == "or"


def test_typed_questions_never_go_to_training_providers(monkeypatch):
    from agents import market_agent
    monkeypatch.setenv("MV_LLM_ORDER", "gemini,groq")
    monkeypatch.setenv("GOOGLE_API_KEY", "x")
    monkeypatch.setenv("GEMINI_MODEL", "some-model")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    calls = _stub(monkeypatch, {"gemini": lambda m: _Resp("gemini"), "groq": lambda m: _Resp("groq")})
    market_agent.run_agent("I earn 9 lakh and owe 4 lakh, how do index funds work?")
    assert calls == ["groq"]


def test_daily_budget_is_enforced(monkeypatch):
    monkeypatch.setenv("MV_LLM_ORDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setenv("GROQ_DAILY_REQUESTS", "2")
    _stub(monkeypatch, {"groq": lambda m: _Resp("ok")})
    llm_router.invoke([], private_context=False)
    llm_router.invoke([], private_context=False)
    with pytest.raises(llm_router.NoProviderAvailable, match="budget"):
        llm_router.invoke([], private_context=False)


def test_rate_limit_starts_cooldown(monkeypatch):
    monkeypatch.setenv("MV_LLM_ORDER", "groq,sarvam")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setenv("SARVAM_API_KEY", "x")

    def limited(_):
        raise _RateLimit("429")

    calls = _stub(monkeypatch, {"groq": limited, "sarvam": lambda m: _Resp("ok")})
    llm_router.invoke([], private_context=False)
    llm_router.invoke([], private_context=False)
    # groq tried once, then skipped while cooling down
    assert calls == ["groq", "sarvam", "sarvam"]
    assert llm_router.status()["groq"]["cooling_down"] is True


def test_provider_without_model_is_skipped(monkeypatch):
    monkeypatch.setenv("MV_LLM_ORDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    with pytest.raises(llm_router.NoProviderAvailable, match="no model"):
        llm_router.invoke([], private_context=False)


def test_cloudflare_url_needs_account_id(monkeypatch):
    spec = llm_router.PROVIDERS["cloudflare"]
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    assert llm_router._base_url(spec) is None
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "abc")
    assert "/accounts/abc/ai/v1" in llm_router._base_url(spec)


# --- fast path -------------------------------------------------------------

def test_fast_path_ignores_open_questions():
    assert fast_path.try_answer("should I buy reliance for the long term?") is None
    assert fast_path.try_answer("compare infy and tcs") is None


def test_fast_path_price(monkeypatch):
    seen = {}

    class _Tool:
        def invoke(self, args):
            seen.update(args)
            return "Company: INFY\nPrice: ₹1500"

    monkeypatch.setattr(fast_path, "price_fetch", _Tool())
    r = fast_path.try_answer("What is the share price of Infy?")
    assert r and r["deterministic"] and r["model_providers"] == []
    assert seen == {"ticker": "INFY"}
    assert fast_path.try_answer("tcs share price")["deterministic"]


def test_fast_path_rejects_invalid_symbol(monkeypatch):
    class _Tool:
        def invoke(self, args):  # pragma: no cover - must not be called
            raise AssertionError("called")

    monkeypatch.setattr(fast_path, "price_fetch", _Tool())
    assert fast_path.try_answer("price of <script>") is None


# --- feature flags -----------------------------------------------------------

def test_flags_follow_mode_and_overrides(monkeypatch):
    monkeypatch.delenv("MV_FEATURE_DIRECTIONAL_SIGNALS", raising=False)
    monkeypatch.setenv("MV_DEPLOYMENT_MODE", "public")
    assert not any(features.snapshot()["flags"].values())
    monkeypatch.setenv("MV_FEATURE_DIRECTIONAL_SIGNALS", "1")
    assert features.enabled("directional_signals")
    monkeypatch.setenv("MV_DEPLOYMENT_MODE", "private")
    monkeypatch.setenv("MV_FEATURE_DIRECTIONAL_SIGNALS", "0")
    assert not features.enabled("directional_signals")
    monkeypatch.setenv("MV_DEPLOYMENT_MODE", "bogus")
    assert features.deployment_mode() == "private"


def test_system_prompt_scope_follows_flag(monkeypatch):
    from agents import market_agent
    monkeypatch.setenv("MV_FEATURE_AI_SUGGESTIONS", "0")
    assert "do NOT give buy/sell/hold" in market_agent.system_prompt()
    monkeypatch.setenv("MV_FEATURE_AI_SUGGESTIONS", "1")
    assert "Experimental view" in market_agent.system_prompt()
