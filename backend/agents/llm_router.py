"""Provider-independent, quota-aware LLM routing.

Every provider here exposes an OpenAI-compatible chat endpoint, so one client
class (langchain ChatOpenAI) covers all of them. For each request, providers
are tried in MV_LLM_ORDER order and skipped when:
  * no API key / model is configured,
  * the request carries private context (portfolio, chat history) and the
    provider's free tier may train on or human-review inputs (private_ok=False),
  * the local daily request budget for that provider is used up,
  * the provider recently answered 429 (cool-down), or
  * its circuit breaker is open after repeated errors.
A provider that answers with no text and no tool call is passed over too.
Sarvam is the owner's first choice. It runs on prepaid credit and refuses
requests when that is used up; the free providers then take over. Background
work passes free_only=True and never spends the credit.
Cerebras is trial credit only (card required), so it is not in the default
order; add it to MV_LLM_ORDER explicitly if you have credit.

Free-tier facts and sources: docs/AI_ARCHITECTURE.md. Re-verify periodically.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from marketdata.resilience import CircuitBreaker, CircuitOpenError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    base_url: str               # may contain {CLOUDFLARE_ACCOUNT_ID}-style env placeholders
    key_env: str
    model_env: str
    default_model: str
    private_ok: bool            # False: free tier may train on / review inputs
    daily_requests: int         # local budget; override with <NAME>_DAILY_REQUESTS
    free: bool = True
    extra_body: dict | None = None  # provider-specific request fields


PROVIDERS: dict[str, ProviderSpec] = {
    "groq": ProviderSpec("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", "GROQ_MODEL",
                         "openai/gpt-oss-120b", private_ok=True, daily_requests=95),
    "cerebras": ProviderSpec("cerebras", "https://api.cerebras.ai/v1", "CEREBRAS_API_KEY", "CEREBRAS_MODEL",
                             "", private_ok=True, daily_requests=900, free=False),
    "cloudflare": ProviderSpec("cloudflare", "https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/v1",
                               "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_MODEL", "@cf/qwen/qwen3-30b-a3b-fp8",
                               private_ok=True, daily_requests=350),
    "openrouter": ProviderSpec("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "OPENROUTER_MODEL",
                               "", private_ok=False, daily_requests=45),
    "gemini": ProviderSpec("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/", "GOOGLE_API_KEY",
                           "GEMINI_MODEL", "", private_ok=False, daily_requests=200),
    "sarvam": ProviderSpec("sarvam", "https://api.sarvam.ai/v1", "SARVAM_API_KEY", "SARVAM_MODEL",
                           "sarvam-105b", private_ok=True, daily_requests=200, free=False,
                           # Reasoning is on by default and can use the whole output limit,
                           # which leaves the answer empty. None turns it off.
                           extra_body={"reasoning_effort": None}),
}

DEFAULT_ORDER = "sarvam,groq,cloudflare,openrouter,gemini"
COOLDOWN_DEFAULT = 90.0

_breakers = {name: CircuitBreaker(f"llm:{name}", failure_threshold=3, reset_after=120) for name in PROVIDERS}
_clients: dict[tuple[str, str, bool], Any] = {}
_lock = threading.Lock()
_usage: dict[str, dict] = {name: {"day": "", "count": 0, "cooldown_until": 0.0, "rate_limited": 0}
                           for name in PROVIDERS}


class NoProviderAvailable(RuntimeError):
    pass


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _order() -> list[str]:
    raw = os.getenv("MV_LLM_ORDER", DEFAULT_ORDER)
    return [p.strip() for p in raw.split(",") if p.strip() in PROVIDERS]


def _model(spec: ProviderSpec) -> str:
    return os.getenv(spec.model_env, spec.default_model).strip()


def _base_url(spec: ProviderSpec) -> str | None:
    url = spec.base_url
    if "{" in url:
        try:
            url = url.format(**{k: v for k, v in os.environ.items()})
        except KeyError:
            return None
    if spec.name == "sarvam":
        url = os.getenv("SARVAM_BASE_URL", url)
    return url


def _daily_budget(spec: ProviderSpec) -> int:
    try:
        return int(os.getenv(f"{spec.name.upper()}_DAILY_REQUESTS", spec.daily_requests))
    except ValueError:
        return spec.daily_requests


def _usage_for(name: str) -> dict:
    u = _usage[name]
    if u["day"] != _today():
        u.update(day=_today(), count=0, rate_limited=0)
    return u


def _has_budget(spec: ProviderSpec) -> bool:
    with _lock:
        u = _usage_for(spec.name)
        return u["count"] < _daily_budget(spec) and time.time() >= u["cooldown_until"]


def _record_call(name: str) -> None:
    with _lock:
        _usage_for(name)["count"] += 1


def _is_rate_limit(e: Exception) -> tuple[bool, float | None]:
    status = getattr(e, "status_code", None) or getattr(getattr(e, "response", None), "status_code", None)
    if status != 429 and type(e).__name__ != "RateLimitError":
        return False, None
    retry = None
    headers = getattr(getattr(e, "response", None), "headers", None) or {}
    try:
        retry = float(headers.get("retry-after")) if headers.get("retry-after") else None
    except (TypeError, ValueError):
        retry = None
    return True, retry


def _record_rate_limit(name: str, retry_after: float | None) -> None:
    with _lock:
        u = _usage_for(name)
        u["rate_limited"] += 1
        # Repeated 429s in one day usually mean the daily quota is gone.
        wait = retry_after or (COOLDOWN_DEFAULT * (2 ** min(u["rate_limited"] - 1, 6)))
        u["cooldown_until"] = time.time() + wait


def _client(spec: ProviderSpec, with_tools: bool, tools: list | None):
    model = _model(spec)
    key = (spec.name, model, with_tools)
    if key in _clients:
        return _clients[key]
    from langchain_openai import ChatOpenAI

    llm = ChatOpenAI(model=model, api_key=os.getenv(spec.key_env), base_url=_base_url(spec),
                     temperature=0.1, timeout=60, max_retries=0, extra_body=spec.extra_body)
    client = llm.bind_tools(tools) if (with_tools and tools) else llm
    _clients[key] = client
    return client


def eligible(spec: ProviderSpec, private_context: bool) -> tuple[bool, str]:
    if not os.getenv(spec.key_env):
        return False, "no key"
    if not _model(spec):
        return False, "no model configured"
    if _base_url(spec) is None:
        return False, "base URL incomplete"
    if private_context and not spec.private_ok:
        return False, "private context not allowed"
    if not _has_budget(spec):
        return False, "daily budget used or cooling down"
    if not _breakers[spec.name].allow():
        return False, "circuit open"
    return True, ""


def invoke(messages: list, *, tools: list | None = None, private_context: bool = True, free_only: bool = False,
           on_provider: Callable[[str], None] | None = None):
    """Invoke the first eligible provider; fall through on errors and 429s.

    free_only=True skips paid providers. Use it for work the user did not ask for.
    """
    errors = []
    for name in _order():
        spec = PROVIDERS[name]
        ok, why = eligible(spec, private_context)
        if ok and free_only and not spec.free:
            ok, why = False, "paid provider"
        if not ok:
            errors.append(f"{name}: {why}")
            continue
        _record_call(name)
        try:
            result = _breakers[name].call(lambda: _client(spec, bool(tools), tools).invoke(messages))
        except CircuitOpenError:
            errors.append(f"{name}: circuit open")
            continue
        except Exception as e:  # noqa: BLE001 - provider error -> next provider
            limited, retry = _is_rate_limit(e)
            if limited:
                _record_rate_limit(name, retry)
            logger.warning("LLM provider %s failed: %s", name, type(e).__name__)
            errors.append(f"{name}: {type(e).__name__}")
            continue
        if not getattr(result, "tool_calls", None) and not str(result.content or "").strip():
            logger.warning("LLM provider %s returned an empty answer", name)
            errors.append(f"{name}: empty answer")
            continue
        if on_provider:
            on_provider(name)
        return result
    raise NoProviderAvailable("; ".join(errors) or "no LLM provider configured")


def status() -> dict:
    out = {}
    with _lock:
        for name in _order():
            spec = PROVIDERS[name]
            u = _usage_for(name)
            out[name] = {
                "configured": bool(os.getenv(spec.key_env)) and bool(_model(spec)),
                "free": spec.free,
                "private_ok": spec.private_ok,
                "breaker": _breakers[name].state,
                "requests_today": u["count"],
                "daily_budget": _daily_budget(spec),
                "cooling_down": time.time() < u["cooldown_until"],
            }
    return out
