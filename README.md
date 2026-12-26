# MarketValve

Research platform for the Indian stock market: live and delayed prices, charts, technical signals, NSE filings and deals, portfolio tracking, and an AI assistant that shows its sources.

[Live site](https://marketvalve.vercel.app) · [API docs](https://adithya5369-marketvalve-api-prod.hf.space/docs) · Started at the ET Gen AI Hackathon 2026

![Market overview with indices, the Nifty 50 chart, movers and sectors](docs/images/overview.png)

> **Not investment advice.** MarketValve is an experimental, educational project and is not SEBI registered. Prices can be delayed or wrong, and AI answers, signals and predictions are uncertain. Check facts yourself and speak to a SEBI-registered professional before investing.

## Features

| Area | What it does |
|---|---|
| **My Day** | The few things that matter today for the stocks you own or follow: filings, results, deals, news and big moves. Quiet stocks are named as quiet |
| **Overview** | Nifty 50, Sensex, Bank Nifty, Midcap 50 and India VIX, top gainers and losers, sectors and headlines |
| **Stock pages** | Candlestick and line charts from 1 day to 5 years, moving averages, Bollinger Bands, RSI and key figures for any NSE stock |
| **Why did it move?** | What was published around a stock's move, next to its sector and the market. Says so when no clear reason is found |
| **AI summary** | A reading of the chart under every stock, with the evidence for and against |
| **AI assistant** | Answers questions about stocks, funds, news and your own holdings, and lists its sources |
| **Scanner** | Finds RSI, MACD, moving-average, volume and breakout patterns in the Nifty 50 or your own stocks, says what each means, and shows trend, volume, 52-week range and coming dates for every stock |
| **Signals** | Shows what happened after the same signal in the past, compared with the stock's usual return |
| **Radar** | Bulk and block deals, filings, insider trades and results reported to NSE |
| **News** | Market headlines with an AI reading of their tone |
| **Events** | Results, dividends, board meetings and ex-dates that companies have announced, for your stocks or all of them |
| **Portfolio** | Stocks and mutual funds with current value and returns, a watchlist, and import of a holdings file from Zerodha, Groww and other brokers |
| **Portfolio check** | How much sits in one share or sector, and how your shares did next to the Nifty 50 |
| **Alerts** | Price alerts while the app is open |

Every price shows its source and whether it is live, delayed or end of day.

![Stock page with price chart, averages and volume](docs/images/stock.png)

## How it works

```
Browser ── Next.js (Vercel) ──┬── Firebase: sign-in, holdings, watchlist, chat history
                              │
                              └── FastAPI (Hugging Face Spaces)
                                    ├── Market data: NSE website, Yahoo Finance, mfapi.in
                                    ├── News: ET Markets, Mint, BusinessLine, SEBI and RBI feeds
                                    └── AI: Sarvam first, then Groq and other free providers
```

My Day, "Why did it move?", events and the portfolio check are lookups and fixed rules. They use no AI.

The AI model never calculates prices or indicators. It calls Python tools for the numbers and explains the results:

| Tool | Provides |
|---|---|
| `price_fetch` | Latest price of a stock or index |
| `chart_pattern` | Indicators, patterns and past evidence |
| `opportunity_radar` | Deals, filings, insider trades and results |
| `news_rag` | Related headlines from Mint, BusinessLine, SEBI and RBI |
| `mutual_fund_lookup` | Fund NAV and past returns |

**Built with:** Next.js 15, React 19, TypeScript, Tailwind CSS, Lightweight Charts, SWR, FastAPI, LangChain, FAISS, Firebase Auth and Firestore.

## Run it locally

You need Python 3.11 or newer, Node.js 20 or newer, a [Firebase](https://console.firebase.google.com/) project and at least one AI key ([Sarvam](https://www.sarvam.ai/) or [Groq](https://console.groq.com/)).

**1. Firebase**
- Turn on Google and Email/Password under **Authentication → Sign-in method**.
- Create a Firestore database, then publish the rules in [`firestore.rules`](firestore.rules).
- Add a web app and keep its config for step 3.

**2. Backend**

```bash
git clone https://github.com/Adithya-5369/marketvalve.git
cd marketvalve/backend
python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
```

Create `backend/.env`:

```env
FIREBASE_PROJECT_ID=your_project_id
SARVAM_API_KEY=your_key
GROQ_API_KEY=your_key
```

```bash
uvicorn main:app --port 8000     # API docs at http://localhost:8000/docs
```

**3. Frontend**

Create `frontend/.env.local`:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_FIREBASE_API_KEY=
NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN=
NEXT_PUBLIC_FIREBASE_PROJECT_ID=
NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET=
NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID=
NEXT_PUBLIC_FIREBASE_APP_ID=
```

```bash
cd frontend
npm ci
npm run dev                      # http://localhost:3000
```

All settings are listed in [CONTRIBUTING.md](CONTRIBUTING.md#configuration-backend-env). Never commit `.env` files.

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest -p no:anyio
```

```bash
cd frontend
npm run typecheck
npm test                         # needs Node.js 22.18 or newer
npm run build
```

## Project structure

```
backend/
  main.py          API routes
  marketdata/      Data providers, cache and freshness labels
  analytics/       Signals and their past evidence, My Day, portfolio check
  agents/          AI assistant and model routing
  tools/, rag/     Tools the assistant can call, news search
  security/        Sign-in checks and rate limits
frontend/          Next.js app
tests/firestore/   Security-rule tests
docs/              Design notes and decisions
```

## Documentation

| Document | Contents |
|---|---|
| [CONTRIBUTING.md](CONTRIBUTING.md) | Commands, project rules and settings |
| [Roadmap](docs/ROADMAP.md) | Priorities and decisions |
| [AI architecture](docs/AI_ARCHITECTURE.md) | Models, limits and costs |
| [Data sources](docs/DATA_SOURCES.md) | Where data comes from and its terms of use |
| [Compliance](docs/COMPLIANCE.md) | SEBI and privacy notes, feature flags |
| [Security](docs/SECURITY.md) | Controls and open items |
| [Infrastructure](docs/INFRASTRUCTURE.md) | Hosting and capacity |

## Team

- **Adithya Sai Srinivas Mutta:** development, AI and architecture
- **Sasanka:** testing and ideas

## License

All rights reserved. The code may be viewed for learning and reference only. See [LICENSE](frontend/LICENSE).
