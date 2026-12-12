# M03 — Agent orchestration & task engine: tasks

Spec: [../modules/03-agent-orchestration.md](../modules/03-agent-orchestration.md). Sources: Prompt 4 (all sections); Prompt 3 §2 and §6.

### [x] M03-T01 — Agent role registry and structured task contracts
- **Description:** Roles declare a capability, minimum tier, instructions and a Pydantic output schema. Agents receive a `TaskContract` and must return validated JSON. Invalid output fails the attempt.
- **Outcome:** Agents communicate only through typed contracts.
- **Depends on:** M01-T11, M02-T07
- **Verification:** `tests/test_units.py::test_parse_output_and_plan_validation`, `tests/test_orchestrator.py::test_retry_then_success_and_retry_budget`.

### [?] M03-T02 — Full logical role catalog
- **Description:** Prompt 4 asks for 14 logical roles, all sharing the model engine: Repository Analyst, Software Architect, Requirement Analyst, Project Planner, Backend Developer, Frontend Developer, General Developer, Test Engineer, Code Reviewer, Security Auditor, Debugging Engineer, Documentation Engineer, Integration Engineer and Delivery Manager. Prompt 3 adds Bug Fix Engineer.
- **Outcome:** Every role exists with a contract, an output schema and a capability mapping, and is used by a phase.
- **Depends on:** M03-T01
- **Verification:** —
- **Notes:** 5 of 14 exist: `analyst` (Repository Analyst), `planner` (Project Planner), `coder` (General Developer), `tester` (Test Engineer; FactoryX runs the tests in TESTING) and `debugger` (Debugging Engineer + Bug Fix Engineer in one call, M05-T06). The others land with the phases that use them: Architect and Requirement Analyst in this module; Backend, Frontend and Bug Fix in M04-T14; Reviewer, Security and Debugging in M05; Integration Engineer in M04-T18; Documentation Engineer and Delivery Manager in M08.

### [?] M03-T03 — Deep repository analysis
- **Description:** Inspect folder structure, languages, frameworks, dependency manifests, architecture, API conventions, authentication, reusable components, tests, build, lint and test commands, coding standards, and instruction files (README, AGENTS.md, CLAUDE.md, CONTRIBUTING, etc.). Deterministic detection comes first, then an LLM summary.
- **Outcome:** A complete, grounded knowledge base about the repository.
- **Depends on:** M03-T01, M04-T11 (command discovery)
- **Verification:** —
- **Notes:** Today the analyst gets the file list (400 max) and README (4k characters max) and returns a summary, tech stack, relevant files, risks and open questions (`tests/test_orchestrator.py::test_pipeline_through_integration_on_real_git`). Missing: manifests, instruction files, build/test/lint detection, conventions.

### [?] M03-T04 — Persisted repository knowledge summary, reused by agents
- **Description:** Store the analysis as a project artifact and include the relevant parts in every later agent contract (conventions, commands, related files).
- **Outcome:** Coders follow the repo's conventions without re-analysing it.
- **Depends on:** M03-T03
- **Verification:** —
- **Notes:** The analysis is persisted as the ANALYZING task result and passed to the planner. It is **not** passed to coder or tester contracts.

### [ ] M03-T05 — Requirement analysis
- **Description:** A Requirement Analyst role turns the natural-language requirement into functional requirements, non-functional requirements, acceptance criteria, technical constraints, dependencies, risks, test scenarios, ambiguities and documented assumptions.
- **Outcome:** A structured, reviewable specification exists before planning starts.
- **Depends on:** M03-T01, M03-T03
- **Verification:** Integration test: planning consumes the specification, and acceptance criteria flow into tasks.

### [ ] M03-T06 — Versioned specification artifact
- **Description:** Persist the specification as version 1 with stable requirement ids (`REQ-n`). Tasks reference the requirement ids they satisfy. This is the base for change requests (M06).
- **Outcome:** Traceability from requirement to task.
- **Depends on:** M03-T05
- **Verification:** Store test: specification versions are immutable; tasks link to requirement ids.

### [?] M03-T07 — Planning engine with full task fields
- **Description:** Every planned task carries: unique id, description, priority, complexity, dependencies, acceptance criteria, suggested agent, suggested model capability, estimated token budget, estimated duration and status.
- **Outcome:** The plan supports scheduling, routing and budgets.
- **Depends on:** M03-T05
- **Verification:** —
- **Notes:** Today: id, title, objective, role (coder or tester), acceptance criteria (required), files, depends_on (validated acyclic), status (`tests/test_units.py::test_parse_output_and_plan_validation`). Missing: priority, complexity, capability, token budget, duration estimate.

### [?] M03-T08 — Dependency graph and parallel groups
- **Description:** Expose the task DAG and its parallel "waves" (which tasks can run together) via the API.
- **Outcome:** The dashboard and operators can see what will run in parallel.
- **Depends on:** M03-T07
- **Verification:** —
- **Notes:** Dependencies are enforced by the scheduler, and the plan is guaranteed acyclic because a task may only depend on earlier tasks. There's no graph or waves endpoint. Since the first real-model run (2026-12-11), planned tasks that list the same file get a dependency on the earlier one, so they run one after another instead of ending in merge conflicts (`tests/test_orchestrator.py::test_overlapping_tasks_serialize_and_already_done_work_is_no_changes`).

### [x] M03-T09 — Dependency-aware, bounded, concurrent scheduler
- **Description:** Runs every task of a phase, respecting dependencies, the global concurrency limit and the retry budget. Detects dependencies that can never be met.
- **Outcome:** Independent tasks run in parallel, and dependent ones wait.
- **Depends on:** M01-T14
- **Verification:** `tests/test_orchestrator.py::test_concurrency_limit`, `tests/test_orchestrator.py::test_pipeline_through_integration_on_real_git` (the tester waits for the coder), `tests/test_units.py::test_bulk_tasks_resolve_dependencies`.

### [ ] M03-T10 — File-ownership-aware scheduling
- **Description:** Each task declares the files it will touch. Two tasks that touch the same file never run at the same time; the scheduler serializes them.
- **Outcome:** Fewer merge conflicts and less wasted work. Prompt 4: "prevent simultaneous edits to shared files".
- **Depends on:** M03-T07
- **Verification:** Integration test: two tasks sharing a file never overlap in time.
- **Notes:** Today such conflicts are only caught at merge time, and the losing task retries (`tests/test_workspace_and_reload.py::test_concurrent_edits_conflict_then_retry_from_new_tip`).

### [ ] M03-T11 — Adaptive concurrency
- **Description:** Effective concurrency = min(configured limit, number of models usable now, budget headroom, tasks that are ready and have no file conflict).
- **Outcome:** Prompt 3 §6: "the maximum safe concurrency based on provider availability, task dependencies and configured limits".
- **Depends on:** M02-T11, M03-T10
- **Verification:** Unit test: with 1 usable model and a limit of 3, only 1 task runs at a time.

### [?] M03-T12 — Execution budgets
- **Description:** Per-project limits on tokens and wall-clock time (configurable). Reaching a limit blocks the project with a clear reason instead of overspending.
- **Outcome:** Prompt 1: "execution budgets".
- **Depends on:** M02-T13
- **Verification:** `tests/test_orchestrator.py::test_budget_exhaustion_blocks_without_burning_attempts` (token part).
- **Notes:** **Token** budgets (shared, project, task, role) are done in M02-T13 and block with `budget_exhausted`. **Wall-clock** time budgets per project are not implemented yet.

### [ ] M03-T13 — Progress calculated from real events
- **Description:** `GET /api/projects/{id}/progress` returns task counts by status, the phase, percent done from verified task counts, elapsed time, and an estimate of the time remaining derived from observed task durations (labelled as an estimate).
- **Outcome:** Prompt 4: "progress must be calculated from actual task and execution events, not generated by the LLM".
- **Depends on:** M01-T07
- **Verification:** API test against a known task mix.

### [ ] M03-T14 — Re-planning
- **Description:** Re-plan the remaining work when a task exhausts its retries, on operator request, or on a change request (M06). Completed tasks are kept; obsolete pending tasks are cancelled with a reason.
- **Outcome:** Prompt 4: "support … re-planning".
- **Depends on:** M03-T07
- **Verification:** Integration test: a re-plan keeps done tasks and cancels or replaces pending ones.

### [?] M03-T15 — Automatic cancellation of obsolete tasks
- **Description:** The orchestrator cancels running agents whose task became obsolete (because of a re-plan or a change request).
- **Outcome:** Prompt 3 §6: "cancel agents when their task becomes obsolete".
- **Depends on:** M03-T14
- **Verification:** —
- **Notes:** Cancelling a running task by hand works and stops the agent (`tests/test_orchestrator.py::test_human_cancel_of_running_task`). Nothing triggers it automatically yet.

### [ ] M03-T16 — Architect role and architecture decision output
- **Description:** A Software Architect role produces design notes (components touched, interfaces, data changes) for complex requirements before planning.
- **Outcome:** Large requirements get a coherent design before tasks are cut.
- **Depends on:** M03-T05
- **Verification:** Integration test: the planner contract includes the architect's output for requirements marked complex.

### [?] M03-T17 — Requirement → task → agent demo
- **Description:** A documented end-to-end run, from a requirement through specification, plan and agents to merged code.
- **Outcome:** Prompt 4: "demonstrate a complete requirement-to-task-to-agent execution flow".
- **Depends on:** M03-T05, M03-T07, M02-T18 for real models
- **Verification:** —
- **Notes:** Demonstrated with a local stub LLM (real process, real git, merged commit; smoke run on 2026-12-11) and in `tests/test_orchestrator.py::test_pipeline_through_integration_on_real_git`. Not yet run with real models, and there's no requirement-analysis step yet.
