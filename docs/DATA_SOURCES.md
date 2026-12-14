# Data-source registry

Terms checked 2026-12-14 against official pages, listed below. Re-verify before any public or commercial launch. "Redistribution" means showing the data to other users of a public app.

| Source | Used for | Access | Terms (summary) | Redistribution | Freshness | Limits / reliability | Status |
|---|---|---|---|---|---|---|---|
| NSE website JSON (`nseindia.com/api/*`) | Market status, indices, quotes, deals, filings, insider trades, results | Undocumented website endpoints; client impersonates a browser TLS fingerprint | NSE Terms of Use cl. 9 prohibit "systematic or automated data collection (including scraping)". Reproduction or display needs prior written permission. | **Not permitted** | Live during market hours | Actively blocked. `quote-equity` → 403 and `equity-stockIndices` → 404 as of 2026-12-14. | Kept behind `MV_ENABLE_NSE_WEBSITE` (default on, to preserve behaviour). **Needs a decision.** |
| Yahoo Finance via `yfinance` | Daily history, fallback quotes, Nifty 50 movers fallback | Unofficial library over Yahoo website endpoints | Yahoo ToS bar automated collection without permission. Licence is personal and non-commercial. | **Not permitted** | Delayed / end of day | Unofficial; breaks when Yahoo changes endpoints | In use; labelled `delayed` or `end_of_day` |
| mfapi.in | MF search, NAV history | Free JSON API, no key | No published terms. Data appears to be AMFI NAVs (inferred). | Unclear | Daily (business days) | Community service; docs mention rate limiting | In use; cached 1 h (NAV) and 6 h (search) |
| AMFI `NAVAll.txt` | (candidate) official daily NAVs | Public file download | AMFI ToU: personal, non-commercial use. No redistribution or storing a "significant portion". | **Not permitted** without permission | Daily | Official, stable | Candidate replacement for mfapi, subject to permission |
| BSE website / APIs | (not used) | — | Automated collection barred without written consent. Personal or educational download allowed with acknowledgement. | Not permitted | — | — | Not used |
| ET Markets RSS | News headlines for RAG and sentiment | Public RSS | No feed-specific terms found (unverified) | Headlines + link likely acceptable; full text is not stored | Minutes | — | In use (headline + summary + link only) |

## Licensed or permitted alternatives (for the decision)

1. **Authorised broker APIs.** Examples: Zerodha Kite Connect, Upstox, Angel One SmartAPI. Each user connects their own account, so data is fetched under that user's own licence. This is good for portfolio and quote data that only that user sees. It is not suitable for public pages; check each broker's terms on display and redistribution.
2. **Licensed vendor feeds** (NSE Data & Analytics, TrueData, Global Datafeeds and others). Proper redistribution licence, but paid. This breaks the zero-cost goal; it becomes necessary once the product is public and commercial.
3. **Official open data with explicit licences.** data.gov.in (Government Open Data Licence – India), RBI DBIE releases, and SEBI/MCA public filings (PDFs). These are fine for macro data and filings research.
4. **User-supplied data.** CSV import of holdings and contract notes. There is no redistribution issue.

## Engineering rules

- The adapters live in `backend/marketdata/providers/`. Each one is wrapped by a circuit breaker and a shared cache, so a given piece of information costs one upstream request no matter how many users ask for it.
- No adapter may evade blocking: no rotating IPs or user agents, and no CAPTCHA solving. When a provider refuses requests, the breaker opens and the app degrades with explicit `stale` or `unavailable` labels.
- Every value carries `source`, `exchange_timestamp`, `retrieved_at` and `freshness`.
