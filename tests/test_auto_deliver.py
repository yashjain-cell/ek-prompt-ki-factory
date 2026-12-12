"""Clone a remote repository (BX-04) and deliver hands-off: merge into main and push (BX-05)."""
import asyncio

from conftest import close_orch, git, git_commit_all, make_orch, make_settings, until
from fastapi.testclient import TestClient

from factoryx.api.app import create_app
from factoryx.workspace.git import Workspaces, auth_args


def run(coro):
    return asyncio.run(coro)


def bare_remote(env):
    remote = env / "remote.git"
    git(env, "clone", "-q", "--bare", str(env / "repo"), str(remote))
    return remote


async def deliver(o, repo):
    p = o.create_project("demo", str(repo), "Add a /hello endpoint", False, "human:t")
    await o.start_project(p["id"], "human:t")
    await until(lambda: o.store.get_project(p["id"])["status"] in ("BLOCKED", "FAILED", "COMPLETED"))
    return o.store.get_project(p["id"])


def test_clone_then_auto_deliver_pushes_to_main_under_the_factory_name(env, fake):
    async def go():
        remote = bare_remote(env)
        o = await make_orch(env, fake, auto_deliver=True)
        try:
            repo = await o.workspaces.clone(str(remote))
            assert repo.parent == env / "repos" and (repo / "app.py").is_file()
            p = await deliver(o, repo)
            assert p["status"] == "COMPLETED", p["error"]
            assert "def hello" in git(remote, "show", "main:app.py")
            assert git(remote, "log", "-1", "--format=%an", "main") == "FactoryX"
            ev = o.store.list_events_of_type(p["id"], "delivery.pushed")
            assert ev and ev[0]["data"]["pushed"] and not ev[0]["data"]["merged_remote"]
            # the hand-in trail is on main: FACTORY.md, factory-logs/ with every prompt, README section
            fm = git(remote, "show", "main:FACTORY.md")
            for h in ("How the factory works", "How it tested its own work", "Decisions it made", "Where it got stuck"):
                assert h in fm
            assert "Check round 1" in fm and "Human (t)" in fm
            files = git(remote, "ls-tree", "-r", "--name-only", "main", "factory-logs").split()
            assert {"factory-logs/prompts.jsonl", "factory-logs/events.jsonl", "factory-logs/model-calls.json",
                    "factory-logs/test-runs.json", "factory-logs/report.md", "factory-logs/tasks.json"} <= set(files)
            prompts = git(remote, "show", "main:factory-logs/prompts.jsonl").splitlines()
            assert len(prompts) == len(o.store.list_model_calls(p["id"])) and '"messages"' in prompts[0]
            assert "Add a /hello endpoint" in git(remote, "show", "main:README.md")
        finally:
            await close_orch(o)
    run(go())


def test_remote_moved_meanwhile_is_merged_then_pushed_without_force(env, fake):
    async def go():
        remote = bare_remote(env)
        o = await make_orch(env, fake, auto_deliver=True)
        try:
            repo = await o.workspaces.clone(str(remote))
            other = env / "other"
            git(env, "clone", "-q", str(remote), str(other))
            (other / "NOTES.md").write_text("organiser change\n")
            git_commit_all(other, "organiser commit")
            git(other, "push", "-q", "origin", "main")
            p = await deliver(o, repo)
            assert p["status"] == "COMPLETED", p["error"]
            assert "organiser change" in git(remote, "show", "main:NOTES.md")       # their commit kept
            assert "def hello" in git(remote, "show", "main:app.py")                # ours added
            assert o.store.list_events_of_type(p["id"], "delivery.pushed")[0]["data"]["merged_remote"]
        finally:
            await close_orch(o)
    run(go())


def test_auto_deliver_off_leaves_main_and_remote_untouched(env, fake):
    async def go():
        remote = bare_remote(env)
        before = git(remote, "rev-parse", "main")
        o = await make_orch(env, fake)
        try:
            p = await deliver(o, await o.workspaces.clone(str(remote)))
            assert p["status"] == "COMPLETED" and git(remote, "rev-parse", "main") == before
        finally:
            await close_orch(o)
    run(go())


def test_api_accepts_repo_url_and_token_never_appears_in_errors(env, fake, monkeypatch):
    remote = bare_remote(env)
    with TestClient(create_app(make_settings(env), transport=fake.transport)) as c:
        r = c.post("/api/projects", json={"name": "d", "repo_url": str(remote), "requirement": "x", "actor": "t"})
        assert r.status_code == 201 and r.json()["repo_path"].endswith("remote")
        r = c.post("/api/projects", json={"name": "d", "requirement": "x", "actor": "t"})
        assert r.status_code == 422          # neither repo_path nor repo_url
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret123")
    assert auth_args() and "ghp_secret123" not in " ".join(auth_args())          # base64 header, not the raw URL

    async def bad():
        try:
            await Workspaces(env).clone("https://127.0.0.1:9/none.git")
        except Exception as e:
            return str(getattr(e, "details", "")) + str(e)
    msg = run(bad())
    assert "extraHeader=<redacted>" in msg and "Basic" not in msg
