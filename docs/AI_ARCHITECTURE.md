# AI Copilot architecture

## Pipeline

1. **Endpoint:** `POST /chat`.
   - The request is validated: message up to 2,000 characters, history up to 40 turns, portfolio up to 100 items.
   - A verified Firebase sign-in is **required** unless `MV_AUTH_MODE=off` (local development). Anonymous callers get 401.
   - Rate limits: `MV_CHAT_PER_10MIN` and `MV_CHAT_PER_DAY`, per user.
2. **Fast path:** `agents/fast_path.py`. Simple lookups never reach an LLM and spend no quota:
   - "price of X", "X share price", "nifty level", "nav of <fund>".
   - The answer is the tool output plus its sources, marked `deterministic: true` with `model_providers: []`.
   - Anything ambiguous falls through to the agent.
3. **Response cache:** identical questions without portfolio or history share one answer for 5 minutes. Only successful answers are cached.
4. **Agent:** `agents/market_agent.py`. A tool-calling loop of up to 6 steps.
   - Tool results are wrapped in `<tool_data>` fences and treated as untrusted.
   - The system prompt's scope rules follow the `ai_suggestions` flag (see `COMPLIANCE.md`).
   - Every response carries a `disclaimer`.
5. **Router:** `agents/llm_router.py`. Free providers first, all OpenAI-compatible. For each call, a provider is skipped when:
   - it has no key or model configured;
   - the request carries private context (portfolio or chat history) and the provider is `private_ok=False`;
   - its local daily budget is used up (`<NAME>_DAILY_REQUESTS` overrides the default);
   - it answered 429 recently (cool-down from `Retry-After`, or 90 s doubling on repeats);
   - its circuit breaker is open.

   If no provider answers, the user gets an explicit "AI unavailable" message, never a made-up answer. Usage is counted per UTC day, in memory (resets on restart).
6. **Tools:** deterministic Python. All numbers come from here.

| Tool | Data | Notes |
|---|---|---|
| `price_fetch` | `marketdata.service` (same cache and contract as `/quote`) | States source, as-of time and freshness |
| `chart_pattern` | 2-year daily bars, `ta` indicators | Indicators are checked against reference formulas in `tests/test_indicators.py`. Signals on the latest bar come with this stock's historical evidence (`analytics/signals.py`) when `signal_evidence` is on. |
| `mutual_fund_lookup` | AMFI NAV history (mfapi.in) | Date-based trailing returns. Does not rank or recommend. |
| `news_rag` | Mint, BusinessLine, SEBI and RBI headlines in FAISS (MiniLM embeddings) | Rebuilt about every 30 minutes while in use. ET Markets is left out because its terms forbid AI use (`docs/DATA_SOURCES.md`). |
| `opportunity_radar` | NSE disclosures | Headline tone goes through the router with `private_context=False` and `free_only=True`, so it never uses Sarvam. It runs in the background: `/news` returns headlines at once and fills in the tone later. |

## Providers (verified 2026-12-14/15)

Default order (`MV_LLM_ORDER`): `sarvam,groq,cloudflare,openrouter,gemini` (owner decision, 2026-12-25). A provider that returns no text and no tool call is passed over. Every question a user types counts as private, so providers with `private_ok` = no never receive one.

| Provider | Default model | Free allowance | `private_ok` | Default budget/day | Notes |
|---|---|---|---|---|---|
| Groq | `openai/gpt-oss-120b` | 10 RPM, 100 RPD, 200K TPD for the large models (check console.groq.com/settings/limits) | yes | 95 | No training on inputs. Set `GROQ_MODEL=openai/gpt-oss-20b` for a separate 100 RPD pool. |
| Cloudflare Workers AI | `@cf/qwen/qwen3-30b-a3b-fp8` | 10,000 Neurons/day, reset 00:00 UTC. About 400 requests/day at 2K in / 500 out tokens on this model. | yes | 350 | Needs `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN`. Tool calling on the OpenAI endpoint was fixed in Feb 2026. Confirm the model page lists function calling before relying on it. Data-use terms not yet read. |
| OpenRouter `:free` | none (set `OPENROUTER_MODEL`) | 20 RPM, 50/day (1,000/day after $10 lifetime credit) | **no** | 45 | Free models change often and many log prompts for training. Public questions only. |
| Gemini API free | none (set `GEMINI_MODEL`) | Per project, shown in AI Studio; resets midnight Pacific | **no** | 200 | Free-tier inputs are used to improve products and may be human-reviewed. No users under 18. |
| Sarvam | `sarvam-105b` | ₹100 one-time credit, then prepaid: ₹10 input / ₹25 output per 1M tokens, introductory until the end of 2026 | yes | 200 | First in order. Reasoning is switched off: with it on, answers hit the 2,048-token output limit and came back empty. Requests fail when the credit is used up, and the next provider answers. `SARVAM_BASE_URL` overrides the endpoint. |
| Cerebras | none | **No permanent free tier**: $5 trial credit for 30 days, card required | yes | 900 | Not in the default order. Add it to `MV_LLM_ORDER` only if you have credit. |

Ruled out: **GitHub Models** (retired 2026-07-30). **Mistral** free-plan limits and data terms could not be confirmed.

**Browser-local AI** (not wired, future option):
- **WebLLM** runs on WebGPU. Small models need 0.7–3.4 GB of VRAM (e.g. `Qwen3-1.7B-q4f16_1` about 2 GB). Function calling is still marked work in progress.
- **Chrome Prompt API** (Gemini Nano) is desktop Chrome only, and Google's docs disagree on whether the web version is stable or an origin trial.
- Both are fully private and cost nothing. They suit short explanations of tool output in the browser, not the tool-calling agent.

## Persistence

- Chat history: Firestore `users/{uid}/data/chat_main` and `chat_mini`, last 100 messages, with a localStorage mirror.
- Portfolio is read from the user's Firestore documents at question time and sent to the agent as `<user_holdings>`.

## Cost controls in the UI

- The stock page's AI summary loads automatically, once per stock until the page is reloaded. The backend also shares identical questions for 5 minutes. A failed summary is retried only on request.
- The chat input is disabled until the user signs in.

## Next steps

- Persist router usage counters (they reset on restart; harmless on one instance, wrong on several).
- Streaming responses (SSE) with a stop control.
- Multiple conversations.
- An evaluation set of Indian-market questions with expected tool calls and numbers (`docs/AI_EVALUATION.md` will be created with the harness).
