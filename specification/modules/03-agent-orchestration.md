# M03 — Agent orchestration & task engine

**Purpose:** Turn a requirement into a validated specification and a rich, dependency-aware plan, then schedule the work across logical agent roles, with accurate progress and re-planning.
**Sources:** Prompt 4 (all); Prompt 3 §2 and §6.
**Tasks:** [../tasks/module-03-agent-orchestration.md](../tasks/module-03-agent-orchestration.md)
**Status:** In progress. 2 of 17 tasks verified and 7 partial. Contracts and the scheduler are solid; requirement analysis, rich planning, progress and re-planning are missing.

## Functionality
- **Roles:** 14 logical roles from Prompt 4, plus Bug Fix from Prompt 3. All share the M02 engine; no role needs its own key.
  - **Built:** analyst, planner, coder, tester.
  - **Placement:** each remaining role lands in the module whose phase uses it (see M03-T02).
- **Repository analysis:**
  - A deterministic scan first: manifests, instruction files (README, AGENTS.md, CLAUDE.md, CONTRIBUTING), and build/test/lint commands from M04-T11.
  - Then an LLM summary.
  - The result is persisted as the **repository knowledge summary** and given to every later agent.
- **Requirement analysis:** functional and non-functional requirements, acceptance criteria, constraints, dependencies, risks, test scenarios, ambiguities and assumptions. Persisted as **specification v1** with ids `REQ-n`.
- **Architecture notes** for complex requirements (Architect role).
- **Planning:** each task has id, description, priority, complexity, dependencies, acceptance criteria, suggested agent, capability, token budget, duration estimate, status and requirement links. The plan is an acyclic graph, exposed together with its parallel waves.
- **Scheduling:**
  - **Built:** dependency-aware, bounded, with retries.
  - **Planned:** file-ownership serialization (T10), adaptive concurrency (T11), execution budgets (T12).
- **Progress** computed only from stored task and event data (T13).
- **Re-planning:** after exhausted retries, on operator request, or from a change request (M06). Completed work is kept; obsolete tasks are cancelled automatically (T14, T15).

## Technical notes
- New roles are entries in `agents/roles.py`, each with an output schema in `core/contracts.py`.
- New phase steps go into the existing ANALYZING and PLANNING handlers, so the lifecycle doesn't change.
- `PlannedTask` gains new fields. Older plans stay readable because the new fields have defaults.

## Dependencies
M01, M02 (selection), and M04-T11 for command discovery in the analysis.

## Verification
Unit tests for schemas, graph and progress; integration tests (scripted provider) for analyze → specify → plan → schedule, the file-ownership no-overlap rule, and re-planning that keeps completed work.

## Completion criteria
Every task is `[x]` except T17's real-model part, which follows M02-T18. A demo runs a requirement through specification, plan and parallel agents on the mock provider.
