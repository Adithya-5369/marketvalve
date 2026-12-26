# MarketValve audit — Phase 0

Audit date: 2026-12-14. Baseline: commit `8438fca` (main).
Method: full reading of backend and the frontend data, auth and chat paths. The backend was run locally and live providers were called a few times. The frontend was type-checked and built. Status: **Fixed** means fixed in version 2.0. Each fixed item has a test unless noted.

## Baseline measurements

| Check | Baseline result |
|---|---|
| Backend automated tests | None existed |
| Frontend type check | 31 errors, hidden by `typescript.ignoreBuildErrors: true` |
| `npm ci` | Fails with ERESOLVE: `react-day-picker@8` needs `date-fns` ^2 or ^3, but the project uses 4. The repo has three lockfiles (npm, pnpm, yarn). |
| `next build` | Passes, but only because type errors are ignored |
| NSE `quote-equity` (original request pattern) | HTTP 403 |
| NSE `equity-stockIndices` | HTTP 404, so the dashboard top-movers list was empty |
| NSE `allIndices`, `marketStatus` | HTTP 200 |

## P0 — financial accuracy, data integrity, security, legal

| # | Finding | Root cause / files | Impact | Status |
|---|---|---|---|---|
| P0-1 | **Made-up fund data.** The AI tool `get_top_mutual_funds` returned hard-coded "top funds" with invented 1Y returns, labelled "MarketValve Verified Metrics". | `backend/tools/mutual_funds.py` | Users saw invented numbers as fact. | **Fixed.** Replaced by `mutual_fund_lookup`, which computes returns from AMFI NAV history. |
| P0-2 | **Made-up analysis on failure.** When the LLM failed, the agent returned a canned "analysis" ("The data shows a mix of technical signals…"). | `backend/agents/market_agent.py` | Invented analysis. | **Fixed.** It now gives an explicit "AI unavailable" message (tested). |
| P0-3 | **Made-up buy prices.** The MF migration overwrote users' average buy price with invented values for three scheme codes. | `frontend/components/pages/ai-chat-page.tsx` | Wrong P&L in AI context. | **Fixed** |
| P0-4 | **Wrong MF returns.** Returns were computed by row count (252 rows = 1Y), not by date. The 3Y CAGR assumed exactly 756 rows. | `backend/tools/mutual_funds.py` | Wrong trailing returns. | **Fixed.** Now date-based, CAGR uses actual days, gaps are shown as unavailable (tested). |
| P0-5 | **Phantom candles.** The chart appended a candle dated *today* from the wall clock, even on weekends and holidays. This created duplicate sessions and a 0% change. | `backend/main.py` `/chart` | Wrong candles, change and indicators. | **Fixed.** The candle date now comes from the quote's own session (regression test). |
| P0-6 | **Mixed price bases.** Yahoo history was dividend-adjusted (`auto_adjust=True` default) but was mixed with unadjusted NSE live prices. | `/chart`, `chart_pattern.py` | Price jumps and wrong levels around dividends. | **Fixed.** Uses `auto_adjust=False` (split-adjusted only), and the basis is labelled. |
| P0-7 | **Wrong volume date.** Volume came from `securityWiseDP.quantityTraded`, the delivery report of a *previous* session, but was shown as today's. | `main.py`, `price_fetch.py` | Wrong volume. | **Fixed.** Volume now carries its `volume_as_of` date and is only merged into a candle of the same date. |
| P0-8 | **Delayed data shown as real-time.** Data was labelled "Real-time" or "live" whatever its age or source. Yahoo fallback data was not marked as delayed. | multiple | Delayed data presented as real-time. | **Fixed.** Every quote has `freshness` (`live`, `delayed`, `end_of_day`, `stale`, `unavailable`), `source` and timestamps. |
| P0-9 | **No backend auth.** `/chat` (LLM spend) and other endpoints had no authentication and no rate limit. | `backend/main.py` | Anyone could drain LLM credit. | **Fixed in code.** Firebase ID-token verification plus per-uid/IP limits. **Needs deploy:** set `MV_AUTH_MODE=required`. |
| P0-10 | **No Firestore rules in repo.** Production rules are unknown. | — | Possible cross-user read/write. | **Rules written** (`firestore.rules`). **Needs your deploy and a check of the current console rules.** |
| P0-11 | **Prompt asked for trading calls.** The agent prompt told the model to give "Buy, Sell, Hold" calls and to "present all information as if you directly know it" (no provenance). | `market_agent.py` | Exposure under the SEBI RA regulations; hidden sources. | **Fixed.** Prompt is educational and cites sources with as-of times. See `COMPLIANCE.md`. |
| P0-12 | **Prompt injection.** News and tool text went to the LLM unfenced. | `market_agent.py` | Prompt-injection path. | **Fixed.** Tool output is fenced as untrusted data, and the fence cannot be closed from inside. |
| P0-13 | **Data sources not licensed for this use.** NSE website JSON, Yahoo (yfinance) and AMFI terms all forbid automated collection or redistribution, or restrict use to personal and non-commercial. The NSE adapter uses browser TLS impersonation. | `providers/nse.py`, `providers/yahoo.py` | Legal risk; NSE is already blocking (403). | **Needs your decision.** See `DATA_SOURCES.md`. NSE can be switched off with `MV_ENABLE_NSE_WEBSITE=0`. No new evasion was added. |
| P0-14 | **Mock data on live routes.** Seven unlinked routes rendered hard-coded sample financial data (budget, forecast, goals, sectors, transactions, crypto, ETFs). | `frontend/app/*` | Mock data served in production. | **Fixed.** Routes return 404; components kept. |

## P1 — broken functionality and reliability

| # | Finding | Status |
|---|---|---|
| P1-1 | `/stocks` (dashboard top movers) is always empty because NSE returns 404. | **Fixed.** Falls back to one batched Yahoo request for the Nifty 50 list (labelled delayed; list is dated). |
| P1-2 | All endpoints were `async def` but call blocking libraries, so the event loop blocked and requests were served one at a time. | **Fixed.** Endpoints are now sync and run in the worker pool. |
| P1-3 | Every NSE call created a new session plus a homepage hit (2× upstream load). The radar does this for 5 fetchers per request (about 15 NSE requests per page view). | **Partly fixed.** Quotes use one shared, throttled session and `/radar` is cached for 5 min. The radar fetchers still use their own sessions (ROADMAP R1). |
| P1-4 | `/scan` made up to 200 sequential yfinance calls per request with no caching. On fallback it labelled Nifty 50 results as "NIFTY 200". | **Fixed.** 15-min shared cache, 4-way bounded concurrency, honest scope label. |
| P1-5 | Scanner "Breakout" fired when price was within 1% of the 20-day high, and the 20-day high included today's bar. | **Fixed.** Now requires a close above the *prior* 20-day high; volume is compared with the prior 20 sessions. |
| P1-6 | Chat history lived only in localStorage and was wiped on logout. With session persistence, closing a tab logged the user out. | **Fixed.** Firestore persistence and standard local auth persistence. |
| P1-7 | News FAISS index is built once at startup and never refreshed. A long-running server serves old news, and the "No articles … today" note misleads. | **Fixed.** Rebuilt about every 30 minutes while in use; the note no longer says "today". |
| P1-8 | `npm ci` fails on a peer-dependency conflict, and there are three competing lockfiles. | Open (R1). Pick one package manager and upgrade `react-day-picker` to v9. |
| P1-9 | A synthesis step always made a second LLM call and threw away the model's actual answer. | **Fixed.** Second call only when the step budget is exhausted. |
| P1-10 | Sarvam endpoint `/v1` is "legacy"; `sarvam-30b` and `sarvam-m` are deprecated. | Base URL is now configurable (`SARVAM_BASE_URL`); `/v2` migration is not yet tested. |
| P1-11 | The radar's sentiment step makes its own Sarvam LLM call per batch of headlines, outside the router. | **Fixed.** Uses `llm_router` with `private_context=False` (free providers first). |
| P1-12 | Chart page sends `/chat` automatically on every chart load (LLM cost on every view). | **Fixed.** Runs only when the user clicks "Explain with AI". |

## P2 — scalability, performance, maintainability

- **Polling per user.** Dashboard polls `/indices` every 10 s per user. The backend cache now makes this one upstream call per 15 s, but every user still generates backend requests. Next step: a shared snapshot endpoint with `Cache-Control` so a CDN can absorb it (R3).
- **Repeated Firestore loads.** Each page loads portfolio documents again. Firestore Spark allows 50K reads a day, which runs out at roughly 800 DAU (see `INFRASTRUCTURE.md`). Next step: a client cache layer.
- **Code smells.** `typescript.ignoreBuildErrors` and `eslint.ignoreDuringBuilds` are on. The package is named `my-v0-project`. There are duplicate `use-toast`/`use-mobile` hooks in `components/ui` and `hooks`. Committed runtime caches (`radar_cache.json`, `sentiment_cache.json`) are written at runtime.
- **In-process state.** Caches and rate limits live in process memory. That is correct for one instance; several instances need a shared store (see `INFRASTRUCTURE.md`).

## P3 — UX and product opportunities

See `ROADMAP.md`. The UI review with Playwright is **blocked**: every route sits behind Firebase sign-in and no test account is available.
