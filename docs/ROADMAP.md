# MarketValve 2.0 roadmap

Priorities come from `AUDIT.md`. Each item must meet the definition of done in `CONTRIBUTING.md` before it is ticked.

## Owner decisions (resolved 2026-12-14)

| # | Decision | Resolution | Where implemented |
|---|---|---|---|
| D1 | Market-data licensing | Keep restricted integrations for private use; disable them for public use. No bypassing, no paid feeds. Research free alternatives. | `restricted_data_sources` flag; `DATA_SOURCES.md` |
| D2 | LLM cost | Zero spend. Free providers first, Sarvam optional and last. Deterministic answers, caching, quota-aware fallback. | `llm_router`, `fast_path`; `AI_ARCHITECTURE.md` |
| D3 | Backend host | Keep the current HF Space. No migration or redeploy without approval. Free alternatives documented. | `INFRASTRUCTURE.md` |
| D4 | SEBI / signals | No registration. Keep predictions and signals for private experimental use behind flags, with methodology, evidence, uncertainty and disclaimers. Reassess before public or monetised use. | `features.py`, `analytics/signals.py`; `COMPLIANCE.md` |
| D5 | Deploys and pushes | Ask before any production deploy or push. | Branch `mv2/phase0-foundation` is local only |

Still needs your approval: pushing this branch, deploying `firestore.rules`, and setting `MV_AUTH_MODE` / `MV_DEPLOYMENT_MODE` on the Space.

## R1 — Foundations (next)

- [ ] Choose one package manager. Delete the other two lockfiles. Upgrade `react-day-picker` to v9 (fixes the `npm ci` ERESOLVE failure).
- [ ] Fix the 31 TypeScript errors, then turn off `ignoreBuildErrors`.
- [ ] Route the `opportunity_radar` NSE fetchers through `marketdata.providers.nse` (shared session, breaker, cache).
- [ ] CI with GitHub Actions: pytest, `tsc`, `next build`, `pip-audit`, `npm audit`.
- [ ] Frontend freshness badge component (live / delayed / end of day / stale) on the dashboard, watchlist, portfolio and chart.
- [ ] A Firebase test user plus Playwright smoke tests for the main flows (needs a test account; see D5).

## R2 — AI Copilot 2.0

- [x] Deterministic fast path for price, NAV and index questions (no LLM call).
- [x] Free-first, quota-aware LLM router (Groq, Cloudflare, OpenRouter, Gemini, Sarvam).
- [x] Move the radar sentiment step onto the router.
- [ ] Periodic news index refresh with time-aware retrieval.
- [x] Make the chart page's AI analysis user-triggered, not automatic.
- [x] Signed-in chat (`/chat` requires a verified token unless `MV_AUTH_MODE=off`).
- [ ] Streaming (SSE), stop and regenerate.
- [ ] Multiple conversations with search (Firestore `users/{uid}/conversations/{id}`).
- [ ] Evaluation harness (`docs/AI_EVALUATION.md`) of about 50 Indian-market questions. Measure numeric correctness, tool choice, citation validity, latency and tokens.

## R3 — Research platform (ordered by value and feasibility)

1. **Stock detail workspace.** Chart, indicators with confirmed and incomplete candles, corporate filings and news timeline. All of these can use existing data.
2. **Portfolio intelligence.** Transaction ledger, XIRR (deterministic and tested), allocation, concentration, drawdown, and benchmark comparison against Nifty 50.
3. **Mutual fund research.** Fund compare, rolling returns, SIP calculator (clearly hypothetical), direct vs regular.
4. **Screener.** Technical filters on the cached daily-bar universe. Fundamental filters wait for a licensed fundamentals source.
5. **Quant lab.** Walk-forward backtests with costs and slippage. Education framing.
6. **Paper trading.** Virtual ledger kept fully separate from real holdings.

## R4 — UX and design system

- Run an `impeccable` / design-critique pass on the real UI once a test account exists.
- Design tokens: colour, type, spacing, gain/loss colours, and an accessible chart palette.
- Dense tables, command palette, and keyboard shortcuts.

## Product strategy notes

These notes come from general knowledge of competing products. They were **not** independently re-verified in this session, so treat them as hypotheses.

Indian retail research tools today:
- **Screener.in and Tickertape** are strong on fundamentals and screening.
- **Trendlyne** is strong on technicals and alerts.
- **TradingView** leads on charting.

**Gap MarketValve can fill sustainably:** *source-verifiable, portfolio-aware explanations*. That means answers where every number links to its source and timestamp, explained in the context of the user's own holdings, and possibly in Indian languages (Sarvam's strength). This combination is rare among incumbents and needs little data beyond what users bring themselves, which also eases the licensing problem.
