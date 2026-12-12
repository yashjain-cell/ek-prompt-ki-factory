"""The hand-in trail written into the delivered repository (buildathon BX-06/07/08/13):
factory-logs/ (agent prompts and answers, events, model calls, checks, Floor messages, the run report),
FACTORY.md (how the factory works, how it tested itself, its decisions, where it got stuck) and a README
section for the delivered change. Every statement is read from stored data."""
import json
import shutil
from pathlib import Path

from . import report

HOW_IT_WORKS = """FactoryX is a multi-agent pipeline driven by one orchestrator that persists every state change:

1. **analyze**: an analyst agent reads the repository against the problem statement (stack, relevant files,
   risks, open questions).
2. **plan**: a planner splits the work into small tasks, each with verifiable acceptance criteria.
3. **execute**: coder and tester agents work on each task in their own git worktree; changes are committed
   and merged into an integration branch only after path and safety checks.
4. **integrate**: every task's merge is verified on the integration branch.
5. **test**: the repository's own install, type-check, test and build commands run on the integrated code.
   A failing check starts self-healing: a debugger agent gets the real output and its fix is re-tested.
6. **review**: an independent reviewer agent (not the one that wrote the code) judges the full diff against
   every acceptance criterion; major findings are sent back for repair.
7. **deliver**: a quality gate labels every task VERIFIED / UNVERIFIED / BLOCKED from evidence; the result
   is merged into `main` and pushed by the factory under its own git name.

Models: free / open-weight only, through an OpenAI-compatible endpoint, with fallback, rate limiting and
circuit breakers. Status is reported live to the event screen every minute."""


def _decisions(orch, pid) -> list[str]:
    out = []
    for t in orch.store.list_tasks(pid):
        res = t["result"] or {}
        if t["role"] == "analyst":
            out += [f"Open question, decided by proceeding with the most literal reading of the problem statement: {q}"
                    for q in res.get("open_questions", [])]
            out += [f"Risk noted: {r}" for r in res.get("risks", [])]
        if t["role"] == "planner":
            out += [f"Planned task: {x.get('title')}: {x.get('objective', '')}" for x in res.get("tasks", [])]
    return out


def factory_md(orch, project, rep: dict) -> str:
    g = rep["quality_gate"]
    out = [f"# FACTORY.md: {project['name']}", "", "## How the factory works", "", HOW_IT_WORKS, "",
           "## How it tested its own work", ""]
    for rnd in rep["tests"]:
        out.append(f"- Check round {rnd['round']} on `{(rnd['commit'] or '')[:10]}`: " + "; ".join(
            f"{c['kind']} {c['status']}" + (f" ({c['passed']} passed, {c['failed']} failed)" if c["passed"] is not None else "")
            for c in rnd["checks"]))
    out += [f"- Independent review round {v['round']} ({v['model']}): {len(v['findings'])} finding(s)"
            for v in rep["reviews"]]
    out += [f"- Quality gate: **{g['status']}** ({', '.join(f'{v} {k}' for k, v in g['counts'].items())})", "",
            "## Decisions it made, and why", ""]
    out += [f"- {d}" for d in _decisions(orch, project["id"])] or ["- none recorded"]
    out += [f"- Repair after failing {x['source']} (round {x['round']}): {x['diagnosis']}" for x in rep["repairs"]]
    out += ["", "## Where it got stuck, and what the humans did", ""]
    stuck = [e for e in orch.store.list_events(project["id"], 0, 1_000_000)
             if e["type"] == "project.transition" and e["data"]["to"] in ("BLOCKED", "FAILED", "PAUSED")]
    out += [f"- {e['data']['from']} -> {e['data']['to']}: {e['data'].get('reason')}" for e in stuck] or ["- never blocked"]
    out += [f"- Human ({e['actor'][6:]}): {e['type']} {e['data'].get('to') or ''} {e['data'].get('reason') or ''}".rstrip()
            for e in rep["human_interventions"]] or ["- no human interventions"]
    out += [f"- Open gap: {x}" for x in rep["open_gaps"]]
    m = rep["models"]
    out += ["", "## Cost", "", f"{m['calls']} model calls; {m['total_tokens']['actual']} tokens reported by the provider, "
            f"{m['total_tokens']['estimated']} estimated. Models: {', '.join(m['per_model']) or 'none'}. "
            "Full logs and every prompt are in `factory-logs/`.", ""]
    return "\n".join(out)


def readme_section(project, rep: dict) -> str:
    tasks = [t for t in rep["quality_gate"]["tasks"]]
    return "\n".join(["", "", f"## {project['name']}", "", project["requirement"].strip()[:1500], "",
                      "Delivered by the factory (details in `FACTORY.md`):", ""]
                     + [f"- {t['title']} ({t['status']})" for t in tasks] + [""])


async def write(orch, project, rep: dict) -> str | None:
    """Write the trail into the integration worktree and commit it. Returns the commit sha (None = no change)."""
    pid, home = project["id"], orch.settings.home
    wt = Path(project["workspace"]["path"])
    logs = wt / "factory-logs"
    logs.mkdir(exist_ok=True)
    st = orch.store
    dump = lambda name, data: (logs / name).write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    (logs / "events.jsonl").write_text("".join(json.dumps(e, default=str) + "\n" for e in st.list_events(pid, 0, 1_000_000)),
                                       encoding="utf-8")
    dump("model-calls.json", st.list_model_calls(pid, 1_000_000))
    dump("test-runs.json", st.list_test_runs(pid))
    dump("tasks.json", [{k: t[k] for k in ("id", "phase", "role", "title", "status", "attempts", "model_id",
                                           "contract", "result", "evidence", "error")} for t in st.list_tasks(pid)])
    (logs / "report.md").write_text(report.markdown(rep), encoding="utf-8")
    for src, name in ((home / "prompts" / f"{pid}.jsonl", "prompts.jsonl"), (home / "logs" / "floor.jsonl", "floor.jsonl")):
        if src.is_file():
            shutil.copyfile(src, logs / name)
    (wt / "FACTORY.md").write_text(factory_md(orch, project, rep), encoding="utf-8")
    readme = wt / "README.md"
    section = readme_section(project, rep)
    old = readme.read_text(encoding="utf-8") if readme.is_file() else ""
    if section.strip() not in old:
        readme.write_text(old.rstrip() + section, encoding="utf-8")
    return await orch.workspaces.commit(wt, "Add factory trail: FACTORY.md, factory-logs/, README\n\n"
                                            f"factoryx-trail: {pid}")
