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

### Next

Start with the R1 items in `ROADMAP.md`, after decisions D1–D5.
