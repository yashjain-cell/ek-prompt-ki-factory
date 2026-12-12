"""Run discovered checks (tests, build, lint, type-check) and turn real executions into test-run records.

Status is decided only from what actually happened:
  PASSED   - the command ran and exited 0 (and did not report "no tests")
  FAILED   - the command ran and the code under test failed (non-zero exit, or timed out)
  BLOCKED  - the environment stopped it: tool missing, dependencies not installable, runner crashed on usage
  NOT_RUN  - nothing to run (no command discovered, or the runner found no tests)
Counts (passed/failed/skipped) are parsed from the runner's own summary when it prints one, else left None.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

from .discovery import Command, _python
from .process import ProcessError, ProcessRefused, ProcessRunner

ORDER = ("build", "lint", "typecheck", "test")
INSTALL_POLICIES = ("lockfile", "allow", "deny")

# the environment, not the code, is at fault
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
ENV_PATTERNS = re.compile(
    r"No module named (pytest|ruff|mypy|flake8)\b|is not recognized as an internal or external command|"
    r"command not found|: not found\b|Cannot find module '(jest|vitest|typescript|eslint)[^']*'|"
    r"ENOENT.*(spawn|node_modules)|Missing script:", re.I)
NO_TESTS = re.compile(r"no tests ran|collected 0 items|No tests found|no test files|0 passing|testing: warning: no tests to run",
                      re.I)


@dataclass
class CheckRun:
    kind: str                       # install | build | lint | typecheck | test
    argv: list[str]
    cwd: str
    source: str
    status: str                     # PASSED | FAILED | BLOCKED | NOT_RUN
    reason: str = ""
    exit_code: int | None = None
    passed: int | None = None
    failed: int | None = None
    skipped: int | None = None
    duration_s: float | None = None
    timed_out: bool = False
    output: str = ""                # redacted tail (stderr + stdout)
    process_id: int | None = None
    extra: dict = field(default_factory=dict)


# ---------------------------------------------------------------- summary parsing
def _sum(text: str, pattern: str) -> int | None:
    hits = re.findall(pattern, text, re.I | re.M)
    return sum(int(h) for h in hits) if hits else None


def parse_counts(output: str) -> tuple[int | None, int | None, int | None]:
    """(passed, failed, skipped) from pytest, jest, vitest, mocha, go test or cargo test output; None if unknown."""
    tail = ANSI.sub("", output[-20_000:])     # runners colour their summary (vitest), which hides the numbers
    # cargo: "test result: ok. 3 passed; 1 failed; 2 ignored" (one per test binary)
    if "test result:" in tail:
        return (_sum(tail, r"test result: \w+\. (\d+) passed"), _sum(tail, r"(\d+) failed;"),
                _sum(tail, r"(\d+) ignored"))
    # jest: "Tests:       1 failed, 2 skipped, 3 passed, 6 total"
    if m := re.search(r"^Tests:\s+(.*\btotal)", tail, re.M):
        line = m.group(1)
        return (_sum(line, r"(\d+) passed") or 0, _sum(line, r"(\d+) failed") or 0, _sum(line, r"(\d+) (?:skipped|todo)") or 0)
    # vitest: "Tests  1 failed | 3 passed | 1 skipped (5)"
    if m := re.search(r"^\s*Tests\s+(.*)\(\d+\)", tail, re.M):
        line = m.group(1)
        return (_sum(line, r"(\d+) passed") or 0, _sum(line, r"(\d+) failed") or 0, _sum(line, r"(\d+) skipped") or 0)
    # pytest: "=== 3 passed, 1 failed, 2 skipped in 0.12s ===" or -q "3 passed, 1 failed in 0.1s"
    if m := re.search(r"^[= ]*((?:\d+ \w+(?:, )?)+) in [\d.]+s", tail, re.M):
        line = m.group(1)
        failed = (_sum(line, r"(\d+) failed") or 0) + (_sum(line, r"(\d+) errors?") or 0)
        return _sum(line, r"(\d+) passed") or 0, failed, _sum(line, r"(\d+) (?:skipped|deselected|xfailed)") or 0
    # mocha: "3 passing" / "1 failing" / "2 pending"
    if re.search(r"^\s*\d+ passing", tail, re.M):
        return _sum(tail, r"^\s*(\d+) passing"), _sum(tail, r"^\s*(\d+) failing") or 0, _sum(tail, r"^\s*(\d+) pending") or 0
    # go test -v style result lines
    if "--- PASS" in tail or "--- FAIL" in tail:
        return len(re.findall(r"--- PASS", tail)), len(re.findall(r"--- FAIL", tail)), len(re.findall(r"--- SKIP", tail))
    return None, None, None


def classify(kind: str, exit_code: int | None, timed_out: bool, output: str, argv: list[str]) -> tuple[str, str]:
    if timed_out:
        return "FAILED", "timed out"
    if exit_code is None:
        return "BLOCKED", "process did not complete"
    is_pytest = "pytest" in argv
    if kind == "test" and (NO_TESTS.search(output) or (is_pytest and exit_code == 5)):
        return "NOT_RUN", "the runner found no tests"
    if exit_code == 0:
        return "PASSED", ""
    if ENV_PATTERNS.search(output):
        return "BLOCKED", "tool or dependency missing in the environment"
    if is_pytest and exit_code in (3, 4):
        return "BLOCKED", f"pytest internal/usage error (exit {exit_code})"
    return "FAILED", f"exit code {exit_code}"


# ---------------------------------------------------------------- runner
def select(cmds: list[Command]) -> list[Command]:
    """Manifest-backed commands (high/medium); README ones (low) only for a kind nothing else covers."""
    strong = [c for c in cmds if c.confidence in ("high", "medium")]
    covered = {c.kind for c in strong}
    weak = [c for c in cmds if c.confidence == "low" and c.kind not in covered]
    return sorted(strong + weak, key=lambda c: (ORDER.index(c.kind), c.cwd))


def install_command(d: Path, policy: str) -> tuple[list[str] | None, str]:
    """Node dependency install for a checkout without node_modules. (argv, why-not)."""
    if not (d / "package.json").is_file() or (d / "node_modules").is_dir():
        return None, ""
    if policy == "deny":
        return None, "node_modules missing and FACTORYX_INSTALL_POLICY=deny"
    if (d / "package-lock.json").is_file() or (d / "npm-shrinkwrap.json").is_file():
        return ["npm", "ci", "--no-audit", "--no-fund"], ""
    if (d / "pnpm-lock.yaml").is_file():
        return ["pnpm", "install", "--frozen-lockfile"], ""
    if (d / "yarn.lock").is_file():
        return ["yarn", "install", "--frozen-lockfile"], ""
    if policy == "allow":
        return ["npm", "install", "--no-audit", "--no-fund"], ""
    return None, "node_modules missing and no lockfile (FACTORYX_INSTALL_POLICY=lockfile)"


def _localize_python(argv: list[str], repo: Path) -> list[str]:
    """Tests run in a fresh checkout without the user's (untracked) virtualenv: use the repo's one if it has it."""
    if argv[0] in ("python", "python3"):
        venv = _python(repo)
        if venv.startswith(("venv", ".venv")):
            return [str((repo / venv).resolve()), *argv[1:]]
    return argv


async def run_checks(runner: ProcessRunner, cmds: list[Command], checkout: Path, repo: Path, *, timeout: float,
                     install_policy: str = "lockfile", project_id=None, on_run=None, checkpoint=None) -> list[CheckRun]:
    """Run every selected command in `checkout`. Never raises for a failing check; each outcome is a CheckRun.
    `on_run(run)` is called as each finishes (persist + publish); `checkpoint()` before each command may raise
    to stop (pause/shutdown); cancellation of the caller kills the running command's process tree."""
    runs: list[CheckRun] = []

    def done(r: CheckRun) -> CheckRun:
        runs.append(r)
        if on_run:
            on_run(r)
        return r

    async def execute(kind, argv, cwd, source) -> CheckRun:
        if checkpoint:
            checkpoint()
        try:
            res = await runner.run(argv, cwd=checkout / cwd, workspace=checkout, timeout=timeout, purpose=kind,
                                   project_id=project_id)
        except (ProcessError, ProcessRefused) as e:
            return CheckRun(kind, argv, cwd, source, "BLOCKED", e.message, output=str(e.details)[:2000])
        out = (res.stderr + "\n" + res.stdout).strip()
        status, reason = classify(kind, res.exit_code, res.timed_out, out, argv)
        p, f, s = parse_counts(res.stdout + "\n" + res.stderr) if kind == "test" else (None, None, None)
        if status == "PASSED" and f:                          # exit 0 yet the summary reports failures
            status, reason = "FAILED", f"{f} failing test(s) reported despite exit code 0"
        return CheckRun(kind, res.argv, cwd, source, status, reason, res.exit_code, p, f, s, res.duration_s,
                        res.timed_out, out[-8000:], res.id)

    blocked_dirs: dict[str, str] = {}
    for cwd in sorted({c.cwd for c in cmds}):
        argv, why = install_command(checkout / cwd, install_policy)
        if why:
            blocked_dirs[cwd] = why
            done(CheckRun("install", [], cwd, "package.json", "BLOCKED", why))
        elif argv:
            r = done(await execute("install", argv, cwd, "lockfile"))
            if r.status != "PASSED":
                blocked_dirs[cwd] = f"dependency install failed: {r.reason}"
                r.status = "BLOCKED"

    for c in select(cmds):
        if c.cwd in blocked_dirs:
            done(CheckRun(c.kind, list(c.argv), c.cwd, c.source, "BLOCKED", blocked_dirs[c.cwd]))
        elif not c.available and not c.argv[0].startswith((".", "/")):
            done(CheckRun(c.kind, list(c.argv), c.cwd, c.source, "BLOCKED", f"{c.argv[0]} is not installed"))
        else:
            done(await execute(c.kind, _localize_python(list(c.argv), repo), c.cwd, c.source))
    if not any(c.kind == "test" for c in cmds):
        done(CheckRun("test", [], ".", "discovery", "NOT_RUN", "no test command discovered in the repository"))
    return runs


def verdict(runs: list[CheckRun]) -> tuple[str, list[CheckRun]]:
    """Overall: BLOCKED (environment) > FAILED (code) > PASSED; NOT_RUN alone means nothing was verified."""
    for status in ("BLOCKED", "FAILED"):
        bad = [r for r in runs if r.status == status]
        if bad:
            return status, bad
    if any(r.status == "PASSED" and r.kind == "test" for r in runs):
        return "PASSED", []
    if any(r.status == "PASSED" for r in runs):
        return "PASSED_WITHOUT_TESTS", []
    return "NOT_RUN", []
