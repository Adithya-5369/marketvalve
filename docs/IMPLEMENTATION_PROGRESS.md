# Implementation progress

Resume work from here. Update this file after each work session.

## Session 1 — 2026-12-14 (branch `mv2/phase0-foundation`)

### Done

| Commit | Change | Verified by |
|---|---|---|
| 76f8272 | Unified market-data layer: contracts, freshness, cache/single-flight, breakers, candle-merge fix, Nifty 50 fallback | `tests/test_marketdata.py`; live smoke run |
| cb37e11 | Removed made-up MF data and made-up AI fallback; date-based MF returns; LLM router; causal backtests; indicator reference tests | `tests/test_mutual_funds.py`, `tests/test_indicators.py` |
| 40ccb39 | Firebase token verification, rate limits, sync endpoints, cached scan/radar, input validation | `tests/test_auth.py`, `tests/test_api.py` |
| 28d52f0 | Security-review fixes: X-Forwarded-For trust, bounded limiter, portfolio prompt cap | `tests/test_auth.py` |
| 3b41b1d | Frontend: Firestore chat persistence, local auth persistence, `apiFetch` with ID token, removed made-up MF buy prices | `tsc` (no new errors), `next build` |
| 933d7d6 | `firestore.rules`; mock-data routes return 404 | `next build` |

### Test status

- Backend: 56 tests passing (`cd backend && venv/Scripts/python -m pytest -p no:anyio`).
- Frontend: 31 pre-existing TypeScript errors, none new. `next build` passes.
- Live smoke run on 2026-12-14 (market closed):
  - `/market-status`, `/indices` and `/quote` (Yahoo fallback) return correct data with labels.
  - `/stocks` works through the fallback.
  - `/scan` works and labels its scope honestly.
  - `/mf/nav/122639` returns sensible date-based returns.

### Not verified

- Frontend in a real browser: every route needs Firebase sign-in and no test account exists.
- `/chat` end to end: skipped to avoid spending Sarvam credit.
- Firestore rules: not deployed, and not tested with the emulator.

## Session 2 — 2026-12-14/15 (same branch, pushed later)

Owner decisions D1–D5 were resolved (see `ROADMAP.md`).

### Done

| Commit | Change | Verified by |
|---|---|---|
| 78ea5a8 | Feature flags (`features.py`, private/public). Evidence-based signals (`analytics/signals.py`). Chart tool uses the evidence instead of win-rate backtests. Restricted providers obey `restricted_data_sources`. | `tests/test_signals.py`, `tests/test_indicators.py` |
| 4d44ced | Free-first, quota-aware LLM router; `fast_path`; response cache; flag-driven prompt scope; disclaimer on every answer; `/chat` requires sign-in; `/features`, `/signals/{ticker}`; scan and radar honour flags | `tests/test_llm_router.py`, `tests/test_api.py` |
| c82bd61 | Radar headline sentiment goes through the router (was a direct, paid Sarvam call) | full backend suite |
| 19ef887 | Frontend: `useFeatures`, `RiskDisclaimer` on chat, widget, scanner, radar, market signals, chart AI and settings; scanner evidence, provisional badge, direction hidden when the flag is off; chart AI on request; chat needs sign-in | `tsc` (31, none new), `next build` |
| 566f7d8 | Firestore rules emulator tests (7 cases) | `npm --prefix tests/firestore test` with JDK 25: 7/7 pass |

### Test status

- Backend: 78 tests passing.
- Frontend: 31 pre-existing TypeScript errors, none new. `next build` passes.
- Firestore rules: 7/7 on the local emulator. The emulator needs **JDK 25+** (firebase-tools 15). The machine's default Java is 1.8; a portable Temurin JDK 25 was used from the session scratchpad. Install JDK 25 and set `JAVA_HOME` to run the tests yourself.

### Not verified

- `/chat` against real providers: no Groq or Cloudflare key was configured here. Router behaviour is covered with stubs only.
- Cloudflare model `@cf/qwen/qwen3-30b-a3b-fp8` tool-calling support (catalogue listing read indirectly).
- Frontend in a real browser (needs a Firebase test account).
- Public mode end to end (`MV_DEPLOYMENT_MODE=public`) beyond the unit and API tests.

## Session 3 — 2026-12-22 (same branch)

The owner reported that the top charts and other parts did not work, and asked for a better layout and a faster, more useful product.

### What was broken

| Symptom | Cause |
|---|---|
| Top and worst performers empty | `/stocks` returned `[]` on the deployed backend: NSE's constituents endpoint answers 404 |
| Dashboard mini charts meaningless | Drawn from `Math.random()` |
| Indices disappearing | One refused NSE endpoint opened a breaker shared by all of them. Breakers are now per path. |
| Index lines empty at times | `yf.download` is not thread-safe. Calls now take a lock and go out in batches. |
| Search results not clickable; most stocks missing | The menu closed before the click, and the list held only 50 symbols |
| Portfolio profit wrong or 0 | The price was saved once when a holding was added. It is now always fetched. |
| Price alerts never fired | Nothing checked them. `alert-watcher.tsx` does while the app is open. |
| Links for symbols such as `M&M` broken; quantities cut to whole numbers | Missing URL encoding; `parseInt` |
| BUY/SELL label on the chart page | Hardcoded and outside the feature flags. Removed. |

### What changed

- Backend: `/quotes`, `/search`, `/index-board`, `/index-history/{key}`, `/news`, custom lists in `/scan`, intraday and 5-year `/chart`. Slow data refreshes in the background, and headline tone never blocks a page or uses a paid provider.
- Frontend: rebuilt on one shell, one set of tokens and shared SWR data hooks. Mock-data pages and unused components were deleted. Plotly and Recharts were replaced by Lightweight Charts.
- Firestore document shapes are unchanged. `price_alerts` items gained an optional `triggeredAt`, and saved prices are ignored.

### Test status

- Backend: 92 tests passing. Frontend: 0 type errors, `npm run build` passes.
- Browser (Firebase emulators, development server; speed, keyboard and phone widths again on the production build): every page in light, all pages at 390 px, overview and stock page in dark, sign-in, wrong password, sign-out, holdings add/edit/remove/undo, fund add, watchlist, alert trigger with a simulated price, assistant fast path, keyboard search. No console errors.
- JavaScript per page: 1,335 KB on the live site, 322 KB now (compressed).

### Not verified

- Google sign-in, and real accounts with data saved by the old version (the code migrates the old fund format; it was not run on real data).
- Browser notifications outside the page.
- Public mode in the browser.
- Search by a company's former name: "zomato" finds nothing because the share is now ETERNAL.

## Session 4 — 2026-12-24/25

### Done

- README rewritten. Merged `alert-*` branches deleted.
- `/quotes` is rate limited and remembers symbols without data.
- Backend deployed to the Hugging Face Space. Settings: `MV_DEPLOYMENT_MODE=private`, NSE and Yahoo on, Sarvam first.
- `google-auth` and `cryptography` added to `requirements.txt`. Sign-in checks need them, and a clean install did not have them.
- Sarvam answers no longer come back empty (reasoning off), and an empty answer moves on to the next provider.
- The AI summary is back under the chart.

### Test status

- Backend: 109 tests passing. Frontend: 0 type errors, `npm run build` passes.
- Browser (Firebase emulators, local backend): every page loads; AI summary, its error state and retry, and AI chat answer through Sarvam.

### Next

1. Done on 2026-12-25: backend uploaded and the new site published from `main`.
2. On the live site, test Google sign-in, AI chat and an account with old saved data.
3. Deploy `firestore.rules`.
4. CI (R1), then filings and deals on the stock page (R3).
5. Persist router usage counters so restarts don't reset daily budgets.

## Session 5 — 2026-12-26

### Done

- **My Day** on the overview, **Why did it move?** on stock pages, an **Events** page, **Portfolio check** and **broker file import**. None of them uses AI credit.
- **Scanner:** one row per stock with change, volume against usual, RSI, distance from the 52-week high, a plain meaning for each pattern, and coming company dates. It can list every scanned stock, sort the columns, and sums up the whole list. All figures come from the daily bars already loaded (`backend/analytics/stock_facts.py`) and NSE's calendar.
- **News from five sources** instead of only ET Markets: ET Markets, Mint, BusinessLine, SEBI and RBI (`backend/marketdata/news.py`). The News page can show one source, and it names any source that did not answer. My Day and "Why did it move?" report missing news as a gap.
- ET Markets headlines no longer go to an AI model, because its terms forbid it. They are still shown. The assistant's news search uses the other four sources and now refreshes about every 30 minutes.
- Company news is matched by name. It used to look for the symbol, so INFY never matched "Infosys".
- "Watch again" on a reached price alert gives it a new id, so it can be reported again.
- The stock page no longer scrolls sideways on phones when a signal is shown.

### Test status

- Backend: 172 tests passing. Frontend: 0 type errors, 8 importer tests, `npm run build` passes.
- Browser (production build, Firebase emulators, local backend, real NSE and Yahoo data): all new screens on desktop and at 390 px in dark; import, undo and wrong files.
- Live backend, 2026-12-26: My Day, move reasons, events, portfolio check and ISIN lookup answered with no missing source, including the NSE event calendar and corporate actions.

### Not verified

- Files downloaded from real Zerodha and Groww accounts. The tests use files built with their column titles.

### Next

1. Alerts when the app is closed (Telegram) are written but not published, by the owner's choice.
