"""Multi-model intelligence engine: FREE_ONLY policy, routing, fallback, circuit breakers, backoff,
rate limits, budgets, catalogue refresh (per adapter), token accounting and context optimization.
Providers are simulated at the HTTP layer; the real router, adapters and store run."""
import asyncio
import json

import httpx
import pytest

from factoryx.errors import BudgetExhausted, NoModelAvailable, ProvidersFailed
from factoryx.providers import adapters as A
from factoryx.providers.context import compress_text, dedupe, fit_context, relevant_files
from factoryx.providers.registry import Budgets, Limits, ModelSpec, Provider, Registry
from factoryx.providers.router import ModelRouter, RouteRequest, classify_complexity
from factoryx.storage.store import Store

SYS = {"role": "system", "content": "ROLE: coder\n"}


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def ok(content="{}", usage=True, headers=None, cached=None):
    body = {"choices": [{"message": {"content": content}}]}
    if usage:
        body["usage"] = {"prompt_tokens": 50, "completion_tokens": 5}
        if cached is not None:
            body["usage"]["prompt_tokens_details"] = {"cached_tokens": cached}
    return httpx.Response(200, json=body, headers=headers or {})


class Net:
    """Programmable provider network. routes[(model or path)] -> list of responses/exceptions (last repeats)."""

    def __init__(self):
        self.routes, self.calls = {}, []

    def on(self, key, *responses):
        self.routes[key] = list(responses)
        return self

    async def handle(self, request: httpx.Request):
        if request.method == "POST" and request.url.path.endswith("/chat/completions"):
            body = json.loads(request.content)
            key = body["model"]
            self.calls.append((request.url.host, key, body))
        else:
            key = f"{request.method} {request.url.host}{request.url.path}"
            self.calls.append((request.url.host, key, None))
        queue = self.routes.get(key, [ok()])
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        return item

    def models_called(self):
        return [k for _, k, b in self.calls if b is not None]


@pytest.fixture
def net(monkeypatch):
    for name in ("P", "Q", "OR", "GQ", "NV"):
        monkeypatch.setenv(f"{name}_URL", f"http://{name.lower()}.test/v1")
        monkeypatch.setenv(f"{name}_KEY", "k")
    monkeypatch.setenv("OL_URL", "http://ol.test")
    return Net()


PROVIDERS = [Provider(name="p", base_url_env="P_URL", api_key_env="P_KEY"),
             Provider(name="q", base_url_env="Q_URL", api_key_env="Q_KEY"),
             Provider(name="or", kind="openrouter", base_url_env="OR_URL", api_key_env="OR_KEY"),
             Provider(name="gq", kind="groq", base_url_env="GQ_URL", api_key_env="GQ_KEY"),
             Provider(name="nv", kind="nvidia", base_url_env="NV_URL", api_key_env="NV_KEY"),
             Provider(name="ol", kind="ollama", base_url_env="OL_URL"),
             Provider(name="mk", kind="mock")]


def M(id, provider="p", **kw):
    kw.setdefault("free", True)
    kw.setdefault("capabilities", ["code", "analyze", "plan"])
    return ModelSpec(id=id, provider=provider, **kw)


def make(net, models, *, competition=True, allowlist=None, budgets=None, **kw):
    reg = Registry(PROVIDERS, models, competition_mode=competition, allow_paid=False, allowlist=allowlist,
                   budgets=Budgets(**(budgets or {})))
    store, clock, sleeps = Store(":memory:"), Clock(), []

    async def sleep(d):
        sleeps.append(d)
        clock.t += d

    kw.setdefault("backoff_base", 1.0)
    r = ModelRouter(reg, store, timeout=5, max_output_tokens=100, transport=httpx.MockTransport(net.handle),
                    clock=clock, sleep=sleep, rng=lambda: 0.5, **kw)
    r.sleeps, r.clk = sleeps, clock
    return r, store


def req(role="coder", capability="code", **kw):
    return RouteRequest(messages=[SYS, {"role": "user", "content": "do it"}], role=role, capability=capability, **kw)


def run(c):
    return asyncio.run(c)


# ================================================================ FREE_ONLY enforcement
def test_free_only_eligibility_rules(net):
    models = [M("attested"), M("unknown", free=None), M("some-model:free", free=None),
              M("or-free", "or"), M("or-paid", "or"), M("llama3", "ol", free=None),
              M("canned", "mk", free=None), M("openai/gpt-4o:free"), M("deepseek-coder", "gq")]
    r, store = make(net, models)
    basis = {m.id: r.eligibility(m).basis for m in models}
    assert basis == {
        "attested": "operator_attested",
        "unknown": "free_eligibility_unverified",
        "some-model:free": "free_eligibility_unverified",     # ':free' in the name proves nothing
        "or-free": "free_eligibility_unverified",             # OpenRouter publishes pricing: must verify first
        "or-paid": "free_eligibility_unverified",
        "llama3": "local_provider",
        "canned": "mock_not_allowed_in_competition",
        "openai/gpt-4o:free": "banned_family",
        "deepseek-coder": "operator_attested",                # Groq exposes no pricing: attestation needed
    }
    net.on("GET or.test/v1/models", httpx.Response(200, json={"data": [
        {"id": "or-free", "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "or-paid", "pricing": {"prompt": "0.000001", "completion": "0.000002"}}]}))
    net.on("GET ol.test/api/tags", httpx.Response(200, json={"models": [{"name": "llama3"}]}))
    run(r.refresh())
    assert r.eligibility(models[3]).basis == "provider_pricing"
    assert r.eligibility(models[4]).basis == "paid_per_provider_pricing"   # operator claim overruled by pricing

    # only eligible models are ever contacted, and the basis is recorded per request
    comp = run(r.complete(req(complexity="SIMPLE")))
    assert comp.eligibility in {"operator_attested", "provider_pricing", "local_provider"}
    blocked = {"unknown", "some-model:free", "or-paid", "canned", "openai/gpt-4o:free"}
    assert not blocked & set(net.models_called())
    row = store._one("SELECT provider, model_id, eligibility FROM model_calls")
    assert row["eligibility"] == comp.eligibility and row["model_id"] == comp.model_id


def test_allowlist_overrides_catalogue(net, tmp_path):
    (tmp_path / "models.json").write_text(json.dumps({
        "providers": [p.model_dump() for p in PROVIDERS[:2]],
        "models": [{"id": "listed", "provider": "p"}, {"id": "other", "provider": "p", "free": True}],
        "allowlist": ["p:other"]}))
    (tmp_path / "allow.json").write_text(json.dumps(
        ["p:listed", {"provider": "q", "id": "organizer-only", "coding": 5, "context_tokens": 65536}]))
    reg = Registry.load(tmp_path / "models.json", competition_mode=True, allow_paid=False,
                        allowlist_path=tmp_path / "allow.json")        # file replaces models.json allowlist
    assert reg.check("p:listed").basis == "allowlist"                    # free not attested, allowlist decides
    assert reg.eligibility(reg.get("p:other")).basis == "not_in_allowlist"
    added = reg.get("q:organizer-only")
    assert added and added.coding == 5 and reg.check(added.key).basis == "allowlist"
    with pytest.raises(ValueError):
        Registry.load(tmp_path / "models.json", competition_mode=True, allow_paid=False,
                      allowlist_path=tmp_path / "missing.json")


def test_mock_provider_is_labelled_and_never_in_competition(net):
    r, store = make(net, [M("canned", "mk", free=None)], competition=False)
    comp = run(r.complete(req(role="analyst", capability="analyze")))
    assert comp.mock and "[MOCK]" in comp.text and comp.estimated
    assert store.usage()[0]["mock"] == 1 and store.usage()[0]["label"] == "ESTIMATED"
    r2, _ = make(net, [M("canned", "mk", free=None)], competition=True)
    with pytest.raises(NoModelAvailable):
        run(r2.complete(req(role="analyst", capability="analyze")))


# ================================================================ routing
def test_complexity_classification():
    c = classify_complexity
    assert c("coder", {"objective": "rename var", "acceptance_criteria": ["ok"], "context": {"files": ["a.py"]}}) == "SIMPLE"
    assert c("coder", {"objective": "x", "acceptance_criteria": ["a", "b", "c"], "context": {"files": ["a", "b"]}}) == "MEDIUM"
    assert c("coder", {"objective": "x", "acceptance_criteria": list("abcdef"), "context": {"files": list("abcd")}}) == "COMPLEX"
    assert c("coder", {"objective": "fix the auth token check", "acceptance_criteria": []}) == "CRITICAL"
    assert c("planner", {"objective": "plan"}) == "COMPLEX"
    assert c("coder", {"objective": "x", "complexity": "CRITICAL"}) == "CRITICAL"     # planner-assigned wins


def test_routes_cheap_models_to_simple_and_strong_to_complex(net):
    models = [M("big", tier=3, coding=5, reasoning=5), M("small", tier=1, coding=2, reasoning=2),
              M("mid", tier=2, coding=3, reasoning=4)]
    r, _ = make(net, models)
    picks = {cx: run(r.complete(req(complexity=cx))).model_id for cx in ("SIMPLE", "MEDIUM", "COMPLEX", "CRITICAL")}
    assert picks == {"SIMPLE": "small", "MEDIUM": "small", "COMPLEX": "big", "CRITICAL": "big"}
    # planner is a reasoning role: ranked by reasoning skill, strongest first for COMPLEX
    assert run(r.complete(req(role="planner", capability="plan", complexity="COMPLEX"))).model_id == "big"


def test_routing_respects_context_tools_history_and_deadline(net):
    r, store = make(net, [M("small-ctx", tier=1, context_tokens=200), M("large-ctx", tier=3, context_tokens=32000)])
    big = RouteRequest(messages=[SYS, {"role": "user", "content": "x" * 2000}], role="coder", capability="code",
                       complexity="SIMPLE")
    assert run(r.complete(big)).model_id == "large-ctx"                 # context requirement

    r, _ = make(net, [M("plain", tier=1), M("tools", tier=3, tool_calling=True)])
    assert run(r.complete(req(complexity="SIMPLE", needs_tools=True))).model_id == "tools"

    r, store = make(net, [M("a"), M("b")])
    for _ in range(4):                                                  # 'a' keeps producing invalid output
        cid = store.record_call(model_id="a", provider="p", ok=True, estimated=False, role="coder")
        store.set_output_valid(cid, False)
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "b"    # historical performance

    r, _ = make(net, [M("slow"), M("fast")])
    r.state["p:slow"].latency_ms, r.state["p:fast"].latency_ms = 9000, 500
    assert run(r.complete(req(complexity="SIMPLE", deadline_s=2))).model_id == "fast"



def test_retry_of_a_task_goes_to_a_different_model(net):
    """Real-model finding: a tier-2 model truncated its answer 3 times in a row on one task, and tier ranking kept
    picking it. A model whose answer failed validation for this task is now tried last for that task only."""
    r, store = make(net, [M("small", tier=2, coding=4), M("big", tier=3, coding=4)])
    assert run(r.complete(req(complexity="MEDIUM", task_id="t1"))).model_id == "small"       # cheap first
    cid = store.record_call(model_id="small", provider="p", ok=True, estimated=False, role="coder", task_id="t1")
    store.set_output_valid(cid, False)                                                      # e.g. empty/truncated
    assert run(r.complete(req(complexity="MEDIUM", task_id="t1"))).model_id == "big"         # the retry moves on
    assert run(r.complete(req(complexity="MEDIUM", task_id="t2"))).model_id == "small"       # other tasks unaffected


# ================================================================ fallback
@pytest.mark.parametrize("failure,kind", [
    (httpx.Response(429, text="slow down"), A.RATE_LIMIT),
    (httpx.Response(429, text="daily quota exceeded"), A.QUOTA),
    (httpx.Response(402, text="negative balance"), A.QUOTA),
    (httpx.ReadTimeout("timed out"), A.TIMEOUT),
    (httpx.ConnectError("refused"), A.OUTAGE),
    (httpx.Response(503, text="unavailable"), A.OUTAGE),
    (httpx.Response(404, text="model not found"), A.UNSUPPORTED),
    (httpx.Response(400, text="This model's maximum context length is 8192 tokens"), A.CONTEXT_LENGTH),
    (httpx.Response(400, text="tool use is not supported for this model"), A.UNSUPPORTED),
])
def test_fallback_transfers_the_same_request(net, failure, kind):
    r, _ = make(net, [M("first", tier=1), M("second", tier=2)])
    net.on("first", failure)
    rq = req(complexity="SIMPLE", checkpoint={"done": ["step 1 verified"]})
    comp = run(r.complete(rq))
    assert comp.model_id == "second" and comp.fallback_chain[0]["error_kind"] == kind
    bodies = [b for _, _, b in net.calls if b]
    assert bodies[0]["messages"] == bodies[1]["messages"]               # instructions/context/checkpoint/format
    assert "step 1 verified" in bodies[1]["messages"][-2]["content"]
    st = r.state["p:first"]
    expected = {A.RATE_LIMIT: st.cooldown_until > r.clk.t, A.QUOTA: st.exhausted_until > r.clk.t,
                A.UNSUPPORTED: st.unsupported, A.CONTEXT_LENGTH: st.max_prompt_tokens is not None,
                A.TIMEOUT: st.failures == 1, A.OUTAGE: st.failures == 1}
    assert expected[kind]


def test_exhausted_model_is_skipped_until_reset(net):
    r, _ = make(net, [M("a", tier=1), M("b", tier=2)])
    net.on("a", httpx.Response(402, text="no credits"), ok())
    run(r.complete(req(complexity="SIMPLE")))
    net.calls.clear()
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "b" and net.models_called() == ["b"]
    r.clk.t += 3601
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "a"


def test_auth_failure_opens_the_whole_provider(net):
    r, _ = make(net, [M("a", tier=1), M("a2", tier=1), M("other", "q", tier=3)])
    net.on("a", httpx.Response(401, text="invalid key"))
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "other"
    assert "a2" not in net.models_called()                              # same provider skipped after 401


def test_circuit_breaker_opens_and_half_opens(net):
    r, _ = make(net, [M("flaky", tier=1), M("steady", tier=2)], breaker_threshold=2, breaker_open_s=30)
    net.on("flaky", httpx.Response(503), httpx.Response(503), ok())
    for _ in range(2):
        assert run(r.complete(req(complexity="SIMPLE"))).model_id == "steady"
    assert r.state["p:flaky"].circuit == "open"
    net.calls.clear()
    run(r.complete(req(complexity="SIMPLE")))
    assert net.models_called() == ["steady"]                            # open: not even tried
    r.clk.t += 31
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "flaky"   # half-open trial succeeds
    assert r.state["p:flaky"].circuit == "closed"


def test_backoff_with_jitter_and_bounded_rounds(net):
    r, _ = make(net, [M("only")], breaker_threshold=10, max_rounds=2)
    net.on("only", httpx.Response(503), httpx.Response(503), ok("{}"))
    assert run(r.complete(req())).model_id == "only"
    assert r.sleeps == [0.75, 1.5]                                      # base*2^n * (0.5 + rng/2), rng=0.5

    r, _ = make(net, [M("dead")], breaker_threshold=10, max_rounds=2)
    net.on("dead", httpx.Response(503))
    with pytest.raises(ProvidersFailed) as e:
        run(r.complete(req()))
    assert len(e.value.details["attempts"]) == 3 and len(r.sleeps) == 2  # bounded


def test_non_transient_failure_is_not_retried(net):
    r, _ = make(net, [M("only")], max_rounds=2)
    net.on("only", httpx.Response(400, text="bad request"))
    with pytest.raises(ProvidersFailed):
        run(r.complete(req()))
    assert r.sleeps == [] and len(net.models_called()) == 1


# ================================================================ rate limits
def test_proactive_rate_limits(net):
    r, _ = make(net, [M("a", tier=1, limits=Limits(rpm=1)), M("b", tier=2)])
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "a"
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "b"    # a's per-minute budget used
    r.clk.t += 61
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "a"

    r, store = make(net, [M("d", tier=1, limits=Limits(rpd=2)), M("e", tier=2)])
    for _ in range(2):
        run(r.complete(req(complexity="SIMPLE")))
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "e"    # daily request limit from history


def test_provider_rate_headers(net):
    assert A.parse_duration("2m59.56s") == pytest.approx(179.56)
    assert A.parse_duration("7.66s") == pytest.approx(7.66) and A.parse_duration("120ms") == pytest.approx(0.12)
    assert A.parse_duration("30") == 30 and A.parse_duration("soon") is None
    r, _ = make(net, [M("g", "gq", tier=1), M("b", tier=2)])
    net.on("g", ok(headers={"x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "2m0s",
                            "x-ratelimit-remaining-tokens": "5000", "x-ratelimit-reset-tokens": "1s"}))
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "g"
    assert r.state["gq:g"].remaining == {"requests": "0", "tokens": "5000"}   # provider-reported only
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "b"    # daily requests exhausted
    r.clk.t += 121
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "g"


# ================================================================ budgets & token accounting
def test_budgets(net):
    r, store = make(net, [M("a")], budgets={"per_task_tokens": 500})
    run(r.complete(req(task_id="t1")))                                  # 55 tokens + 100 reserved: ok
    store.record_call(model_id="a", provider="p", ok=True, estimated=False, task_id="t1", prompt_tokens=400)
    with pytest.raises(BudgetExhausted) as e:
        run(r.complete(req(task_id="t1")))
    assert e.value.details["budget"] == "per_task_tokens"
    run(r.complete(req(task_id="t2")))                                  # other tasks unaffected

    r, store = make(net, [M("a")], budgets={"per_role_tokens": {"coder": 100}})
    with pytest.raises(BudgetExhausted):
        run(r.complete(req(project_id="p1")))
    r, store = make(net, [M("a")], budgets={"shared_tokens_per_day": 50})
    with pytest.raises(BudgetExhausted):
        run(r.complete(req()))

    r, _ = make(net, [M("capped", tier=1, limits=Limits(tpd=150)), M("spare", tier=2)])   # per-model budget
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "capped"
    assert run(r.complete(req(complexity="SIMPLE"))).model_id == "spare"


def test_token_accounting_actual_estimated_cached(net):
    r, store = make(net, [M("a")])
    net.on("a", ok(cached=32), ok(usage=False, content='{"x":1}'))
    c1, c2 = run(r.complete(req())), run(r.complete(req()))
    assert (c1.estimated, c1.prompt_tokens, c1.cached_tokens) == (False, 50, 32)
    assert c2.estimated and c2.cached_tokens is None
    labels = {u["label"]: u for u in store.usage()}
    assert labels["ACTUAL"]["prompt_tokens"] == 50 and labels["ACTUAL"]["cached_tokens"] == 32
    assert "ESTIMATED" in labels
    stats = r.stats()[0]
    assert stats["requests"] == 2 and stats["input_tokens"]["actual"] == 50
    assert stats["provider_reported_remaining"] is None                 # never invented


# ================================================================ catalogue refresh per adapter
def test_catalogue_refresh_per_adapter(net):
    models = [M("or-m", "or"), M("gq-on", "gq"), M("gq-off", "gq"), M("nv-m", "nv"), M("ol-m", "ol", free=None),
              M("or-missing", "or")]
    r, _ = make(net, models)
    net.on("GET or.test/v1/models", httpx.Response(200, json={"data": [
        {"id": "or-m", "pricing": {"prompt": "0", "completion": "0"}, "context_length": 131072,
         "supported_parameters": ["tools", "response_format"]}]}))
    net.on("GET or.test/v1/key", httpx.Response(200, json={"data": {
        "limit_remaining": None, "free_model_daily_requests": {"used": 3, "limit": 50, "remaining": 47}}}))
    net.on("GET gq.test/v1/models", httpx.Response(200, json={"data": [
        {"id": "gq-on", "active": True, "context_window": 32768}, {"id": "gq-off", "active": False}]}))
    net.on("GET nv.test/v1/models", httpx.Response(404))
    net.on("GET ol.test/api/tags", httpx.Response(200, json={"models": [{"name": "ol-m"}]}))
    net.on("POST ol.test/api/show", httpx.Response(200, json={"model_info": {"llama.context_length": 8192}}))
    report = run(r.refresh())
    assert report["nv"]["status"] == "no_listing" and report["or"]["models_listed"] == 1
    s = {x["id"]: x for x in r.stats()}
    assert s["or-m"]["eligibility"] == "provider_pricing" and s["or-m"]["tool_calling"] is True
    assert s["or-m"]["provider_quota"]["free_model_daily_requests"]["remaining"] == 47
    assert s["or-missing"]["available"] is False                        # not listed by the provider
    assert s["gq-on"]["context_tokens"] == 8192                         # min(config 8192, provider 32768)
    assert s["gq-off"]["available"] is False
    assert s["nv-m"]["available"] is None and s["nv-m"]["free_eligible"]   # unknown != blocked
    assert s["ol-m"]["eligibility"] == "local_provider"
    assert r.context_tokens(r.registry.get("ol:ol-m")) == 8192


# ================================================================ context optimization
def test_context_optimization_helpers():
    readme = "R" * 500
    d = dedupe({"repository": {"readme": readme}, "files_content": {"README.md": {"content": readme}}})
    assert d["files_content"]["README.md"]["content"] == "<<duplicate of $.repository.readme>>"

    files = {"src/auth/login.py": "def login(user, password): ...", "src/billing.py": "invoice",
             "docs/intro.md": "hello"}
    assert relevant_files("Fix login password validation", list(files), files.get, k=2)[0] == "src/auth/login.py"
    assert relevant_files("", list(files), files.get) == []

    long = "line\n" * 2000
    short = compress_text(long, 100)
    assert len(short) < len(long) and "omitted" in short
    ctx, notes = fit_context({"repository": {"files": ["f"] * 3000}, "files_content": {"a.py": "keep"}},
                             600, ("repository",))
    assert ctx["files_content"] == {"a.py": "keep"} and notes             # rewritable content untouched


def test_conversation_summarization_when_context_too_small(net):
    r, _ = make(net, [M("tiny", context_tokens=1200)])
    net.on("tiny", ok("summary: decided X; file a.py"), ok("{}"))
    msgs = [SYS] + [{"role": "user" if i % 2 else "assistant", "content": "turn " + "y" * 1500} for i in range(6)] \
        + [{"role": "user", "content": "final question"}]
    comp = run(r.complete(RouteRequest(messages=msgs, role="coder", capability="code")))
    assert comp.model_id == "tiny"
    final_body = [b for _, _, b in net.calls if b][-1]
    assert "Summary of earlier conversation" in final_body["messages"][1]["content"]
    assert final_body["messages"][-1]["content"] == "final question"
