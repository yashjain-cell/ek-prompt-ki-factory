"""Quality gate (M05-T08). A task is VERIFIED only when every condition has evidence from a real execution or
the independent review of the exact integrated commit; missing evidence -> UNVERIFIED, contrary evidence -> BLOCKED.
Computed from stored facts every time it is asked, so it can never disagree with them."""

PASS, MISSING, FAIL = "pass", "missing", "fail"
BLOCKING = ("critical", "major")
PLANNED_ROLES = ("coder", "tester")          # repairs (debugger) are judged through the checks and review


def _checks(runs: list[dict]) -> dict:
    """Latest round on the commit -> condition per check kind present."""
    if not runs:
        return {"tests": (MISSING, "no checks ran on the integrated commit")}
    rnd = max(r["round"] for r in runs)
    cur = [r for r in runs if r["round"] == rnd]
    out = {}
    for kind, name in (("test", "tests"), ("build", "build"), ("lint", "lint"), ("typecheck", "typecheck")):
        rs = [r for r in cur if r["kind"] == kind]
        if not rs:
            if kind == "test":
                out[name] = (MISSING, "no test command was discovered")
            continue                                  # build/lint/typecheck: only where applicable
        if any(r["status"] == "FAILED" for r in rs):
            out[name] = (FAIL, f"failed in test round {rnd}")
        elif all(r["status"] == "PASSED" for r in rs):
            n = sum(r["passed"] or 0 for r in rs)
            out[name] = (PASS, f"passed in test round {rnd}" + (f" ({n} tests)" if kind == "test" and n else ""))
        else:
            out[name] = (MISSING, f"{kind} could not run ({', '.join(sorted({r['status'] for r in rs}))})")
    return out


def task_verdict(task: dict, *, integrated: bool, runs: list[dict], review: dict | None) -> dict:
    """runs: test runs on the current integration commit; review: the done review task of that commit."""
    cond = {}
    ev = task.get("evidence") or {}
    if task["status"] != "done":
        cond["integrated"] = (MISSING, f"task is {task['status']}")
    elif ev.get("kind") == "no_changes":
        cond["integrated"] = (PASS, "no changes needed: the work was already on the integration branch")
    else:
        cond["integrated"] = (PASS, f"merge {ev.get('merge_commit', '')[:10]}") if integrated \
            else (FAIL, "merge commit not on the integration branch")
    cond.update(_checks(runs))
    criteria = []
    if review is None:
        cond["review"] = (MISSING, "the integrated commit has not been reviewed")
        cond["criteria"] = (MISSING, "no review verdicts for the acceptance criteria")
        criteria = [{"text": c, "met": None, "evidence": None} for c in task["contract"]["acceptance_criteria"]]
    else:
        res, ctx = review["result"], review["contract"]["context"]
        bad = [f for f in res.get("findings", []) if f["severity"] in BLOCKING]
        cond["review"] = (FAIL, f"{len(bad)} critical/major finding(s) open") if bad \
            else (PASS, f"review round {ctx['round']}: no critical/major findings")
        verdicts = {v["id"]: v for v in res.get("criteria", [])}
        for c in ctx.get("acceptance_criteria", []):
            if c.get("task_id") == task["id"]:
                v = verdicts.get(c["id"])
                criteria.append({"text": c["text"], "met": None if v is None else v["met"],
                                 "evidence": None if v is None else (v.get("evidence") or None)})
        if not criteria or any(c["met"] is None or (c["met"] and not c["evidence"]) for c in criteria):
            cond["criteria"] = (MISSING, "a criterion has no reviewer verdict with evidence")
        elif not all(c["met"] for c in criteria):
            cond["criteria"] = (FAIL, "a criterion is not met")
        else:
            cond["criteria"] = (PASS, f"{len(criteria)} criteria met, each with evidence")
    states = {s for s, _ in cond.values()}
    status = "BLOCKED" if FAIL in states else "UNVERIFIED" if MISSING in states else "VERIFIED"
    return {"task_id": task["id"], "title": task["title"], "role": task["role"], "status": status,
            "conditions": {k: {"state": s, "detail": d} for k, (s, d) in cond.items()}, "criteria": criteria}


async def evaluate(orch, project: dict) -> dict:
    """Gate report for the project's current integration commit."""
    pid = project["id"]
    tasks = [t for t in orch.store.list_tasks(pid, "EXECUTING") if t["role"] in PLANNED_ROLES]
    if not project.get("workspace"):
        return {"commit": None, "status": "UNVERIFIED", "counts": {}, "tasks": []}
    head = (await orch.workspaces.summary(project))["head"]
    runs = [r for r in orch.store.list_test_runs(pid) if r["commit_sha"] == head]
    reviews = [t for t in orch.store.list_tasks(pid, "REVIEWING")
               if t["status"] == "done" and t["contract"]["context"].get("commit") == head]
    review = reviews[-1] if reviews else None
    out = []
    for t in tasks:
        sha = (t.get("evidence") or {}).get("merge_commit")
        merged = bool(sha) and await orch.workspaces.is_merged(project, sha)
        out.append(task_verdict(t, integrated=merged, runs=runs, review=review))
    counts = {s: sum(v["status"] == s for v in out) for s in ("VERIFIED", "UNVERIFIED", "BLOCKED")}
    status = "BLOCKED" if counts["BLOCKED"] else "UNVERIFIED" if counts["UNVERIFIED"] or not out else "VERIFIED"
    return {"commit": head, "status": status, "counts": counts, "tasks": out}
