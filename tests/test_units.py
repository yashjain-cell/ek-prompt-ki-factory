import asyncio
import json
import sqlite3

import pytest
from conftest import PLAN, make_settings

from factoryx.agents.runner import parse_output
from factoryx.core.contracts import AnalysisOutput, PlanOutput
from factoryx.core.lifecycle import check_project
from factoryx.core.orchestrator import _lock_file
from factoryx.errors import FactoryError, InstanceLocked, InvalidAgentOutput, InvalidTransition, PolicyViolation
from factoryx.providers.registry import ModelSpec, Provider, Registry
from factoryx.storage.store import Store


# ---------------------------------------------------------------- registry policy (details in test_router.py)
def test_registry_policy_basics(env):
    reg = Registry([Provider(name="p", base_url_env="FX_URL", api_key_env="FX_KEY")],
                   [ModelSpec(id="anthropic/claude-3.5-sonnet", provider="p", free=True),
                    ModelSpec(id="qwen-coder", provider="p", free=True)],
                   competition_mode=True, allow_paid=False)
    with pytest.raises(PolicyViolation, match="banned_family"):
        reg.check("p:anthropic/claude-3.5-sonnet")
    assert reg.check("p:qwen-coder").basis == "operator_attested"
    with pytest.raises(ValueError):
        make_settings(env, competition_mode=True, allow_paid=True)


# ---------------------------------------------------------------- lifecycle
def test_project_lifecycle_rules():
    check_project("IDLE", "ANALYZING", None)
    check_project("TESTING", "EXECUTING", None)            # fix loop
    check_project("PAUSED", "PLANNING", "PLANNING")        # resume to where it was
    for cur, new, resume in [("IDLE", "PLANNING", None), ("ANALYZING", "EXECUTING", None),
                             ("PAUSED", "EXECUTING", "PLANNING"), ("COMPLETED", "ANALYZING", None),
                             ("CANCELLED", "ANALYZING", None), ("FAILED", "ANALYZING", None)]:
        with pytest.raises(InvalidTransition):
            check_project(cur, new, resume)


def test_store_transitions_write_events_atomically():
    s = Store(":memory:")
    p, _ = s.create_project("p", ".", "req", False, "human:t")
    s.transition_project(p["id"], "ANALYZING", actor="t")
    p, _ = s.transition_project(p["id"], "PAUSED", actor="t", reason="lunch")
    assert p["resume_phase"] == "ANALYZING"
    p, _ = s.transition_project(p["id"], "BLOCKED", actor="t")
    assert p["resume_phase"] == "ANALYZING"                # hold-to-hold keeps original phase
    with pytest.raises(InvalidTransition):
        s.transition_project(p["id"], "PLANNING", actor="t")
    types = [(e["type"], e["data"].get("to")) for e in s.list_events(p["id"])]
    assert types == [("project.created", None), ("project.transition", "ANALYZING"),
                     ("project.transition", "PAUSED"), ("project.transition", "BLOCKED")]

    (t,), _ = s.create_tasks(p["id"], "ANALYZING", [{"role": "analyst", "title": "a", "contract": {}}], "o")
    assert s.claim_task(t["id"], "o") is not None
    assert s.claim_task(t["id"], "o") is None              # duplicate claim refused
    with pytest.raises(InvalidTransition, match="evidence"):
        s.transition_task(t["id"], "done", actor="o")
    s.transition_task(t["id"], "failed", actor="o")
    s.transition_task(t["id"], "pending", actor="o", max_retries=2)
    s.claim_task(t["id"], "o")
    s.transition_task(t["id"], "failed", actor="o")
    with pytest.raises(InvalidTransition, match="budget"):
        s.transition_task(t["id"], "pending", actor="o", max_retries=2)
    n_events = len(s.list_events(p["id"]))
    assert n_events == 4 + 1 + 1 + 4                         # every transition left an event


def test_bulk_tasks_resolve_dependencies():
    s = Store(":memory:")
    p, _ = s.create_project("p", ".", "r", False, "h")
    tasks, evs = s.create_tasks(p["id"], "EXECUTING", [
        {"role": "coder", "title": "a", "contract": {}},
        {"role": "tester", "title": "b", "contract": {"depends_on": [0]}}], "o")
    assert tasks[1]["contract"]["depends_on"] == [tasks[0]["id"]] and len(evs) == 2


def test_schema_version_guard(tmp_path):
    db = tmp_path / "old.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE projects (id TEXT)")
    c.commit()
    c.close()
    with pytest.raises(FactoryError, match="schema"):
        Store(db)


def test_instance_lock(tmp_path):
    f = _lock_file(tmp_path / "x.lock")
    with pytest.raises(InstanceLocked):
        _lock_file(tmp_path / "x.lock")
    f.close()
    _lock_file(tmp_path / "x.lock").close()


# ---------------------------------------------------------------- contracts & parsing
def test_parse_output_and_plan_validation():
    out = parse_output('```json\n{"summary": "ok"}\n```', AnalysisOutput)
    assert out.summary == "ok"
    with pytest.raises(InvalidAgentOutput):
        parse_output("I think the repo is fine", AnalysisOutput)
    with pytest.raises(InvalidAgentOutput):
        parse_output('{"summary": ""}', AnalysisOutput)
    assert len(PlanOutput.model_validate(PLAN).tasks) == 2
    cyclic = json.loads(json.dumps(PLAN))
    cyclic["tasks"][0]["depends_on"] = [1]
    with pytest.raises(InvalidAgentOutput, match="schema"):
        parse_output(json.dumps(cyclic), PlanOutput)
