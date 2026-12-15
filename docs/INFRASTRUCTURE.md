# Infrastructure, free-tier limits and capacity

Facts were verified on 2026-12-14 from official pricing pages and terms. Free tiers change, so re-check before relying on them.

## Current deployment and its risks

| Component | Platform | Verified limits | Risk |
|---|---|---|---|
| Frontend | Vercel Hobby | 1M function invocations/month, 100 GB fast data transfer, 4 h active CPU, 300 s max duration. **Personal and non-commercial use only** (Vercel ToS §4). Exceeding limits pauses the team for up to 30 days. | Fine while the project stays non-commercial. Any monetisation requires Pro or a move to another host. |
| Backend | Hugging Face Spaces (Docker, CPU basic: 2 vCPU, 16 GB RAM, non-persistent disk) | Since about Jul 2026, **new Docker/Gradio Spaces on free CPU need PRO** ($9/mo). Free hardware sleeps when idle. | Whether the existing Space keeps running for free is **unverified**: a forum report describes free Spaces stuck "Paused" after a push. **Do not redeploy before checking.** |
| Auth + DB | Firebase Spark | Firestore: 1 GiB storage; 50K reads, 20K writes, 20K deletes per day; 10 GiB/month egress. Auth: 50K MAU. Verifying ID tokens on the backend is free. | Reads run out first (see the capacity model). |
| LLM | Free-first router (`AI_ARCHITECTURE.md`) | Groq about 100 RPD; Cloudflare Workers AI 10,000 Neurons/day (about 400 small-model requests); OpenRouter free 50/day; Gemini free per project. Sarvam is optional and last (₹100 one-time credit, then paid). | Combined free capacity is roughly 500–700 LLM calls a day. Fast-path answers and the response cache use none. |

### Backend host options (research only; owner decision: keep the current Space)

Checked 2026-12-15. Confidence H = official page, M = indirect, U = unverified.

| Platform | Free resources | Sleep | Card needed | Fit |
|---|---|---|---|---|
| **HF Spaces (current)** | CPU Basic: 2 vCPU, 16 GB RAM, 50 GB disk (H) | After 48 h idle (H) | U | New Docker Spaces need PRO (H). Whether editing the existing Space triggers that is unconfirmed (forum reports differ). **Do not push to the Space without checking.** |
| Render | 0.1 CPU, 512 MB RAM, 750 h/month (H) | After 15 min; about 1 min cold start (H) | No (M) | Too little RAM for FAISS + MiniLM + pandas. |
| Koyeb | 0.1 vCPU, 512 MB RAM (H) | Scales to zero after 1 h (H) | Pre-authorisation possible (M) | Same RAM problem. |
| Google Cloud Run | 180k–240k vCPU-s per month (H) | Scales to zero | Billing account required (H) | Works, but a billing account risks accidental spend. |
| Oracle Always Free | Ampere A1, about 2 OCPU / 12 GB RAM (H) | None, but idle VMs (CPU under 20%) can be reclaimed (H) | Yes (H) | Best free capacity; card on file and reclamation risk. |
| Own machine + Cloudflare Tunnel | Your hardware | Your uptime | No | Fully free and private; you maintain it. |
| Fly.io | No real free tier (M) | — | Yes | Not suitable. |
| Cloudflare Workers (Python) | 10 ms CPU per request (H) | — | — | Too little CPU for this backend. |

Commercial-use terms were not read for any of these. No migration has been made; any move needs your approval.

## Architecture: modular monolith

```
Next.js (Vercel) ──HTTPS + Firebase ID token──► FastAPI (single process)
                                                 ├─ marketdata/  providers → cache → contracts
                                                 ├─ agents/      router → tools (deterministic)
                                                 ├─ security/    token verify, rate limits
                                                 └─ tools/       MF, charts, radar, news RAG
Firestore (per-user docs, owner-only rules) ◄── client SDK
```

Design properties already implemented:
- Stateless request handling.
- Shared in-process caches with single-flight loading, so N users asking for the same thing cause 1 upstream call.
- Circuit breakers, and bounded concurrency on scans.
- Stale-on-error serving with explicit labels.

**To scale beyond one instance:** move cache and rate-limit state to a shared store (Redis-compatible, e.g. Upstash free tier; verify its limits first). Then put CDN caching (`Cache-Control: s-maxage`) on public market snapshots.

## Capacity model

**Assumptions per daily active user:**
- 12 page views.
- One 20-minute dashboard session while the market is open, polling `/indices` every 10 s and `/market-status` every 60 s.
- 3 chat questions, averaging 2 LLM calls each, with about 3.5K input and 400 output tokens per call.
- About 40 Firestore reads (portfolio, watchlist and chat documents loaded per page) and 8 writes.

**Upstream market-data calls do not grow with users.** Shared caches put a ceiling on them:
- Indices: 1 call per 15 s while open, about 1,500/day.
- Movers and scan: a few per 15 min.
- Quotes: one call per symbol per 15 s while open.

| DAU | Backend requests/day | Firestore reads/day (limit 50K) | LLM calls/day | LLM tokens/day (in / out) | Sarvam cost/day* | Fits free tier? |
|---|---|---|---|---|---|---|
| 100 | ~13K | ~4K | 600 | 2.1M / 0.24M | ~₹27 | Vercel, Firestore and HF yes. LLM **no** (Groq 100 RPD; Sarvam is paid). |
| 1,000 | ~130K | ~40K | 6K | 21M / 2.4M | ~₹270 | Firestore is near its limit. LLM no. |
| 10,000 | ~1.3M | ~400K | 60K | 210M / 24M | ~₹2,700 | No: Firestore 8× over, Vercel near its invocation cap, one CPU instance saturated. |
| 100,000 | ~13M | ~4M | 600K | 2.1B / 240M | ~₹27,000 | No: needs paid infrastructure and licensed data. |

\*Sarvam introductory prices; the tokens are the same whichever provider is used.

**Conclusions**
1. The LLM is the binding constraint, even at 100 DAU. What is in place for zero-cost operation:
   - simple intents (price, NAV, index level) are answered by `fast_path` with **no** LLM call;
   - identical public questions share one cached answer for 5 minutes;
   - the router spreads calls over several free tiers (roughly 500–700 calls/day combined) and stops before each provider's daily limit;
   - the chart page calls the AI only on request;
   - per-user daily chat quotas (`MV_CHAT_PER_DAY`, default 60).

   Owner decision: do not restrict development over hypothetical volumes. Revisit the quota when real usage data exists. Browser-local models (WebLLM) remain a future option.
2. Firestore reads run out at about 1K DAU. Fix: a client-side cache of portfolio documents across navigations, plus one combined user document.
3. Market data is the legal constraint before it is a capacity constraint (see `DATA_SOURCES.md`).
4. Free infrastructure cannot honestly support 10K+ DAU. That scale needs paid tiers or user-run local execution.
