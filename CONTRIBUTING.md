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
- Frontend install: `cd frontend && npm ci`. npm is the only package manager.
- Frontend checks:
  - `npm run typecheck` — must report 0 errors.
  - `npm test` — the broker file importer (Node.js 22.18 or newer).
  - `npm run build` — also fails on type errors.
- Frontend without a real Firebase project: run the auth and Firestore emulators and set `NEXT_PUBLIC_FIREBASE_EMULATOR=1` and `NEXT_PUBLIC_FIREBASE_PROJECT_ID=demo-marketvalve`.
- Firestore rules tests: `npm --prefix tests/firestore install`, then `npm --prefix tests/firestore test`. The emulator needs a recent JDK on `JAVA_HOME`/`PATH` (firebase-tools 15 ran on JDK 23; version 16 needs 25).

## Rules that must not regress
- **No made-up financial data.** Every number shown to users or given to the LLM comes from a provider through `backend/marketdata` or a tool, and carries `source`, a timestamp and `freshness`. Never label delayed, cached or end-of-day data as live.
- **The LLM never does arithmetic.** Prices, returns and indicators are computed in Python and unit-tested against reference formulas.
- **Experimental features stay behind flags.** Directional signals, signal evidence, AI suggestions, Opportunity Radar and restricted data sources are gated by `backend/features.py` (on in private mode, off in public mode).
  - Never show a directional label, prediction or AI view when its flag is off.
  - Predictions must show their methodology, sample size and confidence, and never claim more than "moderate evidence".
  - Even in private mode: no price targets, position sizes or promises of returns.
  - Keep the risk disclaimers on AI chat, scanner, radar, signals and predictions. The wording is owner-approved: change `backend/features.py` and `frontend/lib/features.ts` together, and only on request.
  - Reassess SEBI rules before any public or monetised use (see `docs/COMPLIANCE.md`).
- **LLM spend stays within Sarvam's prepaid credit.** Sarvam is first by the owner's choice; the free providers take over when its credit or daily budget is used up. Background work passes `free_only=True`. New LLM calls go through `agents/llm_router.invoke`, never a provider client directly. Prefer a deterministic tool or `fast_path` when one can answer.
- **Market data access:**
  - Market data goes through `marketdata.service`, so it is cached and coalesced.
  - Never add code that evades provider blocking: no UA or IP rotation, no CAPTCHA solving.
  - New data sources must be added to `docs/DATA_SOURCES.md` with their terms.
- **Missing is not the same as nothing.** My Day, move reasons and events say which source did not answer (`gaps`). Never show "nothing happened" when a source failed, and never claim that a filing or headline caused a move.
- **User privacy:**
  - User data lives only under `users/{uid}`.
  - Never log holdings or chat content.
  - Never send private context to LLM providers marked `private_ok=False`. Everything a user types in chat counts as private.
- **Backend endpoints are sync `def`**, because the providers are blocking libraries.
- **Git and deploys:** work on branches; do not push to `main` or deploy without the owner's approval.

## Configuration (backend env)
| Variable | Purpose |
|---|---|
| `MV_AUTH_MODE` | `off`, `optional` (default) or `required`. `/chat` needs a verified token in every mode except `off`. |
| `FIREBASE_PROJECT_ID` | Firebase project for token verification (falls back to `NEXT_PUBLIC_FIREBASE_PROJECT_ID`) |
| `MV_DEPLOYMENT_MODE` | `private` (default; experimental features on) or `public` (off) |
| `MV_FEATURE_<NAME>` | `1`/`0` override for one flag, e.g. `MV_FEATURE_DIRECTIONAL_SIGNALS` |
| `MV_LLM_ORDER` | LLM provider order (default `sarvam,groq,cloudflare,openrouter,gemini`) |
| `GROQ_API_KEY`, `GROQ_MODEL` | Groq access |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_MODEL` | Cloudflare Workers AI access |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | OpenRouter (public questions only) |
| `GOOGLE_API_KEY`, `GEMINI_MODEL` | Gemini API (public questions only) |
| `SARVAM_API_KEY`, `SARVAM_MODEL`, `SARVAM_BASE_URL` | Sarvam (first choice; prepaid credit) |
| `CEREBRAS_API_KEY`, `CEREBRAS_MODEL` | Cerebras (trial credit only; not in the default order) |
| `<PROVIDER>_DAILY_REQUESTS` | Local daily request budget per provider, e.g. `GROQ_DAILY_REQUESTS` |
| `MV_ENABLE_NSE_WEBSITE` | `1`/`0`; turns the NSE website adapter on or off (also needs `restricted_data_sources`) |
| `MV_CHAT_PER_10MIN`, `MV_CHAT_PER_DAY` | Chat rate limits |
| `MV_TRUSTED_PROXY_HOPS` | Proxy hops to trust in X-Forwarded-For |
| `MV_CORS_ORIGINS` | Allowed CORS origins |
