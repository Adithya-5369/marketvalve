"""Provider-independent LLM routing with fallback.

Every provider here exposes an OpenAI-compatible chat endpoint, so one client
class (langchain ChatOpenAI) covers all of them. Providers are tried in the
order given by MV_LLM_ORDER; a provider is skipped when its key is missing,
its circuit breaker is open, or the request carries private context
(portfolio / chat history) and the provider's free tier may train on inputs.

Free-tier facts used here are documented (with sources) in
docs/AI_ARCHITECTURE.md. Re-verify before relying on them.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Callable

from marketdata.resilience import CircuitBreaker, CircuitOpenError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    base_url: str
    key_env: str
    model_env: str
    default_model: str
    # False when the provider's free tier may use prompts for training or
    # human review (e.g. Gemini "Unpaid Services"). Private user context is
    # never sent to such providers.
    private_ok: bool
    supports_tools: bool = True


PROVIDERS: dict[str, ProviderSpec] = {
    "sarvam": ProviderSpec("sarvam", os.getenv("SARVAM_BASE_URL", "https://api.sarvam.ai/v1"),
                           "SARVAM_API_KEY", "SARVAM_MODEL", "sarvam-105b", private_ok=True),
    "groq": ProviderSpec("groq", "https://api.groq.com/openai/v1",
                         "GROQ_API_KEY", "GROQ_MODEL", "openai/gpt-oss-120b", private_ok=True),
    "openrouter": ProviderSpec("openrouter", "https://openrouter.ai/api/v1",
                               "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "", private_ok=False),
    "gemini": ProviderSpec("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/",
                           "GOOGLE_API_KEY", "GEMINI_MODEL", "", private_ok=False),
}

_breakers = {name: CircuitBreaker(f"llm:{name}", failure_threshold=3, reset_after=120) for name in PROVIDERS}
_clients: dict[tuple[str, bool], Any] = {}


class NoProviderAvailable(RuntimeError):
    pass


def _order() -> list[str]:
    raw = os.getenv("MV_LLM_ORDER", "sarvam,groq")
    return [p.strip() for p in raw.split(",") if p.strip() in PROVIDERS]


def _client(spec: ProviderSpec, with_tools: bool, tools: list | None):
    key = (spec.name, with_tools)
    if key in _clients:
        return _clients[key]
    from langchain_openai import ChatOpenAI

    model = os.getenv(spec.model_env, spec.default_model)
    if not model:
        raise NoProviderAvailable(f"{spec.name}: no model configured ({spec.model_env})")
    llm = ChatOpenAI(model=model, api_key=os.getenv(spec.key_env), base_url=spec.base_url,
                     temperature=0.1, timeout=60, max_retries=0)
    client = llm.bind_tools(tools) if (with_tools and tools) else llm
    _clients[key] = client
    return client


def available_providers(private_context: bool) -> list[ProviderSpec]:
    out = []
    for name in _order():
        spec = PROVIDERS[name]
        if not os.getenv(spec.key_env):
            continue
        if private_context and not spec.private_ok:
            continue
        out.append(spec)
    return out


def invoke(messages: list, *, tools: list | None = None, private_context: bool = True,
           on_provider: Callable[[str], None] | None = None):
    """Invoke the first healthy provider; fall through on errors."""
    errors = []
    for spec in available_providers(private_context):
        if tools and not spec.supports_tools:
            continue
        breaker = _breakers[spec.name]
        try:
            result = breaker.call(lambda: _client(spec, bool(tools), tools).invoke(messages))
        except CircuitOpenError:
            errors.append(f"{spec.name}: circuit open")
            continue
        except Exception as e:  # noqa: BLE001 - provider error -> next provider
            logger.warning("LLM provider %s failed: %s", spec.name, type(e).__name__)
            errors.append(f"{spec.name}: {type(e).__name__}")
            continue
        if on_provider:
            on_provider(spec.name)
        return result
    raise NoProviderAvailable("; ".join(errors) or "no LLM provider configured")


def status() -> dict:
    return {name: {"configured": bool(os.getenv(PROVIDERS[name].key_env)),
                   "breaker": _breakers[name].state,
                   "private_ok": PROVIDERS[name].private_ok}
            for name in _order()}
