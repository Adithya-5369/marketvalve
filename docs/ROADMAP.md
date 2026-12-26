# MarketValve 2.0 roadmap

Priorities come from `AUDIT.md`. Each item must meet the definition of done in `CONTRIBUTING.md` before it is ticked.

## Owner decisions (resolved 2026-12-14)

| # | Decision | Resolution | Where implemented |
|---|---|---|---|
| D1 | Market-data licensing | Keep restricted integrations for private use; disable them for public use. No bypassing, no paid feeds. Research free alternatives. | `restricted_data_sources` flag; `DATA_SOURCES.md` |
| D2 | LLM cost | Zero spend. Free providers first, Sarvam optional and last. Deterministic answers, caching, quota-aware fallback. | `llm_router`, `fast_path`; `AI_ARCHITECTURE.md` |
| D3 | Backend host | Keep the current HF Space. No migration or redeploy without approval. Free alternatives documented. | `INFRASTRUCTURE.md` |
| D4 | SEBI / signals | No registration. Keep predictions and signals for private experimental use behind flags, with methodology, evidence, uncertainty and disclaimers. Reassess before public or monetised use. | `features.py`, `analytics/signals.py`; `COMPLIANCE.md` |
| D5 | Deploys and pushes | Ask before any production deploy or push. | Work happens on short-lived branches |

Changed on 2026-12-25:
- **D1 and D4:** NSE, Yahoo Finance and all experimental features are on for the live site. See `DATA_SOURCES.md` and `COMPLIANCE.md`.
- **D2:** Sarvam is asked first, within its prepaid credit. Free providers are the fallback.

Still needs your approval: each push, deploying the frontend and backend, deploying `firestore.rules`, and setting `MV_AUTH_MODE` / `MV_DEPLOYMENT_MODE` on the Space.

## R1 — Foundations (next)

- [x] One package manager (npm). Unused packages removed, so plain `npm ci` works.
- [x] No TypeScript errors, and the build fails on new ones.
- [x] Route the `opportunity_radar` NSE fetchers through `marketdata.providers.nse` (shared session, breaker, cache).
- [ ] CI with GitHub Actions: pytest, `tsc`, `next build`, `pip-audit`, `npm audit`.
- [x] Frontend freshness badge (live / delayed / end of day / stale) on every price screen.
- [ ] Playwright smoke tests for the main flows. The Firebase emulators provide the test user.

## R2 — AI Copilot 2.0

- [x] Deterministic fast path for price, NAV and index questions (no LLM call).
- [x] Quota-aware LLM router (Sarvam, then Groq, Cloudflare, OpenRouter, Gemini).
- [x] Move the radar sentiment step onto the router.
- [x] Periodic news index refresh.
- [ ] Time-aware news retrieval.
- [x] Automatic AI summary under the chart, cached per stock.
- [x] Signed-in chat (`/chat` requires a verified token unless `MV_AUTH_MODE=off`).
- [ ] Streaming (SSE), stop and regenerate.
- [ ] Multiple conversations with search (Firestore `users/{uid}/conversations/{id}`).
- [ ] Evaluation harness (`docs/AI_EVALUATION.md`) of about 50 Indian-market questions. Measure numeric correctness, tool choice, citation validity, latency and tokens.

## R3 — Research platform (ordered by value and feasibility)

1. **Stock detail workspace.** Done: chart, indicators, incomplete-candle note, signals with evidence, key figures, news, "Why did it move?" with filings, deals and coming dates. Left: older filings on the same page.
2. **Portfolio intelligence.** Done: broker file import, concentration, sectors, drawdown and comparison with the Nifty 50 for today's quantities. Left: transaction ledger and XIRR, which need purchase dates.
3. **Mutual fund research.** Fund compare, rolling returns, SIP calculator (clearly hypothetical), direct vs regular.
4. **Screener.** Technical filters on the cached daily-bar universe. Fundamental filters wait for a licensed fundamentals source.
5. **Quant lab.** Walk-forward backtests with costs and slippage. Education framing.
6. **Paper trading.** Virtual ledger kept fully separate from real holdings.

## R4 — UX and design system

- [x] New layout and design tokens for light and dark, with checked contrast and an accessible chart palette.
- [x] Dense tables, command palette (Ctrl K), phone layouts.
- [x] My Day: a one-minute brief for owned and followed stocks.
- [ ] Alerts when the app is closed, through Telegram. Written but not published, by the owner's choice.
- [ ] Briefs in Hindi and Telugu, with audio.
- [ ] More shortcuts.

## Product strategy notes

These notes come from general knowledge of competing products. They were **not** independently re-verified in this session, so treat them as hypotheses.

Indian retail research tools today:
- **Screener.in and Tickertape** are strong on fundamentals and screening.
- **Trendlyne** is strong on technicals and alerts.
- **TradingView** leads on charting.

**Gap MarketValve can fill sustainably:** *source-verifiable, portfolio-aware explanations*. That means answers where every number links to its source and timestamp, explained in the context of the user's own holdings, and possibly in Indian languages (Sarvam's strength). This combination is rare among incumbents and needs little data beyond what users bring themselves, which also eases the licensing problem.
