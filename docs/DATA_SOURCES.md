# Data-source registry

Terms checked 2026-12-14 against official pages, listed below. Re-verify before any public or commercial launch. "Redistribution" means showing the data to other users of a public app.

| Source | Used for | Access | Terms (summary) | Redistribution | Freshness | Limits / reliability | Status |
|---|---|---|---|---|---|---|---|
| NSE website JSON (`nseindia.com/api/*`) | Market status, indices, quotes, deals, filings, insider trades, results | Undocumented website endpoints; client impersonates a browser TLS fingerprint | NSE Terms of Use cl. 9 prohibit "systematic or automated data collection (including scraping)". Reproduction or display needs prior written permission. | **Not permitted** | Live during market hours | Actively blocked. `quote-equity` → 403 and `equity-stockIndices` → 404 as of 2026-12-14. | Private use only: needs `restricted_data_sources` on and `MV_ENABLE_NSE_WEBSITE` not `0`. |
| Yahoo Finance via `yfinance` | Daily and intraday history, batched quotes, Nifty 50 movers, index history (including Sensex), symbol search | Unofficial library over Yahoo website endpoints | Yahoo ToS bar automated collection without permission. Licence is personal and non-commercial. | **Not permitted** | Delayed / end of day | Unofficial; breaks when Yahoo changes endpoints | Private use only (`restricted_data_sources`); labelled `delayed` or `end_of_day` |
| mfapi.in | MF search, NAV history | Free JSON API, no key | No published terms. Data appears to be AMFI NAVs (inferred). | Unclear | Daily (business days) | Community service; docs mention rate limiting | In use; cached 1 h (NAV) and 6 h (search) |
| AMFI `NAVAll.txt` | (candidate) official daily NAVs | Public file download | AMFI ToU: personal, non-commercial use. No redistribution or storing a "significant portion". | **Not permitted** without permission | Daily | Official, stable | Candidate replacement for mfapi, subject to permission |
| BSE website / APIs | (not used) | — | Automated collection barred without written consent. Personal or educational download allowed with acknowledgement. | Not permitted | — | — | Not used |
| News feeds (ET Markets, Mint, BusinessLine, SEBI, RBI) | Headlines | RSS offered by each publisher | See "News feeds" below | Personal, non-commercial use only for the three newspapers | Minutes; read every 15 minutes | — | In use (headline, short summary and link only) |

Endpoints added on 2026-12-26 (same sources and terms as in the table):

| Endpoint | Used for | Requests |
|---|---|---|
| NSE `/api/corporate-announcements` with a date range | Filings in My Day and move reasons | One per day of filings for all users: today every 10 minutes, past days every 12 hours |
| NSE `/api/event-calendar` | Board meetings and results dates | One an hour for all users |
| NSE `/api/corporates-corporateActions` | Ex-dates | One an hour for all users |
| Yahoo Finance search | ISIN to symbol for broker files; sector of a company | One per ISIN or company, cached for 7 days |

- The one-line filing summaries are NSE's own text, shortened to whole sentences where possible.
- Holdings files are supplied by the user and read in the browser. Only ISINs without a symbol are sent to the backend.

## News feeds

Terms read on 2026-12-26. The list and the feed addresses are in `backend/marketdata/news.py`.

| Source | Terms (summary) | AI use in the app |
|---|---|---|
| ET Markets | RSS for individuals' personal, non-commercial use, with a direct link to the article and no advertising next to it. The site terms forbid using content for AI without a licence, including automated summaries and answers. | **No.** Shown to people only (`ai_ok=False`): no tone label, not in the assistant's news search. |
| Mint | RSS for individuals to read headlines for personal, non-commercial use. Content may not be used to train, tune or evaluate AI systems. | Tone label and assistant search; nothing is trained |
| BusinessLine | RSS (headline, summary, link) for personal and non-commercial use. No AI clause found. | Tone label and assistant search |
| SEBI | Offers the feed for press releases, circulars and orders. Reproduction must be accurate and name SEBI, and its policy asks for permission by mail. Only press releases and circulars are shown. | Tone label and assistant search |
| RBI | May be reproduced accurately with acknowledgement. Auction results and routine statistics are left out. | Tone label and assistant search |

- The newspapers' terms cover personal, non-commercial use. A public or paid product needs their permission.
- Every headline names its source and links to the publisher's own page. Full articles are never fetched.
- When a feed fails, the app names the source and keeps that feed's last headlines until they are too old.

Checked and not used:

| Source | Reason |
|---|---|
| Business Standard | Terms forbid automated collection, caching and any AI use, with no exception for its feeds |
| CNBC-TV18 | Terms forbid automated extraction, storing and public display without written permission, with no exception for its feeds |
| The Hindu | Terms forbid automated scraping, caching and use in software development; BusinessLine, from the same group, covers markets |
| Moneycontrol, Financial Express, PIB | Feeds stopped or empty |
| NDTV Profit, Business Today | Markets mixed with unrelated news; Business Today's terms could not be read |
| Investing.com | Mostly foreign stocks; terms could not be read |

**Owner decision (2026-12-14):** restricted sources stay for private use and are turned off for public use. The `restricted_data_sources` flag (on in `MV_DEPLOYMENT_MODE=private`, off in `public`) disables both the NSE website adapter and Yahoo Finance. `MV_ENABLE_NSE_WEBSITE=0` still turns NSE off on its own. With the flag off, quote and history endpoints return explicit `unavailable` results; no data is made up.

**Owner decision (2026-12-25):** NSE and Yahoo Finance are on for the live site, because without them it has no prices. The terms in the table above have not changed: neither source permits public display. Replace them with a licensed source before any commercial use.

## Free alternatives researched (2026-12-15)

Confidence: **H** = read on an official page, **M** = official but indirect, **U** = unverified.

### Exchange end-of-day files
- **NSE bhavcopy:** `nsearchives.nseindia.in/content/cm/BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip` (H). Published in the evening, after 16:15 IST (M).
- **BSE bhavcopy:** `bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_YYYYMMDD_F_0000.CSV` (H).
- **Terms:** NSE clause 9 and BSE website-policy clause 13 both ban automated collection without consent (H). Even one scheduled download a day is technically against both. Not adopted.

### Broker APIs (each user connects their own account; data is for that user only)

| Broker | Cost | Historical data | Notes |
|---|---|---|---|
| Upstox | "All trading + data APIs are free" (H) | Candle endpoint free | Account likely needed (U) |
| Fyers | Free on Standard plan (H) | 5 years of daily data | Trading + demat account needed |
| Angel One SmartAPI | Free (H) | Candles at 3/s, 180/min | Account needed (M) |
| Zerodha Kite Connect | Personal plan free but without market data; Connect ₹500/month (H) | Connect only | Paid for data |
| Dhan | Data APIs ₹499/month (H) | Paid only | Paid for data |

Best zero-cost fit: Upstox or Fyers as an optional "connect your broker" source for a user's own quotes and history. Personal-use clauses were not checked (U); read them before building.

### Fundamentals and macro
- **NSE XBRL** results files under `nsearchives.nseindia.in/corporate/xbrl/` (H). The no-scraping clause applies.
- **data.gov.in** (GODL-India): free use, including commercial, with attribution (M). Good for macro.
- **RBI DBIE** and **MCA21**: licences not found (U).

### Global vendors

| Vendor | India coverage | Free limit | Terms |
|---|---|---|---|
| Alpha Vantage | `RELIANCE.BSE` in docs (H); `.NSE` unconfirmed | 25 requests/day | Unlimited for verified open-source or educational projects |
| Twelve Data | Free plan probably not NSE (U) | 800/day | Personal or internal use |
| Finnhub | Free tier US only | — | India is paid |
| EODHD | `.NSE` on free tier unconfirmed (U) | 20/day, 1 year of history | Personal use |
| Stooq | — | — | Data stops 2027-01-01. Do not use. |

None of these replaces Yahoo for daily history at zero cost with redistribution rights. Alpha Vantage (BSE tickers, educational terms) is the strongest candidate for a low-volume, cached fallback.

### Other options
1. **Licensed vendor feeds** (NSE Data & Analytics, TrueData, Global Datafeeds). Proper redistribution licence, but paid. Out of scope under the zero-cost rule.
2. **User-supplied data.** CSV import of holdings and contract notes. No redistribution issue.

## Engineering rules

- The adapters live in `backend/marketdata/providers/`. Each one is wrapped by a circuit breaker and a shared cache, so a given piece of information costs one upstream request no matter how many users ask for it.
- No adapter may evade blocking: no rotating IPs or user agents, and no CAPTCHA solving. When a provider refuses requests, the breaker opens and the app degrades with explicit `stale` or `unavailable` labels.
- Every value carries `source`, `exchange_timestamp`, `retrieved_at` and `freshness`.
