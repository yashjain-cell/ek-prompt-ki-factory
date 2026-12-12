"""Safe process execution: the one way FactoryX runs build, test, lint and project commands.

Rules (enforced here, not by convention):
- argv lists only; no shell strings, and no shell interpreters given an inline script (`sh -c`, `cmd /c`, ...).
- cwd must exist and lie inside the workspace the caller owns.
- A denylist refuses destructive commands (git push, git reset --hard outside FactoryX worktrees, rm -rf /, ...).
- Timeout and cancellation kill the whole process tree (Windows: taskkill /T; POSIX: the process group).
- stdout/stderr are captured with a size cap (the tail is kept: that is where failures are).
- The child's environment has FactoryX's secrets removed; every record and event has secret values redacted.
- Every run is persisted (processes table) and evented (process.started / process.finished).
- A semaphore caps concurrent processes.
"""
import asyncio
import os
import re
import shutil
import signal
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from ..errors import FactoryError, PolicyViolation

DEFAULT_TIMEOUT = 600.0
DEFAULT_MAX_OUTPUT = 64_000          # chars kept per stream
SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH)", re.I)
MIN_SECRET_LEN = 6                   # shorter values would redact half the output
SHELLS = {"sh", "bash", "zsh", "dash", "fish", "cmd", "powershell", "pwsh"}
SHELL_INLINE = {"-c", "/c", "/k", "-command", "-encodedcommand", "-e", "-ec"}
GIT_VALUE_OPTS = {"-c",  # args are lowercased, so "-c" also covers -C
                  "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}


class ProcessRefused(PolicyViolation):
    code = "process_refused"


class ProcessError(FactoryError):
    code, status = "process_error", 500


@dataclass
class ProcessResult:
    id: int | None
    argv: list[str]                  # redacted
    cwd: str
    exit_code: int | None            # None when killed (timeout/cancel) or never started
    stdout: str                      # redacted, capped (tail)
    stderr: str
    stdout_truncated: bool
    stderr_truncated: bool
    duration_s: float
    timed_out: bool = False
    cancelled: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0

    def to_dict(self) -> dict:
        return {**asdict(self), "ok": self.ok}


def _name(arg: str) -> str:
    return Path(arg).name.lower().removesuffix(".exe").removesuffix(".cmd").removesuffix(".bat")


def _is_root(path: str) -> bool:
    p = path.replace("\\", "/").rstrip("/")
    return p in ("", "~", "*", "/*", "$HOME") or bool(re.fullmatch(r"[A-Za-z]:(/\*?)?", p))


def check_command(argv: list[str], cwd: Path, owned_root: Path | None) -> None:
    """Raise ProcessRefused for commands FactoryX never runs. Pure; unit-tested."""
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a for a in argv):
        raise ProcessRefused("command must be a non-empty list of strings (no shell strings)", argv=argv)
    prog, args = _name(argv[0]), [a.lower() for a in argv[1:]]
    if prog in SHELLS and any(a in SHELL_INLINE for a in args):
        raise ProcessRefused(f"inline shell scripts are not allowed ({prog} {args[0]})", argv=argv)
    if prog == "git":
        sub, skip = "", False
        for a in args:                       # first non-option word, skipping values of git's global options
            if skip:
                skip = False
            elif a in GIT_VALUE_OPTS:
                skip = True
            elif not a.startswith("-"):
                sub = a
                break
        if sub == "push":
            raise ProcessRefused("git push is never run by FactoryX", argv=argv)
        if sub in ("reset", "clean", "checkout", "restore") and \
                (owned_root is None or not cwd.resolve().is_relative_to(owned_root.resolve())) and \
                any(a in ("--hard", "-f", "-fd", "-fdx", "--force", ".") for a in args):
            raise ProcessRefused(f"destructive git {sub} outside a FactoryX worktree", argv=argv)
    if prog in ("rm", "rmdir", "del", "rd", "remove-item") and any(_is_root(a) for a in argv[1:] if not a.startswith("-")):
        raise ProcessRefused("refusing to delete a filesystem root or home", argv=argv)
    if prog in ("mkfs", "format", "diskpart", "shutdown", "reboot", "halt", "poweroff", "dd") or prog.startswith("mkfs."):
        raise ProcessRefused(f"{prog} is never run by FactoryX", argv=argv)


def kill_tree(proc: asyncio.subprocess.Process) -> None:
    """Kill a child and everything it started. Safe to call on an already-finished process."""
    if proc.returncode is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=30)
        else:
            os.killpg(proc.pid, signal.SIGKILL)     # child was started in its own session/group
    except (ProcessLookupError, PermissionError, OSError, subprocess.SubprocessError):
        pass
    try:
        proc.kill()
    except ProcessLookupError:
        pass


def spawn_kwargs() -> dict:
    """Start the child in its own process group so the whole tree can be killed."""
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


async def _drain(stream: asyncio.StreamReader, cap: int) -> tuple[str, bool]:
    buf, truncated = bytearray(), False
    while chunk := await stream.read(65536):
        buf += chunk
        if len(buf) > cap * 4:                       # bytes; trim early to bound memory
            del buf[: len(buf) - cap * 4]
            truncated = True
    text = buf.decode(errors="replace")
    if len(text) > cap:
        text, truncated = text[-cap:], True
    return text, truncated


class ProcessRunner:
    def __init__(self, store=None, publish: Callable[..., None] | None = None, *, max_concurrent: int = 4,
                 owned_root: Path | None = None, secret_env_names: Callable[[], set[str]] = set):
        self.store, self.publish = store, publish or (lambda *e: None)
        self.sem = asyncio.Semaphore(max_concurrent)
        self.owned_root = owned_root
        self.secret_env_names = secret_env_names     # e.g. provider api_key_env names from models.json

    # ------------------------------------------------------------ secrets
    def _secret_names(self) -> set[str]:
        names = {k for k in os.environ if SECRET_NAME.search(k) or k.startswith("FACTORYX_")}
        return names | set(self.secret_env_names())

    def child_env(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        secret = self._secret_names()
        env = {k: v for k, v in os.environ.items() if k not in secret}
        return {**env, "GIT_TERMINAL_PROMPT": "0", "CI": "1", **(extra or {})}

    def redact(self, text: str) -> str:
        values = sorted({os.environ[k] for k in self._secret_names() if len(os.environ.get(k, "")) >= MIN_SECRET_LEN},
                        key=len, reverse=True)
        for v in values:
            text = text.replace(v, "***")
        return text

    # ------------------------------------------------------------ run
    async def run(self, argv: list[str], *, cwd: Path | str, workspace: Path | str, timeout: float = DEFAULT_TIMEOUT,
                  max_output: int = DEFAULT_MAX_OUTPUT, purpose: str = "", project_id: str | None = None,
                  task_id: str | None = None, env: dict[str, str] | None = None) -> ProcessResult:
        """Run one command. A non-zero exit is a normal result (check .ok), not an exception.
        Raises ProcessRefused for policy violations and ProcessError if the program can't be started."""
        cwd, workspace = Path(cwd).resolve(), Path(workspace).resolve()
        if not workspace.is_dir() or not cwd.is_dir() or not cwd.is_relative_to(workspace):
            raise ProcessRefused("working directory must be an existing directory inside the workspace",
                                 cwd=str(cwd), workspace=str(workspace))
        check_command(argv, cwd, self.owned_root)
        exe = shutil.which(argv[0], path=(env or {}).get("PATH", os.environ.get("PATH")))
        if exe is None:
            raise ProcessError(f"program not found: {argv[0]}", argv=[self.redact(a) for a in argv])
        shown = [self.redact(a) for a in argv]

        async with self.sem:
            rec = self._record_start(shown, cwd, purpose, project_id, task_id)
            t0 = time.monotonic()
            try:
                proc = await asyncio.create_subprocess_exec(
                    exe, *argv[1:], cwd=str(cwd), env=self.child_env(env), stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, **spawn_kwargs())
            except OSError as e:
                res = ProcessResult(rec, shown, str(cwd), None, "", self.redact(str(e)), False, False, 0.0)
                self._record_end(res, project_id, task_id, pid=None)
                raise ProcessError(f"could not start {argv[0]}: {e}", argv=shown) from e
            except asyncio.CancelledError:
                # cancelled while the OS was still starting it: asyncio kills the half-started child itself
                res = ProcessResult(rec, shown, str(cwd), None, "", "", False, False,
                                    round(time.monotonic() - t0, 3), cancelled=True)
                self._record_end(res, project_id, task_id, pid=None)
                raise
            self._record_pid(rec, proc.pid)
            readers = asyncio.gather(_drain(proc.stdout, max_output), _drain(proc.stderr, max_output))
            timed_out = cancelled = False
            try:
                await asyncio.wait_for(asyncio.shield(proc.wait()), timeout)
            except asyncio.TimeoutError:
                timed_out = True
                kill_tree(proc)
            except asyncio.CancelledError:
                cancelled = True
                kill_tree(proc)
            finally:
                if timed_out or cancelled:
                    try:   # pipes close once the tree is dead; bounded in case a grandchild survived
                        await asyncio.wait_for(asyncio.shield(proc.wait()), 10)
                    except (asyncio.TimeoutError, asyncio.CancelledError):
                        pass
                try:
                    (out, out_t), (err, err_t) = await asyncio.wait_for(asyncio.shield(readers), 10)
                except (asyncio.TimeoutError, asyncio.CancelledError):
                    readers.cancel()
                    (out, out_t), (err, err_t) = ("", True), ("output unavailable: pipe held open by a surviving process", True)
                res = ProcessResult(rec, shown, str(cwd), None if (timed_out or cancelled) else proc.returncode,
                                    self.redact(out), self.redact(err), out_t, err_t,
                                    round(time.monotonic() - t0, 3), timed_out, cancelled)
                self._record_end(res, project_id, task_id, pid=proc.pid)
            if cancelled:
                raise asyncio.CancelledError
            return res

    # ------------------------------------------------------------ persistence
    def _record_start(self, argv, cwd, purpose, project_id, task_id) -> int | None:
        if not self.store:
            return None
        pid_row, ev = self.store.process_started(argv, str(cwd), purpose, project_id, task_id)
        self.publish(ev)
        return pid_row

    def _record_pid(self, rec, os_pid) -> None:
        if self.store and rec is not None:
            self.store.process_pid(rec, os_pid)

    def _record_end(self, res: ProcessResult, project_id, task_id, pid) -> None:
        if self.store and res.id is not None:
            self.publish(self.store.process_finished(res, project_id, task_id))
