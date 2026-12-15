"""Deterministic answers for simple lookups: no LLM call, no quota spent.

Handles questions like "price of reliance", "TCS share price", "nifty level",
"nav of parag parikh flexi cap". Anything ambiguous returns None and goes to
the LLM agent.
"""

from __future__ import annotations

import re
from typing import Optional

from marketdata import service
from tools.mutual_funds import mutual_fund_lookup
from tools.price_fetch import INDEX_ALIASES, price_fetch

_PRICE_OF = re.compile(
    r"^(?:what(?:'s| is)\s+)?(?:the\s+)?(?:current\s+|latest\s+|live\s+|today'?s\s+)?"
    r"(?:share\s+|stock\s+)?(?:price|quote|ltp|cmp)\s+(?:of|for)\s+(?P<sym>[a-z0-9&\-. ]{1,30})$")
_SYM_PRICE = re.compile(r"^(?P<sym>[a-z0-9&\-.]{1,20}(?: [a-z0-9&\-.]{1,15})?)\s+(?:share\s+|stock\s+)?"
                        r"(?:price|quote|ltp|cmp)(?:\s+today|\s+now)?$")
_INDEX = re.compile(r"^(?:how(?:'s| is)\s+|what(?:'s| is)\s+)?(?:the\s+)?"
                    r"(?P<idx>nifty(?: ?50)?|bank ?nifty|nifty ?bank|nifty ?it|nifty ?next ?50|fin ?nifty)"
                    r"(?:\s+(?:level|today|now|price|index))?(?: doing)?(?: today)?$")
_NAV = re.compile(r"^(?:what(?:'s| is)\s+)?(?:the\s+)?(?:current\s+|latest\s+)?nav\s+(?:of|for)\s+(?P<fund>.{3,80})$")

_FOOTER_QUOTE = "Sources: exchange quote as labelled above (source, as-of time and freshness shown)."


def _clean(msg: str) -> str:
    return re.sub(r"\s+", " ", msg.lower().strip().rstrip("?.! "))


def try_answer(message: str) -> Optional[dict]:
    text = _clean(message)
    if len(text) > 100:
        return None

    m = _INDEX.match(text)
    if m:
        key = m.group("idx").upper().replace(" ", "")
        if key == "NIFTY":
            key = "NIFTY50"
        if key in INDEX_ALIASES or key == "NIFTY50":
            out = price_fetch.invoke({"ticker": key})
            if out and "unavailable" not in out.lower() and "not a valid" not in out.lower():
                return _result(out, _FOOTER_QUOTE, "price_fetch")

    m = _NAV.match(text)
    if m:
        out = mutual_fund_lookup.invoke({"query": m.group("fund")})
        if out and not out.startswith("No mutual fund"):
            return _result(out, "Sources: AMFI NAVs via mfapi.in.", "mutual_fund_lookup")

    m = _PRICE_OF.match(text) or _SYM_PRICE.match(text)
    if m:
        candidate = m.group("sym").replace(" ", "").upper()
        try:
            service.normalize_symbol(candidate)
        except service.InvalidSymbol:
            return None
        out = price_fetch.invoke({"ticker": candidate})
        if out.startswith("Company:"):
            return _result(out, _FOOTER_QUOTE, "price_fetch")
    return None


def _result(body: str, sources_line: str, tool: str) -> dict:
    return {
        "response": f"{body}\n\n{sources_line}",
        "sources": [sources_line.removeprefix("Sources: ").rstrip(".")],
        "reasoning_steps": [f"Step 1: Direct data lookup ({tool}); no AI model used"],
        "tools_used": 1,
        "model_providers": [],
        "deterministic": True,
    }
