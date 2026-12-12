"""ModelRouter: the single interface every agent uses to reach a model.

    completion = await router.complete(RouteRequest(messages=..., role="coder", capability="code", ...))

Per request: classify complexity -> enforce budgets -> filter models (configuration, FREE_ONLY
eligibility, capability, tools, context, availability, circuit breaker, cooldown, quota, local rate
limits) -> rank (complexity, skill, historical performance, cost tier, latency/deadline) -> try in
order. On failure the *same* request (instructions, context, checkpoint, output format) is handed to
the next compatible model. Transient failures get bounded rounds of exponential backoff with jitter.
"""
import asyncio
import json
import logging
import random
import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

import httpx

from ..errors import BudgetExhausted, NoModelAvailable, PolicyViolation, ProvidersFailed
from ..storage.store import Store
from . import adapters as A
from .context import compress_text, estimate_tokens, messages_tokens, summarize_messages
from .registry import ModelSpec, Registry

log = logging.getLogger("factoryx.router")

COMPLEXITIES = ("SIMPLE", "MEDIUM", "COMPLEX", "CRITICAL")
SKILL_NEEDED = {"SIMPLE": 1, "MEDIUM": 2, "COMPLEX": 3, "CRITICAL": 4}
CODING_ROLES = {"coder", "tester", "backend_developer", "frontend_developer", "bugfix", "integration"}
_CRITICAL = re.compile(r"\b(security|auth\w*|password|secret|credential|payment|billing|migration|"
                       r"encrypt\w*|crypto\w*|concurren\w*|race condition|data loss)\b", re.I)
TRANSIENT_SKIPS = {"rate_limited", "circuit_open", "provider_circuit_open", "local_rate_limit", "circuit_busy"}


def classify_complexity(role: str, contract: dict) -> str:
    """Deterministic SIMPLE/MEDIUM/COMPLEX/CRITICAL. A planner-assigned value always wins."""
    if contract.get("complexity") in COMPLEXITIES:
        return contract["complexity"]
    criteria = contract.get("acceptance_criteria") or []
    text = " ".join([contract.get("objective", ""), *criteria])
    if _CRITICAL.search(text):
        return "CRITICAL"
    if role in ("planner", "architect", "debugger", "reviewer"):     # reviewer: it decides what ships
        return "COMPLEX"
    if role in ("analyst", "requirement_analyst", "security_auditor"):
        return "MEDIUM"
    files = len((contract.get("context") or {}).get("files") or [])
    if files <= 1 and len(criteria) <= 2 and len(contract.get("objective", "")) < 300:
        return "SIMPLE"
    if files <= 3 and len(criteria) <= 5:
        return "MEDIUM"
    return "COMPLEX"


@dataclass
class RouteRequest:
    messages: list[dict]               # instructions + context + required output format
    role: str
    capability: str
    min_tier: int = 1
    complexity: str = "MEDIUM"
    needs_tools: bool = False
    local_only: bool = False
    task_id: str | None = None
    project_id: str | None = None
    deadline_s: float | None = None    # soft latency target; slower models are deprioritized
    checkpoint: dict | None = None     # last verified progress, carried across fallbacks/retries


@dataclass
class Completion:
    text: str
    model_id: str
    provider: str
    call_id: int
    prompt_tokens: int
    completion_tokens: int
    estimated: bool
    config_version: str
    key: str = ""
    eligibility: str = ""
    complexity: str = ""
    cached_tokens: int | None = None
    mock: bool = False
    fallback_chain: list = field(default_factory=list)


@dataclass
class ModelState:
    circuit: str = "closed"            # closed | open | half_open
    failures: int = 0
    opened: int = 0
    open_until: float = 0.0
    half_open_busy: bool = False
    cooldown_until: float = 0.0
    exhausted_until: float = 0.0
    unsupported: bool = False
    max_prompt_tokens: int | None = None   # learned from context-length errors
    latency_ms: float | None = None        # EWMA
    last_error: str | None = None
    last_error_at: float | None = None
    remaining: dict = field(default_factory=dict)
    minute: deque = field(default_factory=deque)   # (ts, tokens) of recent requests


class ModelRouter:
    def __init__(self, registry: Registry, store: Store, *, timeout: float, max_output_tokens: int,
                 transport: httpx.AsyncBaseTransport | None = None, max_rounds: int = 2,
                 backoff_base: float = 1.0, backoff_cap: float = 30.0, breaker_threshold: int = 3,
                 breaker_open_s: float = 30.0, quota_cooldown_s: float = 3600.0, on_event=None,
                 clock=time.time, sleep=asyncio.sleep, rng=random.random):
        self.store, self.timeout, self.max_output_tokens = store, timeout, max_output_tokens
        self.max_rounds, self.backoff_base, self.backoff_cap = max_rounds, backoff_base, backoff_cap
        self.breaker_threshold, self.breaker_open_s, self.quota_cooldown_s = breaker_threshold, breaker_open_s, quota_cooldown_s
        self.on_event = on_event or (lambda type, data: None)
        self.clock, self.sleep, self.rng = clock, sleep, rng
        self.http = httpx.AsyncClient(timeout=timeout, transport=transport)
        self.state: dict[str, ModelState] = defaultdict(ModelState)
        self.provider_open_until: dict[str, float] = {}
        self.catalog: dict[str, dict | None] = {}       # provider -> {model_id: CatalogEntry} | None (unknown)
        self.quotas: dict[str, dict | None] = {}
        self.last_refresh: float | None = None
        self.set_registry(registry)

    async def aclose(self):
        await self.http.aclose()

    def set_registry(self, registry: Registry) -> None:
        """Atomic swap. In-flight attempts finish on the model they reached; every later attempt is
        re-authorized against this registry (a reload can only narrow choices)."""
        self.registry = registry
        self.adapters = {n: A.make_adapter(p, self.http) for n, p in registry.providers.items()}
        keys = {m.key for m in registry.models}
        for k in [k for k in self.state if k not in keys]:
            del self.state[k]

    # ---------------------------------------------------------------- knowledge about a model
    def _entry(self, m: ModelSpec) -> A.CatalogEntry | None:
        cat = self.catalog.get(m.provider)
        if cat is None:
            return None                      # no listing: unknown
        return cat.get(m.id) or A.CatalogEntry(available=False)

    def eligibility(self, m: ModelSpec):
        e = self._entry(m)
        return self.registry.eligibility(m, e.verified_free if e else None,
                                         self.adapters[m.provider].pricing_verifiable)

    def context_tokens(self, m: ModelSpec) -> int:
        e = self._entry(m)
        ctx = min(m.context_tokens, e.context_tokens) if e and e.context_tokens else m.context_tokens
        learned = self.state[m.key].max_prompt_tokens
        return min(ctx, learned + self.max_output_tokens) if learned else ctx

    def _static_ok(self, m, capability, min_tier, local_only, needs_tools=False) -> str | None:
        p = self.registry.providers[m.provider]
        if not p.configured:
            return "not_configured"
        if local_only and not p.is_local:
            return "not_local"
        if capability and capability not in m.capabilities:
            return "capability"
        if m.tier < min_tier:
            return "tier"
        e = self._entry(m)
        if needs_tools and not (e.tool_calling if e and e.tool_calling is not None else m.tool_calling):
            return "no_tool_calling"
        elig = self.eligibility(m)
        if not elig.ok:
            return elig.basis
        if e is not None and not e.available:
            return "unavailable"
        if self.state[m.key].unsupported:
            return "unsupported"
        return None

    def usable(self, capability: str | None = None, min_tier: int = 1, local_only: bool = False) -> list[ModelSpec]:
        """Models that could serve such a request, ignoring transient state (cooldowns, circuits)."""
        return [m for m in self.registry.models if self._static_ok(m, capability, min_tier, local_only) is None]

    def prompt_budget(self, capability: str, min_tier: int = 1, local_only: bool = False) -> int | None:
        """Largest prompt (tokens) any currently usable model can take, after reserving output space."""
        ctx = [self.context_tokens(m) for m in self.usable(capability, min_tier, local_only)]
        return max(ctx) - self.max_output_tokens if ctx else None

    def _skip_reason(self, m: ModelSpec, req: RouteRequest, prompt_tokens: int, now: float) -> str | None:
        if (r := self._static_ok(m, req.capability, req.min_tier, req.local_only, req.needs_tools)):
            return r
        if prompt_tokens + self.max_output_tokens > self.context_tokens(m):
            return "context_too_small"
        st = self.state[m.key]
        if self.provider_open_until.get(m.provider, 0) > now:
            return "provider_circuit_open"
        if st.circuit == "open" and st.open_until > now:
            return "circuit_open"
        if st.circuit in ("open", "half_open") and st.half_open_busy:
            return "circuit_busy"
        if st.exhausted_until > now:
            return "quota_exhausted"
        if st.cooldown_until > now:
            return "rate_limited"
        if self._over_local_limits(m, st, prompt_tokens, now):
            return "local_rate_limit"
        return None

    def _over_local_limits(self, m, st, prompt_tokens, now) -> bool:
        lim = m.limits
        while st.minute and st.minute[0][0] < now - 60:
            st.minute.popleft()
        if lim.rpm is not None and len(st.minute) >= lim.rpm:
            return True
        if lim.tpm is not None and sum(t for _, t in st.minute) + prompt_tokens > lim.tpm:
            return True
        if lim.rpd is not None or lim.tpd is not None:
            day = now - now % 86400
            reqs, toks = self.store.model_usage_since(m.provider, m.id, day)
            if (lim.rpd is not None and reqs >= lim.rpd) or \
                    (lim.tpd is not None and toks + prompt_tokens + self.max_output_tokens > lim.tpd):
                return True
        return False

    def _rank(self, models: list[ModelSpec], req: RouteRequest, history: dict,
              failed_here: set[str] = frozenset()) -> list[ModelSpec]:
        need = SKILL_NEEDED[req.complexity]
        cheap_first = req.complexity in ("SIMPLE", "MEDIUM")

        def key(m):
            skill = m.coding if req.role in CODING_ROLES else m.reasoning
            h = history.get(m.key, {})
            perf = ((h.get("valid", 0) + 1) / (h.get("valid", 0) + h.get("invalid", 0) + 2)) * \
                   ((h.get("ok", 0) + 1) / (h.get("calls", 0) + 2))
            latency = self.state[m.key].latency_ms or h.get("latency_ms") or 0
            late = bool(req.deadline_s and latency / 1000 > req.deadline_s)
            retry_elsewhere = m.key in failed_here
            if cheap_first:
                return (retry_elsewhere, late, skill < need, m.tier, -round(perf, 2), -skill, latency)
            return (retry_elsewhere, late, skill < need, -skill, -round(perf, 2), m.tier, latency)

        return sorted(models, key=key)

    # ---------------------------------------------------------------- budgets
    def _check_budgets(self, req: RouteRequest, needed: int) -> None:
        b, now = self.registry.budgets, self.clock()
        checks = [
            ("shared_tokens_per_day", b.shared_tokens_per_day, dict(since=now - now % 86400)),
            ("per_project_tokens", b.per_project_tokens, dict(project_id=req.project_id) if req.project_id else None),
            ("per_task_tokens", b.per_task_tokens, dict(task_id=req.task_id) if req.task_id else None),
            (f"per_role_tokens[{req.role}]", b.per_role_tokens.get(req.role),
             dict(project_id=req.project_id, role=req.role) if req.project_id else None),
        ]
        for name, limit, scope in checks:
            if limit is None or scope is None:
                continue
            used = self.store.tokens_used(**scope)
            if used + needed > limit:
                raise BudgetExhausted(f"token budget {name} exhausted ({used}+{needed} > {limit})",
                                      budget=name, used=used, needed=needed, limit=limit)

    # ---------------------------------------------------------------- main entry point
    async def complete(self, req: RouteRequest) -> Completion:
        if req.complexity not in COMPLEXITIES:
            req.complexity = "MEDIUM"
        messages = list(req.messages)
        if req.checkpoint:
            messages.insert(len(messages) - 1, {"role": "user", "content":
                            "Checkpoint - verified progress from earlier attempts (continue from here):\n"
                            + json.dumps(req.checkpoint, separators=(",", ":"))})
        prompt_tokens = messages_tokens(messages)
        self._check_budgets(req, prompt_tokens + self.max_output_tokens)
        history = self.store.model_performance(req.role)
        # a retry of a task goes to a different model first: the same model tends to fail the same way
        failed_here = self.store.invalid_output_models(req.task_id) if req.task_id else set()
        attempts: list[dict] = []
        done_with: set[str] = set()          # non-transient failures: not retried in later rounds
        summarized = False

        for rnd in range(self.max_rounds + 1):
            now = self.clock()
            ready, skipped = [], {}
            for m in self.registry.models:
                if m.key in done_with:
                    continue
                reason = self._skip_reason(m, req, prompt_tokens, now)
                if reason is None:
                    ready.append(m)
                else:
                    skipped[m.key] = reason
            if not ready and not summarized and len(messages) > 2 and \
                    any(r == "context_too_small" for r in skipped.values()):
                biggest = max((self.context_tokens(m) for m in self.registry.models
                               if self._static_ok(m, req.capability, req.min_tier, req.local_only) is None), default=0)
                if biggest:
                    budget = biggest - self.max_output_tokens
                    messages = await summarize_messages(
                        messages, budget, lambda text: self._summarize(compress_text(text, budget - 300), req))
                    prompt_tokens, summarized = messages_tokens(messages), True
                    continue
            for m in self._rank(ready, req, history, failed_here):
                # state may have changed during this round (provider circuit opened, cooldown set)
                if (reason := self._skip_reason(m, req, prompt_tokens, self.clock())):
                    skipped[m.key] = reason
                    continue
                comp, kind, err = await self._attempt(m, req, messages, prompt_tokens)
                if comp:
                    comp.fallback_chain, comp.complexity = attempts, req.complexity
                    return comp
                attempts.append({"model": m.key, "error_kind": kind, "error": err})
                if kind not in A.TRANSIENT:
                    done_with.add(m.key)
                self.on_event("model.fallback", {"task_id": req.task_id, "project_id": req.project_id,
                                                  "from": m.key, "error_kind": kind})
            transient_left = any(r in TRANSIENT_SKIPS for r in skipped.values()) or \
                any(a["error_kind"] in A.TRANSIENT for a in attempts)
            if not attempts and not transient_left:
                raise NoModelAvailable(
                    f"no usable model for capability '{req.capability}' (complexity {req.complexity}, "
                    f"tier>={req.min_tier}, local_only={req.local_only}, ~{prompt_tokens} prompt tokens)",
                    capability=req.capability, min_tier=req.min_tier, local_only=req.local_only,
                    needs_tools=req.needs_tools, skipped=skipped)
            if rnd == self.max_rounds or not transient_left:
                break
            delay = min(self.backoff_cap, self.backoff_base * 2 ** rnd) * (0.5 + self.rng() / 2)
            self.on_event("model.backoff", {"task_id": req.task_id, "project_id": req.project_id,
                                           "round": rnd + 1, "delay_s": round(delay, 2)})
            await self.sleep(delay)
        raise ProvidersFailed(f"no model completed the request ({len(attempts)} attempts)",
                              attempts=attempts, skipped=skipped)

    async def _summarize(self, text: str, parent: RouteRequest) -> str:
        comp = await self.complete(RouteRequest(
            messages=[{"role": "system", "content": "Summarize the conversation below for another engineer. "
                       "Keep decisions, file names, errors and open items. Be concise."},
                      {"role": "user", "content": text[: 60_000]}],
            role="summarizer", capability=parent.capability, complexity="SIMPLE", local_only=parent.local_only,
            task_id=parent.task_id, project_id=parent.project_id))
        return comp.text

    async def _attempt(self, planned: ModelSpec, req: RouteRequest, messages, prompt_tokens):
        # Re-validate against the *current* registry immediately before execution: a config reload
        # since ranking may have removed the model or made it paid/incompatible.
        m = self.registry.get(planned.key)
        reason = "removed_by_config_reload" if m is None else \
            self._static_ok(m, req.capability, req.min_tier, req.local_only, req.needs_tools)
        if reason:
            return None, "policy", f"blocked before execution: {reason}"
        elig = self.eligibility(m)
        adapter, st, now = self.adapters[m.provider], self.state[m.key], self.clock()
        if st.circuit == "open":
            st.circuit, st.half_open_busy = "half_open", True
        st.minute.append((now, prompt_tokens))
        timeout = min(self.timeout, req.deadline_s * 3) if req.deadline_s else self.timeout
        is_mock = self.registry.providers[m.provider].kind == "mock"
        base = dict(model_id=m.id, provider=m.provider, task_id=req.task_id, project_id=req.project_id,
                    role=req.role, complexity=req.complexity, eligibility=elig.basis, mock=is_mock)
        started = time.monotonic()
        r, kind, err, body = None, None, None, None
        try:
            r = await adapter.chat(m.id, messages, self.max_output_tokens, timeout,
                                   {"role": req.role, "task_id": req.task_id})
        except Exception as e:                       # transport-level: classify, never crash the router
            kind, err = A.classify(None, exc=e), f"{type(e).__name__}: {e}"[:500]
        ms = int((time.monotonic() - started) * 1000)
        if r is not None:
            info = adapter.rate_info(r)
            if info.remaining:
                st.remaining = info.remaining
            if r.status_code != 200:
                kind, err = A.classify(r.status_code, r.text), f"HTTP {r.status_code}: {r.text[:300]}"
            else:
                try:
                    body = r.json()
                    text = body["choices"][0]["message"]["content"] or ""
                except (ValueError, KeyError, IndexError, TypeError) as e:
                    kind, err = A.INVALID_RESPONSE, f"unparseable response: {e}"
            self._apply_rate_info(st, info, now, kind)
        if kind:
            self._on_failure(m, st, kind, err, prompt_tokens, now)
            self.store.record_call(ok=False, estimated=True, duration_ms=ms, error=err, error_kind=kind, **base)
            log.warning("model %s failed (%s), falling back: %s", m.key, kind, err)
            return None, kind, err
        self._on_success(st, ms)
        usage = body.get("usage") or {}
        actual = isinstance(usage.get("prompt_tokens"), int) and isinstance(usage.get("completion_tokens"), int)
        pt = usage["prompt_tokens"] if actual else prompt_tokens
        ct = usage["completion_tokens"] if actual else estimate_tokens(text)
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
        cached = cached if isinstance(cached, int) else None
        call_id = self.store.record_call(ok=True, estimated=not actual, prompt_tokens=pt, completion_tokens=ct,
                                         cached_tokens=cached, duration_ms=ms, **base)
        return Completion(text, m.id, m.provider, call_id, pt, ct, not actual, self.registry.version,
                          key=m.key, eligibility=elig.basis, cached_tokens=cached, mock=is_mock), None, None

    # ---------------------------------------------------------------- state updates
    def _apply_rate_info(self, st: ModelState, info: A.RateInfo, now: float, kind: str | None) -> None:
        if info.exhausted_s is not None:
            st.exhausted_until = max(st.exhausted_until, now + info.exhausted_s)
        if info.cooldown_s is not None and (kind in (A.RATE_LIMIT, None)):
            st.cooldown_until = max(st.cooldown_until, now + info.cooldown_s)

    def _on_failure(self, m, st, kind, err, prompt_tokens, now) -> None:
        st.last_error, st.last_error_at = f"{kind}: {err}"[:300], now
        if st.circuit == "half_open":
            st.half_open_busy = False
        if kind == A.RATE_LIMIT and st.cooldown_until <= now:
            st.cooldown_until = now + self.backoff_cap
        elif kind == A.QUOTA and st.exhausted_until <= now:
            st.exhausted_until = now + self.quota_cooldown_s
        elif kind == A.AUTH:                         # bad credentials don't heal by retrying
            self.provider_open_until[m.provider] = now + 600
        elif kind == A.UNSUPPORTED:
            st.unsupported = True                    # cleared by the next catalogue refresh / reload
        elif kind == A.CONTEXT_LENGTH:
            st.max_prompt_tokens = max(prompt_tokens - 1, 1)
        if kind in (A.TIMEOUT, A.OUTAGE, A.INVALID_RESPONSE) or st.circuit == "half_open":
            st.failures += 1
            if st.circuit == "half_open" or st.failures >= self.breaker_threshold:
                st.opened += 1
                st.circuit, st.failures, st.half_open_busy = "open", 0, False
                st.open_until = now + min(self.breaker_open_s * 2 ** (st.opened - 1), 600)
                self.on_event("model.circuit_open", {"model": m.key, "until_s": round(st.open_until - now, 1)})

    def _on_success(self, st: ModelState, ms: int) -> None:
        st.circuit, st.failures, st.opened, st.half_open_busy = "closed", 0, 0, False
        st.latency_ms = ms if st.latency_ms is None else 0.7 * st.latency_ms + 0.3 * ms

    def record_output(self, call_id: int, valid: bool) -> None:
        """Agents report whether the output passed schema validation: feeds historical performance."""
        self.store.set_output_valid(call_id, valid)

    # ---------------------------------------------------------------- catalogue refresh & stats
    async def refresh(self) -> dict:
        report = {}
        for name, adapter in self.adapters.items():
            p = self.registry.providers[name]
            if not p.configured:
                report[name] = {"status": "not_configured"}
                continue
            try:
                listing = await adapter.list_models()
                if listing is not None and isinstance(adapter, A.OllamaAdapter):
                    for m in self.registry.models:
                        if m.provider == name and m.id in listing:
                            listing[m.id].context_tokens = await adapter.context_length(m.id)
                self.catalog[name] = listing
                self.quotas[name] = await adapter.quota()
                report[name] = {"status": "ok" if listing is not None else "no_listing",
                                "models_listed": len(listing) if listing is not None else None}
            except Exception as e:                   # provider down: keep previous knowledge
                report[name] = {"status": "error", "error": f"{type(e).__name__}: {e}"[:300]}
        for m in self.registry.models:
            e = self._entry(m)
            if e is not None and e.available:
                self.state[m.key].unsupported = False
        self.last_refresh = self.clock()
        self.on_event("models.refreshed", report)
        return report

    def stats(self) -> list[dict]:
        now, usage = self.clock(), self.store.model_stats()
        out = []
        for m in self.registry.models:
            st, e, elig = self.state[m.key], self._entry(m), self.eligibility(m)
            u = usage.get(m.key, {})
            out.append({
                "key": m.key, "provider": m.provider, "id": m.id, "kind": self.registry.providers[m.provider].kind,
                "capabilities": m.capabilities, "tier": m.tier, "coding": m.coding, "reasoning": m.reasoning,
                "tool_calling": e.tool_calling if e and e.tool_calling is not None else m.tool_calling,
                "context_tokens": self.context_tokens(m), "free_eligible": elig.ok, "eligibility": elig.basis,
                "configured": self.registry.providers[m.provider].configured,
                "available": None if e is None else e.available,
                "circuit": st.circuit if not (st.circuit == "open" and st.open_until <= now) else "half_open",
                "rate_limited_for_s": max(0, round(st.cooldown_until - now, 1)),
                "quota_exhausted_for_s": max(0, round(st.exhausted_until - now, 1)),
                "latency_ms": round(st.latency_ms) if st.latency_ms is not None else u.get("latency_ms"),
                "last_error": st.last_error or u.get("last_error"),
                "requests": u.get("calls", 0), "ok_requests": u.get("ok", 0),
                "input_tokens": {"actual": u.get("prompt_actual", 0), "estimated": u.get("prompt_estimated", 0)},
                "output_tokens": {"actual": u.get("completion_actual", 0), "estimated": u.get("completion_estimated", 0)},
                "limits": m.limits.model_dump(),
                "provider_reported_remaining": st.remaining or None,     # only what the provider said
                "provider_quota": self.quotas.get(m.provider),
            })
        return out
