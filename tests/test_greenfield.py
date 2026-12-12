"""Greenfield: an empty folder (or a repo with no commits) is built from scratch and delivered."""
import asyncio
import subprocess

from factoryx.workspace.git import Workspaces


def g(repo, *args) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def test_empty_folder_is_initialised_built_and_merged_into_the_unborn_branch(tmp_path):
    async def go():
        repo = tmp_path / "new-app"
        repo.mkdir()
        ws = Workspaces(tmp_path / "home")
        project = {"id": "p1", "repo_path": str(repo), "workspace": None}
        project["workspace"] = await ws.ensure_integration(project)
        assert (repo / ".git").exists()
        assert g(repo, "ls-tree", "-r", project["workspace"]["base_commit"]) == ""      # empty starting point
        assert subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD"], cwd=repo).returncode != 0  # HEAD untouched

        wt = await ws.create_task_worktree(project, "t1")                               # a task's work
        (wt / "app.py").write_text("print('hi')\n")
        await ws.commit(wt, "add app")
        await ws.merge(project, "t1", "add app")

        branch = g(repo, "symbolic-ref", "--short", "HEAD")                             # e.g. main / master
        res = await ws.merge_into(project, branch)
        assert res["mode"] == "fast-forward"
        assert (repo / "app.py").read_text() == "print('hi')\n" and g(repo, "status", "--porcelain") == ""
    asyncio.run(go())
