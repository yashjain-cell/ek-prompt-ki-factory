# M04 — Git execution & integration: tasks

Spec: [../modules/04-git-execution-integration.md](../modules/04-git-execution-integration.md). Source: Prompt 3 (all sections). Note: Prompt 3 was never given verbatim. The internal "milestone 3" covered parts of it, and the rest is listed here.

### [x] M04-T01 — Integration branch and per-task worktrees from the correct base
- **Description:** A per-project branch `factoryx/<pid>/integration` is created from the repo's HEAD (recorded as `base_commit`). Each coder or tester task gets its own worktree branched from the integration tip, so it starts with its dependencies' merged code.
- **Outcome:** Every agent works in isolation, on the right base.
- **Depends on:** M01-T11
- **Verification:** `tests/test_orchestrator.py::test_pipeline_through_integration_on_real_git`, plus a real-process smoke run on a scratch repo.

### [x] M04-T02 — Repository validation
- **Description:** EXECUTING requires a git work tree with at least one commit. Otherwise the project goes to BLOCKED with a clear reason.
- **Outcome:** No confusing failures on folders that aren't git repositories.
- **Depends on:** M04-T01
- **Verification:** `tests/test_workspace_and_reload.py::test_non_git_repo_blocks_execution`.

### [ ] M04-T03 — Unique branch per attempt
- **Description:** Branch names include project id, task id and attempt number: `factoryx/<pid>/task-<tid>-a<n>`.
- **Outcome:** A failed attempt's branch can be kept (M04-T05) without colliding with the next attempt.
- **Depends on:** M04-T04
- **Verification:** Test: two attempts produce two distinct branches.
- **Notes:** Today the branch is `factoryx/<pid>/task-<tid>`, reused across attempts.

### [ ] M04-T04 — Worktree metadata persisted
- **Description:** A `worktrees` table holding id, project, task, attempt, branch, path, base commit, head commit, status (active/merged/failed/preserved/removed) and timestamps. Every create, merge and remove updates it, with an event.
- **Outcome:** Prompt 3 §1: "track every worktree in persistent storage".
- **Depends on:** M01-T04
- **Verification:** Store and integration tests: the rows match what `git worktree list` reports.
- **Notes:** Today only the integration workspace is persisted (`projects.workspace`). Task worktrees are reflected only in task evidence.

### [ ] M04-T05 — Preserve failed worktrees, with a retention policy
- **Description:** Successful worktrees are removed after merge. Failed ones are kept (status `preserved`) for debugging, up to a configurable count or age, then pruned by policy.
- **Outcome:** Prompt 3 §1: "preserve failed worktrees for debugging".
- **Depends on:** M04-T03, M04-T04
- **Verification:** Test: a failed attempt's worktree and branch still exist; a successful one's are gone.
- **Notes:** Today every task worktree is removed in a `finally` block, including failed ones.

### [?] M04-T06 — Recover orphaned worktrees at startup
- **Description:** On start, compare the `worktrees` table, `git worktree list` and the filesystem. Abort half-finished merges, mark orphans, and never assume an interrupted agent finished. Record the reconciliation as an event.
- **Outcome:** Prompt 3 §8: "after a crash, inspect actual Git and filesystem state before resuming".
- **Depends on:** M04-T04
- **Verification:** —
- **Notes:** Partly there: a stale task worktree is removed before it's recreated; the integration worktree is repaired (merge aborted, reset to HEAD) before reuse; work that was merged but not recorded is detected from git (`tests/test_workspace_and_reload.py::test_merged_work_is_recovered_not_redone`). There's no sweep at startup and no reconciliation record.

### [x] M04-T07 — User repository safety
- **Description:** The user's checked-out branch, HEAD and working tree are never modified. Only `factoryx/*` refs are created or changed. Nothing is pushed or force-updated. Only FactoryX-owned worktrees and branches are removed.
- **Outcome:** Prompt 3 §1 and Prompt 1: no destructive git operations, and the original working directory is never overwritten.
- **Depends on:** M04-T01
- **Verification:** `tests/test_orchestrator.py::test_pipeline_through_integration_on_real_git` (asserts user HEAD and a clean working tree); `Workspaces._remove`/`_repair` refuse paths FactoryX doesn't own.

### [x] M04-T08 — Safe application of file changes
- **Description:** Paths must stay inside the worktree and `.git` is off limits. Existing files may only be rewritten or deleted if their **full** content was shown to the agent. Writes have a size cap. All changes are checked before any is written, so a set is applied all-or-nothing.
- **Outcome:** An agent can't damage code it hasn't seen or escape its workspace.
- **Depends on:** M04-T01
- **Verification:** `tests/test_workspace_and_reload.py::test_path_and_overwrite_safety`.

### [x] M04-T09 — Changes verified from the filesystem, not the LLM's claims
- **Description:** FactoryX applies the changes itself, and the changed file list comes from what it actually applied. An agent output that leaves no git diff fails the task.
- **Outcome:** Prompt 3 §2: "never accept an LLM response claiming files were modified unless actual filesystem changes confirm it".
- **Depends on:** M04-T08
- **Verification:** `tests/test_orchestrator.py::test_pipeline_through_integration_on_real_git` (evidence lists the files changed), `agents/runner.py::run_code_task` (no diff → `invalid_agent_output`).

### [x] M04-T10 — Safe process execution service
- **Description:** A single service for running git, package-manager, build, test, lint, type-check and project commands:
  - Commands are argument arrays; no shell strings.
  - The working directory is checked and must be inside the assigned workspace.
  - Configurable timeouts.
  - stdout, stderr and exit code are captured, with size caps.
  - Cancellation is supported, and the whole process tree is killed (Windows and POSIX).
  - A cap on concurrent processes.
  - A denylist of destructive operations (e.g. `git push`, `git reset --hard` outside owned worktrees, `rm -rf /`).
  - The environment is scrubbed of FactoryX secrets.
  - Every command is recorded (a `processes` table plus an event) with secret values redacted.
- **Outcome:** Prompt 3 §3, in full.
- **Depends on:** M01-T04
- **Verification:** `tests/test_process.py` (21 tests, 2026-12-11): exit code and output capture plus `processes` row and events; timeout kills the whole tree (a grandchild never gets to write its marker); cancellation kills and records `cancelled`; cwd outside the workspace refused; denylist (shell strings, inline shells, `git push`, `rm -rf /`, `mkfs`, ...); destructive git allowed only inside FactoryX worktrees; secrets removed from the child env and redacted from output, argv, the DB row and events; output capped keeping the tail; concurrency cap; missing program is a clear `process_error`. `tests/test_api.py` covers `GET /api/processes`.
- **Notes:** `factoryx/workspace/process.py::ProcessRunner`, owned by the orchestrator (`orch.processes`); settings `FACTORYX_MAX_PROCESSES`, `FACTORYX_PROCESS_TIMEOUT`. Records go to the new `processes` table (with the OS pid, for M09-T05) and `process.started`/`process.finished` events; read via `GET /api/processes?task_id=|project_id=`. `workspace/git.py::git()` now shares the tree-kill and has a timeout; FactoryX's own fixed git plumbing is deliberately not recorded per call. Windows `.cmd` programs (npm) run through `cmd.exe` implicitly, so their arguments must come from discovery (M04-T11), never from model output.

### [x] M04-T11 — Toolchain and command discovery
- **Description:** Detect test, build, lint and type-check commands from the repository, without assuming any particular ecosystem:
  - `package.json` scripts, together with the npm/pnpm/yarn lockfile.
  - `pyproject.toml`, `setup.cfg`, `tox.ini` and pytest config.
  - Makefile targets.
  - `go.mod`, `Cargo.toml`, Maven/Gradle and .NET projects.
  - Commands named in instruction files.
  
  Each result carries its source and a confidence. A command is only reported if it was actually found.
- **Outcome:** Prompt 3 §4: "discover them first".
- **Depends on:** M04-T10
- **Verification:** `tests/test_discovery.py` (14 tests, 2026-12-11): empty repo reports nothing; Python with config (pytest/ruff/mypy, high) and test files only (medium); repo virtualenv preferred; Node scripts with npm/pnpm/yarn chosen by lockfile; npm's placeholder test script ignored; Makefile targets; Go, Rust, Maven (wrapper), Gradle, .NET; polyglot monorepo (root + subfolders, node_modules skipped, tests/ not treated as a project); README commands are low confidence and refuse shell metacharacters and unknown runners; manifest beats README; availability flagged. `tests/test_api.py` covers `GET /api/projects/{id}/toolchain`. Real check: discovery on the FactoryX repo itself finds exactly `pytest`, `frontend: npm test`, `frontend: npm run build`.
- **Notes:** `factoryx/workspace/discovery.py::discover(root) -> [Command(kind, argv, cwd, source, confidence, available)]`; `by_kind()` filters by kind and minimum confidence. Reads files only. `available=False` lets the tester report BLOCKED (tool missing) instead of FAILED (M04-T15). Instruction-file commands are untrusted repository text: only known runners and plain-word arguments are accepted, so they are safe to hand to the process service.

### [ ] M04-T12 — Developers run checks and self-review before committing
- **Description:** After applying changes in its worktree, the developer runs the relevant discovered checks (build, lint, affected tests). Failures go back to the agent with the real output, within the attempt's iteration budget. A self-review pass then compares the diff against the acceptance criteria. Only then is the work committed.
- **Outcome:** Prompt 3 §2, steps 6–7.
- **Depends on:** M04-T10, M04-T11
- **Verification:** Integration test: a failing check makes the agent iterate, and the final commit passes the check.

### [?] M04-T13 — Structured execution result
- **Description:** Each coding task records: task id, agent id, provider and model, status, files modified, files created, files deleted, commands executed, tests executed, test results, token usage, errors, commit hash and a completion summary.
- **Outcome:** Prompt 3 §2: result contract.
- **Depends on:** M04-T10
- **Verification:** —
- **Notes:** Today the evidence holds model, provider, model call id, config version, tokens (marked actual or estimated), changed files (not split into modified/created/deleted), commit, merge commit, and the agent's summary (in the result). Missing: agent id, the file split, commands, tests and their results.

### [ ] M04-T14 — Developer role specializations
- **Description:** Backend Developer, Frontend Developer, General Developer and Bug Fix Engineer roles with tailored instructions. The planner assigns them, and they route to capabilities.
- **Outcome:** Prompt 3 §2 and Prompt 4 role list.
- **Depends on:** M03-T02, M03-T07
- **Verification:** Test: the planner's role choice reaches the right agent instructions.
- **Notes:** Today one `coder` role (≈ General Developer) and a `tester` role exist.

### [x] M04-T15 — Tester agent runs real tests and reports structured results
- **Description:** The tester runs the discovered test commands through the process service and parses results where possible (JUnit XML, pytest/jest summaries). It reports command, exit code, passed, failed, duration, failure output, related task ids, and a status of PASSED, FAILED, BLOCKED or NOT_RUN. **It never fabricates results.** No command found means NOT_RUN, and an environment failure means BLOCKED.
- **Outcome:** Prompt 3 §4.
- **Depends on:** M04-T10, M04-T11
- **Verification:** `tests/test_checks.py` (2026-12-11): summary parsing for pytest, jest, vitest, cargo, go -v and mocha; status rules (exit 0 PASSED, failure FAILED, timeout FAILED, pytest exit 5 / “No tests found” NOT_RUN, missing module/command BLOCKED, pytest usage error BLOCKED); real runs: passing and failing Python suites with counts and failure output, no tests → NOT_RUN, missing tool → BLOCKED, hanging test → FAILED (timed out), Node without lockfile → install BLOCKED. Never PASSED without a successful execution.
- **Notes:** `factoryx/workspace/checks.py::run_checks` runs discovered commands through the process service and returns `CheckRun`s; `verdict()` gives BLOCKED > FAILED > PASSED (or NOT_RUN / PASSED_WITHOUT_TESTS). The runner is deterministic, not an LLM agent; the `tester` role still writes tests during EXECUTING. JUnit XML parsing is not done (counts come from runner summaries; None when absent).

### [x] M04-T16 — Serialized merges with conflict detection
- **Description:** Developers never merge directly. FactoryX merges each finished task into the integration branch with `--no-ff`, one merge at a time per repository. A conflict aborts the merge cleanly, fails the task with `merge_conflict` and the conflicted files, and the retry starts from the new tip.
- **Outcome:** Prompt 3 §5, items 5–6, and "prevent concurrent merges".
- **Depends on:** M04-T01
- **Verification:** `tests/test_workspace_and_reload.py::test_concurrent_edits_conflict_then_retry_from_new_tip`.

### [ ] M04-T17 — Pre-merge checks: task completion, file ownership, base commit
- **Description:** Before merging: confirm the task's evidence is complete, compare its changed files against other in-flight tasks' declared files, and check whether the task branch's base is behind the integration tip (and by how much).
- **Outcome:** Prompt 3 §5, items 2–4.
- **Depends on:** M04-T04, M03-T10
- **Verification:** Unit tests covering each check.

### [ ] M04-T18 — Conflict-resolution agent
- **Description:** On a merge conflict, an Integration Engineer agent gets both sides and the conflicting regions and resolves them in an isolated worktree. The resolution must pass checks before it's merged. If no safe resolution is found, it falls back to re-running the task on the new tip, which is today's behaviour.
- **Outcome:** Prompt 3 §5, item 7.
- **Depends on:** M04-T16, M04-T12
- **Verification:** Integration test: a conflict is resolved by the agent, and the merged result passes checks.

### [ ] M04-T19 — Tests after integration and a verified integration commit
- **Description:** After merging, run the discovered test suite on the integration branch. Only a passing result marks the integration commit as **verified** (recorded with its test report). A regression is attributed to the merge that introduced it.
- **Outcome:** Prompt 3 §5, items 8–9.
- **Depends on:** M04-T15
- **Verification:** Integration test: a merge that breaks tests is detected and flagged.

### [x] M04-T20 — INTEGRATING phase verification
- **Description:** Checks in git that every completed task's merge commit is an ancestor of the integration branch, and records a summary event (head, commit count, files changed, diffstat).
- **Outcome:** Integration is proven from git, not assumed.
- **Depends on:** M04-T16
- **Verification:** `tests/test_orchestrator.py::test_pipeline_through_integration_on_real_git` (the `workspace.integrated` event).

### [x] M04-T21 — Crash between merge and bookkeeping
- **Description:** A merge commit carries the trailer `factoryx-merge: <task id>`. A re-run that finds its merge already on the integration branch marks the task done without re-running the agent.
- **Outcome:** Work is never duplicated after a crash.
- **Depends on:** M04-T16
- **Verification:** `tests/test_workspace_and_reload.py::test_merged_work_is_recovered_not_redone`.

### [ ] M04-T22 — Persist execution attempts, process metadata, test and integration results
- **Description:** An `attempts` table (task, attempt number, agent, model, start and end, outcome, error, worktree) plus links to `processes` and `test_runs`. Each attempt records a checkpoint.
- **Outcome:** Prompt 3 §8 and Prompt 4 "save checkpoints".
- **Depends on:** M04-T04, M04-T10, M04-T15
- **Verification:** Store tests; after a crash, the attempt history is complete.
- **Notes:** Today: an attempt counter on the task, the last error, the evidence of the successful attempt, the full event history, and every model request in `model_calls`. The router already carries a `checkpoint` across fallbacks (M02-T08). This task makes the orchestrator **produce** one from each attempt's verified progress, so a retry resumes from it (Prompt 3M "resume from the last verified checkpoint").

### [x] M04-T23 — Tests for process execution, cancellation, test discovery and result capture
- **Description:** The Prompt 3 §9 test items that aren't covered yet.
- **Outcome:** Every item in Prompt 3 §9 has a test.
- **Depends on:** M04-T10, M04-T11, M04-T15
- **Verification:** `tests/test_process.py` (22: execution, timeout tree-kill, cancellation incl. cancel during start-up, policy, redaction, caps), `tests/test_discovery.py` (14: test discovery across ecosystems), `tests/test_checks.py` (27: result capture, parsing, statuses, TESTING phase, cancel during TESTING).
- **Notes:** Writing the cancel-during-TESTING test found a real bug: a cancel that arrived while Windows was still starting the process left its record `running` forever. Fixed in `ProcessRunner.run`, with a regression test.

### [!] M04-T24 — Real-provider coding run when credentials are configured
- **Description:** An opt-in test (`pytest -m real_provider`, skipped when no usable model is configured) that runs a small requirement against a fixture repository using real models, through to a verified integration.
- **Outcome:** Prompt 3 §9: "verify that real provider-backed execution remains functional when credentials are configured".
- **Depends on:** M02-T18 (blocked: no credentials yet), M04-T19
- **Verification:** The marked test passes against the organizers' models.

### [x] M04-T25 — Clone a private repository (buildathon BX-04)
- **Description:** `POST /api/projects` accepts `repo_url` instead of `repo_path`. The factory clones it into `FACTORYX_HOME/repos/<name>`; an existing clone is reused and fast-forwarded. HTTPS auth comes from `GITHUB_TOKEN` (or `GH_TOKEN`), sent as an `http.extraHeader`, so the token is never in the remote URL or `.git/config`. Git errors show the header as `<redacted>`.
- **Outcome:** A run can start from the organisers' private repository.
- **Depends on:** M04-T01
- **Verification:** `tests/test_auto_deliver.py::test_api_accepts_repo_url_and_token_never_appears_in_errors`, `::test_clone_then_auto_deliver_pushes_to_main_under_the_factory_name`.

### [x] M04-T26 — Hands-off delivery: merge into main and push (buildathon BX-05)
- **Description:** With `FACTORYX_AUTO_DELIVER=true`, DELIVERING merges the verified integration branch into `FACTORYX_DELIVER_BRANCH` (default `main`) and pushes it to `origin`, with no human approval. It never force-pushes. If origin moved meanwhile, it fetches, merges `origin/main` (a conflict aborts and changes nothing) and pushes once more. A failed delivery puts the project in `BLOCKED @ DELIVERING`, so no Floor `done` is sent. Commits are made as `FactoryX`. Agent commands still can never run `git push` (`process.py` denylist).
- **Outcome:** Only the factory commits to `main`, and the Floor `done` follows a successful push.
- **Depends on:** M08-T01
- **Verification:** `tests/test_auto_deliver.py::test_clone_then_auto_deliver_pushes_to_main_under_the_factory_name`, `::test_remote_moved_meanwhile_is_merged_then_pushed_without_force`, `::test_auto_deliver_off_leaves_main_and_remote_untouched`.
- **Notes:** ponytail: after merging a moved origin, the checks are not re-run on the merged result (BX-10 will cover this with the fresh-clone check).
