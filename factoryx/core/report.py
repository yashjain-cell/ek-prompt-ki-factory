"""Final run report (M08-T02). Every figure is a direct read of stored data (tasks, events, model_calls,
test_runs, git); nothing is estimated here, and what FactoryX does not track yet is said explicitly."""
import time
from collections import defaultdict

from . import gate
from .lifecycle import PIPELINE

NOT_TRACKED = "not tracked yet"


def _timings(project: dict, events: list[dict]) -> dict:
    moves = [e for e in events if e["type"] == "project.transition"]
    phases, prev = [], None
    for e in moves:
        if prev and prev["data"]["to"] in PIPELINE:
            phases.append({"phase": prev["data"]["to"], "started_at": prev["ts"], "seconds": round(e["ts"] - prev["ts"], 1)})
        prev = e
    total = defaultdict(float)
    for p in phases:
        total[p["phase"]] += p["seconds"]
    end = moves[-1]["ts"] if moves else time.time()
    return {"created_at": project["created_at"], "last_transition_at": end,
            "wall_seconds": round(end - project["created_at"], 1),
            "seconds_per_phase": {k: round(v, 1) for k, v in total.items()}, "phase_visits": phases}


def _models(calls: list[dict]) -> dict:
    per = defaultdict(lambda: {"calls": 0, "ok_calls": 0, "roles": set(), "mock": False,
                               "prompt_tokens": {"actual": 0, "estimated": 0},
                               "completion_tokens": {"actual": 0, "estimated": 0}})
    for c in calls:
        m = per[f"{c['provider']}:{c['model_id']}"]
        kind = "estimated" if c["tokens_estimated"] else "actual"
        m["calls"] += 1
        m["ok_calls"] += bool(c["ok"])
        m["roles"].add(c["role"])
        m["mock"] = m["mock"] or bool(c["mock"])
        m["prompt_tokens"][kind] += c["prompt_tokens"] or 0
        m["completion_tokens"][kind] += c["completion_tokens"] or 0
    models = {k: {**v, "roles": sorted(r for r in v["roles"] if r)} for k, v in per.items()}
    tot = {kind: sum(v["prompt_tokens"][kind] + v["completion_tokens"][kind] for v in models.values())
           for kind in ("actual", "estimated")}
    return {"per_model": models, "total_tokens": tot, "calls": len(calls)}


def _tests(runs: list[dict]) -> list[dict]:
    rounds = defaultdict(list)
    for r in runs:
        rounds[r["round"]].append(r)
    return [{"round": n, "commit": rs[0]["commit_sha"],
             "checks": [{"kind": r["kind"], "command": " ".join(r["argv"]), "status": r["status"],
                         "passed": r["passed"], "failed": r["failed"], "skipped": r["skipped"]} for r in rs]}
            for n, rs in sorted(rounds.items())]


async def build(orch, project: dict) -> dict:
    pid, st = project["id"], orch.store
    tasks = st.list_tasks(pid)
    events = st.list_events(pid, 0, 1_000_000)
    ws = project.get("workspace")
    report_gate = await gate.evaluate(orch, project)
    reviews = [t for t in tasks if t["role"] == "reviewer"]
    latest_review = next((t for t in reversed(reviews) if t["status"] == "done"), None)
    runs = st.list_test_runs(pid)
    latest_round = _tests(runs)[-1] if runs else None
    gaps = [f"task '{t['title']}' is {t['status']}: " + "; ".join(
                f"{k} {c['state']} ({c['detail']})" for k, c in t["conditions"].items() if c["state"] != "pass")
            for t in report_gate["tasks"] if t["status"] != "VERIFIED"]
    gaps += [f"{c['kind']} check `{c['command']}` ended {c['status']}"
             for c in (latest_round or {"checks": []})["checks"] if c["status"] in ("NOT_RUN", "BLOCKED")]
    gaps += [f"minor review finding: {f['message']}" for f in (latest_review or {"result": {}})["result"].get("findings", [])
             if f["severity"] == "minor"]
    return {
        "project": {k: project[k] for k in ("id", "name", "status", "repo_path", "confidential")},
        "requirement": project["requirement"],
        "specification_versions": NOT_TRACKED + " (M03-T06); the requirement above is the only specification",
        "change_requests": NOT_TRACKED + " (M06)",
        "deliverable": {"branch": ws and ws["branch"], "base_commit": ws and ws["base_commit"],
                        "head": report_gate["commit"], "commits": await orch.workspaces.commits(project) if ws else []},
        "quality_gate": report_gate,
        "tasks": [{"id": t["id"], "phase": t["phase"], "role": t["role"], "title": t["title"], "status": t["status"],
                   "attempts": t["attempts"], "model": t["model_id"],
                   "evidence": {k: (t["evidence"] or {}).get(k) for k in ("kind", "commit", "merge_commit", "files")}
                   if t["evidence"] else None} for t in tasks],
        "models": _models(st.list_model_calls(pid, 1_000_000)),
        "tests": _tests(runs),
        "reviews": [{"round": t["contract"]["context"]["round"], "commit": t["contract"]["context"]["commit"],
                     "status": t["status"], "model": t["model_id"],
                     "findings": (t["result"] or {}).get("findings", [])} for t in reviews],
        "repairs": [{"source": t["contract"]["context"]["repair"].get("source", "tester"),
                     "round": t["contract"]["context"]["repair"]["round"], "status": t["status"],
                     "diagnosis": (t["result"] or {}).get("summary")} for t in tasks if t["role"] == "debugger"],
        "human_interventions": [{"at": e["ts"], "actor": e["actor"], "type": e["type"], "data": e["data"]}
                                for e in events if e["actor"].startswith("human:")],
        "timings": _timings(project, events),
        "open_gaps": gaps,
        "generated_at": time.time(),
    }


def markdown(r: dict) -> str:
    g, m = r["quality_gate"], r["models"]
    out = [f"# FactoryX report: {r['project']['name']}", "",
           f"**Status when written:** {r['project']['status']} · **Quality gate:** {g['status']} "
           f"({', '.join(f'{v} {k}' for k, v in g['counts'].items())}) · **Wall time:** {r['timings']['wall_seconds']} s", "",
           "## Requirement", "", r["requirement"], "",
           "## Deliverable", "",
           f"- Branch `{r['deliverable']['branch']}`, head `{(r['deliverable']['head'] or '')[:12]}`, "
           f"base `{(r['deliverable']['base_commit'] or '')[:12]}`, {len(r['deliverable']['commits'])} commits",
           *[f"- {k}: `{v}`" for k, v in r["deliverable"].items() if k in ("patch", "report_json", "report_md")], "",
           "## Tasks and quality gate", "", "| Task | Role | Verdict | Conditions |", "|---|---|---|---|"]
    out += [f"| {t['title']} | {t['role']} | {t['status']} | "
            + ", ".join(f"{k}: {c['state']}" for k, c in t["conditions"].items()) + " |" for t in g["tasks"]]
    for t in g["tasks"]:
        out += ["", f"**{t['title']}** acceptance criteria:"]
        out += [f"- {'met' if c['met'] else 'NOT met' if c['met'] is False else 'no verdict'}: {c['text']}"
                + (f" (evidence: {c['evidence']})" if c["evidence"] else "") for c in t["criteria"]]
    out += ["", "## Checks", ""]
    for rnd in r["tests"]:
        out.append(f"- Round {rnd['round']} on `{(rnd['commit'] or '')[:10]}`: " + "; ".join(
            f"{c['kind']} {c['status']}" + (f" ({c['passed']} passed, {c['failed']} failed)" if c["passed"] is not None else "")
            for c in rnd["checks"]))
    out += ["", "## Reviews and repairs", ""]
    out += [f"- Review round {v['round']} ({v['model']}): {len(v['findings'])} finding(s)"
            + "".join(f"\n  - {f['severity']}: {f['message']}" for f in v["findings"]) for v in r["reviews"]]
    out += [f"- Repair after {x['source']} round {x['round']} ({x['status']}): {x['diagnosis']}" for x in r["repairs"]]
    out += ["", "## Models and tokens", "", "| Model | Calls (ok) | Roles | Prompt tokens | Completion tokens |", "|---|---|---|---|---|"]
    out += [f"| {k}{' (mock)' if v['mock'] else ''} | {v['calls']} ({v['ok_calls']}) | {', '.join(v['roles'])} | "
            f"{v['prompt_tokens']['actual']} actual, {v['prompt_tokens']['estimated']} est. | "
            f"{v['completion_tokens']['actual']} actual, {v['completion_tokens']['estimated']} est. |"
            for k, v in m["per_model"].items()]
    out += ["", f"Total tokens: {m['total_tokens']['actual']} actual, {m['total_tokens']['estimated']} estimated, "
            f"{m['calls']} calls.", "", "## Timings", ""]
    out += [f"- {k}: {v} s" for k, v in r["timings"]["seconds_per_phase"].items()]
    out += ["", "## Human interventions", ""]
    out += [f"- {e['actor']}: {e['type']} {e['data'].get('to') or ''} {e['data'].get('reason') or ''}".rstrip()
            for e in r["human_interventions"]] or ["- none"]
    out += ["", "## Open gaps", ""] + ([f"- {x}" for x in r["open_gaps"]] or ["- none"])
    out += ["", f"Specification versions: {r['specification_versions']}. Change requests: {r['change_requests']}.", ""]
    return "\n".join(out)
