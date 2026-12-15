# Implementation progress

Resume work from here. Update this file after each work session.

## Session 1 — 2026-12-14 (branch `mv2/phase0-foundation`)

### Done

| Commit | Change | Verified by |
|---|---|---|
| e5f7d88 | Unified market-data layer: contracts, freshness, cache/single-flight, breakers, candle-merge fix, Nifty 50 fallback | `tests/test_marketdata.py`; live smoke run |
| d0334cd | Removed made-up MF data and made-up AI fallback; date-based MF returns; LLM router; causal backtests; indicator reference tests | `tests/test_mutual_funds.py`, `tests/test_indicators.py` |
| e921a3b | Firebase token verification, rate limits, sync endpoints, cached scan/radar, input validation | `tests/test_auth.py`, `tests/test_api.py` |
| 89a3b6b | Security-review fixes: X-Forwarded-For trust, bounded limiter, portfolio prompt cap | `tests/test_auth.py` |
| ba4e643 | Frontend: Firestore chat persistence, local auth persistence, `apiFetch` with ID token, removed made-up MF buy prices | `tsc` (no new errors), `next build` |
| 7e7ce20 | `firestore.rules`; mock-data routes return 404 | `next build` |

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

## Session 2 — 2026-12-14/15 (same branch, local only, not pushed)

Owner decisions D1–D5 were resolved (see `ROADMAP.md`).

### Done

| Commit | Change | Verified by |
|---|---|---|
| d17a447 | Feature flags (`features.py`, private/public). Evidence-based signals (`analytics/signals.py`). Chart tool uses the evidence instead of win-rate backtests. Restricted providers obey `restricted_data_sources`. | `tests/test_signals.py`, `tests/test_indicators.py` |
| 7d87c50 | Free-first, quota-aware LLM router; `fast_path`; response cache; flag-driven prompt scope; disclaimer on every answer; `/chat` requires sign-in; `/features`, `/signals/{ticker}`; scan and radar honour flags | `tests/test_llm_router.py`, `tests/test_api.py` |
| 091b47d | Radar headline sentiment goes through the router (was a direct, paid Sarvam call) | full backend suite |
| c439e94 | Frontend: `useFeatures`, `RiskDisclaimer` on chat, widget, scanner, radar, market signals, chart AI and settings; scanner evidence, provisional badge, direction hidden when the flag is off; chart AI on request; chat needs sign-in | `tsc` (31, none new), `next build` |
| 0fb4311 | Firestore rules emulator tests (7 cases) | `npm --prefix tests/firestore test` with JDK 25: 7/7 pass |

### Test status

- Backend: 78 tests passing.
- Frontend: 31 pre-existing TypeScript errors, none new. `next build` passes.
- Firestore rules: 7/7 on the local emulator. The emulator needs **JDK 25+** (firebase-tools 15). The machine's default Java is 1.8; a portable Temurin JDK 25 was used from the session scratchpad. Install JDK 25 and set `JAVA_HOME` to run the tests yourself.

### Not verified

- `/chat` against real providers: no Groq or Cloudflare key was configured here. Router behaviour is covered with stubs only.
- Cloudflare model `@cf/qwen/qwen3-30b-a3b-fp8` tool-calling support (catalogue listing read indirectly).
- Frontend in a real browser (needs a Firebase test account).
- Public mode end to end (`MV_DEPLOYMENT_MODE=public`) beyond the unit and API tests.

### Next

1. Add `GROQ_API_KEY` and Cloudflare credentials locally and run a real `/chat` smoke test.
2. Persist router usage counters so restarts don't reset daily budgets.
3. Optional broker-connected data source (Upstox or Fyers) for each user's own quotes — read their terms first.
4. R1 items in `ROADMAP.md` (package manager, TypeScript errors, CI).
5. Needs your approval: push the branch, deploy `firestore.rules`, set `MV_AUTH_MODE` and `MV_DEPLOYMENT_MODE` on the Space.
