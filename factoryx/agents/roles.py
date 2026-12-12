"""Agent registry: the roles the orchestrator can dispatch, and what each must return."""
from dataclasses import dataclass

from pydantic import BaseModel

from ..core.contracts import AnalysisOutput, CodeOutput, PlanOutput, ReviewOutput


@dataclass(frozen=True)
class AgentRole:
    name: str
    capability: str                 # matched against ModelSpec.capabilities
    min_tier: int
    instructions: str
    output_model: type[BaseModel]
    workspace: bool = False         # True: runs in its own git worktree and its changes get merged

    def describe(self) -> dict:
        return {"name": self.name, "capability": self.capability, "min_tier": self.min_tier,
                "workspace": self.workspace, "output_schema": self.output_model.model_json_schema()}


_CHANGE_RULES = (
    "Return complete file contents for every file you write (no diffs, no placeholders, no '...'). "
    "You may only modify or delete files listed in context.files_content with truncated=false; "
    "you may create new files. Paths are repository-relative with forward slashes. "
    "Keep changes minimal and focused on the objective and acceptance criteria.")

ROLES: dict[str, AgentRole] = {r.name: r for r in [
    AgentRole(
        "analyst", "analyze", 2,
        "You analyze an existing software repository against a requirement. Identify the tech stack, "
        "the files relevant to the requirement, risks and open questions. Base every claim on the "
        "repository snapshot provided; do not invent files.",
        AnalysisOutput),
    AgentRole(
        "planner", "plan", 3,
        "You turn a requirement and a repository analysis into an ordered list of small, independently "
        "verifiable engineering tasks for coder and tester agents. Each task needs concrete acceptance "
        "criteria and must list in 'files' every existing file it needs to read or modify. "
        "depends_on may only reference earlier task indices. Every task must change files: no analysis-only, "
        "review-only or 'run the tests' tasks (FactoryX runs every test, build and lint check itself after "
        "integration). Prefer few, cohesive tasks.",
        PlanOutput),
    AgentRole(
        "coder", "code", 2,
        "You are a software engineer implementing one task in an existing repository. " + _CHANGE_RULES,
        CodeOutput, workspace=True),
    AgentRole(
        "tester", "test", 2,
        "You write automated tests for one task in an existing repository, using the project's existing "
        "test framework and conventions. " + _CHANGE_RULES,
        CodeOutput, workspace=True),
    AgentRole(
        "debugger", "code", 2,
        "You are a debugging engineer. context.failures holds what is wrong with the integrated code: the real "
        "output of failing checks, or an independent reviewer's findings. Find the root cause first, then fix it at the source. The requirement is the source of truth: "
        "fix the code when it is wrong, and change a test only when the test contradicts the requirement. "
        "Never delete, skip or weaken a test just to make it pass, and never undo a change that made a failing "
        "check pass (context.previous_repairs): a review finding is not a reason to break a check again. "
        "Put the root cause in 'summary'. "
        + _CHANGE_RULES,
        CodeOutput, workspace=True),
    AgentRole(
        "reviewer", "review", 2,
        "You are an independent code reviewer. You get the requirement, the acceptance criteria and the full "
        "diff of the integrated change; you do not get the developers' own claims, so judge only the code. "
        "Report real defects: acceptance criteria not met, wrong behaviour, bugs, security problems, broken "
        "conventions. Severity: critical = wrong or unsafe in a way that must not ship; major = a criterion is "
        "not met or a real bug; minor = style or a nice-to-have. Give file and line where you can. Do not "
        "report something you cannot point to in the diff. context.check_repairs lists checks that failed on "
        "this change, with their real output: edits that make those checks pass are in scope, even outside "
        "the requirement, so never ask to revert them unless the edit itself is wrong. An empty findings list "
        "means the change is good. For every entry of context.acceptance_criteria return a 'criteria' verdict "
        "with its id, met true/false, and the evidence: file:line in the diff or the check that proves it. "
        "context.checks_on_this_commit are the real results of every check on the "
        "exact code you review; do not contradict them.",
        ReviewOutput),
]}
