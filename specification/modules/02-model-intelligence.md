# M02 — Model intelligence engine

**Purpose:** The single model router every agent uses. It works with free open-weight models across OpenRouter, Groq, the NVIDIA API Catalog and Ollama, picks the best available model for each task, survives failures and quota exhaustion, never runs a model that isn't free, and keeps token use down.
**Sources:** **Prompt 3 "Multi-Model Intelligence Engine"** (given 2026-12-11); Prompt 1 objectives 2–6; Prompt 4; Prompt 7 §5–6; the operator's requirements (2026-12-11).
**Tasks:** [../tasks/module-02-model-intelligence.md](../tasks/module-02-model-intelligence.md)
**Status:** 20 of 25 tasks verified. All of Prompt 3 is implemented and tested against simulated providers. Open:
- Explicit prompt-cache markers (T16, partial).
- The `models check` command (T17).
- Enable/disable models at runtime (T24).
- Official credentials (T18, PENDING) and live adapter verification (T25, blocked).

## Components
| File | Role |
|---|---|
| `providers/registry.py` | Config: providers (`kind`, env var names, `local`), models (capabilities, context, tool calling, coding and reasoning skill, tier, limits), allowlist, budgets. FREE_ONLY `eligibility()`. Version and diff for hot reload. |
| `providers/adapters.py` | One adapter per provider kind: chat call, model listing (availability, verified pricing, context, tools), quota, rate-limit headers. `classify()` maps HTTP and transport failures to error kinds. |
| `providers/router.py` | `ModelRouter.complete(RouteRequest)`: complexity, budgets, filters, ranking, attempts with fallback, backoff with jitter, circuit breakers, proactive rate limits, summarization fallback, catalog refresh, per-model statistics. |
| `providers/context.py` | Token estimation, duplicate removal, relevant-file retrieval, compression, budget fitting, conversation summarization. |
| `agents/runner.py` | The single caller: builds a compact, de-duplicated, budget-fitted prompt; classifies complexity; validates the output and reports its validity back to the router. |

## Request flow
1. **Classify** the task as SIMPLE, MEDIUM, COMPLEX or CRITICAL. A planner-assigned value wins.
2. **Check budgets:** shared, project, task and role. If one would be exceeded, raise `budget_exhausted`, which blocks the project without using a retry.
3. **Filter** models by:
   - configured provider; local-only for confidential projects
   - capability and minimum tier
   - tool calling
   - **FREE_ONLY eligibility**
   - catalog availability
   - not unsupported
   - context fit, including limits learned from context-length errors
   - provider and model circuit
   - quota not exhausted, no cooldown
   - proactive rpm, tpm, rpd and tpd
4. **Rank:**
   - SIMPLE and MEDIUM: cheapest adequate model first.
   - COMPLEX and CRITICAL: strongest coding or reasoning skill first.
   - Then historical performance (schema-valid outputs and call success per model and role), then latency against the deadline.
5. **Attempt** in order. Each attempt re-fetches the model's config by key and re-checks every static rule (a hot reload can only narrow choices). Failures update the model's state by error kind, and the **same** request (instructions, context, checkpoint, output format) moves to the next model.
6. **Repeat on transient failure:** if everything failed transiently, retry in bounded rounds with exponential backoff and jitter. If no model can take the context, summarize the conversation and retry.
7. **Record** every attempt in `model_calls`: provider, model, eligibility basis, complexity, role, tokens (ACTUAL or ESTIMATED, plus cached), latency, error kind, and output validity once the agent reports it.

## FREE_ONLY rules (D12)
| Basis | Accepted when |
|---|---|
| `allowlist` | The model is on the competition allowlist. In competition mode with an allowlist set, **only** these run |
| `provider_pricing` | The provider's catalog shows zero prompt and completion price (OpenRouter) |
| `local_provider` | `kind: ollama` or `local: true` (no billing possible) |
| `operator_attested` | `free: true` **and** the provider publishes no pricing (Groq, NVIDIA, generic) |
| blocked | banned family (Claude, GPT, o-series) · paid per provider pricing · unverifiable (including OpenRouter before its pricing has been fetched) · not on the allowlist · mock provider in competition mode |

## Provider facts used (provider docs, checked 2026-12-11)
- **OpenRouter:** pricing values are strings (`"0"` means free). `/key` returns `free_model_daily_requests` and `limit_remaining`. 402 means a negative balance. Its own 429s carry `X-RateLimit-Reset` in epoch milliseconds. Usage includes `prompt_tokens_details.cached_tokens`.
- **Groq:** base URL `…/openai/v1`. `x-ratelimit-remaining-requests` counts requests **per day**; `x-ratelimit-remaining-tokens` counts tokens **per minute**. Resets are written like `2m59.56s`. A 429 carries `retry-after` in seconds.
- **NVIDIA:** `POST /v1/chat/completions` at `integrate.api.nvidia.com`. The model listing, auth header and rate headers are **not documented**, so availability is treated as unknown and Bearer auth is assumed. To be confirmed in M02-T25.
- **Ollama:** OpenAI-compatible under `/v1` (the key is ignored). Models via `/api/tags`; context window via `/api/show` → `model_info["<arch>.context_length"]`. Whether non-streaming usage counts are returned isn't documented, so FactoryX falls back to ESTIMATED.

## Dependencies
M01. M03-T07 (the planner assigning complexity) improves routing but isn't required.

## Credentials
See **M02-T18**. Not needed for development: tests simulate the providers, and the `mock` provider runs demos. Needed for live adapter verification (M02-T25) and real-model runs, ideally now, and at the latest before M05. A local Ollama install allows real runs with no organizer credentials.

## Completion criteria
Every task is `[x]` except T18 and T25, which are blocked on outside input. `GET /api/models` shows each model's eligibility basis, availability, circuit, rate and quota state and usage.
