"""Provider adapters. Each knows one provider's conventions; the router treats them uniformly.

Contract notes (from provider docs, checked 2026-12-11; anything not documented is treated as unknown,
never assumed):
- OpenRouter: GET {base}/models -> data[].pricing.{prompt,completion} as strings; free = both "0"
  ("-1" = dynamic router, not free). GET {base}/key -> data.{limit_remaining, usage_daily,
  free_model_daily_requests{used,limit,remaining}}. Its own 429s carry X-RateLimit-Reset (epoch ms).
  402 = negative balance (also blocks free models). usage.prompt_tokens_details.cached_tokens.
- Groq: OpenAI-compatible under {base} (= .../openai/v1). Headers x-ratelimit-remaining-requests
  (per DAY), x-ratelimit-remaining-tokens (per MINUTE), x-ratelimit-reset-* like "2m59.56s";
  retry-after (s) on 429. GET {base}/models: id; `active`/`context_window` read only if present.
- NVIDIA API catalog: OpenAI-compatible POST {base}/chat/completions (base = .../v1). A models
  listing endpoint and rate headers are not documented: tried, failure = "unknown".
- Ollama: OpenAI-compatible at {root}/v1/chat/completions (API key ignored); models at
  {root}/api/tags (models[].name); context from POST {root}/api/show -> model_info["<arch>.context_length"].
"""
import json
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

import httpx

from .registry import Provider


@dataclass
class CatalogEntry:
    available: bool = True
    verified_free: bool | None = None       # True/False only from provider pricing data
    context_tokens: int | None = None
    tool_calling: bool | None = None


@dataclass
class RateInfo:
    cooldown_s: float | None = None         # seconds until a short (per-minute) limit clears
    exhausted_s: float | None = None        # seconds until a daily request/token quota resets
    remaining: dict = field(default_factory=dict)   # raw provider-reported remaining values


# ---------------------------------------------------------------- error classification
RATE_LIMIT, QUOTA, TIMEOUT, OUTAGE, UNSUPPORTED, CONTEXT_LENGTH, AUTH, BAD_REQUEST, INVALID_RESPONSE = (
    "rate_limit", "quota_exhausted", "timeout", "outage", "unsupported", "context_length", "auth",
    "bad_request", "invalid_response")
TRANSIENT = {RATE_LIMIT, TIMEOUT, OUTAGE, INVALID_RESPONSE}        # worth retrying after backoff

_CTX = re.compile(r"context.{0,20}(length|window)|maximum context|too many tokens|prompt is too long|"
                  r"reduce the length|max_tokens.{0,40}exceed|input.{0,20}too long", re.I)
_UNSUPPORTED = re.compile(r"not supported|unsupported|does not support|no endpoints found|model.{0,30}not (found|exist)", re.I)
_QUOTA = re.compile(r"quota|insufficient|credits|per day|daily|exceeded your", re.I)


def classify(status: int | None, text: str = "", exc: Exception | None = None) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return TIMEOUT
    if isinstance(exc, httpx.TransportError):
        return OUTAGE
    if exc is not None:
        return INVALID_RESPONSE
    if status == 402:
        return QUOTA
    if status == 429:
        return QUOTA if _QUOTA.search(text) else RATE_LIMIT
    if status in (401, 403):
        return AUTH
    if status == 404:
        return UNSUPPORTED
    if status in (400, 413, 422):
        if _CTX.search(text):
            return CONTEXT_LENGTH
        if _UNSUPPORTED.search(text):
            return UNSUPPORTED
        return BAD_REQUEST
    if status is not None and status >= 500:
        return OUTAGE
    return INVALID_RESPONSE


def parse_duration(v: str | None) -> float | None:
    """Groq-style '2m59.56s', '7.66s', '1h2m', '120ms' -> seconds."""
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        pass
    total, found = 0.0, False
    for num, unit in re.findall(r"([\d.]+)(ms|h|m|s)", v):
        found = True
        total += float(num) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[unit]
    return total if found else None


def _zero_price(v) -> bool | None:
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None
    return d == 0


# ---------------------------------------------------------------- adapters
class Adapter:
    """Generic OpenAI-compatible provider."""
    pricing_verifiable = False      # provider exposes per-model pricing we can verify against

    def __init__(self, provider: Provider, http: httpx.AsyncClient):
        self.provider, self.http = provider, http

    @property
    def api_base(self) -> str:
        return self.provider.base_url

    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.provider.api_key}"} if self.provider.api_key else {}

    async def chat(self, model_id: str, messages: list[dict], max_tokens: int, timeout: float,
                   request_meta: dict) -> httpx.Response:
        return await self.http.post(f"{self.api_base}/chat/completions", headers=self.headers(), timeout=timeout,
                                    json={"model": model_id, "messages": messages, "temperature": 0.2,
                                          "max_tokens": max_tokens})

    def rate_info(self, r: httpx.Response) -> RateInfo:
        info = RateInfo()
        if (ra := parse_duration(r.headers.get("retry-after"))) is not None:
            info.cooldown_s = ra
        return info

    async def list_models(self) -> dict[str, CatalogEntry] | None:
        """None = provider gives no usable listing (availability unknown, nothing is blocked)."""
        r = await self.http.get(f"{self.api_base}/models", headers=self.headers(), timeout=30)
        if r.status_code != 200:
            return None
        return {m["id"]: CatalogEntry() for m in r.json().get("data", []) if isinstance(m, dict) and "id" in m}

    async def quota(self) -> dict | None:
        return None


class OpenRouterAdapter(Adapter):
    pricing_verifiable = True

    def rate_info(self, r):
        info = super().rate_info(r)
        reset = r.headers.get("x-ratelimit-reset")
        if r.status_code == 429 and reset and reset.isdigit():          # epoch milliseconds
            info.cooldown_s = max(0.0, int(reset) / 1000 - time.time())
        if r.headers.get("x-ratelimit-remaining") is not None:
            info.remaining["requests"] = r.headers["x-ratelimit-remaining"]
        return info

    async def list_models(self):
        r = await self.http.get(f"{self.api_base}/models", headers=self.headers(), timeout=30)
        if r.status_code != 200:
            return None
        out = {}
        for m in r.json().get("data", []):
            pricing = m.get("pricing") or {}
            p, c = _zero_price(pricing.get("prompt")), _zero_price(pricing.get("completion"))
            free = None if p is None or c is None else (p and c)
            params = m.get("supported_parameters")
            out[m["id"]] = CatalogEntry(
                verified_free=free,
                context_tokens=m.get("context_length") if isinstance(m.get("context_length"), int) else None,
                tool_calling=("tools" in params) if isinstance(params, list) else None)
        return out

    async def quota(self):
        r = await self.http.get(f"{self.api_base}/key", headers=self.headers(), timeout=30)
        if r.status_code != 200:
            return None
        d = r.json().get("data") or {}
        return {k: d[k] for k in ("limit", "limit_remaining", "usage_daily", "free_model_daily_requests",
                                  "is_free_tier") if k in d}


class GroqAdapter(Adapter):
    def rate_info(self, r):
        info = super().rate_info(r)
        h = r.headers
        for kind in ("requests", "tokens"):
            if (v := h.get(f"x-ratelimit-remaining-{kind}")) is not None:
                info.remaining[kind] = v
                reset = parse_duration(h.get(f"x-ratelimit-reset-{kind}"))
                if v.strip() == "0" and reset is not None:
                    if kind == "requests":            # documented: requests = per DAY
                        info.exhausted_s = reset
                    else:                             # documented: tokens = per MINUTE
                        info.cooldown_s = max(info.cooldown_s or 0, reset)
        return info

    async def list_models(self):
        r = await self.http.get(f"{self.api_base}/models", headers=self.headers(), timeout=30)
        if r.status_code != 200:
            return None
        out = {}
        for m in r.json().get("data", []):
            ctx = m.get("context_window")
            out[m["id"]] = CatalogEntry(available=m.get("active", True) is not False,
                                        context_tokens=ctx if isinstance(ctx, int) else None)
        return out


class NvidiaAdapter(Adapter):
    async def list_models(self):
        try:
            return await super().list_models()
        except (httpx.HTTPError, ValueError, json.JSONDecodeError):
            return None


class OllamaAdapter(Adapter):
    @property
    def root(self) -> str:
        return re.sub(r"/v1$", "", self.provider.base_url)

    @property
    def api_base(self) -> str:
        return f"{self.root}/v1"

    async def list_models(self):
        r = await self.http.get(f"{self.root}/api/tags", timeout=30)
        if r.status_code != 200:
            return None
        out = {}
        for m in r.json().get("models", []):
            name = m.get("name") or m.get("model")
            if name:
                out[name] = CatalogEntry(verified_free=True)      # runs locally: no billing
        return out

    async def context_length(self, model: str) -> int | None:
        r = await self.http.post(f"{self.root}/api/show", json={"model": model}, timeout=30)
        if r.status_code != 200:
            return None
        info = r.json().get("model_info") or {}
        return next((v for k, v in info.items() if k.endswith(".context_length") and isinstance(v, int)), None)


class MockAdapter(Adapter):
    """Deterministic, offline, clearly-labelled provider for development and demos. Never in
    competition mode (enforced by Registry.eligibility). Output is canned, NOT AI-generated."""

    async def chat(self, model_id, messages, max_tokens, timeout, request_meta):
        role = request_meta.get("role", "")
        task = request_meta.get("task_id") or "task"
        canned = {
            "analyst": {"summary": "[MOCK] canned repository analysis", "tech_stack": [], "relevant_files": [],
                        "risks": ["[MOCK] output is not AI-generated"]},
            "planner": {"summary": "[MOCK] canned plan", "tasks": [{
                "title": "[MOCK] placeholder change", "role": "coder", "objective": "[MOCK]",
                "acceptance_criteria": ["[MOCK] file exists"], "files": []}]},
            "coder": {"summary": "[MOCK] canned change", "changes": [{
                "path": f"factoryx-mock/{task}.md", "action": "write",
                "content": "MOCK OUTPUT - generated by the FactoryX mock provider, not by an AI model.\n"}]},
        }
        canned["tester"] = canned["coder"]
        body = canned.get(role, {"summary": "[MOCK]"})
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(body)}}]},
                              request=httpx.Request("POST", "mock://chat"))

    async def list_models(self):
        return None


ADAPTERS = {"openai": Adapter, "openrouter": OpenRouterAdapter, "groq": GroqAdapter,
            "nvidia": NvidiaAdapter, "ollama": OllamaAdapter, "mock": MockAdapter}


def make_adapter(provider: Provider, http: httpx.AsyncClient) -> Adapter:
    return ADAPTERS[provider.kind](provider, http)
