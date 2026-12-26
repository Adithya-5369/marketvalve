# Security

## Controls in place

| Area | Control | Where |
|---|---|---|
| API authentication | The backend verifies Firebase ID tokens against Google public certs, checking signature, `aud`, `iss`, `exp` and `sub`. The mode is set by `MV_AUTH_MODE` (`off`, `optional`, `required`). | `backend/security/auth.py` |
| Abuse and cost control | Sliding-window limits per uid, or per client IP for anonymous callers. The IP is taken from the trusted-proxy position in X-Forwarded-For (`MV_TRUSTED_PROXY_HOPS`). The limiter's memory is bounded. Batch quotes allow 60 requests a minute, and the other lookups (quote, chart, index history, search, news, funds) share 120. Each headline is sent for AI classification at most once every ten minutes. In batch quotes, a symbol without data is not requested from the provider again for 60 seconds. | `security/auth.py`, `main.py` |
| Input validation | Pydantic limits on chat payloads, symbol regex, MF scheme codes must be digits, chart period is an enum. | `main.py`, `marketdata/service.py`, `tools/mutual_funds.py` |
| Injection | mfapi query sent as encoded params instead of URL interpolation. Prompt-injection fencing of tool data. Portfolio text sanitised and length-capped. | `tools/mutual_funds.py`, `agents/market_agent.py` |
| Data isolation | Owner-only Firestore rules with a document shape check. | `firestore.rules` (**not deployed yet**) |
| Broker files | Read in the browser with size limits; never uploaded. Cell text is shown as plain text. | `frontend/lib/import-holdings.ts` |
| CORS | Allow-list from `MV_CORS_ORIGINS`; only GET/POST; only the `Authorization` and `Content-Type` headers. | `main.py` |
| Error hygiene | Internal errors are logged server-side. Clients get generic messages. | `main.py` |
| XSS | Chat links are rendered through `lib/safe-links.tsx` (earlier code-scanning fixes). | frontend |

## Deployment steps (each needs your approval)

1. Set `FIREBASE_PROJECT_ID` on the backend.
2. Deploy the frontend, so it sends tokens.
3. Set `MV_AUTH_MODE=required` on the backend.
4. Review the current Firestore rules in the console, then run `firebase deploy --only firestore:rules`.
5. Set `MV_TRUSTED_PROXY_HOPS` to match the host's proxy chain. 1 is assumed for HF Spaces; confirm by logging the X-Forwarded-For header once.

## Known gaps

- Rate-limit state is per process. Several instances need a shared store.
- No account deletion or data export yet (also a DPDP requirement; see `COMPLIANCE.md`).
- `next.config.mjs` ignores type and lint errors (31 pre-existing TypeScript errors).
- No dependency scanning in CI yet (roadmap: GitHub Actions with `pip-audit` and `npm audit`).
- Logs: no user content or holdings are logged by the new code. The older radar and news modules still `print` provider errors.
