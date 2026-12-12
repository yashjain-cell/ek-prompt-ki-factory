"""Phase handlers: each makes sure its tasks exist (idempotently, so restarts are safe), runs them
through the orchestrator, and returns the next phase. A phase with no handler blocks the project."""
import json
import os
import re
from pathlib import Path

from ..errors import FactoryError, PhaseBlocked, PhaseFailed
from ..workspace.checks import run_checks, verdict
from ..workspace.discovery import discover
from .contracts import PlanOutput, TaskContract
from . import gate, report, trail
from .gate import PLANNED_ROLES
from .lifecycle import TASK_OPEN

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target",
             ".factoryx", ".idea", ".vscode", ".mypy_cache", ".pytest_cache", ".next"}


def scan_repo(root: str, max_files: int = 400, readme_chars: int = 4000) -> dict:
    """Bounded, read-only snapshot of a repository for analysis prompts."""
    files, truncated = [], False
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for f in sorted(filenames):
            if len(files) >= max_files:
                truncated = True
                break
            files.append(os.path.relpath(os.path.join(dirpath, f), root).replace("\\", "/"))
        if truncated:
            break
    readme = next((Path(root, f) for f in ("README.md", "README.rst", "README.txt", "README")
                   if Path(root, f).is_file()), None)
    return {"files": files, "files_truncated": truncated,
            "readme": readme.read_text(encoding="utf-8", errors="replace")[:readme_chars] if readme else None}


def _results(orch, pid, phase) -> list[dict]:
    return [t["result"] for t in orch.store.list_tasks(pid, phase) if t["status"] == "done"]


async def analyzing(orch, project) -> str:
    pid = project["id"]
    if not orch.store.list_tasks(pid, "ANALYZING"):
        contract = TaskContract(
            role="analyst", objective="Analyze the repository against the requirement.",
            acceptance_criteria=["Every file referenced exists in the repository snapshot"],
            context={"requirement": project["requirement"], "repository": scan_repo(project["repo_path"])})
        orch.create_tasks(pid, "ANALYZING", [{"role": "analyst", "title": "Analyze repository",
                                              "contract": contract.model_dump()}])
    await orch.run_phase_tasks(pid, "ANALYZING")
    return "PLANNING"


async def planning(orch, project) -> str:
    pid = project["id"]
    if not orch.store.list_tasks(pid, "PLANNING"):
        contract = TaskContract(
            role="planner", objective="Produce an ordered implementation plan for the requirement.",
            acceptance_criteria=["Each task is small and has verifiable acceptance criteria"],
            context={"requirement": project["requirement"], "analysis": _results(orch, pid, "ANALYZING")})
        orch.create_tasks(pid, "PLANNING", [{"role": "planner", "title": "Plan implementation",
                                             "contract": contract.model_dump()}])
    await orch.run_phase_tasks(pid, "PLANNING")

    if not orch.store.list_tasks(pid, "EXECUTING"):
        results = _results(orch, pid, "PLANNING")
        if not results:
            raise PhaseFailed("planning finished without a validated plan")
        plan = PlanOutput.model_validate(results[0])
        # tasks touching the same files run one after another: parallel edits only end in merge conflicts
        # ponytail: file-level overlap only; files a task creates without listing them aren't seen
        for i, t in enumerate(plan.tasks):
            t.depends_on = sorted(set(t.depends_on) | {j for j in range(i) if set(plan.tasks[j].files) & set(t.files)})
        orch.create_tasks(pid, "EXECUTING", [
            {"role": t.role, "title": t.title,
             "contract": TaskContract(role=t.role, objective=t.objective,
                                      acceptance_criteria=t.acceptance_criteria,
                                      context={"files": t.files, "requirement": project["requirement"]},
                                      ).model_dump() | {"depends_on": t.depends_on}}
            for t in plan.tasks])
    return "EXECUTING"


async def executing(orch, project) -> str:
    """Coder/tester agents each work in their own worktree; each finished task is merged into the
    project's integration branch (serialized), so dependent tasks start from their dependencies' code."""
    project = await orch.ensure_workspace(project)
    await orch.run_phase_tasks(project["id"], "EXECUTING")
    return "INTEGRATING"


async def integrating(orch, project) -> str:
    """Verify, from git itself, that every completed task's work is on the integration branch."""
    pid = project["id"]
    project = await orch.ensure_workspace(project)
    missing = []
    for t in orch.store.list_tasks(pid, "EXECUTING"):
        if t["status"] != "done" or (t["evidence"] or {}).get("kind") == "no_changes":
            continue
        sha = (t["evidence"] or {}).get("merge_commit")
        if not sha or not await orch.workspaces.is_merged(project, sha):
            missing.append(t["id"])
    if missing:
        raise PhaseFailed("completed tasks are missing from the integration branch", tasks=missing)
    summary = await orch.workspaces.summary(project)
    if summary["commits"] == 0:
        raise PhaseFailed("execution produced no changes on the integration branch")
    orch.bus.publish(orch.store.add_event("workspace.integrated", "orchestrator", summary, pid))
    return "TESTING"


def _brief(r) -> dict:
    return {"kind": r.kind, "cwd": r.cwd, "argv": r.argv, "status": r.status, "reason": r.reason,
            "failed": r.failed, "output_tail": r.output[-1500:]}


async def testing(orch, project) -> str:
    """Run every discovered check on a fresh checkout of the integration tip; record each real execution.
    Re-entrant: a restart or resume simply runs a new round."""
    pid = project["id"]
    if any(t["status"] in TASK_OPEN for t in _repairs(orch, pid)):
        return "EXECUTING"          # a repair was queued but not run yet (crash/restart in between)
    project = await orch.ensure_workspace(project)
    checkout, commit = await orch.workspaces.create_check_worktree(project)
    rnd = orch.store.next_test_round(pid)
    orch.bus.publish(orch.store.add_event("test.round_started", "tester", {"round": rnd, "commit": commit}, pid))

    def checkpoint():
        if orch.stopping or orch.store.get_project(pid)["status"] != "TESTING":
            raise orch.Interrupted()

    try:
        runs = await run_checks(orch.processes, discover(checkout), checkout, Path(project["repo_path"]),
                                timeout=orch.settings.process_timeout, install_policy=orch.settings.install_policy,
                                project_id=pid, checkpoint=checkpoint,
                                on_run=lambda r: orch.bus.publish(orch.store.add_test_run(pid, rnd, commit, r)))
    finally:
        await orch.workspaces.remove_check_worktree(project)

    overall, bad = verdict(runs)
    counts = {s: sum(r.status == s for r in runs) for s in ("PASSED", "FAILED", "BLOCKED", "NOT_RUN")}
    orch.bus.publish(orch.store.add_event("test.round_finished", "tester",
                                          {"round": rnd, "commit": commit, "verdict": overall, **counts}, pid))
    if overall == "BLOCKED":
        raise PhaseBlocked("checks could not run in this environment; fix it and resume to re-run them",
                           round=rnd, commit=commit, checks=[_brief(r) for r in bad])
    if overall == "FAILED":
        return await _repair_or_block(orch, project, rnd, commit, bad, checkout)
    return "REVIEWING"      # PASSED, or nothing verifiable (NOT_RUN / PASSED_WITHOUT_TESTS): recorded, gated later (M05-T08)


# ---------------------------------------------------------------- self-healing
PY_IMPORT = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))", re.M)
PATH_IN_OUTPUT = re.compile(r"[\w.:/\\-]+\.[A-Za-z]{1,5}\b")


def _repairs(orch, pid) -> list[dict]:
    return [t for t in orch.store.list_tasks(pid, "EXECUTING") if t["role"] == "debugger"]


def _signature(r) -> str:
    # ponytail: one signature per failing check command; different tests failing under the same command
    # count as the same failure. Per-test signatures need parsed test ids per runner.
    return f"{r.kind}|{r.cwd}|{' '.join(r.argv)}"


def _failure_files(bad, checkout: Path, integ: Path) -> list[str]:
    """Files named in the failing output that exist in the integration worktree (relative paths)."""
    prefix = str(checkout).replace("\\", "/").lower().rstrip("/") + "/"
    found = []
    for r in bad:
        for m in PATH_IN_OUTPUT.findall(r.output):
            m = m.replace("\\", "/")
            if m.lower().startswith(prefix):
                m = m[len(prefix):]
            for rel in (m, f"{r.cwd}/{m}"):
                rel = os.path.normpath(rel).replace("\\", "/")
                if not rel.startswith("..") and not os.path.isabs(rel) and (integ / rel).is_file():
                    found.append(rel)
                    break
    # the code under test is often only imported by the failing test, never named in the output
    # ponytail: Python imports only; JS/TS import resolution when a JS repo needs it
    for f in [f for f in found if f.endswith(".py")]:
        src = (integ / f).read_text(encoding="utf-8", errors="replace")
        for mod in filter(None, (a or b for a, b in PY_IMPORT.findall(src))):
            path = mod.replace(".", "/")
            hit = next((c for c in (f"{path}.py", f"{path}/__init__.py") if (integ / c).is_file()), None)
            if hit:
                found.append(hit)
    return list(dict.fromkeys(found))


async def _repair_or_block(orch, project, rnd, commit, bad, checkout) -> str:
    """Failing checks -> a debugger repair on their real output; the next TESTING round re-runs every check
    (the failed ones and all regressions)."""
    integ = Path(project["workspace"]["path"])
    return await _queue_repair(
        orch, project, source="tester", round_=rnd, commit=commit, sigs=sorted({_signature(r) for r in bad}),
        failures=[{**_brief(r), "output_tail": r.output[-4000:]} for r in bad],
        files=_failure_files(bad, checkout, integ),
        criteria=[f"`{' '.join(r.argv)}` ({r.kind}) passes" for r in bad] + ["No other check regresses"],
        title=f"Repair {len(bad)} failing check(s) from test round {rnd}",
        problem=f"{len(bad)} check(s) failed on the integrated code", resume="re-run the checks",
        checks=[_brief(r) for r in bad])


async def _queue_repair(orch, project, *, source, round_, commit, sigs, failures, files, criteria, title,
                        problem, resume, **block_details) -> str:
    """Queue one debugger repair task in EXECUTING (the loop back from TESTING or REVIEWING), or block.
    Bounded per failure signature and per project; past a limit the project blocks with the whole repair
    history, each attempt's diagnosis included."""
    pid, s = project["id"], orch.settings
    repairs = _repairs(orch, pid)
    history = [{"task_id": t["id"], "source": t["contract"]["context"]["repair"].get("source", "tester"),
                "round": t["contract"]["context"]["repair"]["round"], "status": t["status"],
                "diagnosis": (t["result"] or {}).get("summary")} for t in repairs]
    per_sig = max(sum(sig in t["contract"]["context"]["repair"]["signatures"] for t in repairs) for sig in sigs)
    if per_sig >= s.max_repairs or len(repairs) >= s.max_project_repairs:
        raise PhaseBlocked(f"{problem} after {len(repairs)} repair attempt(s) (limits: {s.max_repairs} per "
                           f"failure, {s.max_project_repairs} per project); fix it and resume to {resume}",
                           round=round_, commit=commit, repairs=history, **block_details)
    changed = (await orch.workspaces.summary(project))["files_changed"]
    contract = TaskContract(
        role="debugger",
        objective="The integrated code has the problems listed in context.failures. Diagnose the root cause and fix it.",
        acceptance_criteria=[*criteria, "The behaviour still meets the requirement"],
        context={"requirement": project["requirement"], "files": list(dict.fromkeys(files + changed))[:12],
                 "failures": failures, "previous_repairs": history,
                 "repair": {"source": source, "round": round_, "commit": commit, "signatures": sigs}})
    orch.create_tasks(pid, "EXECUTING", [{"role": "debugger", "contract": contract.model_dump(), "title": title}],
                      actor=source)
    return "EXECUTING"


# ---------------------------------------------------------------- independent review
BLOCKING_SEVERITIES = ("critical", "major")


async def reviewing(orch, project) -> str:
    """An independent reviewer judges the whole integrated diff against the requirement and the acceptance
    criteria, without the developers' own claims. Critical/major findings become a repair (REVIEWING ->
    EXECUTING, then INTEGRATING and TESTING again, then a fresh review); a clean review -> DELIVERING."""
    pid = project["id"]
    if any(t["status"] in TASK_OPEN for t in _repairs(orch, pid)):
        return "EXECUTING"          # a repair was queued but not run yet (crash/restart in between)
    project = await orch.ensure_workspace(project)
    head = (await orch.workspaces.summary(project))["head"]
    reviews = orch.store.list_tasks(pid, "REVIEWING")
    if not reviews or reviews[-1]["contract"]["context"]["commit"] != head or reviews[-1]["status"] == "cancelled":
        diff, truncated = await orch.workspaces.diff(project)
        planned = [t for t in orch.store.list_tasks(pid, "EXECUTING") if t["role"] in PLANNED_ROLES]
        criteria = [{"id": f"C{i}", "task_id": t["id"], "task": t["title"], "text": c}
                    for i, (t, c) in enumerate(((t, c) for t in planned for c in t["contract"]["acceptance_criteria"]), 1)]
        rnd = len(reviews) + 1
        contract = TaskContract(
            role="reviewer", objective="Review the integrated change against the requirement and acceptance criteria.",
            acceptance_criteria=["Every finding points to code in the diff"],
            context={"requirement": project["requirement"], "acceptance_criteria": criteria,
                     "analysis": _results(orch, pid, "ANALYZING"), "diff": diff, "diff_truncated": truncated,
                     # objective evidence for out-of-scope edits: the failing check and its real output, never
                     # the debugger's own account
                     "check_repairs": [f for t in _repairs(orch, pid) if t["status"] == "done"
                                       and t["contract"]["context"]["repair"].get("source", "tester") == "tester"
                                       for f in t["contract"]["context"]["failures"]],
                     "checks_on_this_commit": [
                         {k: r[k] for k in ("kind", "argv", "status", "passed", "failed")}
                         for r in orch.store.list_test_runs(pid) if r["commit_sha"] == head],
                     "commit": head, "round": rnd})
        orch.create_tasks(pid, "REVIEWING", [{"role": "reviewer", "title": f"Code review round {rnd}",
                                              "contract": contract.model_dump()}])
    await orch.run_phase_tasks(pid, "REVIEWING")

    review = orch.store.list_tasks(pid, "REVIEWING")[-1]
    rnd, findings = review["contract"]["context"]["round"], review["result"]["findings"]
    bad = [f for f in findings if f["severity"] in BLOCKING_SEVERITIES]
    # a criterion the reviewer says is not met is a defect even if it wasn't also filed as a finding
    by_id = {c["id"]: c for c in review["contract"]["context"]["acceptance_criteria"]}
    bad += [{"severity": "major", "file": None, "line": None, "requirement": by_id[v["id"]]["text"],
             "message": f"Acceptance criterion not met: {by_id[v['id']]['text']}" + (f" ({v['evidence']})" if v.get("evidence") else "")}
            for v in review["result"].get("criteria", []) if not v["met"] and v["id"] in by_id
            and not any(f.get("requirement") == by_id[v["id"]]["text"] for f in bad)]
    counts = {sev: sum(f["severity"] == sev for f in findings) for sev in ("critical", "major", "minor")}
    orch.bus.publish(orch.store.add_event("review.finished", "reviewer",
                                          {"round": rnd, "commit": head, "task_id": review["id"], **counts,
                                           "criteria_not_met": sum(not v["met"] for v in review["result"].get("criteria", []))}, pid))
    if not bad:
        report = await gate.evaluate(orch, orch.store.get_project(pid))
        orch.bus.publish(orch.store.add_event("quality.gate", "reviewer", {
            "commit": report["commit"], "status": report["status"], **report["counts"],
            "tasks": [{"task_id": t["task_id"], "status": t["status"]} for t in report["tasks"]]}, pid))
        if report["status"] == "BLOCKED":
            raise PhaseBlocked("the quality gate found contrary evidence for a task; see the quality report",
                               gate=report)
        return "DELIVERING"         # UNVERIFIED tasks go on, labelled as such; minor findings stay on record
    integ = Path(project["workspace"]["path"])
    files = [f["file"].replace("\\", "/") for f in bad if f.get("file") and (integ / f["file"]).is_file()]
    return await _queue_repair(
        orch, project, source="reviewer", round_=rnd, commit=head,
        # ponytail: one signature for all review findings; LLM findings are reworded every round, so only a
        # count of review-driven repairs can stop a loop
        sigs=["review"], failures=bad, files=files,
        criteria=[f"Resolved: {f['message']}" for f in bad],
        title=f"Fix {len(bad)} review finding(s) from review round {rnd}",
        problem=f"{len(bad)} critical/major review finding(s) remain", resume="review again", findings=bad)


# ---------------------------------------------------------------- delivery
async def delivering(orch, project) -> str:
    """The deliverable: the verified integration branch (left in place), a patch of base..tip, and the final
    report (JSON + Markdown), all under FACTORYX_HOME/deliveries/<project>. The user's own branches are never
    touched here; merging into one needs a separate human approval (Orchestrator.merge_delivery)."""
    pid = project["id"]
    project = await orch.ensure_workspace(project)
    out = orch.settings.home / "deliveries" / pid
    out.mkdir(parents=True, exist_ok=True)
    files = {"patch": out / "changes.patch", "report_json": out / "report.json", "report_md": out / "report.md"}
    await orch.workspaces.write_patch(project, files["patch"])
    rep = await report.build(orch, project)
    rep["deliverable"].update({k: str(v) for k, v in files.items()})
    files["report_json"].write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
    files["report_md"].write_text(report.markdown(rep), encoding="utf-8")
    orch.bus.publish(orch.store.add_event("delivery.ready", "delivery", {
        "branch": rep["deliverable"]["branch"], "head": rep["deliverable"]["head"],
        "quality_gate": rep["quality_gate"]["status"], "open_gaps": len(rep["open_gaps"]),
        **{k: str(v) for k, v in files.items()}}, pid))
    if orch.settings.auto_deliver:      # hands-off rule: the factory itself merges and pushes; COMPLETED (and
        target = orch.settings.deliver_branch    # the Floor `done`) only follows a successful push
        try:
            trail_commit = await trail.write(orch, project, rep)
            orch.bus.publish(orch.store.add_event("delivery.trail", "delivery", {"commit": trail_commit}, pid))
            merged = await orch.workspaces.merge_into(project, target)
            pushed = await orch.workspaces.push(project, target)
        except FactoryError as e:
            raise PhaseBlocked(f"automatic delivery to '{target}' failed: {e.message}", cause=e.code, **e.details)
        orch.bus.publish(orch.store.add_event("delivery.pushed", "delivery", {**merged, **pushed}, pid))
    return "COMPLETED"


PHASE_HANDLERS = {"ANALYZING": analyzing, "PLANNING": planning,
                  "EXECUTING": executing, "INTEGRATING": integrating, "TESTING": testing,
                  "REVIEWING": reviewing, "DELIVERING": delivering}
