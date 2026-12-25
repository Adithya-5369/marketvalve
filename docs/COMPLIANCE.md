# Regulatory and privacy readiness

This is an engineering summary of the rules found on 2026-12-14. It is **not legal advice**. Have a lawyer review it before a public launch.

## SEBI: education vs research and advice

| Rule | What it says | Consequence for MarketValve |
|---|---|---|
| SEBI (Research Analysts) Regulations 2014, as amended (Aug 2025 and 2nd amendment Nov 2025); RA Master Circular of 6 Feb 2026 §1.8 | Research for "consideration", direct or indirect (ads or referral income count), requires RA registration. | A free app with no income of any kind is lower risk. Any monetisation changes this. |
| Circular of 29 Jan 2025, FAQ 8 (updated 8 May 2026) | People "engaged solely in education" must not use market price data from the **preceding 30 days** to name a security in a way that suggests a future price, advice or recommendation. | Showing named stocks with recent prices **together with** forward-looking views or buy/sell calls falls on the advice side. |
| Intermediaries Regulations, Reg 16A (in force from 29 Aug 2024) | Regulated entities (brokers and others) may not "associate" with unregistered entities that give advice or claim returns. Association includes IT-system integration and referrals. | A broker API integration may itself put this rule in play if the app makes recommendations. |
| RA Reg 24(7) / 19(vii) (registered RAs using AI) | The RA is solely responsible for AI output and must disclose that AI is used. | Applies if the operator ever registers as an RA. |

## Owner decision (2026-12-14)

- MarketValve will **not** register with SEBI for now.
- Predictions, technical signals, bullish/bearish labels, Opportunity Radar, AI suggestions and portfolio insights are **kept for private, experimental use**. They are not deleted.
- They sit behind feature flags. A public deployment turns them off by default.
- **Reassess the regulatory position before any public or monetised use.** Enabling a flag in public mode is that reassessment, not a configuration detail.

## Owner decision (2026-12-25)

- The live site runs with `MV_DEPLOYMENT_MODE=private`, so signals, predictions, AI views and Opportunity Radar are visible to every visitor. The mode does not restrict access.
- SEBI and data-licence questions stay open. A legal review is still needed before any commercial use.
- Setting `MV_DEPLOYMENT_MODE=public` turns all of them off again. It also turns off prices unless `MV_FEATURE_RESTRICTED_DATA_SOURCES=1` is set.

## Feature flags (`backend/features.py`)

`MV_DEPLOYMENT_MODE` selects the defaults: `private` (default) or `public`. Any flag can be overridden with `MV_FEATURE_<NAME>=1|0`. The frontend reads the result from `GET /features`; the backend enforces it.

| Flag | Private | Public | Controls |
|---|---|---|---|
| `directional_signals` | on | off | Bullish/bearish labels on scanner, chart tool and signals. Off: direction is reported as `neutral` and the UI shows no direction. |
| `signal_evidence` | on | off | Per-stock historical evidence and confidence for each signal. |
| `ai_suggestions` | on | off | The AI may give an "Experimental view" (lean, evidence for and against, confidence, what would change it). Off: the educational prompt forbids any directional view. |
| `opportunity_radar` | on | off | `/radar` and the Market Signals page (NSE website data). Off: 404 with an explanation. |
| `restricted_data_sources` | on | off | NSE website and Yahoo Finance adapters, whose terms allow personal use only. |

## What the code enforces now

- **Risk disclaimers.** The owner-approved short text is on the AI chat page, the chat widget, the scanner, radar, market signals and the chart page's AI analysis. The full text is in Settings. Every `/chat`, `/scan`, `/radar` and `/signals` response carries a `disclaimer` field. The wording lives in `backend/features.py` and `frontend/lib/features.ts`; change both together.
- **Predictions show their method and limits.** `backend/analytics/signals.py` measures what happened after past occurrences of each signal on the same stock:
  - Non-overlapping events, compared with the stock's unconditional baseline over the same horizon.
  - A seeded bootstrap 95% confidence interval and a half-sample stability check.
  - Fewer than 8 events is labelled "insufficient evidence".
  - Confidence is capped at "moderate evidence" because the analysis is in-sample with no costs.
  - The methodology text is returned with every result.
- **Unfinished bars are marked.** Signals on today's incomplete daily bar are flagged `confirmed: false` and shown as "provisional".
- **The AI never claims more confidence than the tools state.** In experimental mode it must quote the evidence labels; in educational mode it gives no directional view.
- **Numbers come from tools**, with sources and as-of times.

## Still open

1. A disclaimer is not compliance. Before going public, review FAQ 8 (named stocks, recent prices, forward-looking views) with a lawyer.
2. Paper trading and the quant lab must not show "recommended trades".
3. Monetisation of any kind (ads, referrals, subscriptions) triggers the RA "consideration" test.

## Data protection: DPDP Act 2023 and DPDP Rules 2025

The Rules were notified on 13–14 Nov 2025. Most user-facing obligations apply from about **13 May 2027**: notice, consent, security safeguards, breach notification, retention, rights, and children's data.

| Obligation | Current state | Gap |
|---|---|---|
| A standalone, plain-language notice of purpose, and consent | None | Add before May 2027: privacy notice plus a consent step at sign-up for storing portfolio and chat. |
| Right to access, correction and erasure, via a published grievance channel answered within 90 days | Settings can clear local data only | Build account deletion that removes Firestore `users/{uid}/**` and the Auth user. Build a data export. Publish a contact. |
| Breach notice to users and the Data Protection Board (detailed report within 72 h) | No process | Write an incident runbook. |
| Children: verifiable parental consent for users under 18 | No age gate | Add an 18+ declaration at sign-up. Gemini's free tier also forbids apps aimed at people under 18. |
| Processors | Firebase (Google) and the configured LLM providers (`AI_ARCHITECTURE.md`) receive user data | List them in the privacy notice. Portfolio and chat are never sent to providers whose free tier trains on inputs (enforced by `llm_router.private_ok`). |
