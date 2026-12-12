"""Runs one agent on one task contract through a real provider and validates its output."""
import json
import logging
import re
import time
from pathlib import Path

from pydantic import BaseModel, ValidationError

from ..core.contracts import TaskContract
from ..errors import InvalidAgentOutput
from ..providers.context import dedupe, fit_context, relevant_files
from ..providers.router import Completion, ModelRouter, RouteRequest, classify_complexity
from ..workspace.git import Workspaces
from .roles import AgentRole

log = logging.getLogger("factoryx.agents")


# Context that may be shortened to fit a model. File contents an agent may rewrite are never here.
COMPRESSIBLE = ("repository", "analysis", "repository_files", "diff")


def build_messages(role: AgentRole, contract: TaskContract, budget_tokens: int | None = None) -> list[dict]:
    """System prompt first and identical per role (a stable prefix lets providers with automatic
    prompt caching reuse it); then the contract as compact, de-duplicated JSON fitted to the budget."""
    schema = json.dumps(role.output_model.model_json_schema(), separators=(",", ":"))
    system = (f"ROLE: {role.name}\n{role.instructions}\n\n"
              f"Respond with ONE JSON object only, no prose, matching this JSON schema:\n{schema}")
    data = dedupe(contract.model_dump())
    if budget_tokens:
        data["context"], notes = fit_context(data["context"], budget_tokens - len(system) // 4 - 200, COMPRESSIBLE)
        if notes:
            data["context"]["_context_notes"] = notes
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps(data, separators=(",", ":"))}]


def parse_output(text: str, model: type[BaseModel]) -> BaseModel:
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = s.find("{"), s.rfind("}")
    if start < 0 or end < start:
        raise InvalidAgentOutput("agent did not return a JSON object", sample=text[:300])
    try:
        return model.model_validate_json(s[start:end + 1])
    except ValidationError as e:
        raise InvalidAgentOutput("agent output failed schema validation",
                                 errors=e.errors(include_url=False, include_context=False)[:10],
                                 sample=text[:300])


def _log_prompt(router, project_id, task_id, role, comp, messages) -> None:
    """Every prompt and answer, for the factory-logs/ trail. Never breaks the run."""
    try:
        if not project_id or router.store.path == ":memory:":
            return
        d = Path(router.store.path).parent / "prompts"
        d.mkdir(parents=True, exist_ok=True)
        with (d / f"{project_id}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.time(), "task_id": task_id, "role": role, "model": comp.model_id,
                                "provider": comp.provider, "messages": messages, "response": comp.text}) + "\n")
    except Exception:
        log.exception("prompt log write failed")


async def run_agent(role: AgentRole, contract: TaskContract, router: ModelRouter, *, local_only: bool,
                    task_id: str, project_id: str | None = None, checkpoint: dict | None = None
                    ) -> tuple[BaseModel, Completion]:
    """The one path from any agent to a model: route, call (with fallback), validate, report validity."""
    budget = router.prompt_budget(role.capability, role.min_tier, local_only)
    req = RouteRequest(messages=build_messages(role, contract, budget), role=role.name,
                       capability=role.capability, min_tier=role.min_tier,
                       complexity=classify_complexity(role.name, contract.model_dump()),
                       local_only=local_only, task_id=task_id, project_id=project_id, checkpoint=checkpoint)
    completion = await router.complete(req)
    _log_prompt(router, project_id, task_id, role.name, completion, req.messages)
    try:
        output = parse_output(completion.text, role.output_model)
    except InvalidAgentOutput:
        router.record_output(completion.call_id, False)
        raise
    router.record_output(completion.call_id, True)
    return output, completion


def _evidence(role: AgentRole, comp: Completion, kind: str, **extra) -> dict:
    return {"kind": kind, "schema": role.output_model.__name__, "model": comp.model_id,
            "provider": comp.provider, "model_call_id": comp.call_id, "config_version": comp.config_version,
            "eligibility": comp.eligibility, "complexity": comp.complexity, "mock": comp.mock,
            "fallback_chain": comp.fallback_chain, "prompt_tokens": comp.prompt_tokens,
            "completion_tokens": comp.completion_tokens, "cached_tokens": comp.cached_tokens,
            "tokens": "ESTIMATED" if comp.estimated else "ACTUAL", "tokens_estimated": comp.estimated, **extra}


TaskOutcome = tuple[dict | None, dict, str | None]     # (result, evidence, model_id)


async def run_plain_task(router: ModelRouter, project: dict, task: dict, role: AgentRole) -> TaskOutcome:
    output, comp = await run_agent(role, TaskContract(**task["contract"]), router,
                                   local_only=project["confidential"], task_id=task["id"], project_id=project["id"])
    return output.model_dump(), _evidence(role, comp, "schema_validated_output"), comp.model_id


async def run_code_task(router: ModelRouter, ws: Workspaces, project: dict, task: dict,
                        role: AgentRole) -> TaskOutcome:
    """Fresh worktree from the integration tip -> agent -> safe apply -> commit -> serialized merge."""
    tid = task["id"]
    if (merge := await ws.find_merge(project, tid)):
        # crashed after merging but before recording: the work already landed, don't redo it
        return None, {"kind": "recovered_merge", "merge_commit": merge}, None
    wt = await ws.create_task_worktree(project, tid)
    try:
        contract = TaskContract(**task["contract"])
        repo_files = await ws.list_files(wt)
        listed = contract.context.get("files", [])
        # relevant-file retrieval: add the files most related to the task that the plan did not list
        extra = relevant_files(" ".join([contract.objective, *contract.acceptance_criteria]), repo_files,
                               lambda p: ws.read_files(wt, [p]).get(p, {}).get("content"), k=3, exclude=listed)
        shown = ws.read_files(wt, [*listed, *extra])
        contract.context = {**contract.context, "files_content": shown, "repository_files": repo_files}
        output, comp = await run_agent(role, contract, router, local_only=project["confidential"],
                                       task_id=tid, project_id=project["id"])
        changed = ws.apply_changes(wt, output.changes, shown)
        commit = await ws.commit(wt, f"{task['title']}\n\n{output.summary}\n\nfactoryx-task: {tid}\n"
                                     f"factoryx-model: {comp.model_id}")
        if commit is None:
            if role.name == "debugger":         # a repair that changes nothing cannot fix anything
                raise InvalidAgentOutput("agent changes produced no diff")
            # the work is already on the integration tip (an earlier task did it): nothing to merge.
            # Honest evidence, not a claim of new work; TESTING and review still judge the result.
            return output.model_dump(), _evidence(role, comp, "no_changes", files=changed), comp.model_id
        merge = await ws.merge(project, tid, task["title"])
        return output.model_dump(), _evidence(role, comp, "merged_commit", commit=commit,
                                              merge_commit=merge, files=changed), comp.model_id
    finally:
        try:
            await ws.remove_task_worktree(project, tid)
        except Exception:
            log.exception("cleanup of worktree for task %s failed (will be retried on next run)", tid)
