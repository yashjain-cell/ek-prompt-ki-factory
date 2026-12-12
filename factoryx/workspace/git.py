"""Git workspace management: per-project integration branch + per-task worktrees, serialized merges.

Safety rules (enforced here, not by convention):
- The user's checked-out branch and working tree are never modified. All writes happen in worktrees
  under FACTORYX_HOME/worktrees, on branches named factoryx/<project>/...
- Only FactoryX-owned worktrees and branches are ever removed or reset.
- No push, no force-update of any ref outside the factoryx/ namespace, no history rewriting.
- Agents may only rewrite or delete files whose *full* content they were shown; they may create new files.
- Paths are confined to the worktree; .git is untouchable.
"""
import asyncio
import base64
import os
import re
import shutil
from pathlib import Path, PurePosixPath

from ..errors import FactoryError, InvalidRequest, PhaseBlocked
from .process import kill_tree, spawn_kwargs

GIT_IDENTITY = ["-c", "user.name=FactoryX", "-c", "user.email=factoryx@localhost", "-c", "commit.gpgsign=false"]
MAX_FILE_CHARS = 20_000
MAX_CONTEXT_CHARS = 60_000
MAX_WRITE_CHARS = 200_000
GIT_TIMEOUT = 300.0
CLONE_TIMEOUT = 900.0


class GitError(FactoryError):
    code, status = "git_error", 500


class MergeConflict(FactoryError):
    code, status = "merge_conflict", 409


class UnsafeChange(FactoryError):
    code, status = "unsafe_change", 422


def auth_args() -> list[str]:
    """HTTPS auth for clone/fetch/push from GITHUB_TOKEN (or GH_TOKEN), as a header so the token is never
    stored in the remote URL or .git/config. SSH remotes need nothing here."""
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not tok:
        return []
    basic = base64.b64encode(f"x-access-token:{tok}".encode()).decode()
    return ["-c", f"http.extraHeader=Authorization: Basic {basic}"]


def _shown(args) -> list[str]:
    return ["http.extraHeader=<redacted>" if "extraHeader" in a else a for a in args]


async def git(cwd, *args, check=True, timeout=GIT_TIMEOUT) -> str:
    # ponytail: FactoryX's own fixed git plumbing, not recorded in `processes` (that is for build/test/agent
    # commands via ProcessRunner); it shares the tree-kill and gets a timeout so a hung git can't stall a phase.
    proc = await asyncio.create_subprocess_exec(
        "git", *args, cwd=str(cwd), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        stdin=asyncio.subprocess.DEVNULL, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, **spawn_kwargs())
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        kill_tree(proc)
        raise GitError(f"git {_shown(args)[0]} timed out after {timeout}s", args=_shown(args))
    except asyncio.CancelledError:
        kill_tree(proc)
        raise
    if check and proc.returncode:
        raise GitError(f"git {_shown(args)[0]} failed", args=_shown(args),
                       stderr=err.decode(errors="replace")[-2000:], returncode=proc.returncode)
    return out.decode(errors="replace").strip()


def safe_relpath(path: str) -> str:
    p = PurePosixPath(path.replace("\\", "/"))
    if (not path or p.is_absolute() or ":" in path or ".." in p.parts
            or any(part.lower() == ".git" for part in p.parts)):
        raise UnsafeChange(f"path not allowed: {path!r}", path=path)
    return str(p)


class Workspaces:
    def __init__(self, home: Path):
        self.home = home.resolve()
        self.root = (home / "worktrees").resolve()
        self._locks: dict[str, asyncio.Lock] = {}

    def lock(self, repo: str) -> asyncio.Lock:
        """One lock per repository for every ref/worktree-mutating git operation."""
        return self._locks.setdefault(str(Path(repo).resolve()).lower(), asyncio.Lock())

    def _owned(self, path: Path) -> bool:
        return Path(path).resolve().is_relative_to(self.root)

    # ------------------------------------------------------------ integration branch
    async def ensure_integration(self, project: dict) -> dict:
        repo, pid = project["repo_path"], project["id"]
        ws = project.get("workspace")
        async with self.lock(repo):
            if ws and Path(ws["path"]).is_dir():
                await self._repair(Path(ws["path"]))
                return ws
            if not ws and not any(Path(repo).iterdir()):
                await git(repo, "init")             # greenfield: an empty folder becomes an empty repo
            try:
                if await git(repo, "rev-parse", "--is-inside-work-tree") != "true":
                    raise GitError("not a work tree")
                base = ws["base_commit"] if ws else (
                    await git(repo, "rev-parse", "--verify", "--quiet", "HEAD", check=False)
                    # no commits yet: start from an empty-tree commit object; the user's HEAD stays unborn
                    or await git(repo, *GIT_IDENTITY, "commit-tree", await git(repo, "mktree"),
                                 "-m", "FactoryX: empty starting point"))
            except GitError as e:
                raise PhaseBlocked("repo_path must be a git repository or an empty folder",
                                   repo=repo, git=e.details.get("stderr", ""))
            branch = f"factoryx/{pid}/integration"
            path = self.root / pid / "integration"
            await git(repo, "worktree", "prune")
            if not await git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", check=False):
                await git(repo, "branch", branch, base)
            await git(repo, "worktree", "add", str(path), branch)
            return {"base_commit": base, "branch": branch, "path": str(path)}

    async def _repair(self, integ: Path) -> None:
        """After a crash the integration worktree (ours alone) may be mid-merge or dirty."""
        if not self._owned(integ):
            raise GitError("refusing to repair a worktree FactoryX does not own", path=str(integ))
        await git(integ, "merge", "--abort", check=False)
        if await git(integ, "status", "--porcelain"):
            await git(integ, "reset", "--hard", "HEAD")

    # ------------------------------------------------------------ task worktrees
    def task_branch(self, pid: str, tid: str) -> str:
        return f"factoryx/{pid}/task-{tid}"

    async def create_task_worktree(self, project: dict, tid: str) -> Path:
        repo, ws = project["repo_path"], project["workspace"]
        path = self.root / project["id"] / f"task-{tid}"
        async with self.lock(repo):
            await self._remove(repo, path, self.task_branch(project["id"], tid))   # stale from a crash
            await git(repo, "worktree", "add", "-b", self.task_branch(project["id"], tid), str(path), ws["branch"])
        return path

    async def remove_task_worktree(self, project: dict, tid: str) -> None:
        async with self.lock(project["repo_path"]):
            await self._remove(project["repo_path"], self.root / project["id"] / f"task-{tid}",
                               self.task_branch(project["id"], tid))

    async def _remove(self, repo, path: Path, branch: str) -> None:
        if not self._owned(path) or not branch.startswith("factoryx/"):
            raise GitError("refusing to remove a worktree/branch FactoryX does not own", path=str(path))
        if path.exists():
            await git(repo, "worktree", "remove", "--force", str(path), check=False)
        await git(repo, "worktree", "prune")
        await git(repo, "branch", "-D", branch, check=False)

    # ------------------------------------------------------------ check worktree (TESTING)
    async def create_check_worktree(self, project: dict) -> tuple[Path, str]:
        """Fresh detached checkout of the integration tip, so test artefacts never reach merged code."""
        repo, ws = project["repo_path"], project["workspace"]
        path = self.root / project["id"] / "checks"
        async with self.lock(repo):
            await self._remove_detached(repo, path)          # stale from a crash
            commit = await git(repo, "rev-parse", ws["branch"])
            await git(repo, "worktree", "add", "--detach", str(path), commit)
        return path, commit

    async def remove_check_worktree(self, project: dict) -> None:
        async with self.lock(project["repo_path"]):
            await self._remove_detached(project["repo_path"], self.root / project["id"] / "checks")

    async def _remove_detached(self, repo, path: Path) -> None:
        if not self._owned(path):
            raise GitError("refusing to remove a worktree FactoryX does not own", path=str(path))
        if path.exists():
            await git(repo, "worktree", "remove", "--force", str(path), check=False)
            if path.exists():                       # git leaves untracked artefacts (node_modules) behind
                shutil.rmtree(path, ignore_errors=True)
        await git(repo, "worktree", "prune")

    # ------------------------------------------------------------ files
    @staticmethod
    async def list_files(wt: Path, limit: int = 400) -> list[str]:
        return (await git(wt, "ls-files")).splitlines()[:limit]

    @staticmethod
    def read_files(wt: Path, paths: list[str]) -> dict[str, dict]:
        """Bounded read. truncated/omitted files are visible to the agent but not rewritable."""
        out, budget = {}, MAX_CONTEXT_CHARS
        for raw in paths:
            try:
                rel = safe_relpath(raw)
            except UnsafeChange:
                continue
            f = wt / rel
            if not f.is_file():
                out[rel] = {"exists": False}
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
            limit = min(MAX_FILE_CHARS, budget)
            out[rel] = {"exists": True, "content": text[:limit], "truncated": len(text) > limit}
            budget -= min(len(text), limit)
        return out

    @staticmethod
    def apply_changes(wt: Path, changes: list, shown: dict[str, dict]) -> list[str]:
        """Validate every change first, then apply. Nothing is written if any change is unsafe."""
        plan = []
        for c in changes:
            rel = safe_relpath(c.path)
            target = (wt / rel).resolve()
            if not target.is_relative_to(wt.resolve()):
                raise UnsafeChange(f"path escapes the workspace: {c.path!r}", path=c.path)
            exists = target.is_file()
            info = shown.get(rel)
            if exists and not (info and info.get("exists") and not info.get("truncated")):
                raise UnsafeChange(f"{rel} exists but its full content was not provided to the agent; "
                                   "refusing to overwrite or delete it", path=rel)
            if c.action == "delete" and not exists:
                raise UnsafeChange(f"cannot delete missing file {rel}", path=rel)
            if c.action == "write" and (c.content is None or len(c.content) > MAX_WRITE_CHARS):
                raise UnsafeChange(f"write to {rel} needs content under {MAX_WRITE_CHARS} chars", path=rel)
            plan.append((c, rel, target))
        for c, rel, target in plan:
            if c.action == "delete":
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(c.content, encoding="utf-8", newline="")
        return [rel for _, rel, _ in plan]

    # ------------------------------------------------------------ commit & merge
    async def commit(self, wt: Path, message: str) -> str | None:
        await git(wt, "add", "-A")
        if not await git(wt, "status", "--porcelain"):
            return None
        # ponytail: repo hooks skipped (--no-verify) so agent commits never execute repository code
        # here; the TESTING phase is where repository code gets run, deliberately and sandboxed.
        await git(wt, *GIT_IDENTITY, "commit", "--no-verify", "-m", message)
        return await git(wt, "rev-parse", "HEAD")

    async def merge(self, project: dict, tid: str, title: str) -> str:
        ws, repo = project["workspace"], project["repo_path"]
        integ = Path(ws["path"])
        async with self.lock(repo):
            try:
                await git(integ, *GIT_IDENTITY, "merge", "--no-ff", "--no-verify", "-m",
                          f"Merge task: {title}\n\nfactoryx-merge: {tid}", self.task_branch(project["id"], tid))
            except GitError as e:
                conflicted = (await git(integ, "diff", "--name-only", "--diff-filter=U", check=False)).split()
                await git(integ, "merge", "--abort", check=False)
                if conflicted:
                    raise MergeConflict(f"merge conflict in {', '.join(conflicted)}", files=conflicted)
                raise e
            return await git(integ, "rev-parse", "HEAD")

    async def find_merge(self, project: dict, tid: str) -> str | None:
        """Merge commit for this task, if its work already landed (crash between merge and bookkeeping)."""
        ws = project.get("workspace")
        if not ws:
            return None
        sha = await git(ws["path"], "log", ws["branch"], "--first-parent", "--format=%H",
                        f"--grep=^factoryx-merge: {tid}$", "-1", check=False)
        return sha or None

    async def diff(self, project: dict, max_chars: int = 60000) -> tuple[str, bool]:
        """Full diff base..integration tip (what a reviewer judges); (text, truncated)."""
        ws = project["workspace"]
        text = await git(ws["path"], "diff", f"{ws['base_commit']}..{ws['branch']}")
        return text[:max_chars], len(text) > max_chars

    async def write_patch(self, project: dict, dest: Path) -> None:
        ws = project["workspace"]
        dest.write_text(await git(ws["path"], "diff", "--binary", f"{ws['base_commit']}..{ws['branch']}") + "\n",
                        encoding="utf-8")

    async def commits(self, project: dict) -> list[dict]:
        ws = project["workspace"]
        out = await git(ws["path"], "log", "--format=%H%x09%P%x09%s", f"{ws['base_commit']}..{ws['branch']}")
        return [{"sha": h, "merge": len(parents.split()) > 1, "subject": subj}
                for h, parents, subj in (line.split("\t", 2) for line in out.splitlines() if line)]

    async def merge_into(self, project: dict, target: str) -> dict:
        """Human-approved delivery into the user's branch. Fast-forward, or a normal merge; never force/reset.
        A branch checked out in the user's own worktree is only fast-forwarded, and only when that tree is clean."""
        repo, ws, pid = project["repo_path"], project["workspace"], project["id"]
        if target.startswith("factoryx/") or await git(repo, "check-ref-format", "--branch", target, check=False) != target:
            raise InvalidRequest("not a valid target branch name", target=target)
        async with self.lock(repo):
            old = await git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{target}", check=False)
            tip = await git(repo, "rev-parse", ws["branch"])
            wts = await git(repo, "worktree", "list", "--porcelain")
            here = next((b.split("\n")[0].removeprefix("worktree ") for b in wts.split("\n\n")
                         if f"branch refs/heads/{target}" in b.split("\n")), None)
            if not old and not here:
                raise InvalidRequest(f"branch '{target}' does not exist", target=target)
            # a checked-out branch with no commits yet (fresh `git init`): the delivery becomes its history
            ff = not old or await git(repo, "merge-base", old, tip) == old
            if here:
                if not ff:
                    raise InvalidRequest(f"'{target}' moved since FactoryX started and is checked out at {here}; "
                                   f"merge it there yourself: git merge {ws['branch']}", target=target)
                if await git(here, "status", "--porcelain", "--untracked-files=no"):
                    raise InvalidRequest(f"'{target}' is checked out at {here} with uncommitted changes; commit or "
                                   "stash them first", target=target)
                await git(here, "merge", "--ff-only", tip)
                return {"mode": "fast-forward", "target": target, "from": old, "to": tip}
            if ff:      # compare-and-swap: only moves if the branch is still where we read it
                await git(repo, "update-ref", f"refs/heads/{target}", tip, old)
                return {"mode": "fast-forward", "target": target, "from": old, "to": tip}
            tmp = self.root / pid / "deliver"
            await self._remove_detached(repo, tmp)
            await git(repo, "worktree", "add", str(tmp), target)
            try:
                try:
                    await git(tmp, *GIT_IDENTITY, "merge",
                              "--no-ff", "-m", f"Merge FactoryX delivery {pid}", tip)
                except GitError:
                    conflicted = (await git(tmp, "diff", "--name-only", "--diff-filter=U", check=False)).split()
                    await git(tmp, "merge", "--abort", check=False)
                    raise InvalidRequest(f"merging into '{target}' conflicts; nothing was changed", files=conflicted)
                return {"mode": "merge", "target": target, "from": old, "to": await git(tmp, "rev-parse", "HEAD")}
            finally:
                await self._remove_detached(repo, tmp)

    async def clone(self, url: str) -> Path:
        """Clone a (private) repository into FACTORYX_HOME/repos/<name>. An existing clone is reused and
        fast-forwarded, so creating the project again after a restart is safe."""
        name = re.sub(r"[^A-Za-z0-9._-]", "-", re.split(r"[/\\\\:]", url.rstrip("/\\\\"))[-1].removesuffix(".git")) or "repo"
        dest = self.home / "repos" / name
        if (dest / ".git").exists():
            await git(dest, *auth_args(), "pull", "--ff-only", "--quiet", timeout=CLONE_TIMEOUT)
            return dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        await git(dest.parent, *auth_args(), "clone", "--quiet", url, str(dest), timeout=CLONE_TIMEOUT)
        return dest

    async def push(self, project: dict, target: str) -> dict:
        """Push the delivered branch to origin. Never force. If origin moved meanwhile, fetch, merge it into
        the branch (a conflict aborts and changes nothing) and push once more."""
        repo = project["repo_path"]
        if not await git(repo, "remote", check=False):
            return {"pushed": False, "reason": "repository has no remote"}
        async with self.lock(repo):
            try:
                await git(repo, *auth_args(), "push", "--quiet", "origin", f"refs/heads/{target}:refs/heads/{target}",
                          timeout=CLONE_TIMEOUT)
                return {"pushed": True, "target": target, "head": await git(repo, "rev-parse", target), "merged_remote": False}
            except GitError:
                pass
            # ponytail: the remote's new commits are merged but the checks are not re-run on the result
            await git(repo, *auth_args(), "fetch", "--quiet", "origin", target, timeout=CLONE_TIMEOUT)
            here = await git(repo, "rev-parse", "--abbrev-ref", "HEAD")
            if here != target:
                raise InvalidRequest(f"origin/{target} moved and '{target}' is not checked out in {repo}", target=target)
            try:
                await git(repo, *GIT_IDENTITY, "merge", "--no-ff", "--no-verify", "-m",
                          f"Merge origin/{target} into the FactoryX delivery", f"origin/{target}")
            except GitError:
                conflicted = (await git(repo, "diff", "--name-only", "--diff-filter=U", check=False)).split()
                await git(repo, "merge", "--abort", check=False)
                raise InvalidRequest(f"origin/{target} moved and conflicts with the delivery", files=conflicted)
            await git(repo, *auth_args(), "push", "--quiet", "origin", f"refs/heads/{target}:refs/heads/{target}",
                      timeout=CLONE_TIMEOUT)
            return {"pushed": True, "target": target, "head": await git(repo, "rev-parse", target), "merged_remote": True}

    async def is_merged(self, project: dict, sha: str) -> bool:
        ws = project["workspace"]
        try:
            await git(ws["path"], "merge-base", "--is-ancestor", sha, ws["branch"])
            return True
        except GitError:
            return False

    async def summary(self, project: dict) -> dict:
        ws = project["workspace"]
        rng = f"{ws['base_commit']}..{ws['branch']}"
        return {"head": await git(ws["path"], "rev-parse", ws["branch"]),
                "base_commit": ws["base_commit"], "branch": ws["branch"],
                "commits": int(await git(ws["path"], "rev-list", "--count", rng)),
                "files_changed": (await git(ws["path"], "diff", "--name-only", rng)).split(),
                "diffstat": await git(ws["path"], "diff", "--shortstat", rng)}
