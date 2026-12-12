"""DELIVERING phase, final report and human-approved merge (M08-T01, M08-T02)."""
import asyncio
import json

import pytest
from conftest import close_orch, git, make_orch, until

from factoryx.errors import FactoryError, InvalidTransition


def run(coro):
    return asyncio.run(coro)


async def completed(o, env):
    p = o.create_project("demo", str(env / "repo"), "Add a /hello endpoint", False, "human:t")
    await o.start_project(p["id"], "human:t")
    await until(lambda: o.store.get_project(p["id"])["status"] in ("BLOCKED", "FAILED", "COMPLETED"))
    proj = o.store.get_project(p["id"])
    assert proj["status"] == "COMPLETED", proj["error"]
    return proj


def test_delivery_completes_with_patch_and_report_traced_to_stored_data(env, fake):
    async def go():
        repo = env / "repo"
        user_head = git(repo, "rev-parse", "HEAD")
        o = await make_orch(env, fake)
        p = await completed(o, env)
        pid, ws = p["id"], p["workspace"]
        out = env / "deliveries" / pid
        patch = (out / "changes.patch").read_text()
        assert "def hello" in patch and "tests/test_app.py" in patch
        rep = json.loads((out / "report.json").read_text())
        # every figure is the stored data
        calls = o.store.list_model_calls(pid)
        assert rep["models"]["calls"] == len(calls) == 5
        assert rep["models"]["total_tokens"]["actual"] == sum(c["prompt_tokens"] + c["completion_tokens"] for c in calls)
        assert [r["round"] for r in rep["tests"]] == sorted({r["round"] for r in o.store.list_test_runs(pid)})
        assert len(rep["tasks"]) == len(o.store.list_tasks(pid))
        assert rep["deliverable"]["head"] == git(repo, "rev-parse", ws["branch"])
        assert len(rep["deliverable"]["commits"]) == 4 and rep["deliverable"]["patch"] == str(out / "changes.patch")
        assert rep["quality_gate"]["status"] == "VERIFIED"
        assert [(e["type"], e["data"].get("to")) for e in rep["human_interventions"]] == \
            [("project.created", None), ("project.transition", "ANALYZING")]                 # created + started
        assert set(rep["timings"]["seconds_per_phase"]) >= {"ANALYZING", "TESTING", "REVIEWING"}  # written during DELIVERING
        assert any("minor review finding" in g for g in rep["open_gaps"])                 # nothing hidden
        md = (out / "report.md").read_text()
        for section in ("## Deliverable", "## Tasks and quality gate", "## Checks", "## Models and tokens", "## Open gaps"):
            assert section in md
        [ev] = [e["data"] for e in o.store.list_events(pid) if e["type"] == "delivery.ready"]
        assert ev["quality_gate"] == "VERIFIED"
        # the user's branch is untouched until a human approves a merge
        assert git(repo, "rev-parse", "HEAD") == user_head and git(repo, "status", "--porcelain") == ""
        await close_orch(o)
    run(go())


def test_approved_merge_fast_forwards_the_users_branch(env, fake):
    async def go():
        repo = env / "repo"
        o = await make_orch(env, fake)
        idle = o.create_project("x", str(repo), "r", False, "human:t")
        with pytest.raises(InvalidTransition):
            await o.merge_delivery(idle["id"], "main", "human:t", "too early")
        p = await completed(o, env)
        tip = git(repo, "rev-parse", p["workspace"]["branch"])
        for bad in ("factoryx/x", "no-such-branch", "bad..name"):
            with pytest.raises(FactoryError):
                await o.merge_delivery(p["id"], bad, "human:t", "x")
        (repo / "README.md").write_text("# local edit\n")                     # user's tree is dirty
        with pytest.raises(FactoryError, match="uncommitted"):
            await o.merge_delivery(p["id"], "main", "human:t", "ship it")
        git(repo, "checkout", "--", "README.md")
        res = await o.merge_delivery(p["id"], "main", "human:yash", "ship it")
        assert res["mode"] == "fast-forward" and git(repo, "rev-parse", "main") == tip
        assert "def hello" in (repo / "app.py").read_text()                     # checked-out tree moved with it
        [ev] = [e for e in o.store.list_events(p["id"]) if e["type"] == "delivery.merged"]
        assert ev["actor"] == "human:yash" and ev["data"]["reason"] == "ship it"
        await close_orch(o)
    run(go())


def test_approved_merge_into_a_diverged_branch_is_a_normal_merge(env, fake):
    async def go():
        repo = env / "repo"
        git(repo, "branch", "release")
        o = await make_orch(env, fake)
        p = await completed(o, env)
        git(repo, "checkout", "-q", "release")                       # the release branch moves on meanwhile
        (repo / "CHANGELOG.md").write_text("release notes\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "release work")
        git(repo, "checkout", "-q", "main")
        before = git(repo, "rev-parse", "release")
        with pytest.raises(FactoryError, match="merge it there yourself"):
            git(repo, "checkout", "-q", "release")
            try:
                await o.merge_delivery(p["id"], "release", "human:t", "x")   # diverged and checked out: refused
            finally:
                git(repo, "checkout", "-q", "main")
        res = await o.merge_delivery(p["id"], "release", "human:t", "release it")
        assert res["mode"] == "merge" and res["from"] == before
        parents = git(repo, "log", "-1", "--format=%P", "release").split()
        assert parents == [before, git(repo, "rev-parse", p["workspace"]["branch"])]
        files = git(repo, "ls-tree", "-r", "--name-only", "release").split()
        assert {"CHANGELOG.md", "app.py", "tests/test_app.py"} <= set(files)
        assert not (env / "worktrees" / p["id"] / "deliver").exists()
        await close_orch(o)
    run(go())
