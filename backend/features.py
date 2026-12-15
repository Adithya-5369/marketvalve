"""Feature flags: private/experimental vs public deployment.

MV_DEPLOYMENT_MODE selects the defaults:
  private (default) - owner's experimental use. Every feature on, including
                      directional signals, AI suggestions, signal evidence and
                      data sources whose terms only allow personal use.
  public            - anything potentially regulated (SEBI RA framework) or
                      not licensed for redistribution is OFF by default.

Any flag can be overridden with MV_FEATURE_<NAME>=1|0. Reassess the
regulatory position (docs/COMPLIANCE.md) before enabling a public override.
"""

from __future__ import annotations

import os

FLAGS: dict[str, dict] = {
    "directional_signals": {
        "private": True, "public": False,
        "desc": "Bullish/bearish labels on scanner, radar and chart signals.",
    },
    "signal_evidence": {
        "private": True, "public": False,
        "desc": "Historical event-study statistics and confidence for signals.",
    },
    "ai_suggestions": {
        "private": True, "public": False,
        "desc": "AI may give an experimental directional view with evidence and confidence.",
    },
    "opportunity_radar": {
        "private": True, "public": False,
        "desc": "Deals, insider trades and news-sentiment signals (NSE website data).",
    },
    "restricted_data_sources": {
        "private": True, "public": False,
        "desc": "Providers whose terms allow personal use only (NSE website, Yahoo Finance).",
    },
}

DISCLAIMER_SHORT = (
    "AI-generated insights and market predictions are experimental and intended for informational and "
    "educational purposes only. MarketValve is not SEBI registered. Verify information independently before "
    "making investment decisions."
)

DISCLAIMER_FULL = (
    "MarketValve is an experimental financial analytics and research platform intended for informational, "
    "educational and research purposes. MarketValve is not a SEBI-registered Investment Adviser or Research "
    "Analyst. AI-generated insights, predictions, technical indicators, signals and suggestions are experimental "
    "and should not be relied upon as professional investment advice. Market data may be delayed, incomplete or "
    "inaccurate. Predictions are inherently uncertain, and past performance does not guarantee future results. "
    "Investments in securities markets are subject to market risks. Users should independently verify "
    "information, conduct their own research and consult a qualified SEBI-registered financial professional "
    "before making investment decisions."
)


def deployment_mode() -> str:
    m = os.getenv("MV_DEPLOYMENT_MODE", "private").strip().lower()
    return m if m in ("private", "public") else "private"


def enabled(name: str) -> bool:
    spec = FLAGS[name]
    override = os.getenv(f"MV_FEATURE_{name.upper()}")
    if override is not None and override.strip() != "":
        return override.strip().lower() in ("1", "true", "yes", "on")
    return bool(spec[deployment_mode()])


def snapshot() -> dict:
    return {
        "mode": deployment_mode(),
        "flags": {name: enabled(name) for name in FLAGS},
        "disclaimer_short": DISCLAIMER_SHORT,
        "disclaimer_full": DISCLAIMER_FULL,
    }
