"""Factory Floor reporting (BX-02, BX-03): pipeline, heartbeat, stage_change, human_intervention, done once."""
import asyncio
import json

import httpx
from conftest import close_orch, make_orch, make_settings, until
from fastapi.testclient import TestClient

from factoryx.api.app import create_app
from factoryx.reporting.floor import RATE_LIMIT, STAGES, FloorReporter


class FakeFloor:
    def __init__(self):
        self.events: list[dict] = []
        self.headers: list[dict] = []
        self.status = 202
        self.down = False
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("floor unreachable")
        self.events.append(json.loads(request.content))
        self.headers.append(dict(request.headers))
        return httpx.Response(self.status, json={"problems": ["x"]} if self.status == 400 else {})

    def of(self, type):
        return [e for e in self.events if e["type"] == type]


def run(coro):
    return asyncio.run(coro)


def reporter(o, floor, interval=3600.0):
    return FloorReporter(o, "http://floor.test/v1/events", "team-token", interval, transport=floor.transport)


def walk_to_completed(o):
    p = o.create_project("demo", "/nowhere", "req", False, "human:t")
    for phase in ["ANALYZING", *list(STAGES)[1:], "COMPLETED"]:
        o.store.transition_project(p["id"], phase, actor="orchestrator")
    return o.store.get_project(p["id"])


def claimed(r, p):
    r.claim(p["id"])
    return p


def test_full_run_reports_pipeline_stages_humans_usage_and_one_done(env, fake):
    async def go():
        floor = FakeFloor()
        o = await make_orch(env, fake)
        r = reporter(o, floor)
        r.start()
        try:
            p = o.create_project("demo", str(env / "repo"), "Add a /hello endpoint", False, "human:t")
            await o.start_project(p["id"], "human:t")
            await until(lambda: floor.of("done"))
            assert o.store.get_project(p["id"])["status"] == "COMPLETED"
            first = floor.events[0]
            assert first == {"type": "pipeline", "stages": list(STAGES.values()), "stage": "analyze"}
            assert floor.headers[0]["authorization"] == "Bearer team-token"
            changes = [e["stage"] for e in floor.of("stage_change")]
            assert {"plan", "execute", "test", "review", "deliver"} <= set(changes)
            humans = floor.of("human_intervention")
            assert humans and humans[0]["human_interventions"] == 2      # created + started by a person
            last = floor.of("stage_change")[-1]
            assert last["status"] == "done" and last["progress"]["done"] == last["progress"]["total"] > 0
            assert last["tests"]["passed"] > 0 and last["tests"]["failed"] == 0
            usage = last["usage"]
            assert usage["llm_calls"] == len(o.store.list_model_calls(p["id"]))
            assert sum(m["input_tokens"] for m in usage["by_model"]) > 0
            assert all(len(e.get("now", "")) <= 200 for e in floor.events)
            # done exactly once: not again on later ticks, nor after a restart (persisted)
            await r.tick()
            again = reporter(o, floor)
            await again.tick()
            await again.client.aclose()
            assert len(floor.of("done")) == 1
            assert len(o.store.list_events_of_type(p["id"], "floor.done_sent")) == 1
            assert (env / "logs" / "floor.jsonl").read_text().count('"done"') >= 1
        finally:
            await r.stop()
            await close_orch(o)
    run(go())


def test_unreachable_server_never_raises_and_done_is_retried(env, fake):
    async def go():
        floor = FakeFloor()
        o = await make_orch(env, fake)
        r = reporter(o, floor)
        try:
            p = claimed(r, walk_to_completed(o))
            floor.down = True
            await r.tick()                                 # must not raise
            assert not o.store.list_events_of_type(p["id"], "floor.done_sent")
            floor.down, floor.status = False, 400          # rejected: still not counted as sent
            await r.tick()
            assert not o.store.list_events_of_type(p["id"], "floor.done_sent")
            floor.status = 202
            await r.tick()
            await r.tick()
            assert len(floor.of("done")) == 1 + 1          # the rejected 400 attempt + the accepted one
            assert len(o.store.list_events_of_type(p["id"], "floor.done_sent")) == 1
        finally:
            await r.client.aclose()
            await close_orch(o)
    run(go())


def test_blocked_and_paused_map_to_floor_statuses(env, fake):
    async def go():
        floor = FakeFloor()
        o = await make_orch(env, fake)
        r = reporter(o, floor)
        try:
            p = o.create_project("demo", "/nowhere", "req", False, "human:t")
            o.store.transition_project(p["id"], "ANALYZING", actor="orchestrator")
            r.claim(p["id"])
            o.store.transition_project(p["id"], "PLANNING", actor="orchestrator")
            o.store.transition_project(p["id"], "BLOCKED", actor="orchestrator",
                                       error={"code": "x", "message": "no usable model"})
            await r.tick()
            hb = floor.of("heartbeat")[-1]
            assert (hb["stage"], hb["status"]) == ("plan", "blocked") and "no usable model" in hb["now"]
            o.store.transition_project(p["id"], "PLANNING", actor="orchestrator")
            o.store.transition_project(p["id"], "PAUSED", actor="human:t")
            await r.tick()
            assert floor.of("heartbeat")[-1]["status"] == "waiting_on_human"
            assert not floor.of("done")
        finally:
            await r.client.aclose()
            await close_orch(o)
    run(go())


def test_non_essential_messages_stay_under_the_rate_limit(env, fake):
    async def go():
        floor = FakeFloor()
        o = await make_orch(env, fake)
        r = reporter(o, floor)
        try:
            for _ in range(RATE_LIMIT + 10):
                await r.send({"type": "heartbeat"})
            assert len(floor.events) == RATE_LIMIT < 30
            assert await r.send({"type": "done"}, essential=True)   # done is never dropped locally
        finally:
            await r.client.aclose()
            await close_orch(o)
    run(go())


def test_app_runs_the_reporter_only_when_configured(env, fake):
    with TestClient(create_app(make_settings(env), transport=fake.transport)) as c:
        assert c.app.state.floor is None
    floor = FakeFloor()
    s = make_settings(env, floor_url="http://floor.test/v1/events", floor_token="t")
    with TestClient(create_app(s, transport=fake.transport, floor_transport=floor.transport)) as c:
        assert isinstance(c.app.state.floor, FloorReporter)


def test_projects_not_started_while_reporting_is_on_are_never_sent(env, fake):
    async def go():
        floor = FakeFloor()
        o = await make_orch(env, fake)
        try:
            walk_to_completed(o)                       # an old project, e.g. from earlier testing
            r = reporter(o, floor)
            await r.tick()
            assert floor.events == []                  # no pipeline, no heartbeat, no done
            await r.client.aclose()
        finally:
            await close_orch(o)
    run(go())


def test_dry_run_logs_but_sends_nothing_and_never_leaks_into_a_real_run(env, fake):
    async def go():
        floor = FakeFloor()
        o = await make_orch(env, fake)
        try:
            dry = FloorReporter(o, "http://floor.test/v1/events", "t", transport=floor.transport, dry_run=True)
            p = claimed(dry, walk_to_completed(o))
            await dry.tick()
            await dry.client.aclose()
            assert floor.events == []
            log = (env / "logs" / "floor.jsonl").read_text()
            assert '"done"' in log and "dry run: not sent" in log
            real = reporter(o, floor)                  # switched to real: the dry-run project is not reported
            await real.tick()
            await real.client.aclose()
            assert floor.events == [] and real.project() is None and dry.project()["id"] == p["id"]
        finally:
            await close_orch(o)
    run(go())
