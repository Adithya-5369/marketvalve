# AI Copilot architecture

## Pipeline

1. **Endpoint:** `POST /chat`. The request is validated (message up to 2,000 characters, history up to 40 turns, portfolio up to 100 items). The caller's identity is verified and rate limits apply: `MV_CHAT_PER_10MIN` and `MV_CHAT_PER_DAY`.
2. **Agent:** `agents/market_agent.py`. A tool-calling loop of up to 6 steps.
   - Tool results are wrapped in `<tool_data>` fences and treated as untrusted.
   - The model's final answer is used directly. A second "synthesis" call happens only when the step budget runs out.
3. **Router:** `agents/llm_router.py`. It uses OpenAI-compatible providers in the order set by `MV_LLM_ORDER` (default `sarvam,groq`).
   - Each provider has a circuit breaker.
   - Providers marked `private_ok=False` (free tiers that may train on inputs, e.g. Gemini "Unpaid Services") are skipped whenever the request carries portfolio data or chat history.
   - If no provider answers, the user gets an explicit "AI unavailable" message, never a made-up one.
4. **Tools:** deterministic Python. All numbers come from here.

| Tool | Data | Notes |
|---|---|---|
| `price_fetch` | `marketdata.service` (same cache and contract as `/quote`) | States source, as-of time and freshness |
| `chart_pattern` | 1-year daily bars, `ta` indicators | Indicators are checked against reference formulas in `tests/test_indicators.py`. Event-study "backtests" are causal and flag low samples. |
| `mutual_fund_lookup` | AMFI NAV history (mfapi.in) | Date-based trailing returns. Does not rank or recommend. |
| `news_rag` | ET RSS headlines in FAISS (MiniLM embeddings) | Index built once at startup (stale: R2) |
| `opportunity_radar` | NSE disclosures | Uses its own NSE sessions and its own Sarvam call for sentiment (R2) |

## Provider facts (verified 2026-12-14)

| Provider | Free? | Limits | Privacy | Role |
|---|---|---|---|---|
| Sarvam (`sarvam-105b`) | ₹100 one-time credit, then paid | ₹10 / ₹25 per 1M tokens (in / out) | — | Primary (existing) |
| Groq (`openai/gpt-oss-120b`) | Yes | About 10 RPM and 100 RPD; check your console | No training on inputs | Fallback |
| OpenRouter `:free` | Yes | 20 RPM; 50 per day (1,000 per day after $10 of lifetime credit) | Varies by upstream | Public, non-private queries only |
| Gemini API free | Yes | Per-project, shown in AI Studio | Free-tier prompts may train models and be human-reviewed; no users under 18; paid tier only for EEA/UK/CH | Public, non-private queries only |
| Ollama (local) | Yes | Your hardware | Fully private | Self-host option (not yet wired) |

## Persistence

- Chat history: Firestore `users/{uid}/data/chat_main` and `chat_mini`, last 100 messages, with a localStorage mirror.
- Portfolio is read from the user's Firestore documents at question time and sent to the agent as `<user_holdings>`.

## Next steps (from ROADMAP)

- Deterministic fast path for simple intents (no LLM).
- Streaming responses (SSE) with a stop control.
- Multiple conversations.
- An evaluation set of Indian-market questions with expected tool calls and numbers (`docs/AI_EVALUATION.md` will be created with the harness).
