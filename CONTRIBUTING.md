# MarketValve — project guide

Educational research platform for Indian markets.
- **Frontend:** Next.js 15 / React 19 (`frontend/`), Firebase Auth + Firestore.
- **Backend:** FastAPI (`backend/`).
- **Hosting:** Vercel (frontend) and Hugging Face Spaces (backend).

## Start here
- Current state and next steps: `docs/IMPLEMENTATION_PROGRESS.md`.
- Priorities and open owner decisions: `docs/ROADMAP.md`.
- Findings and the reasons behind them: `docs/AUDIT.md`.
- Other docs: `DATA_SOURCES.md`, `COMPLIANCE.md`, `INFRASTRUCTURE.md` (also covers architecture and capacity), `AI_ARCHITECTURE.md`, `SECURITY.md`.

## Commands
- Backend tests: `cd backend && venv/Scripts/python -m pytest -p no:anyio`
- Backend dev server: `cd backend && venv/Scripts/python -m uvicorn main:app --port 8000`
- Frontend install: `cd frontend && npm ci --legacy-peer-deps`. Plain `npm ci` fails until R1 fixes `react-day-picker`.
- Frontend checks:
  - `npx tsc --noEmit -p .` — 31 errors already exist; adding a new one is a regression.
  - `npx next build`

## Rules that must not regress
- **No made-up financial data.** Every number shown to users or given to the LLM comes from a provider through `backend/marketdata` or a tool, and carries `source`, a timestamp and `freshness`. Never label delayed, cached or end-of-day data as live.
- **The LLM never does arithmetic.** Prices, returns and indicators are computed in Python and unit-tested against reference formulas.
- **Educational framing.** No buy/sell/hold calls, price targets or promises of returns (see `docs/COMPLIANCE.md`).
- **Market data access:**
  - Market data goes through `marketdata.service`, so it is cached and coalesced.
  - Never add code that evades provider blocking: no UA or IP rotation, no CAPTCHA solving.
  - New data sources must be added to `docs/DATA_SOURCES.md` with their terms.
- **User privacy:**
  - User data lives only under `users/{uid}`.
  - Never log holdings or chat content.
  - Never send private context to LLM providers marked `private_ok=False`.
- **Backend endpoints are sync `def`**, because the providers are blocking libraries.
- **Git and deploys:** work on branches; do not push to `main` or deploy without the owner's approval.

## Configuration (backend env)
| Variable | Purpose |
|---|---|
| `MV_AUTH_MODE` | `off`, `optional` (default) or `required` |
| `FIREBASE_PROJECT_ID` | Firebase project for token verification |
| `MV_LLM_ORDER` | LLM provider order (default `sarvam,groq`) |
| `SARVAM_API_KEY`, `SARVAM_BASE_URL` | Sarvam access |
| `GROQ_API_KEY`, `GROQ_MODEL` | Groq access |
| `MV_ENABLE_NSE_WEBSITE` | `1`/`0`; turns the NSE website adapter on or off |
| `MV_CHAT_PER_10MIN`, `MV_CHAT_PER_DAY` | Chat rate limits |
| `MV_TRUSTED_PROXY_HOPS` | Proxy hops to trust in X-Forwarded-For |
| `MV_CORS_ORIGINS` | Allowed CORS origins |
