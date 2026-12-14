# Regulatory and privacy readiness

This is an engineering summary of the rules found on 2026-12-14. It is **not legal advice**. Have a lawyer review it before a public launch.

## SEBI: education vs research and advice

| Rule | What it says | Consequence for MarketValve |
|---|---|---|
| SEBI (Research Analysts) Regulations 2014, as amended (Aug 2025 and 2nd amendment Nov 2025); RA Master Circular of 6 Feb 2026 §1.8 | Research for "consideration", direct or indirect (ads or referral income count), requires RA registration. | A free app with no income of any kind is lower risk. Any monetisation changes this. |
| Circular of 29 Jan 2025, FAQ 8 (updated 8 May 2026) | People "engaged solely in education" must not use market price data from the **preceding 30 days** to name a security in a way that suggests a future price, advice or recommendation. | Showing named stocks with recent prices **together with** forward-looking views or buy/sell calls falls on the advice side. |
| Intermediaries Regulations, Reg 16A (in force from 29 Aug 2024) | Regulated entities (brokers and others) may not "associate" with unregistered entities that give advice or claim returns. Association includes IT-system integration and referrals. | A broker API integration may itself put this rule in play if the app makes recommendations. |
| RA Reg 24(7) / 19(vii) (registered RAs using AI) | The RA is solely responsible for AI output and must disclose that AI is used. | Applies if the operator ever registers as an RA. |

## What the code enforces now

- The agent prompt forbids buy/sell/hold calls, price targets and promises of returns. It explains evidence and risk on both sides and refers decisions to a SEBI-registered adviser.
- Every answer carries a `disclaimer` field. Numbers come from tools, with sources and as-of times.
- The technical "backtests" are labelled as an in-sample, descriptive event study and say when the sample is too small. Scanner output describes conditions such as "MACD crossed above signal". It does not say "buy signal".

## Still to decide or do (open)

1. **Signal wording.** Opportunity Radar and Scanner show named stocks with labels such as "bullish" and "Breakout" next to current prices. Under FAQ 8 this is borderline. Options: (a) frame them as neutral descriptions of conditions, without directional labels; (b) remove the "bullish/bearish" direction; (c) obtain RA registration. **Needs your decision.**
2. A disclaimer alone is not compliance. Keep the product within education and data presentation unless it is registered.
3. Paper trading and quant lab must not show "recommended trades".

## Data protection: DPDP Act 2023 and DPDP Rules 2025

The Rules were notified on 13–14 Nov 2025. Most user-facing obligations apply from about **13 May 2027**: notice, consent, security safeguards, breach notification, retention, rights, and children's data.

| Obligation | Current state | Gap |
|---|---|---|
| A standalone, plain-language notice of purpose, and consent | None | Add before May 2027: privacy notice plus a consent step at sign-up for storing portfolio and chat. |
| Right to access, correction and erasure, via a published grievance channel answered within 90 days | Settings can clear local data only | Build account deletion that removes Firestore `users/{uid}/**` and the Auth user. Build a data export. Publish a contact. |
| Breach notice to users and the Data Protection Board (detailed report within 72 h) | No process | Write an incident runbook. |
| Children: verifiable parental consent for users under 18 | No age gate | Add an 18+ declaration at sign-up. Gemini's free tier also forbids apps aimed at people under 18. |
| Processors | Firebase (Google), Sarvam, Groq (fallback) receive user data | List them in the privacy notice. Portfolio and chat are never sent to providers whose free tier trains on inputs (enforced by `llm_router.private_ok`). |
