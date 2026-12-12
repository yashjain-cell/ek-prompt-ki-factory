# M05 — Quality assurance & self-healing: tasks

Spec: [../modules/05-quality-self-healing.md](../modules/05-quality-self-healing.md). Source: Prompt 5 (all sections); Prompt 1 objective 8.

Nothing in this module is implemented yet. The TESTING and REVIEWING phases currently have no handler, so a project stops at `BLOCKED @ TESTING`.

### [x] M05-T01 — TESTING phase handler
- **Description:** On the integration branch, run every discovered check that applies: unit, integration and API tests, build, lint, type-check, and regression tests. Each runs through the process service in a clean worktree and produces structured reports.
- **Outcome:** A real test result for the integrated code. A project no longer stops at TESTING.
- **Depends on:** M04-T10, M04-T11, M04-T15
- **Verification:** `tests/test_checks.py::test_testing_phase_blocks_on_failure_then_passes_after_fix` (failing tests → BLOCKED @ TESTING with the failing checks and output; after a fix, resume runs round 2, PASSED → REVIEWING); `::test_cancel_during_testing_kills_the_run`; `tests/test_orchestrator.py::test_pipeline_through_integration_on_real_git` (the tester's test really runs and passes on the integration tip). Live mock-mode run 2026-12-11: a Python repo went ANALYZING → … → TESTING (pytest 1 passed) → REVIEWING.
- **Notes:** Runs on a fresh detached checkout of the integration tip (`Workspaces.create_check_worktree`, removed afterwards). Node dependencies installed first per `FACTORYX_INSTALL_POLICY`; Python uses the user repo's `.venv` if present. Each TESTING pass is a numbered round; restart or resume re-runs it. Failing checks start self-healing (M05-T06); checks that cannot run (BLOCKED environment) still block for a human, since code changes can't fix them. Browser tests are M05-T03.

### [x] M05-T02 — Test report model and persistence
- **Description:** A `test_runs` table: command, kind (unit, lint, build, …), exit code, passed, failed, skipped, duration, truncated output, status (PASSED / FAILED / BLOCKED / NOT_RUN), the commit tested, and related tasks. A report is only ever built from an actual execution.
- **Outcome:** Prompt 1: "never claim a test passed unless it actually executed successfully".
- **Depends on:** M04-T10
- **Verification:** `test_runs` table + `Store.add_test_run/list_test_runs/next_test_round`; `test.finished`, `test.round_started`, `test.round_finished` events; `GET /api/projects/{id}/test-runs` (`tests/test_api.py`). BLOCKED/NOT_RUN are recorded as such and never PASSED (`tests/test_checks.py::test_missing_tool_is_blocked_never_passed`, `::test_no_tests_is_not_run_never_passed`).
- **Notes:** Fields: round, commit tested, kind, argv (redacted), cwd, discovery source, status, reason, exit code, passed/failed/skipped (NULL when unknown), duration, timed_out, redacted output tail, the processes row. Related tasks are not linked per run yet (all tasks of the round are on the tested commit).

### [ ] M05-T03 — Browser tests when applicable
- **Description:** If the repository already uses Playwright or Cypress, run its configured browser tests. Never introduce a new testing framework.
- **Outcome:** Prompt 5: "browser tests when applicable"; "do not introduce unnecessary testing frameworks".
- **Depends on:** M04-T11, M05-T01
- **Verification:** Discovery test on a fixture with a Playwright config; tests are skipped (NOT_RUN) when browsers aren't installed.

### [x] M05-T04 — Independent code reviewer
- **Description:** A Code Reviewer role receives the diff (base..integration), the specification, the acceptance criteria and the repository conventions. It does **not** see the developer's self-assessment. It returns findings with severity (critical, major, minor), file and line, and the requirement each relates to.
- **Outcome:** Prompt 5: review must be independent and must not take the developer's claims on trust.
- **Depends on:** M03-T04, M03-T06
- **Verification:** Test: a diff that misses an acceptance criterion produces a finding. Done: `tests/test_checks.py::test_review_finding_is_repaired_then_review_passes` (the reviewer's prompt holds the diff and the acceptance criteria and none of the developers' summaries; a major finding with file, line and requirement is recorded).
- **Notes:** `reviewer` role, `ReviewOutput` (summary + findings: severity critical/major/minor, file, line, requirement, message). Context: requirement, acceptance criteria of the planned tasks, the analysis (stack and conventions), the full `base..integration` diff (shortened to fit the model if needed, flagged). Repository knowledge summary and specification artifact (M03-T04/T06) are added when they exist.

### [ ] M05-T05 — Security auditor
- **Description:** Deterministic checks first: secret patterns, unsafe shell and `eval` usage, injection-prone patterns, unsafe file operations, and dependency audit tools **if they're already available** (pip-audit, npm audit, etc.). Then an LLM review of authentication/authorization and data-leakage risks. Findings carry a severity.
- **Outcome:** Prompt 5: security auditor checklist.
- **Depends on:** M04-T10, M09-T03
- **Verification:** Fixture repos with a planted hardcoded key and a shell-injection pattern are both flagged.

### [x] M05-T06 — Self-healing loop
- **Description:** When a gate fails:
  1. Capture the real error output.
  2. Identify the affected files.
  3. Have a Debugging Engineer diagnose the root cause.
  4. Create a repair task assigned to a Bug Fix role, with a model chosen for it.
  5. Apply the repair in an isolated worktree.
  6. Re-run the failed test, then the relevant regression tests.
  7. Record the outcome. The project re-enters EXECUTING through the existing TESTING→EXECUTING or REVIEWING→EXECUTING loop.
- **Outcome:** Prompt 5: self-healing steps 1–9.
- **Depends on:** M05-T01, M05-T04, M04-T14
- **Verification:** Integration test: a planted bug makes a test fail, a repair task is created, its fix is merged, and the test passes. Done: `tests/test_checks.py::test_failing_check_is_repaired_and_passes` (round 1 FAILED → `debugger` task with the real output and affected files → merged → round 2 PASSED → REVIEWING).
- **Notes:** Steps 3 and 4 are one agent call: the `debugger` role diagnoses (root cause in `summary`) and fixes in the same answer, routed as COMPLEX. Affected files = paths named in the failing output that exist + the files the project changed. Step 6 re-runs every check (failed ones and all regressions) as the next TESTING round. A repair queued but not yet run when FactoryX restarts is picked up, not duplicated. **Live real-model run (2026-12-11):** a planted bug in `pricing.py` (a file the requirement never touches) failed round 1 (9 passed, 1 failed); the debugger (nemotron-3-ultra `:free` via OpenRouter) diagnosed "returns the discount instead of the discounted price", fixed `pricing.py` only, round 2 passed 10/10 → REVIEWING. An earlier attempt showed the failing test file's imports must be handed over too, so they now are (`tests/test_checks.py::test_failure_files_include_code_imported_by_failing_test`).

### [x] M05-T07 — Repair loop limits
- **Description:** Configurable maximum repair attempts per failure signature and per project, so the same failure can't loop forever. Reaching a limit blocks the project with the full failure history.
- **Outcome:** Prompt 5: "prevent endless repair loops".
- **Depends on:** M05-T06
- **Verification:** Test: a failure that can't be fixed reaches BLOCKED after N repairs. Done: `tests/test_checks.py::test_unfixable_failure_blocks_after_repair_limit` (2 repairs, 3 FAILED rounds, BLOCKED @ TESTING with the repair history and each diagnosis).
- **Notes:** `FACTORYX_MAX_REPAIRS` (per failing check, default 2; 0 turns self-healing off) and `FACTORYX_MAX_PROJECT_REPAIRS` (default 5). Signature = the failing check command; different tests failing under the same command count as one failure (per-test signatures need parsed test ids).

### [x] M05-T08 — Quality gates and VERIFIED / UNVERIFIED status
- **Description:** A task becomes **VERIFIED** only when all of these hold: its acceptance criteria have evidence; its relevant tests pass; build and lint pass where applicable; critical review findings are resolved; and its changes are integrated. When evidence is missing, the status is UNVERIFIED or BLOCKED.
- **Outcome:** Prompt 5: quality gates.
- **Depends on:** M05-T01, M05-T04, M05-T05
- **Verification:** Gate unit tests, one per condition. Done: `tests/test_gate.py` (13 tests: integration, tests, build/lint only where applicable, latest round only, review, criteria verdicts, missing vs contrary evidence); end to end `tests/test_orchestrator.py::test_pipeline_through_integration_on_real_git` (both planned tasks VERIFIED, `quality.gate` event) and `tests/test_api.py` (`GET /api/projects/{id}/quality`); an unmet criterion is repaired: `tests/test_checks.py::test_unmet_criterion_goes_back_for_repair`.
- **Notes:** `factoryx/core/gate.py`. Computed from stored facts on demand (never stored, so it can't drift), for the current integration commit. Conditions per planned task: integrated (merge on the branch, or `no_changes`), tests + build/lint/typecheck (latest round on that commit; FAILED → BLOCKED, could-not-run → UNVERIFIED), review (no open critical/major), criteria (the reviewer's per-criterion verdict with evidence: file:line or the proving check). Any contrary evidence → BLOCKED, any missing → UNVERIFIED. "Relevant tests" = the whole suite on the integrated commit (every task is on it); per-task test mapping isn't done. Projects with UNVERIFIED tasks still go to DELIVERING, labelled; BLOCKED stops at REVIEWING. **Live real-model run (2026-12-11):** test repair → clean review (nemotron-3-ultra `:free`) → both planned tasks VERIFIED, all 8 criteria met with evidence (file:line ranges in the diff, or the passing check) → DELIVERING.

### [?] M05-T09 — REVIEWING phase handler
- **Description:** Runs the reviewer and the security auditor. Critical or major findings create repair tasks and loop back to EXECUTING (within limits). When the review is clean, the project moves to DELIVERING.
- **Outcome:** The project no longer stops at REVIEWING.
- **Depends on:** M05-T04, M05-T05, M05-T06
- **Verification:** Integration test covering both outcomes. Done for the reviewer: `tests/test_checks.py::test_review_finding_is_repaired_then_review_passes` (major finding → debugger repair → INTEGRATING → TESTING → re-review of the new commit → clean → DELIVERING) and `::test_review_findings_that_keep_coming_block_after_limit` (BLOCKED @ REVIEWING with the findings and repair history).
- **Notes:** Partial: the security auditor (M05-T05) doesn't run yet. A review is tied to the integration commit it reviewed; a restart reuses it, a new commit gets a new review round. Review repairs share the repair limits (all review findings count as one signature, since an LLM rewords them every round). `review.finished` event per round with counts by severity. Minor findings don't block and stay on record. **Live real-model runs (2026-12-11):** the first reviewer (qwen3.8-27b) twice called a necessary test repair "unrelated, revert it", and the debugger obeyed; the repair limits stopped that loop at BLOCKED with the history. Fixes: the reviewer gets the objective evidence for repairs (`check_repairs`: failing check + real output, never the debugger's account) and the real check results for the commit it reviews; review is routed as COMPLEX; the debugger may never undo a change that made a check pass. Rerun: test repair → review clean (nemotron-3-ultra) → DELIVERING.

### [ ] M05-T10 — Auditable quality report
- **Description:** A per-project report (JSON and Markdown) listing every test run, review finding and security finding, each acceptance criterion with the evidence behind it, repairs attempted, and final verdicts.
- **Outcome:** Prompt 5: "generate an auditable quality report".
- **Depends on:** M05-T08
- **Verification:** Snapshot test of the report for a fixture run.

### [?] M05-T11 — Failure and recovery tests
- **Description:** Tests for: a test command that fails, one that times out, a missing test framework (NOT_RUN), a repair that succeeds, repair limits being reached, a crash in the middle of a repair, and a critical review finding blocking delivery.
- **Outcome:** Prompt 5: "implement automated tests for failure and recovery scenarios".
- **Depends on:** M05-T06, M05-T07
- **Verification:** The pytest node ids are listed here once written. So far, in `tests/test_checks.py`: failing command `test_testing_phase_blocks_on_failure_then_passes_after_fix`, timeout `test_hanging_test_times_out_as_failed`, NOT_RUN `test_no_tests_is_not_run_never_passed`, repair succeeds `test_failing_check_is_repaired_and_passes`, limits `test_unfixable_failure_blocks_after_repair_limit`. Missing: crash in the middle of a repair, critical review finding blocking delivery (needs M05-T09).
