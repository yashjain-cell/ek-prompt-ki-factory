"""Integration tests of the orchestrator against a scripted OpenAI-compatible endpoint."""
import asyncio
import json

import pytest
from conftest import ANALYSIS, close_orch, git, make_orch, until

from factoryx.core.contracts import TaskContract
from factoryx.core.lifecycle import PIPELINE
from factoryx.core.phases import analyzing, planning
from factoryx.errors import InstanceLocked
from factoryx.storage.store import Store


def run(coro):
    return asyncio.run(coro)


def status(o, pid):
    return o.store.get_project(pid)["status"]


def new_project(o, env, confidential=False):
    return o.create_project("demo", str(env / "repo"), "Add a /hello endpoint", confidential, "human:t")


async def passthrough(nxt):
    async def h(orch, project):
        return nxt
    return h


def test_pipeline_through_integration_on_real_git(env, fake):
    async def go():
        repo = env / "repo"
        user_head = git(repo, "rev-parse", "HEAD")
        o = await make_orch(env, fake)
        p = new_project(o, env)
        await o.start_project(p["id"], "human:t")
        await until(lambda: status(o, p["id"]) in ("BLOCKED", "FAILED", "COMPLETED"))
        proj = o.store.get_project(p["id"])
        assert proj["status"] == "COMPLETED", proj["error"]

        a, pl = o.store.list_tasks(p["id"], "ANALYZING")[0], o.store.list_tasks(p["id"], "PLANNING")[0]
        assert a["result"]["summary"] == ANALYSIS["summary"] and pl["status"] == "done"
        assert "app.py" in a["contract"]["context"]["repository"]["files"]
        execs = o.store.list_tasks(p["id"], "EXECUTING")
        assert [(t["role"], t["status"]) for t in execs] == [("coder", "done"), ("tester", "done")]
        assert execs[1]["contract"]["depends_on"] == [execs[0]["id"]]
        assert execs[0]["evidence"]["kind"] == "merged_commit" and execs[0]["evidence"]["files"] == ["app.py"]

        # the integration branch really contains both tasks' work, tester built on coder's code
        ws = proj["workspace"]
        assert "def hello" in git(repo, "show", f"{ws['branch']}:app.py")
        assert "from app import hello" in git(repo, "show", f"{ws['branch']}:tests/test_app.py")
        assert git(repo, "merge-base", "--is-ancestor", execs[0]["evidence"]["merge_commit"],
                   execs[1]["evidence"]["commit"]) == ""
        # the user's branch, HEAD and working tree are untouched; task worktrees/branches cleaned up
        assert git(repo, "rev-parse", "HEAD") == user_head and git(repo, "status", "--porcelain") == ""
        assert git(repo, "branch", "--list", f"factoryx/{p['id']}/task-*") == ""
        assert not any(d.name.startswith("task-") for d in (env / "worktrees" / p["id"]).iterdir())

        flow = [e["data"]["to"] for e in o.store.list_events(p["id"]) if e["type"] == "project.transition"]
        assert flow == ["ANALYZING", "PLANNING", "EXECUTING", "INTEGRATING", "TESTING", "REVIEWING", "DELIVERING",
                        "COMPLETED"]
        # TESTING really ran the tester's test against the coder's code, on the integration tip
        [run_] = o.store.list_test_runs(p["id"])
        assert (run_["kind"], run_["status"], run_["passed"], run_["failed"]) == ("test", "PASSED", 1, 0)
        assert run_["commit_sha"] == git(repo, "rev-parse", ws["branch"]) and run_["argv"][-3:] == ["-m", "pytest", "-q"]
        assert o.store.list_processes(project_id=p["id"])[0]["status"] == "exited"
        assert not (env / "worktrees" / p["id"] / "checks").exists()       # check checkout cleaned up
        # quality gate: both planned tasks VERIFIED from real evidence (merge, passing tests, review verdicts)
        from factoryx.core import gate
        report = await gate.evaluate(o, o.store.get_project(p["id"]))
        assert report["status"] == "VERIFIED" and [t["status"] for t in report["tasks"]] == ["VERIFIED"] * 2
        assert report["tasks"][0]["criteria"] == [{"text": "GET /hello returns 200", "met": True,
                                                   "evidence": "app.py:3 def hello"}]
        [g] = [e["data"] for e in o.store.list_events(p["id"]) if e["type"] == "quality.gate"]
        assert (g["status"], g["VERIFIED"]) == ("VERIFIED", 2)
        integrated = [e for e in o.store.list_events(p["id"]) if e["type"] == "workspace.integrated"]
        assert integrated[0]["data"]["commits"] == 4      # 2 task commits + 2 merge commits
        await close_orch(o)
    run(go())


def test_full_lifecycle_to_completed(env, fake):
    async def go():
        later = {ph: await passthrough(PIPELINE[i + 1]) for i, ph in enumerate(PIPELINE)
                 if ph in ("EXECUTING", "INTEGRATING", "TESTING", "REVIEWING", "DELIVERING")}
        o = await make_orch(env, fake, phases={"ANALYZING": analyzing, "PLANNING": planning, **later})
        p = new_project(o, env)
        await o.start_project(p["id"], "human:t")
        await until(lambda: status(o, p["id"]) == "COMPLETED")
        flow = [e["data"]["to"] for e in o.store.list_events(p["id"]) if e["type"] == "project.transition"]
        assert flow == PIPELINE[1:]
        await close_orch(o)
    run(go())


async def fan_out(n):
    async def h(orch, project):
        if not orch.store.list_tasks(project["id"], "ANALYZING"):
            c = TaskContract(role="analyst", objective="x").model_dump()
            orch.create_tasks(project["id"], "ANALYZING",
                              [{"role": "analyst", "title": f"t{i}", "contract": c} for i in range(n)])
        await orch.run_phase_tasks(project["id"], "ANALYZING")
        return "PLANNING"
    return h


def test_concurrency_limit(env, fake):
    async def go():
        fake.delay = 0.05
        o = await make_orch(env, fake, phases={"ANALYZING": await fan_out(6)}, max_concurrency=2)
        p = new_project(o, env)
        await o.start_project(p["id"], "human:t")
        await until(lambda: status(o, p["id"]) == "BLOCKED")      # PLANNING has no handler here
        assert fake.max_inflight == 2 and len(fake.calls) == 6
        await close_orch(o)
    run(go())


def test_duplicate_execution_prevented(env, fake):
    async def go():
        o = await make_orch(env, fake, phases={})
        p = new_project(o, env)
        o.store.transition_project(p["id"], "ANALYZING", actor="t")
        (t,) = o.create_tasks(p["id"], "ANALYZING", [{"role": "analyst", "title": "a",
                                                       "contract": TaskContract(role="analyst", objective="x").model_dump()}])
        await asyncio.gather(o._execute(t), o._execute(t), o._execute(t))
        assert len(fake.calls) == 1 and o.store.get_task(t["id"])["attempts"] == 1
        o._spawn(p["id"]); o._spawn(p["id"])
        assert len(o.drivers) == 1
        await close_orch(o)
    run(go())


def test_retry_then_success_and_retry_budget(env, fake):
    async def go():
        fake.script["analyst"] = ["not json", '{"summary": ""}', ANALYSIS]
        o = await make_orch(env, fake, phases={"ANALYZING": analyzing}, max_retries=3)
        p = new_project(o, env)
        await o.start_project(p["id"], "human:t")
        await until(lambda: status(o, p["id"]) == "BLOCKED")
        t = o.store.list_tasks(p["id"], "ANALYZING")[0]
        assert t["status"] == "done" and t["attempts"] == 3

        fake.script["analyst"] = ["never valid"]
        p2 = new_project(o, env)
        await o.start_project(p2["id"], "human:t")
        await until(lambda: status(o, p2["id"]) == "FAILED")
        proj = o.store.get_project(p2["id"])
        assert proj["error"]["code"] == "phase_failed"
        assert proj["error"]["details"]["last_error"]["code"] == "invalid_agent_output"
        assert o.store.list_tasks(p2["id"])[0]["attempts"] == 3
        await close_orch(o)
    run(go())


def test_no_model_blocks_without_burning_attempts(env, fake, monkeypatch):
    async def go():
        o = await make_orch(env, fake)
        p = new_project(o, env, confidential=True)       # needs a local provider; none configured
        await o.start_project(p["id"], "human:t")
        await until(lambda: status(o, p["id"]) == "BLOCKED")
        t = o.store.list_tasks(p["id"])[0]
        assert t["status"] == "pending" and t["attempts"] == 0 and fake.calls == []
        assert o.store.get_project(p["id"])["error"]["details"]["local_only"] is True
        await close_orch(o)
    run(go())


def test_pause_keeps_inflight_result_and_resume_continues(env, fake):
    async def go():
        fake.gate = asyncio.Event()
        o = await make_orch(env, fake)
        p = new_project(o, env)
        await o.start_project(p["id"], "human:t")
        await until(lambda: fake.inflight == 1)
        await o.pause(p["id"], "human:t", "review requirement")
        fake.gate.set()
        await until(lambda: o.store.list_tasks(p["id"])[0]["status"] == "done")
        await asyncio.sleep(0.1)
        assert status(o, p["id"]) == "PAUSED" and fake.calls_for("planner") == []
        await o.resume(p["id"], "human:t", "go")
        await until(lambda: status(o, p["id"]) == "COMPLETED")    # ran to the end
        assert len(fake.calls_for("analyst")) == 1               # analysis not redone
        await close_orch(o)
    run(go())


def test_cancel_stops_running_agent(env, fake):
    async def go():
        fake.gate = asyncio.Event()
        o = await make_orch(env, fake)
        p = new_project(o, env)
        await o.start_project(p["id"], "human:t")
        await until(lambda: fake.inflight == 1)
        await o.cancel(p["id"], "human:t", "requirement withdrawn")
        assert status(o, p["id"]) == "CANCELLED"
        assert [t["status"] for t in o.store.list_tasks(p["id"])] == ["cancelled"]
        assert not o.drivers and not o.running
        await close_orch(o)
    run(go())


def test_graceful_shutdown_then_restart_resumes(env, fake):
    async def go():
        fake.gate = asyncio.Event()
        o = await make_orch(env, fake, shutdown_timeout=0.1)
        p = new_project(o, env)
        await o.start_project(p["id"], "human:t")
        await until(lambda: fake.inflight == 1)
        with pytest.raises(InstanceLocked):
            await make_orch(env, fake)                          # second instance refused
        await close_orch(o)
        t = Store(env / "factoryx.db").list_tasks(p["id"])[0]
        assert t["status"] == "pending" and t["attempts"] == 0   # attempt refunded
        assert Store(env / "factoryx.db").get_project(p["id"])["status"] == "ANALYZING"

        fake.gate = None
        o2 = await make_orch(env, fake)
        await until(lambda: status(o2, p["id"]) in ("BLOCKED", "COMPLETED"))
        assert o2.store.list_tasks(p["id"])[0]["status"] == "done"
        await close_orch(o2)
    run(go())


def test_crash_recovery(env, fake):
    async def go():
        o = await make_orch(env, fake, phases={})
        p = new_project(o, env)
        o.store.transition_project(p["id"], "ANALYZING", actor="t")
        (t,) = o.create_tasks(p["id"], "ANALYZING", [{"role": "analyst", "title": "a",
                                                       "contract": TaskContract(role="analyst", objective="x").model_dump()}])
        o.store.claim_task(t["id"], "o")                        # 'running' when the process "dies"
        o._lock.close()
        o.store.db.close()                                      # no shutdown: simulated crash

        o2 = await make_orch(env, fake)
        await until(lambda: status(o2, p["id"]) in ("BLOCKED", "COMPLETED"))
        t2 = o2.store.get_task(t["id"])
        assert t2["status"] == "done" and t2["attempts"] == 2    # crash attempt counts
        recovered = [e for e in o2.store.list_events(p["id"]) if e["data"].get("reason") == "interrupted by restart"]
        assert len(recovered) == 1
        await close_orch(o2)
    run(go())


def test_human_cancel_of_running_task(env, fake):
    async def go():
        fake.gate = asyncio.Event()
        o = await make_orch(env, fake)
        p = new_project(o, env)
        await o.start_project(p["id"], "human:t")
        await until(lambda: fake.inflight == 1)
        tid = o.store.list_tasks(p["id"])[0]["id"]
        await o.human_task_transition(tid, "cancelled", "human:t", "not needed")
        fake.gate.set()                                         # let the planner call through
        await until(lambda: status(o, p["id"]) in ("BLOCKED", "COMPLETED"))    # analysis skipped, plan ran
        assert o.store.get_task(tid)["status"] == "cancelled"
        await close_orch(o)
    run(go())


def test_budget_exhaustion_blocks_without_burning_attempts(env, fake):
    async def go():
        cfg = json.loads((env / "models.json").read_text())
        cfg["budgets"] = {"per_task_tokens": 50}            # smaller than any prompt
        (env / "models.json").write_text(json.dumps(cfg))
        o = await make_orch(env, fake)
        p = new_project(o, env)
        await o.start_project(p["id"], "human:t")
        await until(lambda: status(o, p["id"]) == "BLOCKED")
        proj = o.store.get_project(p["id"])
        assert proj["error"]["details"]["cause"] == "budget_exhausted"
        t = o.store.list_tasks(p["id"])[0]
        assert t["status"] == "pending" and t["attempts"] == 0 and fake.calls == []
        await close_orch(o)
    run(go())


def test_overlapping_tasks_serialize_and_already_done_work_is_no_changes(env, fake):
    """Real-model finding: the planner listed the same file in two unlinked tasks, and the first task did
    the second's work. The second must wait for the first and finish as no_changes, not fail."""
    async def go():
        dup = {"title": "Again", "role": "coder", "objective": "Add /hello", "acceptance_criteria": ["ok"],
               "files": ["app.py"]}
        fake.script["planner"] = [{"summary": "two", "tasks": [{**dup, "title": "First"}, dup]}]
        o = await make_orch(env, fake)
        p = new_project(o, env)
        await o.start_project(p["id"], "human:t")
        await until(lambda: status(o, p["id"]) in ("BLOCKED", "FAILED", "COMPLETED"), timeout=60)
        assert status(o, p["id"]) == "COMPLETED"
        first, second = o.store.list_tasks(p["id"], "EXECUTING")
        assert second["contract"]["depends_on"] == [first["id"]]
        assert (first["evidence"]["kind"], second["evidence"]["kind"]) == ("merged_commit", "no_changes")
        await close_orch(o)
    run(go())
