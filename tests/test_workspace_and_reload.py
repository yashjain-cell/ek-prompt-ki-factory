"""Milestone 3 (git workspaces, merge control) and safe configuration reload."""
import asyncio
import json
import os
import sqlite3

import pytest
from conftest import MODELS, close_orch, git, make_orch, until

from factoryx.agents.roles import ROLES
from factoryx.agents.runner import run_code_task
from factoryx.config import load_dotenv
from factoryx.core.contracts import FileChange, TaskContract
from factoryx.core.phases import executing, integrating
from factoryx.errors import InvalidRequest, NoModelAvailable
from factoryx.providers.router import RouteRequest
from factoryx.storage.store import Store
from factoryx.workspace.git import UnsafeChange, Workspaces, safe_relpath


def run(coro):
    return asyncio.run(coro)


def status(o, pid):
    return o.store.get_project(pid)["status"]


# ---------------------------------------------------------------- change safety
def test_path_and_overwrite_safety(tmp_path):
    for bad in ["../x", "/etc/passwd", "C:/x", "a/../../x", ".git/config", "src/.GIT/hooks/x", ""]:
        with pytest.raises(UnsafeChange):
            safe_relpath(bad)
    (tmp_path / "big.py").write_text("x" * 50_000)
    (tmp_path / "unseen.py").write_text("keep me")
    shown = Workspaces.read_files(tmp_path, ["big.py", "new.py"])
    assert shown["big.py"]["truncated"] and shown["new.py"] == {"exists": False}

    def change(path, action="write", content="y"):
        return FileChange(path=path, action=action, content=content)
    for bad in ([change("big.py")], [change("unseen.py")], [change("unseen.py", "delete", None)],
                [change("new.py"), change("unseen.py")]):           # last: valid + invalid => nothing written
        with pytest.raises(UnsafeChange):
            Workspaces.apply_changes(tmp_path, bad, shown)
    assert not (tmp_path / "new.py").exists() and (tmp_path / "unseen.py").read_text() == "keep me"
    assert Workspaces.apply_changes(tmp_path, [change("pkg/new.py")], shown) == ["pkg/new.py"]


# ---------------------------------------------------------------- merge control
async def _project_in_executing(o, env, specs):
    p = o.create_project("demo", str(env / "repo"), "req", False, "human:t")
    for ph in ("ANALYZING", "PLANNING", "EXECUTING"):
        o.store.transition_project(p["id"], ph, actor="t")
    o.create_tasks(p["id"], "EXECUTING", specs)
    return p


def _coder_spec(title):
    return {"role": "coder", "title": title,
            "contract": TaskContract(role="coder", objective=title, context={"files": ["app.py"]}).model_dump()}


def test_concurrent_edits_conflict_then_retry_from_new_tip(env, fake):
    async def go():
        a = {"summary": "a", "changes": [{"path": "app.py", "action": "write", "content": "A = 1\n"}]}
        b = {"summary": "b", "changes": [{"path": "app.py", "action": "write", "content": "B = 2\n"}]}
        fake.script["coder"] = [a, b]           # retries keep getting b
        fake.delay = 0.3                        # both worktrees branch from the same tip
        o = await make_orch(env, fake, phases={"EXECUTING": executing, "INTEGRATING": integrating},
                            max_concurrency=2)
        p = await _project_in_executing(o, env, [_coder_spec("first"), _coder_spec("second")])
        o._spawn(p["id"])
        await until(lambda: status(o, p["id"]) == "BLOCKED", timeout=20)     # TESTING has no handler here
        tasks = o.store.list_tasks(p["id"], "EXECUTING")
        assert all(t["status"] == "done" for t in tasks)
        assert sorted(t["attempts"] for t in tasks) == [1, 2]
        conflicts = [e for e in o.store.list_events(p["id"])
                     if (e["data"].get("error") or {}).get("code") == "merge_conflict"]
        assert len(conflicts) == 1 and conflicts[0]["data"]["error"]["details"]["files"] == ["app.py"]
        branch = o.store.get_project(p["id"])["workspace"]["branch"]
        assert git(env / "repo", "show", f"{branch}:app.py") == "B = 2"   # second change built on the first
        await close_orch(o)
    run(go())


def test_merged_work_is_recovered_not_redone(env, fake):
    async def go():
        o = await make_orch(env, fake, phases={})
        p = await _project_in_executing(o, env, [_coder_spec("only")])
        p = await o.ensure_workspace(o.store.get_project(p["id"]))
        t = o.store.list_tasks(p["id"])[0]
        # simulate: previous run merged the work, then the process died before recording it
        wt = await o.workspaces.create_task_worktree(p, t["id"])
        (wt / "app.py").write_text("merged before crash\n")
        await o.workspaces.commit(wt, "x")
        merge = await o.workspaces.merge(p, t["id"], "only")
        await o.workspaces.remove_task_worktree(p, t["id"])

        result, evidence, model = await run_code_task(o.router, o.workspaces, p, t, ROLES["coder"])
        assert evidence == {"kind": "recovered_merge", "merge_commit": merge} and fake.calls == []
        await close_orch(o)
    run(go())


def test_non_git_repo_blocks_execution(env, fake, tmp_path_factory):
    async def go():
        plain = tmp_path_factory.mktemp("plain")
        (plain / "app.py").write_text("x = 1\n")
        o = await make_orch(env, fake)
        p = o.create_project("demo", str(plain), "req", False, "human:t")
        await o.start_project(p["id"], "human:t")
        await until(lambda: status(o, p["id"]) == "BLOCKED")
        proj = o.store.get_project(p["id"])
        assert proj["resume_phase"] == "EXECUTING" and "git repository" in proj["error"]["message"]
        assert fake.calls_for("coder") == []
        await close_orch(o)
    run(go())


def test_schema_migration_v2_to_latest(tmp_path):
    Store(tmp_path / "f.db").db.close()
    c = sqlite3.connect(tmp_path / "f.db")
    c.execute("ALTER TABLE projects DROP COLUMN workspace")                 # back to the v2 shape
    for col in ("project_id", "role", "complexity", "error_kind", "eligibility", "output_valid",
                "cached_tokens", "mock"):
        c.execute(f"ALTER TABLE model_calls DROP COLUMN {col}")
    c.execute("PRAGMA user_version=2")
    c.commit()
    c.close()
    s = Store(tmp_path / "f.db")
    assert s.db.execute("PRAGMA user_version").fetchone()[0] == 4
    p, _ = s.create_project("p", ".", "r", False, "h")
    s.set_workspace(p["id"], {"branch": "b"}, "o")
    assert s.get_project(p["id"])["workspace"] == {"branch": "b"}
    s.record_call(model_id="m", provider="p", ok=True, estimated=False, role="coder", mock=True)
    assert s.usage()[0]["mock"] == 1


# ---------------------------------------------------------------- config reload
def test_dotenv_reload_semantics(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FX_REAL", "from-env")
    (tmp_path / ".env").write_text("FX_A=1\nFX_B=2\nFX_REAL=from-file\n")
    load_dotenv(tmp_path / ".env")
    assert (os.environ["FX_A"], os.environ["FX_REAL"]) == ("1", "from-env")      # real env wins
    (tmp_path / ".env").write_text("FX_A=10\n")
    load_dotenv(tmp_path / ".env")
    assert os.environ["FX_A"] == "10" and "FX_B" not in os.environ and os.environ["FX_REAL"] == "from-env"
    (tmp_path / ".env").write_text("")
    load_dotenv(tmp_path / ".env")
    assert "FX_A" not in os.environ


def test_reload_cannot_widen_an_in_flight_call(env, fake):
    """A call whose first model fails after a reload made the fallback paid must NOT fall back to it."""
    async def go():
        o = await make_orch(env, fake, phases={})
        fake.gate = asyncio.Event()
        fake.fail["strong:free"] = [503]
        msgs = [{"role": "system", "content": "ROLE: analyst\n"}, {"role": "user", "content": "x"}]
        call = asyncio.create_task(o.router.complete(RouteRequest(messages=msgs, role="analyst", capability="analyze")))
        await until(lambda: fake.inflight == 1)
        cfg = json.loads(json.dumps(MODELS))
        cfg["models"][1]["free"] = False                     # backup becomes paid
        (env / "models.json").write_text(json.dumps(cfg))
        info = await o.reload_config("human:t", "pricing changed")
        assert info["diff"]["models"]["changed"] == ["fx:backup:free"] and info["from_version"] != info["to_version"]
        fake.gate.set()
        comp = await call                                    # strong failed (503), backoff, strong retried
        assert comp.key == "fx:strong:free"
        assert comp.fallback_chain[1]["error_kind"] == "policy"   # backup re-checked and refused before execution
        assert {c[0] for c in fake.calls} == {"strong:free"}      # paid model never contacted
        await close_orch(o)
    run(go())


def test_reload_rejects_invalid_config_and_keeps_old(env, fake):
    async def go():
        o = await make_orch(env, fake, phases={})
        before = o.router.registry
        (env / "models.json").write_text('{"models": [{"id": "x", "provider": "nope", "free": true, "tier": 1}]}')
        with pytest.raises(InvalidRequest):
            await o.reload_config("human:t", "oops")
        assert o.router.registry is before
        await close_orch(o)
    run(go())


def test_blocked_on_missing_model_needs_fix_then_resumes(env, fake, monkeypatch):
    async def go():
        monkeypatch.chdir(env)
        monkeypatch.delenv("FX_KEY")
        o = await make_orch(env, fake)
        p = o.create_project("demo", str(env / "repo"), "req", False, "human:t")
        await o.start_project(p["id"], "human:t")
        await until(lambda: status(o, p["id"]) == "BLOCKED")
        with pytest.raises(NoModelAvailable):
            await o.resume(p["id"], "human:t", "try again")           # no fix yet: refused
        assert status(o, p["id"]) == "BLOCKED"
        monkeypatch.setenv("FX_KEY", "k")
        info = await o.reload_config("human:t", "added key")
        assert info["resumable_projects"] == [p["id"]] and status(o, p["id"]) == "BLOCKED"  # no auto-resume
        await o.resume(p["id"], "human:t", "key configured")
        await until(lambda: o.store.get_project(p["id"])["status"] == "COMPLETED")
        assert o.store.list_tasks(p["id"], "ANALYZING")[0]["attempts"] == 1
        await close_orch(o)
    run(go())
