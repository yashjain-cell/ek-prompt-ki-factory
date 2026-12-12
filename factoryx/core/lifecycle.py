"""Project and task state machines. Pure data + checks; storage enforces them transactionally."""
from ..errors import InvalidTransition

PIPELINE = ["IDLE", "ANALYZING", "PLANNING", "EXECUTING", "INTEGRATING",
            "TESTING", "REVIEWING", "DELIVERING", "COMPLETED"]
ACTIVE = set(PIPELINE[1:-1])                       # phases the orchestrator drives
HOLD = {"PAUSED", "BLOCKED"}                       # resumable; resume target is resume_phase
TERMINAL = {"COMPLETED", "FAILED", "CANCELLED"}
PROJECT_STATES = set(PIPELINE) | HOLD | TERMINAL

_LOOPBACK = {"TESTING": {"EXECUTING"}, "REVIEWING": {"EXECUTING"}}   # fix / rework loops


def check_project(cur: str, new: str, resume_phase: str | None) -> None:
    if cur == "IDLE":
        ok = new in {"ANALYZING", "CANCELLED"}
    elif cur in ACTIVE:
        nxt = PIPELINE[PIPELINE.index(cur) + 1]
        ok = new in {nxt, "PAUSED", "BLOCKED", "FAILED", "CANCELLED"} | _LOOPBACK.get(cur, set())
    elif cur in HOLD:
        ok = new == resume_phase or new == "CANCELLED" or (cur == "PAUSED" and new == "BLOCKED")
    else:
        ok = False
    if not ok:
        raise InvalidTransition(f"project {cur} -> {new} not allowed", current=cur, requested=new)


# 'running' is only reachable via Store.claim_task (atomic), never via a plain transition.
TASK_TRANSITIONS = {
    "pending":   {"blocked", "cancelled"},
    "running":   {"done", "review", "failed", "pending", "blocked", "cancelled"},
    "review":    {"done", "failed", "pending", "cancelled"},
    "failed":    {"pending", "cancelled"},
    "blocked":   {"pending", "cancelled"},
    "done":      set(),
    "cancelled": set(),
}
TASK_OPEN = {"pending", "running", "review", "failed", "blocked"}


def check_task(cur: str, new: str, evidence) -> None:
    if new not in TASK_TRANSITIONS[cur]:
        raise InvalidTransition(f"task {cur} -> {new} not allowed", current=cur, requested=new)
    if new == "done" and not evidence:
        raise InvalidTransition("cannot complete a task without evidence")
