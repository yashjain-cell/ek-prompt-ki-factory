"""Safe process execution service (M04-T10). Children are small Python scripts, so this runs on any OS."""
import asyncio
import sys
import time

import pytest

from factoryx.storage.store import Store
from factoryx.workspace.process import ProcessError, ProcessRefused, ProcessRunner, check_command

PY = sys.executable


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def ws(tmp_path):
    w = tmp_path / "ws"
    (w / "sub").mkdir(parents=True)
    return w


def runner(store=None, events=None, **kw):
    return ProcessRunner(store, (lambda *e: events.extend(e)) if events is not None else None, **kw)


def test_exit_code_output_and_record(ws, tmp_path):
    store, events = Store(tmp_path / "db.sqlite"), []
    r = runner(store, events)
    res = run(r.run([PY, "-c", "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"],
                    cwd=ws / "sub", workspace=ws, purpose="test", project_id="p1", task_id="t1"))
    assert (res.exit_code, res.ok, res.stdout.strip(), res.stderr.strip()) == (3, False, "out", "err")
    assert [e["type"] for e in events] == ["process.started", "process.finished"]
    assert events[1]["data"]["exit_code"] == 3 and events[1]["task_id"] == "t1"
    [row] = store.list_processes(task_id="t1")
    assert (row["status"], row["exit_code"], row["purpose"], row["argv"][0]) == ("exited", 3, "test", PY)
    assert row["os_pid"] and row["ended_at"] >= row["started_at"]


def test_timeout_kills_the_whole_process_tree(ws, tmp_path):
    marker = tmp_path / "grandchild_survived"
    # the child starts a grandchild that would write the marker after 3s, then the child hangs
    grandchild = f"import time; time.sleep(3); open({str(marker)!r}, 'w').write('x')"
    child = f"import subprocess, sys, time\nsubprocess.Popen([sys.executable, '-c', {grandchild!r}])\ntime.sleep(60)\n"
    store = Store(tmp_path / "db.sqlite")
    t0 = time.monotonic()
    res = run(runner(store).run([PY, "-c", child], cwd=ws, workspace=ws, timeout=1.0, task_id="tt"))
    assert res.timed_out and res.exit_code is None and time.monotonic() - t0 < 20
    assert store.list_processes(task_id="tt")[0]["status"] == "timed_out"
    time.sleep(4)
    assert not marker.exists(), "grandchild outlived the timeout: tree was not killed"


def test_cancellation_kills_and_records(ws, tmp_path):
    store, events = Store(tmp_path / "db.sqlite"), []

    async def go():
        t = asyncio.create_task(runner(store, events).run([PY, "-c", "import time; time.sleep(60)"], cwd=ws,
                                                          workspace=ws, task_id="t9"))
        await asyncio.sleep(1.0)
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
    t0 = time.monotonic()
    run(go())
    assert time.monotonic() - t0 < 20
    assert store.list_processes(task_id="t9")[0]["status"] == "cancelled"
    assert events[-1]["data"]["status"] == "cancelled"


def test_cwd_outside_workspace_refused(ws, tmp_path):
    r = runner()
    for cwd in (tmp_path, ws / "missing", ws / ".." / ".."):
        with pytest.raises(ProcessRefused):
            run(r.run([PY, "-c", "pass"], cwd=cwd, workspace=ws))


@pytest.mark.parametrize("argv", [
    "pytest -q",                                   # shell string
    [], ["git", "push", "origin", "main"], ["git", "-C", "x", "push"],
    ["bash", "-c", "rm -rf ~"], ["cmd", "/c", "del x"], ["powershell", "-Command", "x"],
    ["rm", "-rf", "/"], ["rm", "-rf", "~"], ["rm", "-rf", "C:\\"], ["mkfs.ext4", "/dev/sda"], ["shutdown", "/s"],
])
def test_denylist(argv, ws):
    with pytest.raises(ProcessRefused):
        check_command(argv, ws, owned_root=None)


def test_destructive_git_only_inside_owned_worktrees(tmp_path):
    owned = tmp_path / "worktrees"
    (owned / "p" / "t").mkdir(parents=True)
    check_command(["git", "reset", "--hard", "HEAD"], owned / "p" / "t", owned_root=owned)     # allowed
    with pytest.raises(ProcessRefused):
        check_command(["git", "reset", "--hard", "HEAD"], tmp_path, owned_root=owned)
    check_command(["git", "status"], tmp_path, owned_root=owned)                              # harmless: allowed
    check_command(["rm", "-rf", "build"], tmp_path, owned_root=owned)


def test_secrets_scrubbed_from_env_and_redacted_from_records(ws, tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_supersecretvalue")
    monkeypatch.setenv("ODDLY_NAMED_VAR", "provider-secret-123")     # named by models.json api_key_env
    store, events = Store(tmp_path / "db.sqlite"), []
    r = runner(store, events, secret_env_names=lambda: {"ODDLY_NAMED_VAR"})
    script = ("import os; print(os.environ.get('GROQ_API_KEY'), os.environ.get('ODDLY_NAMED_VAR'));"
              "print('leak gsk_supersecretvalue provider-secret-123')")
    res = run(r.run([PY, "-c", script, "gsk_supersecretvalue"], cwd=ws, workspace=ws, task_id="s"))
    assert res.stdout.splitlines()[0] == "None None"                  # child never saw them
    assert "gsk_supersecretvalue" not in res.stdout and "provider-secret-123" not in res.stdout
    assert res.argv[-1] == "***"
    row = store.list_processes(task_id="s")[0]
    blob = str(row) + str(events)
    assert "gsk_supersecretvalue" not in blob and "provider-secret-123" not in blob


def test_output_is_capped_keeping_the_tail(ws):
    res = run(runner().run([PY, "-c", "print('x' * 50000); print('THE END')"], cwd=ws, workspace=ws, max_output=1000))
    assert res.stdout_truncated and len(res.stdout) == 1000 and res.stdout.rstrip().endswith("THE END")


def test_concurrency_cap(ws, tmp_path):
    r = runner(max_concurrent=2)
    log = tmp_path / "log"
    script = (f"import time, os; f = open(r'{log}', 'a'); f.write('s %f\\n' % time.time()); f.flush(); "
              "time.sleep(0.5); f.write('e %f\\n' % time.time())")

    async def go():
        await asyncio.gather(*(r.run([PY, "-c", script], cwd=ws, workspace=ws) for _ in range(4)))
    run(go())
    ev = sorted((float(t), k) for k, t in (line.split() for line in log.read_text().splitlines()))
    live = peak = 0
    for _, k in ev:
        live += 1 if k == "s" else -1
        peak = max(peak, live)
    assert peak <= 2


def test_missing_program_is_a_clear_error(ws):
    with pytest.raises(ProcessError) as e:
        run(runner().run(["definitely-not-a-real-program-xyz"], cwd=ws, workspace=ws))
    assert e.value.code == "process_error"


def test_cancel_while_starting_never_leaves_a_running_record(ws, tmp_path):
    store = Store(tmp_path / "db.sqlite")

    async def go():
        for i in range(5):                      # cancel at different points of process start-up
            t = asyncio.create_task(runner(store).run([PY, "-c", "import time; time.sleep(30)"], cwd=ws,
                                                      workspace=ws, task_id=f"c{i}"))
            for _ in range(i):
                await asyncio.sleep(0)
            t.cancel()
            with pytest.raises(asyncio.CancelledError):
                await t
    run(go())
    statuses = [store.list_processes(task_id=f"c{i}") for i in range(5)]
    assert all(s == [] or s[0]["status"] == "cancelled" for s in statuses)
