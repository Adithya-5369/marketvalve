"""Company names, and whether a headline is about a company.

Headlines rarely use the NSE symbol: Infosys is INFY, State Bank of India is
"SBI". Matching is case-sensitive and on whole words, so ITC does not match
"Switch" and IDEA does not match "a good idea".
"""

from __future__ import annotations

import re

from .universe import NIFTY50

_NIFTY_NAMES = dict(NIFTY50)
# Full names seen in exchange filings and searches since the process started.
_names: dict[str, str] = {}
_MAX_NAMES = 10_000

# How the press writes companies whose name or symbol is not enough. The
# lookaheads keep out other listed companies of the same group.
_PRESS_NAMES = {
    "RELIANCE": [r"Reliance(?!\s+(?:Power|Infra|Infrastructure|Home|Capital|Communications|Naval|Chemotex))", "RIL"],
    "SBIN": [r"SBI(?!\s+(?:Life|Cards?|Funds?|Mutual|Securities|Caps?|General))"],
    "LT": ["L&T(?!\\s+(?:Finance|Tech|Technology))", "Larsen"],
    "HINDUNILVR": ["HUL"],
    "BHARTIARTL": ["Airtel"],
    "MARUTI": ["Maruti"],
    "KOTAKBANK": ["Kotak Mahindra Bank"],
    "DRREDDY": [r"Dr\.? Reddy"],
    "TMPV": ["Tata Motors"],
    "ULTRACEMCO": ["UltraTech"],
    "HCLTECH": ["HCLTech"],
    "ETERNAL": ["Zomato"],
    "SUNPHARMA": ["Sun Pharmaceutical"],
    "BAJAJFINSV": ["Bajaj Finserv"],
}
_SUFFIX = re.compile(r"[\s,]*(?:\(India\)|\b(?:Limited|Ltd\.?|Company|Co\.?))\s*$", re.IGNORECASE)


def remember(symbol: str, name: str | None) -> None:
    if symbol and name and len(_names) < _MAX_NAMES:
        _names[symbol] = name.strip()


def name_of(symbol: str) -> str | None:
    """Company name without a network call, or None when it is not known yet."""
    return _NIFTY_NAMES.get(symbol) or _names.get(symbol)


def _core_name(name: str) -> str:
    while True:
        shorter = _SUFFIX.sub("", name).strip()
        if shorter == name:
            return name
        name = shorter


def names_company(text: str, symbol: str, name: str | None = None) -> bool:
    """True when the text names the company by symbol, name or press name."""
    patterns = list(_PRESS_NAMES.get(symbol, []))
    if len(symbol) >= 3:
        patterns.append(re.escape(symbol))
    for known in {name, _NIFTY_NAMES.get(symbol), _names.get(symbol)}:
        core = _core_name(known.strip()) if known else ""
        if len(core) >= 3:
            patterns.append(re.escape(core))
    return any(re.search(rf"(?<![\w&]){p}(?![\w&])", text) for p in patterns)
