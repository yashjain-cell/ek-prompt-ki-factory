"""Test runner and TESTING phase (M04-T15, M05-T01, M05-T02): statuses come only from real executions."""
import asyncio
import json

import pytest
from conftest import REVIEW_OK, close_orch, git, git_commit_all, make_orch, until

from factoryx.core.phases import testing as phase_testing
from factoryx.storage.store import Store
from factoryx.workspace.checks import classify, parse_counts, run_checks, verdict
from factoryx.workspace.discovery import Command, discover
from factoryx.workspace.process import ProcessRunner


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- parsing and classification
@pytest.mark.parametrize("out,expect", [
    ("..F\n=== 2 passed, 1 failed, 1 skipped in 0.12s ===", (2, 1, 1)),
    ("3 passed in 0.05s", (3, 0, 0)),
    ("1 failed, 2 passed, 1 error in 1.2s", (2, 2, 0)),
    ("Tests:       1 failed, 2 skipped, 3 passed, 6 total", (3, 1, 2)),                  # jest
    (" Test Files  1 passed (1)\n      Tests  1 failed | 3 passed | 1 skipped (5)", (3, 1, 1)),   # vitest
    ("test result: ok. 4 passed; 0 failed; 1 ignored\ntest result: FAILED. 1 passed; 2 failed; 0 ignored", (5, 2, 1)),
    ("--- PASS: TestA\n--- FAIL: TestB\n--- PASS: TestC", (2, 1, 0)),                    # go -v
    ("  5 passing (20ms)\n  1 failing", (5, 1, 0)),                                     # mocha
    ("compiled fine", (None, None, None)),
])
def test_parse_counts(out, expect):
    assert parse_counts(out) == expect


@pytest.mark.parametrize("kind,code,timed_out,out,argv,expect", [
    ("test", 0, False, "3 passed", ["python", "-m", "pytest"], "PASSED"),
    ("test", 1, False, "1 failed", ["python", "-m", "pytest"], "FAILED"),
    ("test", None, True, "", ["npm", "test"], "FAILED"),
    ("test", 5, False, "", ["python", "-m", "pytest"], "NOT_RUN"),
    ("test", 1, False, "No tests found, exiting with code 1", ["npm", "test"], "NOT_RUN"),
    ("test", 1, False, "C:\\py\\python.exe: No module named pytest", ["python", "-m", "pytest"], "BLOCKED"),
    ("build", 1, False, "'vite' is not recognized as an internal or external command", ["npm", "run", "build"], "BLOCKED"),
    ("lint", 1, False, "src/a.py:1: E501", ["ruff"], "FAILED"),
    ("test", None, False, "", ["x"], "BLOCKED"),
])
def test_classify(kind, code, timed_out, out, argv, expect):
    assert classify(kind, code, timed_out, out, argv)[0] == expect


def test_verdict_precedence():
    class R:
        def __init__(self, s, k="test"):
            self.status, self.kind = s, k
    assert verdict([R("PASSED"), R("FAILED"), R("BLOCKED")])[0] == "BLOCKED"
    assert verdict([R("PASSED"), R("FAILED")])[0] == "FAILED"
    assert verdict([R("PASSED", "build"), R("NOT_RUN")])[0] == "PASSED_WITHOUT_TESTS"
    assert verdict([R("NOT_RUN")])[0] == "NOT_RUN"
    assert verdict([R("PASSED"), R("NOT_RUN", "lint")])[0] == "PASSED"


# ---------------------------------------------------------------- real executions
def repo(tmp_path, files):
    for rel, content in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content if isinstance(content, str) else json.dumps(content))
    return tmp_path


def checks(root, cmds=None, **kw):
    store = Store(":memory:")
    runner = ProcessRunner(store, None)
    return run(run_checks(runner, discover(root) if cmds is None else cmds, root, root, timeout=kw.pop("timeout", 60), **kw))


def test_passing_and_failing_python_tests(tmp_path, env):      # env puts the venv python (with pytest) on PATH
    ok = repo(tmp_path / "ok", {"m.py": "def f(): return 1\n", "tests/test_m.py": "from m import f\ndef test_f(): assert f() == 1\n"})
    [r] = checks(ok)
    assert (r.kind, r.status, r.passed, r.failed, r.exit_code) == ("test", "PASSED", 1, 0, 0) and r.process_id

    bad = repo(tmp_path / "bad", {"m.py": "def f(): return 2\n",
                                  "tests/test_m.py": "from m import f\ndef test_f(): assert f() == 1\ndef test_g(): pass\n"})
    [r] = checks(bad)
    assert (r.status, r.passed, r.failed) == ("FAILED", 1, 1) and "assert 2 == 1" in r.output


def test_no_tests_is_not_run_never_passed(tmp_path, env):
    r = checks(repo(tmp_path, {"pytest.ini": "[pytest]\n", "m.py": ""}))
    assert [(x.kind, x.status) for x in r] == [("test", "NOT_RUN")]           # pytest exit 5
    r = checks(repo(tmp_path / "empty", {"README.md": "hi"}))
    assert [(x.kind, x.status, x.reason) for x in r] == [("test", "NOT_RUN", "no test command discovered in the repository")]


def test_missing_tool_is_blocked_never_passed(tmp_path):
    cmd = Command("test", ("definitely-missing-runner-xyz", "test"), ".", "Makefile", "high", False)
    [r] = checks(repo(tmp_path, {"Makefile": ""}), [cmd])
    assert (r.status, r.reason) == ("BLOCKED", "definitely-missing-runner-xyz is not installed")


def test_hanging_test_times_out_as_failed(tmp_path, env):
    root = repo(tmp_path, {"tests/test_slow.py": "import time\ndef test_slow(): time.sleep(60)\n"})
    [r] = checks(root, timeout=3)
    assert (r.status, r.timed_out, r.reason) == ("FAILED", True, "timed out")


def test_node_without_lockfile_is_blocked_by_install_policy(tmp_path):
    root = repo(tmp_path, {"package.json": {"scripts": {"test": "vitest run"}}})
    runs = checks(root)
    assert [(r.kind, r.status) for r in runs] == [("install", "BLOCKED"), ("test", "BLOCKED")]
    assert "no lockfile" in runs[0].reason
    runs = checks(root, install_policy="deny")
    assert "FACTORYX_INSTALL_POLICY=deny" in runs[0].reason


def test_readme_commands_used_only_when_nothing_better(tmp_path, env):
    root = repo(tmp_path, {"README.md": "```\npython -m pytest -q\n```\n", "tests/test_a.py": "def test_a(): pass\n"})
    [r] = checks(root)
    assert r.source == "test files (test_*.py)"           # the medium manifest-ish command wins; README not run twice


# ---------------------------------------------------------------- TESTING phase
async def _in_testing(o, env):
    p = o.create_project("demo", str(env / "repo"), "req", False, "human:t")
    for ph in ("ANALYZING", "PLANNING", "EXECUTING", "INTEGRATING"):
        o._project_to(p["id"], ph, "human:t")
    p = await o.ensure_workspace(o.store.get_project(p["id"]))
    o._project_to(p["id"], "TESTING", "human:t")
    return o.store.get_project(p["id"])


def test_testing_phase_blocks_on_failure_then_passes_after_fix(env, fake):
    async def go():
        o = await make_orch(env, fake, phases={"TESTING": phase_testing}, max_repairs=0)   # self-healing off
        p = await _in_testing(o, env)
        integ = p["workspace"]["path"]
        from pathlib import Path
        Path(integ, "tests").mkdir()
        Path(integ, "tests", "test_app.py").write_text("def test_app():\n    assert 1 == 2\n")
        git_commit_all(Path(integ), "add failing test")
        o._spawn(p["id"])
        await until(lambda: o.store.get_project(p["id"])["status"] == "BLOCKED", timeout=60)
        proj = o.store.get_project(p["id"])
        assert proj["resume_phase"] == "TESTING" and "1 check(s) failed" in proj["error"]["message"]
        [bad] = proj["error"]["details"]["checks"]
        assert bad["status"] == "FAILED" and bad["failed"] == 1 and "assert 1 == 2" in bad["output_tail"]
        assert o.store.list_test_runs(p["id"])[0]["commit_sha"] == git(Path(integ), "rev-parse", "HEAD")

        # a human fixes it; resume re-runs the checks as a new round
        Path(integ, "tests", "test_app.py").write_text("def test_app():\n    assert 2 == 2\n")
        git_commit_all(Path(integ), "fix test")
        await o.resume(p["id"], "human:t", "fixed")
        await until(lambda: o.store.get_project(p["id"])["status"] == "BLOCKED"
                    and o.store.get_project(p["id"])["resume_phase"] == "REVIEWING", timeout=60)
        runs = o.store.list_test_runs(p["id"])
        assert [(r["round"], r["status"]) for r in runs] == [(1, "FAILED"), (2, "PASSED")]
        types = [e["type"] for e in o.store.list_events(p["id"])]
        assert types.count("test.round_started") == 2 and types.count("test.finished") == 2
        assert not (env / "worktrees" / p["id"] / "checks").exists()
        await close_orch(o)
    run(go())


def test_cancel_during_testing_kills_the_run(env, fake):
    async def go():
        o = await make_orch(env, fake, phases={"TESTING": phase_testing})
        p = await _in_testing(o, env)
        from pathlib import Path
        integ = Path(p["workspace"]["path"])
        (integ / "tests").mkdir()
        (integ / "tests" / "test_slow.py").write_text("import time\ndef test_slow():\n    time.sleep(120)\n")
        git_commit_all(integ, "slow")
        o._spawn(p["id"])
        await until(lambda: any(x["os_pid"] for x in o.store.list_processes(project_id=p["id"])), timeout=30)
        await asyncio.sleep(1.0)                                     # pytest is really running now
        await o.cancel(p["id"], "human:t", "stop")
        await until(lambda: o.store.list_processes(project_id=p["id"])[0]["status"] == "cancelled", timeout=30)
        assert o.store.get_project(p["id"])["status"] == "CANCELLED"
        assert not (env / "worktrees" / p["id"] / "checks").exists()
        await close_orch(o)
    run(go())


# ---------------------------------------------------------------- self-healing (M05-T06/T07)
def _wrong_expectation(fake):
    """The tester expects 'hello world' while the coder returns 'hello': round 1 fails for real."""
    fake.script["tester"] = [{"summary": "test hello", "changes": [
        {"path": "tests/test_app.py", "action": "write",
         "content": "from app import hello\n\ndef test_hello():\n    assert hello() == 'hello world'\n"}]}]


def _flow(o, pid):
    return [e["data"]["to"] for e in o.store.list_events(pid) if e["type"] == "project.transition"]


def test_failing_check_is_repaired_and_passes(env, fake):
    async def go():
        _wrong_expectation(fake)
        fake.script["debugger"] = [{"summary": "root cause: hello() returns 'hello', requirement says 'hello world'",
                                    "changes": [{"path": "app.py", "action": "write",
                                                 "content": "def hello():\n    return 'hello world'\n"}]}]
        o = await make_orch(env, fake)
        p = o.create_project("demo", str(env / "repo"), "hello() returns 'hello world'", False, "human:t")
        await o.start_project(p["id"], "human:t")
        await until(lambda: o.store.get_project(p["id"])["status"] in ("BLOCKED", "FAILED", "COMPLETED"), timeout=90)
        proj = o.store.get_project(p["id"])
        assert proj["status"] == "COMPLETED", proj["error"]
        assert _flow(o, p["id"])[3:] == ["INTEGRATING", "TESTING", "EXECUTING", "INTEGRATING", "TESTING",
                                        "REVIEWING", "DELIVERING", "COMPLETED"]
        [fix] = [t for t in o.store.list_tasks(p["id"], "EXECUTING") if t["role"] == "debugger"]
        ctx = fix["contract"]["context"]
        assert fix["status"] == "done" and fix["evidence"]["kind"] == "merged_commit"
        assert "hello world" in ctx["failures"][0]["output_tail"] and ctx["repair"]["round"] == 1
        assert {"tests/test_app.py", "app.py"} <= set(ctx["files"])          # from the output + the diff
        assert fake.calls_for("debugger")
        runs = o.store.list_test_runs(p["id"])
        assert [(r["round"], r["status"]) for r in runs] == [(1, "FAILED"), (2, "PASSED")]
        branch = proj["workspace"]["branch"]
        assert "hello world" in git(env / "repo", "show", f"{branch}:app.py")
        # the reviewer learns why app.py changed from the failing check's real output, not the debugger's account
        [rev] = [json.loads(b["messages"][1]["content"]) for b in fake.bodies
                 if b["messages"][0]["content"].startswith("ROLE: reviewer")]
        [ev] = rev["context"]["check_repairs"]
        assert "hello world" in ev["output_tail"] and "root cause" not in json.dumps(rev)
        assert [c["status"] for c in rev["context"]["checks_on_this_commit"]] == ["PASSED"]   # round 2, same commit
        await close_orch(o)
    run(go())


def test_unfixable_failure_blocks_after_repair_limit(env, fake):
    async def go():
        _wrong_expectation(fake)
        fake.script["debugger"] = [{"summary": f"attempt {i}", "changes": [
            {"path": "app.py", "action": "write", "content": f"# attempt {i}\ndef hello():\n    return 'hello'\n"}]}
            for i in (1, 2, 3)]
        o = await make_orch(env, fake, max_repairs=2)
        p = o.create_project("demo", str(env / "repo"), "hello() returns 'hello world'", False, "human:t")
        await o.start_project(p["id"], "human:t")
        await until(lambda: o.store.get_project(p["id"])["status"] in ("BLOCKED", "FAILED", "COMPLETED"), timeout=120)
        proj = o.store.get_project(p["id"])
        assert proj["status"] == "BLOCKED" and proj["resume_phase"] == "TESTING", proj["error"]
        assert "after 2 repair attempt(s)" in proj["error"]["message"]
        hist = proj["error"]["details"]["repairs"]
        assert [(h["round"], h["status"], h["diagnosis"]) for h in hist] == [(1, "done", "attempt 1"),
                                                                            (2, "done", "attempt 2")]
        assert [(r["round"], r["status"]) for r in o.store.list_test_runs(p["id"])] == \
            [(1, "FAILED"), (2, "FAILED"), (3, "FAILED")]
        assert len(fake.calls_for("debugger")) == 2
        await close_orch(o)
    run(go())


def test_failure_files_include_code_imported_by_failing_test(tmp_path):
    """Real-model finding: pytest names only the test file; the bug lives in the module it imports."""
    from types import SimpleNamespace
    from factoryx.core.phases import _failure_files
    (tmp_path / "tests").mkdir()
    (tmp_path / "pkg").mkdir()
    (tmp_path / "tests" / "test_p.py").write_text("import os\nfrom pricing import apply\nimport pkg.sub\n")
    (tmp_path / "pricing.py").write_text("x")
    (tmp_path / "pkg" / "sub.py").write_text("x")
    checkout = tmp_path / "elsewhere" / "checks"
    out = f"{checkout}\\tests\\test_p.py:4: in test_x\ntests/test_p.py::test_x FAILED\nfoo.py missing.txt"
    bad = [SimpleNamespace(output=out, cwd=".")]
    assert _failure_files(bad, checkout, tmp_path) == ["tests/test_p.py", "pricing.py", "pkg/sub.py"]


# ---------------------------------------------------------------- REVIEWING (M05-T04/T09)
MAJOR = {"summary": "One criterion not met", "findings": [
    {"severity": "major", "file": "app.py", "line": 1, "requirement": "no output at import",
     "message": "app.py prints at import time"}]}
FIX_PRINT = {"summary": "root cause: leftover print at module level", "changes": [
    {"path": "app.py", "action": "write", "content": "def hello():\n    return 'hello'\n"}]}


def test_review_finding_is_repaired_then_review_passes(env, fake):
    async def go():
        fake.script["reviewer"] = [MAJOR, {"summary": "clean", "findings": []}]
        fake.script["debugger"] = [FIX_PRINT]
        o = await make_orch(env, fake)
        p = o.create_project("demo", str(env / "repo"), "Add hello() with no output at import", False, "human:t")
        await o.start_project(p["id"], "human:t")
        await until(lambda: o.store.get_project(p["id"])["status"] in ("BLOCKED", "FAILED", "COMPLETED"), timeout=90)
        proj = o.store.get_project(p["id"])
        assert proj["status"] == "COMPLETED", proj["error"]
        assert _flow(o, p["id"])[4:] == ["TESTING", "REVIEWING", "EXECUTING", "INTEGRATING", "TESTING", "REVIEWING",
                                        "DELIVERING", "COMPLETED"]
        r1, r2 = o.store.list_tasks(p["id"], "REVIEWING")
        assert r1["contract"]["context"]["commit"] != r2["contract"]["context"]["commit"]     # re-reviewed the fix
        # independent: the reviewer sees the diff and the criteria, never the developers' own summaries
        [first_review] = [b for b in fake.bodies if b["messages"][0]["content"].startswith("ROLE: reviewer")][:1]
        user = first_review["messages"][1]["content"]
        assert "def hello" in user and "GET /hello returns 200" in user
        assert "add hello" not in user and "test hello" not in user
        [fix] = [t for t in o.store.list_tasks(p["id"], "EXECUTING") if t["role"] == "debugger"]
        ctx = fix["contract"]["context"]
        assert ctx["repair"]["source"] == "reviewer" and ctx["failures"] == MAJOR["findings"] and "app.py" in ctx["files"]
        assert "print" not in git(env / "repo", "show", f"{proj['workspace']['branch']}:app.py")
        evs = [e["data"] for e in o.store.list_events(p["id"]) if e["type"] == "review.finished"]
        assert [(e["round"], e["major"]) for e in evs] == [(1, 1), (2, 0)]
        await close_orch(o)
    run(go())


def test_review_findings_that_keep_coming_block_after_limit(env, fake):
    async def go():
        fake.script["reviewer"] = [MAJOR]                  # never satisfied
        fake.script["debugger"] = [FIX_PRINT]
        o = await make_orch(env, fake, max_repairs=1)
        p = o.create_project("demo", str(env / "repo"), "Add hello()", False, "human:t")
        await o.start_project(p["id"], "human:t")
        await until(lambda: o.store.get_project(p["id"])["status"] in ("BLOCKED", "FAILED", "COMPLETED"), timeout=90)
        proj = o.store.get_project(p["id"])
        assert proj["resume_phase"] == "REVIEWING", proj["error"]
        assert "1 critical/major review finding(s) remain after 1 repair attempt(s)" in proj["error"]["message"]
        d = proj["error"]["details"]
        assert d["findings"] == MAJOR["findings"] and [h["source"] for h in d["repairs"]] == ["reviewer"]
        assert len(o.store.list_tasks(p["id"], "REVIEWING")) == 2
        await close_orch(o)
    run(go())


def test_unmet_criterion_goes_back_for_repair(env, fake):
    """The reviewer files no finding but says a criterion is not met: that is a defect, so it is repaired."""
    async def go():
        unmet = {"summary": "ok-ish", "findings": [], "criteria": [
            {"id": "C1", "met": False, "evidence": "hello() is never exposed"}, {"id": "C2", "met": True, "evidence": "t"}]}
        fake.script["reviewer"] = [unmet, REVIEW_OK]
        fake.script["debugger"] = [FIX_PRINT]
        o = await make_orch(env, fake)
        p = o.create_project("demo", str(env / "repo"), "Add hello()", False, "human:t")
        await o.start_project(p["id"], "human:t")
        await until(lambda: o.store.get_project(p["id"])["status"] in ("BLOCKED", "FAILED", "COMPLETED"), timeout=90)
        assert o.store.get_project(p["id"])["status"] == "COMPLETED"
        [fix] = [t for t in o.store.list_tasks(p["id"], "EXECUTING") if t["role"] == "debugger"]
        [f] = fix["contract"]["context"]["failures"]
        assert f["severity"] == "major" and f["message"].startswith("Acceptance criterion not met: GET /hello returns 200")
        await close_orch(o)
    run(go())


def test_vitest_counts_are_read_through_colour_codes():
    from factoryx.workspace.checks import parse_counts
    out = ("\x1b[2m Test Files \x1b[22m \x1b[1m\x1b[32m1 passed\x1b[39m\x1b[22m\x1b[90m (1)\x1b[39m\n"
           "\x1b[2m      Tests \x1b[22m \x1b[1m\x1b[32m3 passed\x1b[39m\x1b[22m\x1b[90m (3)\x1b[39m\n")
    assert parse_counts(out) == (3, 0, 0)
