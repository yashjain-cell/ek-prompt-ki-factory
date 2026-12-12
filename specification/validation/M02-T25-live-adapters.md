# M02-T25: live adapter verification (2026-12-11)

Run with real free-tier keys through FactoryX's own adapters (`make_adapter`), FREE_ONLY on.

| Provider | Listing (`/models`) | Free check | Chat | Usage counts | Rate-limit info |
|---|---|---|---|---|---|
| Groq | 11 models, `context_window` present | operator attested (`free: true`) | 200 | yes | `x-ratelimit-{limit,remaining,reset}-{requests,tokens}` present and parsed |
| OpenRouter | 429 models, 11 `:free` | **verified from pricing** (`provider_pricing`) | 200 | yes | no headers on success; `/key` gives `free_model_daily_requests` (50/day on this key) |
| NVIDIA | 33 models (`/models` exists, Bearer auth) | operator attested | 200 (kimi-k3.1-pro gave one 503; router fails over) | yes | none on success |
| Ollama | not verified: not installed | | | | |

Findings:
- No adapter behaved differently from its docs, so no code changes.
- `gpt-oss-*` (Groq's main models) is blocked by the competition ban list, as intended.
- Rejected from the config: `z-ai/glm-5.3-flash` (timed out at 90 s), `stepfun-ai/step-5-preview` (empty content), `google/gemma-4-31b-it:free` (429 upstream), `mistral-large-4` (30 s per reply).
