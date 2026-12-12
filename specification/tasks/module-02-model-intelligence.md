# M02 — Model intelligence engine: tasks

Spec: [../modules/02-model-intelligence.md](../modules/02-model-intelligence.md). Sources: **Prompt 3 "Multi-Model Intelligence Engine"** (given 2026-12-11); Prompt 1 objectives 2–6; Prompt 4 ("central Model Intelligence Engine"); Prompt 7 §5–6 (data); the operator's model-configuration requirements (2026-12-11).

Test files: `tests/test_router.py` (27 tests), plus the router-related tests in `tests/test_orchestrator.py` and `tests/test_workspace_and_reload.py`.

### [x] M02-T01 — Configurable model registry with the full model profile
- **Description:** `models.json` lists providers and models.
  - **Each provider:** `kind`, the names of the env vars holding its URL and key, and a `local` flag.
  - **Each model:** id, provider, family, `free` (operator attestation), tier (cost class), capabilities, context window, tool calling, coding skill (1–5), reasoning skill (1–5), and `limits` (rpm, rpd, tpm, tpd).
  - **Nothing is hardcoded:** no keys, model ids or URLs in code.
- **Outcome:** Prompt 3 "Model registry" (static part). New providers and models are added through config only.
- **Depends on:** M01-T03
- **Verification:** `tests/test_router.py::test_free_only_eligibility_rules`, `::test_allowlist_overrides_catalogue`. `models.example.json` loads (checked 2026-12-11).

### [x] M02-T02 — FREE_ONLY execution policy
- **Description:** A model may only run if it's free on one of these grounds:
  - **Competition allowlist.**
  - **Provider pricing:** OpenRouter's pricing shows prompt and completion price `"0"`.
  - **Local provider:** Ollama, or a provider marked `local`.
  - **Operator attestation:** `free: true`, accepted **only** for providers that publish no pricing (Groq, NVIDIA, generic).
  
  Rules:
  - Freeness is never inferred from the name (`:free` in an id proves nothing).
  - When pricing can be checked but hasn't been seen yet, the model is blocked.
  - When provider pricing says a model is paid, it's blocked even if the operator marked it free.
  - Claude, GPT and o-series models are banned in competition mode.
  - Eligibility is checked again against the **current** config immediately before every execution.
  - The basis for each decision (`eligibility`) is recorded with every request, alongside provider and model.
- **Outcome:** Prompt 3 "Strict free-model enforcement", every bullet.
- **Depends on:** M02-T01
- **Verification:** `tests/test_router.py::test_free_only_eligibility_rules`, `tests/test_workspace_and_reload.py::test_reload_cannot_widen_an_in_flight_call`, `tests/test_units.py::test_registry_policy_basics`.

### [x] M02-T03 — Competition allowlist overrides the default catalogue
- **Description:** The allowlist can live in `models.json` or in a separate file (`FACTORYX_MODEL_ALLOWLIST`); the file replaces the inline list. Entries are `provider:id` strings, or objects that can override fields or add models missing from `models.json`. In competition mode, only allowlisted models run.
- **Outcome:** The organizers' list is enforced exactly.
- **Depends on:** M02-T02
- **Verification:** `tests/test_router.py::test_allowlist_overrides_catalogue`.

### [x] M02-T04 — Independent provider adapters: OpenRouter, Groq, NVIDIA, Ollama (plus generic and mock)
- **Description:** One adapter per provider kind, covering URL layout, model listing, pricing, quota and rate-limit headers. Each follows the provider's **documented** contract (checked 2026-12-11; notes at the top of `providers/adapters.py`). Anything undocumented is treated as *unknown*, never assumed. A provider is active only when it's configured.
- **Outcome:** Prompt 3 "Provider architecture".
- **Depends on:** M02-T01
- **Verification:** `tests/test_router.py::test_catalogue_refresh_per_adapter`, `::test_provider_rate_headers` (simulated HTTP matching the docs).
- **Notes:** Testing against live endpoints is tracked separately in M02-T25, which needs credentials.

### [x] M02-T05 — Dynamic availability refresh
- **Description:** `router.refresh()` reads each provider's catalog (availability, verified pricing, context window, tool support) and quota information. It runs at startup and every `FACTORYX_MODEL_REFRESH_SECONDS`, and can be triggered with `POST /api/models/refresh`. A model the provider doesn't list is marked unavailable. A provider with no listing stays *unknown* and isn't blocked.
- **Outcome:** Prompt 3: "refresh model availability dynamically where provider APIs support it".
- **Depends on:** M02-T04
- **Verification:** `tests/test_router.py::test_catalogue_refresh_per_adapter`; real-process smoke (`last_refresh` set at startup, `/api/models/refresh` answered).

### [x] M02-T06 — Task complexity classification
- **Description:** SIMPLE, MEDIUM, COMPLEX or CRITICAL. A complexity assigned by the planner always wins. Otherwise it's derived deterministically: risk keywords (auth, security, payment, migration, concurrency…) mean CRITICAL; planning and architecture are COMPLEX; analysis and review are MEDIUM; coding tasks depend on scope (files and acceptance criteria).
- **Outcome:** Prompt 3 "Intelligent routing", first part.
- **Depends on:** —
- **Verification:** `tests/test_router.py::test_complexity_classification`; real-process smoke (analyst MEDIUM, planner COMPLEX, coder SIMPLE).

### [x] M02-T07 — Intelligent routing
- **Description:**
  - **Hard filters:** capability, minimum tier, context window (including limits learned from context-length errors), tool calling, availability, circuit state, rate-limit and quota state, budgets.
  - **Ranking for SIMPLE and MEDIUM:** a model that meets the skill bar comes first, then the cheapest tier, then historical performance.
  - **Ranking for COMPLEX and CRITICAL:** the strongest coding skill (for coding roles) or reasoning skill (for other roles) first, then historical performance.
  - **Historical performance:** the rate of schema-valid outputs and call success, per model and role.
  - **Deadline:** models slower than the deadline go last.
- **Outcome:** Prompt 3: route by coding and reasoning capability, context, tool calling, availability, rate limits, history, token budget and deadline; cheap models for simple tasks, strong ones for complex tasks.
- **Depends on:** M02-T06
- **Verification:** `tests/test_router.py::test_routes_cheap_models_to_simple_and_strong_to_complex`, `::test_routing_respects_context_tools_history_and_deadline`.

### [x] M02-T08 — Automatic fallback, handing over the same request
- **Description:** Failures are classified as:
  - 429 rate limit
  - quota exhaustion (429 quota message, or 402)
  - timeout
  - outage (5xx or a connection error)
  - unsupported operation (404, "not supported")
  - context length (400 with a context message)
  - auth (401 or 403)
  - bad request
  - invalid response
  
  Each kind updates the model's state in its own way, and the **identical** request moves to the next compatible model: instructions, repository context, the `checkpoint` (previous verified steps) and the required output format.
- **Outcome:** Prompt 3 "Automatic fallback", all six failure kinds, and the handover.
- **Depends on:** M02-T07
- **Verification:** `tests/test_router.py::test_fallback_transfers_the_same_request` (9 cases), `::test_exhausted_model_is_skipped_until_reset`, `::test_auth_failure_opens_the_whole_provider`.
- **Notes:** The router carries any checkpoint it's given. The orchestrator doesn't yet *produce* checkpoints from earlier attempts; that comes with attempt persistence (M04-T22).

### [x] M02-T09 — Exponential backoff with jitter, bounded retries
- **Description:** When every candidate fails transiently, the router retries in up to `FACTORYX_ROUTER_MAX_ROUNDS` extra rounds, waiting `base·2^n·(0.5–1.0 jitter)` (capped) between them. Non-transient failures aren't retried. Task-level retries stay bounded by `FACTORYX_MAX_RETRIES`.
- **Outcome:** Prompt 3: "exponential backoff with jitter … bounded retries".
- **Depends on:** M02-T08
- **Verification:** `tests/test_router.py::test_backoff_with_jitter_and_bounded_rounds`, `::test_non_transient_failure_is_not_retried`.

### [x] M02-T10 — Circuit breakers
- **Description:**
  - **Per model:** after N consecutive failures (timeout, outage or invalid response) the circuit opens. The open period doubles each time it reopens, up to 600s. After that, a single trial request is let through (half-open); success closes the circuit and failure reopens it.
  - **Per provider:** an auth failure opens the whole provider's circuit.
- **Outcome:** Prompt 3: "circuit breakers".
- **Depends on:** M02-T08
- **Verification:** `tests/test_router.py::test_circuit_breaker_opens_and_half_opens`, `::test_auth_failure_opens_the_whole_provider`.

### [x] M02-T11 — Quota tracking and exhaustion handling
- **Description:** Quota information comes only from what providers actually expose: Groq's `x-ratelimit-remaining-*` and reset headers, OpenRouter's `X-RateLimit-Reset` on its own 429s, and OpenRouter's `/key` data (`free_model_daily_requests`, `limit_remaining`). An exhausted model is skipped until its reset time, or a configurable fallback period if no reset is given. Remaining quota is reported **only** as the provider gave it; otherwise it's `null`.
- **Outcome:** Prompt 3: "quota information where exposed", and "never invent remaining quota".
- **Depends on:** M02-T04
- **Verification:** `tests/test_router.py::test_provider_rate_headers`, `::test_exhausted_model_is_skipped_until_reset`, `::test_catalogue_refresh_per_adapter`, `::test_token_accounting_actual_estimated_cached` (`provider_reported_remaining` is None).

### [x] M02-T12 — Proactive rate limiting
- **Description:** Configured `limits` per model: `rpm` and `tpm` (sliding one-minute window, kept in memory) and `rpd` and `tpd` (counted from `model_calls` since the start of the day). A model at its limit is skipped before any request is sent.
- **Outcome:** Fewer 429s; free quotas are respected.
- **Depends on:** M02-T01
- **Verification:** `tests/test_router.py::test_proactive_rate_limits`.

### [x] M02-T13 — Token budgets: shared, per project, per task, per agent, per model
- **Description:** `budgets` in config: `shared_tokens_per_day`, `per_project_tokens`, `per_task_tokens` and `per_role_tokens` (per agent role, per project), plus a per-model daily cap through `limits.tpd`. Each check counts the prompt plus the reserved output. A per-model limit means falling back to another model. Any other budget means **BLOCKED** (`budget_exhausted`), released without using up a retry, for the operator to decide.
- **Outcome:** Prompt 3: shared, per-model, per-task and per-agent budgets.
- **Depends on:** M02-T14
- **Verification:** `tests/test_router.py::test_budgets`, `tests/test_orchestrator.py::test_budget_exhaustion_blocks_without_burning_attempts`.

### [x] M02-T14 — Token accounting: ACTUAL vs ESTIMATED
- **Description:** Provider-reported usage is used when it's present and labelled ACTUAL. Otherwise tokens are estimated (chars/4) and labelled ESTIMATED. Cached prompt tokens are recorded (`prompt_tokens_details.cached_tokens`). Failed calls record no tokens.
- **Outcome:** Prompt 3 "Token optimization", first two bullets.
- **Depends on:** M02-T04
- **Verification:** `tests/test_router.py::test_token_accounting_actual_estimated_cached`, `::test_mock_provider_is_labelled_and_never_in_competition`.

### [x] M02-T15 — Context optimization
- **Description:**
  - **Compact prompts:** compact JSON instead of indented.
  - **Duplicate context detection:** repeated long strings become references to their first occurrence.
  - **Relevant-file retrieval:** coding tasks get the top files related to the task, beyond those the plan listed.
  - **Context compression:** compressible fields (repository snapshot, analysis, file list) are shrunk to fit the largest usable model. File contents an agent may rewrite are never compressed.
  - **Conversation summarization:** when no model can fit the messages, the middle turns are summarized with a SIMPLE-complexity call.
- **Outcome:** Prompt 3: context compression, duplicate context detection, relevant-file retrieval, conversation summarization.
- **Depends on:** M02-T07
- **Verification:** `tests/test_router.py::test_context_optimization_helpers`, `::test_conversation_summarization_when_context_too_small`. The pipeline tests exercise retrieval inside `run_code_task`.

### [?] M02-T16 — Prompt caching where supported
- **Description:** Use provider prompt caching where it's available.
- **Outcome:** Lower token cost for repeated prefixes.
- **Depends on:** M02-T15
- **Verification:** `tests/test_router.py::test_token_accounting_actual_estimated_cached` (cached-token accounting).
- **Notes:** **Done:** the system prompt is a stable, identical prefix per role, which suits providers that cache automatically, and cache hits are recorded. **Not done:** explicit cache markers (`cache_control`) for OpenRouter models that only cache when asked. Add them once the official models are known and turn out to need it.

### [ ] M02-T17 — Model availability check command
- **Description:** `python -m factoryx models check` and `POST /api/models/check` send one tiny request to each configured model and report reachability, auth, eligibility, latency, and whether usage is reported. Actual tokens are recorded.
- **Outcome:** Credentials and models can be validated in seconds once they're supplied.
- **Depends on:** M02-T04
- **Verification:** Test against the mock provider; manual run against real credentials (M02-T18).

### [?] M02-T18 — ★ Configure official buildathon models and provider credentials
- **Status:** **PARTIAL (2026-12-11).** Configured with self-obtained free keys: Groq (qwen3.8-27b), OpenRouter (nemotron-3-ultra :free, verified free from pricing), NVIDIA (nemotron-3-ultra, kimi-k3.1-pro, minimax-m3.1-flash, laguna-xs-2.1). All 6 usable under FREE_ONLY. Still to do: swap in the organizers' official model list when it arrives (edit `models.json`, then `POST /api/config/reload`).
- **When credentials are needed:**
  - **Not needed** for any development work. Every automated test uses simulated providers.
  - **First needed** for the real-model checks: M02-T25 (live adapter verification), M04-T24 (real coding run) and M03-T17 (requirement-to-execution demo). That's **as soon as possible now that M02 is built**, and at the latest before M05: real models produce messier JSON than fakes, and prompts need tuning before the quality gates can be trusted.
  - **Hard requirement** at **M10** (final validation and buildathon dry run).
  - **Shortcut:** an Ollama install on this machine allows real (local, free) runs **today**, with no organizer credentials.
- **What to get from the organizers:**
  1. The permitted model list (exact ids, per provider).
  2. For each provider: which one it is (OpenRouter, Groq, NVIDIA, other), the base URL, and the API key. If it's none of the four and not OpenAI-compatible, a new adapter is needed (a small class in `providers/adapters.py`).
  3. Rate limits and quotas per model (rpm, rpd, tpm, tpd), which go into `limits`.
  4. Context window per model, and whether tool calling is supported.
  5. Whether responses include `usage`. If not, FactoryX records ESTIMATED tokens.
  6. The competition allowlist as a file (it can go straight into `FACTORYX_MODEL_ALLOWLIST`).
  7. The competition reporting endpoint and format (M08-T03).
- **How to configure it (no code changes):**
  1. Put secrets in `.env`, e.g. `GROQ_BASE_URL=https://api.groq.com/openai/v1` and `GROQ_API_KEY=…`. Never put them in `models.json`.
  2. In `models.json`, set the provider's `kind`: `openrouter`, `groq`, `nvidia`, `ollama`, or `openai` for any other compatible API. See `models.example.json`.
  3. Add one entry per model: `id`, `provider`, `tier`, `coding`, `reasoning`, `capabilities`, `context_tokens`, `tool_calling`, `limits`.
     - **OpenRouter:** leave `free` out; it's verified from pricing.
     - **Groq and NVIDIA:** set `"free": true` only if the organizers confirm it, or rely on the allowlist.
  4. Point `FACTORYX_MODEL_ALLOWLIST` at the organizers' allowlist file.
  5. Apply with `POST /api/config/reload`, then `POST /api/models/refresh`.
- **Validating free-model eligibility:**
  - `GET /api/models` shows `free_eligible` and the `eligibility` basis for each model.
  - Anything showing `free_eligibility_unverified`, `paid_per_provider_pricing`, `not_in_allowlist` or `banned_family` will never run.
- **Testing availability:**
  - `GET /api/health` should show `status: ok`.
  - `GET /api/models` shows `available`, `circuit` and `provider_quota` for each model.
  - Then run `models check` (M02-T17).
- **Verifying automatic switching:**
  - Use a bad key for one provider (auth opens its circuit) or set `limits.rpm: 1` on a model, then run a project.
  - The `model.fallback` events and each task's `evidence.fallback_chain` show the switch, and `model_calls` holds every attempt with its `error_kind`.
- **Depends on:** M02-T17 (recommended before onboarding).
- **Verification:** Health is `ok`, `models check` passes for every official model, and one full real-model project run completes (M10-T01).

### [x] M02-T19 — Built-in mock provider, clearly labelled
- **Description:** `kind: "mock"` returns canned, schema-valid outputs per role, offline. Every mock call is recorded with `mock=1`. Task evidence carries `mock: true`; usage is ESTIMATED. Files it writes say they weren't AI-generated. It's **refused in competition mode**.
- **Outcome:** Development and demos without credentials, never confusable with real AI output.
- **Depends on:** M02-T04
- **Verification:** `tests/test_router.py::test_mock_provider_is_labelled_and_never_in_competition`; real-process smoke on 2026-12-11 (full pipeline to `BLOCKED @ TESTING` on a scratch repo; refused under competition mode).

### [x] M02-T20 — One common interface for every agent
- **Description:** `ModelRouter.complete(RouteRequest)` is the only way any agent reaches a model. `agents/runner.run_agent` is the single caller: it builds the request (role, capability, complexity, budgets, checkpoint), validates the output and reports whether it was valid.
- **Outcome:** Prompt 3: "usable by every agent through one common interface".
- **Depends on:** M02-T07
- **Verification:** Code inspection: no other code path sends chat requests (`grep "chat/completions"` finds only `adapters.py`). All the agent pipeline tests go through it.

### [x] M02-T21 — Per-model statistics API
- **Description:** `GET /api/models` reports, per model: eligibility and its basis, configured, availability, circuit, rate-limited and quota-exhausted time remaining, latency, last error, request counts, input and output tokens (actual and estimated), limits, provider-reported remaining, provider quota, context and tool calling.
- **Outcome:** Prompt 3 registry fields (live part); data for Prompt 7 §5.
- **Depends on:** M02-T14
- **Verification:** `tests/test_router.py::test_token_accounting_actual_estimated_cached`, `::test_catalogue_refresh_per_adapter` (through `router.stats()`); real-process smoke (`/api/models`).

### [x] M02-T22 — Safe configuration hot reload
- **Description:** Validate, then swap; versioned and audited. A reload can only narrow choices: each attempt re-fetches the model's config by key and re-checks it. Policy mode is fixed until restart.
- **Outcome:** Model and provider changes without a restart.
- **Depends on:** M02-T01
- **Verification:** `tests/test_workspace_and_reload.py::test_reload_cannot_widen_an_in_flight_call`, `::test_reload_rejects_invalid_config_and_keeps_old`, `::test_blocked_on_missing_model_needs_fix_then_resumes`, `::test_dotenv_reload_semantics`.

### [x] M02-T23 — Confidential projects use local providers only
- **Description:** `confidential` projects only route to providers marked `local` or `kind: ollama`.
- **Outcome:** Client code never goes to an external provider.
- **Depends on:** M02-T02
- **Verification:** `tests/test_orchestrator.py::test_no_model_blocks_without_burning_attempts`.

### [ ] M02-T24 — Enable and disable models at runtime
- **Description:** An audited API to disable or enable a model or provider without editing files. The setting is persisted and applies to new requests.
- **Outcome:** Prompt 7 §5 controls.
- **Depends on:** M02-T22
- **Verification:** API test: a disabled model is never selected; the action is audited.

### [?] M02-T25 — Live verification of each adapter against real endpoints
- **Description:** With real credentials, confirm each adapter against its live API: model listing fields, pricing (OpenRouter), rate-limit headers (Groq), whether NVIDIA has a `/models` endpoint and which auth header it uses, and whether Ollama's OpenAI-compatible responses include usage counts. Adjust any adapter whose live behaviour differs from its docs.
- **Outcome:** The adapters are proven against the real services, not only against their docs.
- **Depends on:** M02-T18 (blocked). Ollama can be verified as soon as it's installed locally.
- **Verification:** A recorded check per provider in `specification/validation/`. Done for Groq, OpenRouter and NVIDIA: `specification/validation/M02-T25-live-adapters.md`. Ollama still to do.
