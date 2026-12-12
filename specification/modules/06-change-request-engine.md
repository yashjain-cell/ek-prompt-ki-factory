# M06 — Change request intelligence engine

**Purpose:** Accept new or changed requirements while a project is running, and re-plan only what's affected.
**Sources:** Prompt 6 (all); Prompt 1 objective 9.
**Tasks:** [../tasks/module-06-change-request-engine.md](../tasks/module-06-change-request-engine.md)
**Status:** Not started.

## Functionality
- A change request is stored on its own.
- Each change request creates a new immutable specification version, and traceability runs from requirement to task to commit to test run.
- **Impact analysis:** the requirement diff is mapped to tasks, files and dependencies, sorting the work into preserve, rework, obsolete and new. An LLM proposes; a deterministic check validates against stored task and file data.
- **Selective action:** only impacted tasks (including running agents) are paused or cancelled. Unaffected work continues. Uncommitted work in affected worktrees is preserved, never discarded.
- The task diff is applied, the dependency graph updated, agents reassigned, and impacted tests plus the regression suite run.
- An impact report is produced, and events are emitted for each step (the 9 kinds Prompt 6 lists).

## Dependencies
M03-T06 (specification versions), M03-T14 (re-planning), M03-T15 (cancel obsolete tasks), M04-T05 (preserved worktrees), M05-T01 (test runs).

## Verification
The main scenario: several agents are running when a change request arrives. Unaffected tasks finish, only impacted ones are re-planned, verified work stays done, and the events arrive in the expected order.

## Completion criteria
Every M06 task is `[x]`, and the scenario test passes on the mock provider.
