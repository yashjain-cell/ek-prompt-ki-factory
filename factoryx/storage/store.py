"""SQLite persistence. Every state transition writes its event in the same transaction."""
import json
import re
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from ..core.lifecycle import TASK_OPEN, check_project, check_task
from ..errors import FactoryError, InvalidTransition, NotFound

SCHEMA_VERSION = 4
# version -> statements upgrading from that version to the next
_V4_COLS = ["project_id TEXT", "role TEXT", "complexity TEXT", "error_kind TEXT", "eligibility TEXT",
            "output_valid INTEGER", "cached_tokens INTEGER", "mock INTEGER NOT NULL DEFAULT 0"]
MIGRATIONS = {2: ["ALTER TABLE projects ADD COLUMN workspace TEXT"],
              3: [f"ALTER TABLE model_calls ADD COLUMN {c}" for c in _V4_COLS]}
SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    repo_path TEXT NOT NULL,
    requirement TEXT NOT NULL,
    confidential INTEGER NOT NULL DEFAULT 0,   -- 1 => local providers only
    status TEXT NOT NULL DEFAULT 'IDLE',
    resume_phase TEXT,                         -- where PAUSED/BLOCKED resumes to
    error TEXT,                                -- JSON structured error for BLOCKED/FAILED
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    workspace TEXT                             -- JSON {base_commit, branch, path} once EXECUTING starts
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id),
    phase TEXT NOT NULL,
    role TEXT NOT NULL,
    title TEXT NOT NULL,
    contract TEXT NOT NULL,                    -- JSON TaskContract
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    model_id TEXT,
    result TEXT,                               -- JSON validated agent output
    evidence TEXT,                             -- JSON; required to reach 'done'
    error TEXT,                                -- JSON structured error of last failure
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    project_id TEXT,
    task_id TEXT,
    type TEXT NOT NULL,
    actor TEXT NOT NULL,                       -- system | orchestrator | agent:<role> | human:<name>
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS model_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    task_id TEXT,
    model_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    tokens_estimated INTEGER NOT NULL,         -- 0 = provider-reported, 1 = our estimate
    duration_ms INTEGER,
    ok INTEGER NOT NULL,
    error TEXT,
    project_id TEXT,
    role TEXT,
    complexity TEXT,                           -- SIMPLE | MEDIUM | COMPLEX | CRITICAL
    error_kind TEXT,                           -- rate_limit, quota_exhausted, timeout, outage, ...
    eligibility TEXT,                          -- basis on which the model was allowed (FREE_ONLY audit)
    output_valid INTEGER,                      -- did the output pass schema validation (NULL = n/a)
    cached_tokens INTEGER,                     -- provider-reported prompt-cache hits
    mock INTEGER NOT NULL DEFAULT 0            -- 1 = mock provider, not an AI model
);
CREATE TABLE IF NOT EXISTS processes (         -- every command run through workspace/process.py
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT,
    task_id TEXT,
    purpose TEXT,                              -- e.g. test, build, lint
    argv TEXT NOT NULL,                        -- JSON list, secrets redacted
    cwd TEXT NOT NULL,
    os_pid INTEGER,                            -- for orphan cleanup after a crash (M09-T05)
    status TEXT NOT NULL DEFAULT 'running',    -- running | exited | timed_out | cancelled | failed_to_start
    exit_code INTEGER,
    duration_s REAL,
    stdout TEXT,                               -- redacted, capped tail
    stderr TEXT,
    truncated INTEGER NOT NULL DEFAULT 0,
    started_at REAL NOT NULL,
    ended_at REAL
);
CREATE INDEX IF NOT EXISTS ix_processes_task ON processes(task_id, id);
CREATE TABLE IF NOT EXISTS test_runs (          -- one row per executed (or explicitly not run) check
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    round INTEGER NOT NULL,                    -- one TESTING pass = one round
    commit_sha TEXT,                           -- integration commit that was tested
    kind TEXT NOT NULL,                        -- install | build | lint | typecheck | test
    argv TEXT NOT NULL,                        -- JSON, redacted
    cwd TEXT NOT NULL,
    source TEXT,                               -- where discovery found the command
    status TEXT NOT NULL,                      -- PASSED | FAILED | BLOCKED | NOT_RUN
    reason TEXT,
    exit_code INTEGER,
    passed INTEGER, failed INTEGER, skipped INTEGER,   -- NULL when the runner printed no summary
    duration_s REAL,
    timed_out INTEGER NOT NULL DEFAULT 0,
    output TEXT,                               -- redacted tail
    process_id INTEGER,                        -- the processes row that produced it (NULL if never run)
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_test_runs_project ON test_runs(project_id, round, id);
CREATE INDEX IF NOT EXISTS ix_tasks_project ON tasks(project_id, phase);
CREATE INDEX IF NOT EXISTS ix_events_project ON events(project_id, id);
CREATE INDEX IF NOT EXISTS ix_calls_model ON model_calls(provider, model_id, ts);
"""

_JSON_COLS = ("contract", "result", "evidence", "error", "workspace")


def _row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for k in _JSON_COLS:
        if d.get(k) is not None:
            d[k] = json.loads(d[k])
    if "confidential" in d:
        d["confidential"] = bool(d["confidential"])
    return d


def _dump(v):
    return None if v is None else json.dumps(v)


class Store:
    # ponytail: one connection + lock, single process (enforced by the instance lock).
    def __init__(self, path: Path | str):
        self.path = str(path)
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        has_tables = self.db.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        while has_tables and version in MIGRATIONS:
            with self.db:
                for stmt in MIGRATIONS[version]:
                    m = re.match(r"ALTER TABLE (\w+) ADD COLUMN (\w+)", stmt)
                    if m and any(r[1] == m.group(2) for r in self.db.execute(f"PRAGMA table_info({m.group(1)})")):
                        continue                     # already there: migrations are idempotent
                    self.db.execute(stmt)
                version += 1
                self.db.execute(f"PRAGMA user_version={version}")
        if has_tables and version != SCHEMA_VERSION:
            raise FactoryError(f"database schema v{version} != v{SCHEMA_VERSION}; "
                               f"move {path} aside or migrate it", path=str(path))
        self.db.executescript(SCHEMA)
        self.db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    @contextmanager
    def tx(self):
        with self.lock, self.db:
            yield self.db

    def _one(self, sql, args=()) -> dict | None:
        with self.lock:
            return _row(self.db.execute(sql, args).fetchone())

    def _all(self, sql, args=()) -> list[dict]:
        with self.lock:
            return [_row(r) for r in self.db.execute(sql, args).fetchall()]

    def ping(self) -> bool:
        return self._one("SELECT 1 AS ok") == {"ok": 1}

    @staticmethod
    def _event(c, type, actor, data, project_id=None, task_id=None) -> dict:
        ts = time.time()
        cur = c.execute("INSERT INTO events (ts, project_id, task_id, type, actor, data) VALUES (?,?,?,?,?,?)",
                        (ts, project_id, task_id, type, actor, json.dumps(data)))
        return {"id": cur.lastrowid, "ts": ts, "project_id": project_id, "task_id": task_id,
                "type": type, "actor": actor, "data": data}

    def add_event(self, type, actor, data, project_id=None, task_id=None) -> dict:
        with self.tx() as c:
            return self._event(c, type, actor, data, project_id, task_id)

    def list_events(self, project_id: str, after_id: int = 0, limit: int = 500) -> list[dict]:
        rows = self._all("SELECT * FROM events WHERE project_id=? AND id>? ORDER BY id LIMIT ?",
                         (project_id, after_id, limit))
        for r in rows:
            r["data"] = json.loads(r["data"])
        return rows

    # --- projects
    def create_project(self, name, repo_path, requirement, confidential, actor) -> tuple[dict, dict]:
        pid, now = uuid.uuid4().hex[:12], time.time()
        with self.tx() as c:
            c.execute("INSERT INTO projects (id, name, repo_path, requirement, confidential, created_at, updated_at)"
                      " VALUES (?,?,?,?,?,?,?)", (pid, name, repo_path, requirement, int(confidential), now, now))
            ev = self._event(c, "project.created", actor, {"name": name, "confidential": confidential}, pid)
        return self.get_project(pid), ev

    def get_project(self, pid: str) -> dict:
        p = self._one("SELECT * FROM projects WHERE id=?", (pid,))
        if p is None:
            raise NotFound(f"project {pid} not found", project_id=pid)
        return p

    def list_projects(self, status: set[str] | None = None) -> list[dict]:
        rows = self._all("SELECT * FROM projects ORDER BY created_at DESC")
        return [r for r in rows if status is None or r["status"] in status]

    def transition_project(self, pid, new, *, actor, reason="", error=None,
                           expect: str | None = None) -> tuple[dict, dict]:
        """expect: only transition if current status equals it (guards races with human actions)."""
        with self.tx() as c:
            row = c.execute("SELECT status, resume_phase FROM projects WHERE id=?", (pid,)).fetchone()
            if row is None:
                raise NotFound(f"project {pid} not found", project_id=pid)
            cur, resume = row["status"], row["resume_phase"]
            if expect is not None and cur != expect:
                raise InvalidTransition(f"project is {cur}, expected {expect}", current=cur)
            check_project(cur, new, resume)
            # entering a hold remembers where to resume; PAUSED->BLOCKED keeps the original phase
            resume = (resume if cur in ("PAUSED", "BLOCKED") else cur) if new in ("PAUSED", "BLOCKED") else None
            c.execute("UPDATE projects SET status=?, resume_phase=?, error=?, updated_at=? WHERE id=?",
                      (new, resume, _dump(error), time.time(), pid))
            ev = self._event(c, "project.transition", actor,
                             {"from": cur, "to": new, "reason": reason, "error": error}, pid)
        return self.get_project(pid), ev

    def set_workspace(self, pid, workspace: dict, actor) -> dict:
        with self.tx() as c:
            c.execute("UPDATE projects SET workspace=?, updated_at=? WHERE id=?", (json.dumps(workspace), time.time(), pid))
            return self._event(c, "workspace.prepared", actor, workspace, pid)

    # --- tasks
    def create_tasks(self, project_id, phase, specs: list[dict], actor) -> tuple[list[dict], list[dict]]:
        """Bulk-create atomically. spec: {role, title, contract(dict)}; contract may reference
        sibling specs via depends_on indices, resolved here to task ids."""
        now = time.time()
        ids = [uuid.uuid4().hex[:12] for _ in specs]
        evs = []
        with self.tx() as c:
            for tid, s in zip(ids, specs):
                contract = dict(s["contract"])
                contract["depends_on"] = [ids[i] if isinstance(i, int) else i
                                          for i in contract.get("depends_on", [])]
                c.execute("INSERT INTO tasks (id, project_id, phase, role, title, contract, created_at, updated_at)"
                          " VALUES (?,?,?,?,?,?,?,?)",
                          (tid, project_id, phase, s["role"], s["title"], json.dumps(contract), now, now))
                evs.append(self._event(c, "task.created", actor,
                                       {"phase": phase, "role": s["role"], "title": s["title"]}, project_id, tid))
        return [self.get_task(t) for t in ids], evs

    def get_task(self, tid: str) -> dict:
        t = self._one("SELECT * FROM tasks WHERE id=?", (tid,))
        if t is None:
            raise NotFound(f"task {tid} not found", task_id=tid)
        return t

    def list_tasks(self, project_id: str, phase: str | None = None) -> list[dict]:
        if phase:
            return self._all("SELECT * FROM tasks WHERE project_id=? AND phase=? ORDER BY created_at, rowid",
                             (project_id, phase))
        return self._all("SELECT * FROM tasks WHERE project_id=? ORDER BY created_at, rowid", (project_id,))

    def claim_task(self, tid, actor) -> tuple[dict, dict] | None:
        """Atomic pending->running. Returns None if someone else already claimed it."""
        with self.tx() as c:
            cur = c.execute("UPDATE tasks SET status='running', attempts=attempts+1, updated_at=?"
                            " WHERE id=? AND status='pending'", (time.time(), tid))
            if cur.rowcount != 1:
                return None
            t = c.execute("SELECT project_id, attempts FROM tasks WHERE id=?", (tid,)).fetchone()
            ev = self._event(c, "task.transition", actor,
                             {"from": "pending", "to": "running", "attempt": t["attempts"]}, t["project_id"], tid)
        return self.get_task(tid), ev

    def transition_task(self, tid, new, *, actor, reason="", evidence=None, result=None, error=None,
                        model_id=None, refund=False, max_retries=None) -> tuple[dict, dict]:
        """refund: give back the attempt (interrupted by shutdown/crash, not the task's fault)."""
        with self.tx() as c:
            row = c.execute("SELECT project_id, status, attempts FROM tasks WHERE id=?", (tid,)).fetchone()
            if row is None:
                raise NotFound(f"task {tid} not found", task_id=tid)
            cur = row["status"]
            check_task(cur, new, evidence)
            attempts = row["attempts"] - (1 if refund and row["attempts"] > 0 else 0)
            if cur == "failed" and new == "pending" and max_retries is not None and attempts >= max_retries:
                raise InvalidTransition(f"retry budget exhausted ({attempts}/{max_retries})")
            c.execute("UPDATE tasks SET status=?, attempts=?, updated_at=?, evidence=COALESCE(?, evidence),"
                      " result=COALESCE(?, result), error=?, model_id=COALESCE(?, model_id) WHERE id=?",
                      (new, attempts, time.time(), _dump(evidence), _dump(result), _dump(error), model_id, tid))
            ev = self._event(c, "task.transition", actor,
                             {"from": cur, "to": new, "reason": reason, "error": error}, row["project_id"], tid)
        return self.get_task(tid), ev

    def cancel_open_tasks(self, project_id, actor, reason) -> list[dict]:
        evs = []
        for t in self.list_tasks(project_id):
            if t["status"] in TASK_OPEN and t["status"] != "running":
                evs.append(self.transition_task(t["id"], "cancelled", actor=actor, reason=reason)[1])
        return evs

    # --- model usage
    _CALL_COLS = ("task_id", "project_id", "role", "complexity", "prompt_tokens", "completion_tokens",
                  "cached_tokens", "duration_ms", "error", "error_kind", "eligibility")

    def record_call(self, *, model_id, provider, ok, estimated, mock=False, **fields) -> int:
        unknown = set(fields) - set(self._CALL_COLS)
        if unknown:
            raise TypeError(f"unknown model_call fields: {unknown}")
        cols = ["ts", "model_id", "provider", "ok", "tokens_estimated", "mock", *fields]
        vals = [time.time(), model_id, provider, int(ok), int(estimated), int(mock), *fields.values()]
        with self.tx() as c:
            return c.execute(f"INSERT INTO model_calls ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                             vals).lastrowid

    def set_output_valid(self, call_id: int, valid: bool) -> None:
        with self.tx() as c:
            c.execute("UPDATE model_calls SET output_valid=? WHERE id=?", (int(valid), call_id))

    def tokens_used(self, *, since=None, project_id=None, task_id=None, role=None) -> int:
        where, args = ["1=1"], []
        for col, v in (("ts >=", since), ("project_id =", project_id), ("task_id =", task_id), ("role =", role)):
            if v is not None:
                where.append(f"{col} ?")
                args.append(v)
        row = self._one("SELECT COALESCE(SUM(COALESCE(prompt_tokens,0)+COALESCE(completion_tokens,0)),0) AS n"
                        f" FROM model_calls WHERE {' AND '.join(where)}", args)
        return row["n"]

    def model_usage_since(self, provider, model_id, since) -> tuple[int, int]:
        row = self._one("SELECT COUNT(*) AS n, COALESCE(SUM(COALESCE(prompt_tokens,0)+COALESCE(completion_tokens,0)),0) AS t"
                        " FROM model_calls WHERE provider=? AND model_id=? AND ts>=?", (provider, model_id, since))
        return row["n"], row["t"]

    def invalid_output_models(self, task_id: str) -> set[str]:
        """Models whose answer for this task already failed validation (empty, truncated, wrong schema)."""
        rows = self._all("SELECT DISTINCT provider || ':' || model_id AS key FROM model_calls"
                         " WHERE task_id=? AND output_valid=0", (task_id,))
        return {r["key"] for r in rows}

    def model_performance(self, role: str) -> dict:
        """Historical performance per model for a role: schema-valid outputs vs invalid, call success."""
        rows = self._all(
            "SELECT provider || ':' || model_id AS key, COUNT(*) AS calls, SUM(ok) AS ok,"
            " SUM(CASE WHEN output_valid=1 THEN 1 ELSE 0 END) AS valid,"
            " SUM(CASE WHEN output_valid=0 THEN 1 ELSE 0 END) AS invalid,"
            " AVG(CASE WHEN ok=1 THEN duration_ms END) AS latency_ms"
            " FROM model_calls WHERE role=? GROUP BY provider, model_id", (role,))
        return {r.pop("key"): r for r in rows}

    def model_stats(self) -> dict:
        rows = self._all(
            "SELECT provider || ':' || model_id AS key, COUNT(*) AS calls, SUM(ok) AS ok,"
            " CAST(AVG(CASE WHEN ok=1 THEN duration_ms END) AS INTEGER) AS latency_ms,"
            " SUM(CASE WHEN tokens_estimated=0 THEN COALESCE(prompt_tokens,0) ELSE 0 END) AS prompt_actual,"
            " SUM(CASE WHEN tokens_estimated=1 THEN COALESCE(prompt_tokens,0) ELSE 0 END) AS prompt_estimated,"
            " SUM(CASE WHEN tokens_estimated=0 THEN COALESCE(completion_tokens,0) ELSE 0 END) AS completion_actual,"
            " SUM(CASE WHEN tokens_estimated=1 THEN COALESCE(completion_tokens,0) ELSE 0 END) AS completion_estimated,"
            " (SELECT error FROM model_calls m2 WHERE m2.provider=m.provider AND m2.model_id=m.model_id"
            "   AND m2.ok=0 ORDER BY id DESC LIMIT 1) AS last_error"
            " FROM model_calls m GROUP BY provider, model_id")
        return {r.pop("key"): r for r in rows}

    def usage(self) -> list[dict]:
        """Token totals per model, split ACTUAL vs ESTIMATED. No remaining-quota numbers invented."""
        rows = self._all(
            "SELECT model_id, provider, tokens_estimated AS estimated, mock, COUNT(*) AS calls,"
            " SUM(ok) AS ok_calls, COALESCE(SUM(prompt_tokens),0) AS prompt_tokens,"
            " COALESCE(SUM(completion_tokens),0) AS completion_tokens, COALESCE(SUM(cached_tokens),0) AS cached_tokens"
            " FROM model_calls GROUP BY model_id, provider, tokens_estimated, mock")
        for r in rows:
            r["label"] = "ESTIMATED" if r["estimated"] else "ACTUAL"
        return rows

    def list_model_calls(self, project_id=None, limit=5000) -> list[dict]:
        """Per-call accounting rows (no prompt content is stored), oldest first, for token analytics."""
        where, args = ("WHERE project_id=?", (project_id,)) if project_id else ("", ())
        return self._all("SELECT id, ts, task_id, project_id, role, model_id, provider, complexity, prompt_tokens,"
                         " completion_tokens, cached_tokens, tokens_estimated, mock, duration_ms, ok, error_kind"
                         f" FROM (SELECT * FROM model_calls {where} ORDER BY id DESC LIMIT ?) ORDER BY id",
                         (*args, limit))

    def human_actions(self, limit=500) -> list[dict]:
        """Audit trail: every event caused by a human, newest first, across all projects."""
        rows = self._all("SELECT * FROM events WHERE actor LIKE 'human:%' ORDER BY id DESC LIMIT ?", (limit,))
        for r in rows:
            r["data"] = json.loads(r["data"])
        return rows

    def count_human_events(self, project_id: str) -> int:
        return self._one("SELECT COUNT(*) AS n FROM events WHERE project_id=? AND actor LIKE 'human:%'",
                         (project_id,))["n"]

    def list_events_of_type(self, project_id: str, type: str) -> list[dict]:
        rows = self._all("SELECT * FROM events WHERE project_id=? AND type=? ORDER BY id", (project_id, type))
        for r in rows:
            r["data"] = json.loads(r["data"])
        return rows

    # --- processes (workspace/process.py)
    def process_started(self, argv, cwd, purpose, project_id, task_id) -> tuple[int, dict]:
        with self.tx() as c:
            rid = c.execute("INSERT INTO processes (project_id, task_id, purpose, argv, cwd, started_at)"
                            " VALUES (?,?,?,?,?,?)", (project_id, task_id, purpose, json.dumps(argv), cwd,
                                                      time.time())).lastrowid
            ev = self._event(c, "process.started", "process", {"process_id": rid, "argv": argv, "cwd": cwd,
                                                               "purpose": purpose}, project_id, task_id)
        return rid, ev

    def process_pid(self, rid, os_pid) -> None:
        with self.tx() as c:
            c.execute("UPDATE processes SET os_pid=? WHERE id=?", (os_pid, rid))

    def process_finished(self, res, project_id, task_id) -> dict:
        status = ("timed_out" if res.timed_out else "cancelled" if res.cancelled
                  else "failed_to_start" if res.exit_code is None else "exited")
        with self.tx() as c:
            c.execute("UPDATE processes SET status=?, exit_code=?, duration_s=?, stdout=?, stderr=?, truncated=?,"
                      " ended_at=? WHERE id=?", (status, res.exit_code, res.duration_s, res.stdout, res.stderr,
                                                 int(res.stdout_truncated or res.stderr_truncated), time.time(), res.id))
            return self._event(c, "process.finished", "process",
                               {"process_id": res.id, "argv": res.argv, "status": status, "exit_code": res.exit_code,
                                "duration_s": res.duration_s, "truncated": res.stdout_truncated or res.stderr_truncated},
                               project_id, task_id)

    # --- test runs (workspace/checks.py)
    def next_test_round(self, project_id) -> int:
        return self._one("SELECT COALESCE(MAX(round), 0) + 1 AS n FROM test_runs WHERE project_id=?", (project_id,))["n"]

    def add_test_run(self, project_id, round_, commit_sha, run) -> dict:
        with self.tx() as c:
            rid = c.execute(
                "INSERT INTO test_runs (project_id, round, commit_sha, kind, argv, cwd, source, status, reason, exit_code,"
                " passed, failed, skipped, duration_s, timed_out, output, process_id, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (project_id, round_, commit_sha, run.kind, json.dumps(run.argv), run.cwd, run.source, run.status,
                 run.reason, run.exit_code, run.passed, run.failed, run.skipped, run.duration_s, int(run.timed_out),
                 run.output, run.process_id, time.time())).lastrowid
            return self._event(c, "test.finished", "tester",
                               {"test_run_id": rid, "round": round_, "commit": commit_sha, "kind": run.kind,
                                "argv": run.argv, "cwd": run.cwd, "status": run.status, "reason": run.reason,
                                "passed": run.passed, "failed": run.failed, "skipped": run.skipped}, project_id)

    def list_test_runs(self, project_id, round_=None) -> list[dict]:
        if round_ is None:
            rows = self._all("SELECT * FROM test_runs WHERE project_id=? ORDER BY id", (project_id,))
        else:
            rows = self._all("SELECT * FROM test_runs WHERE project_id=? AND round=? ORDER BY id", (project_id, round_))
        for r in rows:
            r["argv"] = json.loads(r["argv"])
            r["timed_out"] = bool(r["timed_out"])
        return rows

    def list_processes(self, task_id=None, project_id=None, limit=200) -> list[dict]:
        col, val = ("task_id", task_id) if task_id else ("project_id", project_id)
        rows = self._all(f"SELECT * FROM processes WHERE {col}=? ORDER BY id DESC LIMIT ?", (val, limit))
        for r in rows:
            r["argv"] = json.loads(r["argv"])
        return rows

    def recent_call_failures(self, limit=10) -> list[dict]:
        # model_calls.error is plain text, not JSON: skip _row's JSON decoding of "error"
        with self.lock:
            return [dict(r) for r in self.db.execute(
                "SELECT ts, model_id, provider, error_kind, error FROM model_calls WHERE ok=0"
                " ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]
