"""End-to-end through HTTP and WebSocket with the real app lifespan (orchestrator start/shutdown)."""
from conftest import make_settings, sync_until
from fastapi.testclient import TestClient

from factoryx.api.app import create_app

H = {"actor": "yash", "reason": "test"}


def project_status(c, pid):
    return c.get(f"/api/projects/{pid}").json()["status"]


def test_http_lifecycle_and_ws_disconnect(env, fake):
    fake.delay = 0.2
    app = create_app(make_settings(env), transport=fake.transport)
    with TestClient(app) as c:
        h = c.get("/api/health").json()
        assert h["status"] == "ok" and h["orchestrator"]["started"] and h["models"]["usable"] == 2

        p = c.post("/api/projects", json={"name": "demo", "repo_path": str(env / "repo"),
                                          "requirement": "Add /hello", "actor": "yash"}).json()
        assert p["status"] == "IDLE"
        with c.websocket_connect("/ws") as ws:
            assert c.post(f"/api/projects/{p['id']}/start", json=H).json()["status"] == "ANALYZING"
            assert ws.receive_json()["type"] == "project.transition"
        # dashboard gone mid-execution: the factory keeps going
        sync_until(lambda: project_status(c, p["id"]) in ("BLOCKED", "FAILED", "COMPLETED"))

        detail = c.get(f"/api/projects/{p['id']}").json()
        assert [t["status"] for t in detail["tasks"]] == ["done"] * 5 and detail["status"] == "COMPLETED"
        evs = c.get(f"/api/projects/{p['id']}/events").json()
        assert evs[0]["actor"] == "human:yash"
        assert any(e["actor"] == "agent:analyst" for e in evs)
        usage = c.get("/api/usage").json()
        assert sum(u["calls"] for u in usage) == 5 and all(u["estimated"] == 0 for u in usage)
        assert {r["name"] for r in c.get("/api/agents").json()["roles"]} == {"analyst", "planner", "coder", "tester", "debugger", "reviewer"}
        q = c.get(f"/api/projects/{p['id']}/quality").json()
        assert q["status"] == "VERIFIED" and q["counts"]["VERIFIED"] == 2
        calls = c.get("/api/model-calls", params={"project_id": p["id"]}).json()
        assert len(calls) == 5 and calls[0]["id"] < calls[-1]["id"] and calls[0]["role"] == "analyst"
        assert "prompt" not in calls[0] and calls[0]["prompt_tokens"] == 100
        procs = c.get("/api/processes", params={"project_id": p["id"]}).json()
        assert [x["purpose"] for x in procs] == ["test"] and procs[0]["exit_code"] == 0
        runs = c.get(f"/api/projects/{p['id']}/test-runs").json()
        assert [(x["status"], x["passed"]) for x in runs] == [("PASSED", 1)]
        assert c.get("/api/processes").status_code == 422
        tc = c.get(f"/api/projects/{p['id']}/toolchain").json()
        assert tc["root"] == detail["workspace"]["path"]
        assert [x["argv"][-2:] for x in tc["commands"] if x["kind"] == "test"] == [["pytest", "-q"]]   # tester wrote tests/
        audit = c.get("/api/audit").json()
        assert audit and all(e["actor"].startswith("human:") for e in audit)

        # delivered: the final report, live from stored data, as JSON and Markdown
        rep = c.get(f"/api/projects/{p['id']}/report").json()
        assert rep["project"]["status"] == "COMPLETED" and rep["models"]["calls"] == 5
        md = c.get(f"/api/projects/{p['id']}/report", params={"format": "md"})
        assert md.headers["content-type"].startswith("text/markdown") and "**Status when written:** COMPLETED" in md.text
        # a completed project can't be cancelled; merging needs a valid branch and an actor/reason
        assert c.post(f"/api/projects/{p['id']}/cancel", json=H).json()["error"]["code"] == "invalid_transition"
        assert c.post(f"/api/projects/{p['id']}/merge", json={**H, "target_branch": "nope"}).json()["error"]["code"] == "invalid_request"
        assert c.post(f"/api/projects/{p['id']}/merge", json={"target_branch": "main"}).status_code == 422


def test_structured_errors(env, fake):
    app = create_app(make_settings(env), transport=fake.transport)
    with TestClient(app) as c:
        r = c.get("/api/projects/nope")
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
        r = c.post("/api/projects", json={"name": "x", "repo_path": str(env / "missing"),
                                          "requirement": "r", "actor": "y"})
        assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"
        r = c.post("/api/projects", json={"name": "x"})
        assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
        p = c.post("/api/projects", json={"name": "x", "repo_path": str(env / "repo"),
                                          "requirement": "r", "actor": "y"}).json()
        r = c.post(f"/api/projects/{p['id']}/resume", json=H)
        assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_transition"


def test_health_degraded_without_models(env, fake, monkeypatch):
    monkeypatch.delenv("FX_KEY")
    with TestClient(create_app(make_settings(env), transport=fake.transport)) as c:
        h = c.get("/api/health").json()
        assert h["status"] == "degraded" and h["models"]["usable"] == 0
        assert h["providers"][0] == {"name": "fx", "configured": False, "local": False}
