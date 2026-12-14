# MarketValve 2.0 roadmap

Priorities come from `AUDIT.md`. Each item must meet the definition of done in `CONTRIBUTING.md` before it is ticked.

## Decisions needed from the owner (blocking)

| # | Decision | Why it matters | Options |
|---|---|---|---|
| D1 | **Market-data licensing** | The NSE and Yahoo terms forbid automated collection and redistribution, and NSE already blocks the app (403). | (a) Keep as a personal, non-commercial project, document the risk, and set `MV_ENABLE_NSE_WEBSITE=0`. (b) Have users connect their own broker API for quotes and portfolio. (c) Licensed vendor feed (paid). |
| D2 | **LLM cost** | Sarvam has no ongoing free tier. Groq free allows about 100 requests a day. | (a) Groq first, with strict per-user quotas. (b) Keep Sarvam and accept the spend. (c) Add an Ollama option for self-hosting. |
| D3 | **Backend host** | Free Docker Spaces now need PRO for new Spaces. | Check that the current Space survives a redeploy, or choose an alternative (see `INFRASTRUCTURE.md`). |
| D4 | **Signal wording vs SEBI FAQ 8** | Directional labels next to recent prices sit close to "advice". | Use neutral descriptions, remove direction, or register as an RA. |
| D5 | **Deploys** | Firestore rules, `MV_AUTH_MODE=required`, merge of this branch. | Your approval. |

## R1 — Foundations (next)

- [ ] Choose one package manager. Delete the other two lockfiles. Upgrade `react-day-picker` to v9 (fixes the `npm ci` ERESOLVE failure).
- [ ] Fix the 31 TypeScript errors, then turn off `ignoreBuildErrors`.
- [ ] Route the `opportunity_radar` NSE fetchers through `marketdata.providers.nse` (shared session, breaker, cache).
- [ ] CI with GitHub Actions: pytest, `tsc`, `next build`, `pip-audit`, `npm audit`.
- [ ] Frontend freshness badge component (live / delayed / end of day / stale) on the dashboard, watchlist, portfolio and chart.
- [ ] A Firebase test user plus Playwright smoke tests for the main flows (needs a test account; see D5).

## R2 — AI Copilot 2.0

- [ ] Deterministic fast path for price, NAV and index questions (no LLM call).
- [ ] Periodic news index refresh with time-aware retrieval. Move the radar sentiment step onto the router.
- [ ] Make the chart page's AI analysis user-triggered, not automatic.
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
