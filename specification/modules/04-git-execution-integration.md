# M04 — Git execution & integration

**Purpose:** Let agents really change real repositories, safely: isolated worktrees, controlled process execution, real checks and tests, and an integration manager that merges only verified work.
**Sources:** Prompt 3 (all sections).
**Tasks:** [../tasks/module-04-git-execution-integration.md](../tasks/module-04-git-execution-integration.md)
**Status:** In progress. 8 of 24 tasks verified. Worktrees, safe change application, serialized merges, integration verification and merge-crash recovery work. **No commands other than git are executed yet, so nothing runs real tests.** That is the biggest gap against Prompt 3's completion criteria (#7, "run actual tests").

## Functionality
- **Worktree manager:**
  - **Built:** an integration branch per project and a worktree per task from the integration tip.
  - **Planned:** branch names that include the attempt (T03); persisted worktree records (T04); keeping failed worktrees under a retention policy (T05); a startup reconciliation sweep (T06).
  - The user's own repository is never touched (T07).
- **Process execution service (T10):**
  - Commands are argument arrays, never shell strings.
  - The working directory must be inside the task's workspace.
  - Timeouts, output capture with size caps, cancellation that kills the whole process tree, and a cap on concurrent processes.
  - A denylist of destructive operations; FactoryX secrets are scrubbed from the environment.
  - Every command is recorded in a `processes` table and as an event, with secrets redacted.
  - All git calls are re-based onto it.
- **Toolchain discovery (T11):** works for any language. A command is reported only when it was actually found, together with where it came from.
- **Developer flow (T12, T14):**
  1. Receive the contract and the repository knowledge summary.
  2. Read the relevant files.
  3. Apply changes safely (T08).
  4. Run the relevant checks, iterating within the attempt budget.
  5. Self-review against the acceptance criteria.
  6. Commit and return the full structured result (T13).
  
  Roles: Backend, Frontend, General and Bug Fix.
- **Tester (T15):** runs the discovered test commands and parses the results. Status is PASSED, FAILED, BLOCKED or NOT_RUN, and is never invented.
- **Integration manager:**
  - **Built:** serialized `--no-ff` merges with conflict detection (T16).
  - **Planned:** pre-merge checks for completion, ownership and base (T17); a conflict-resolution agent (T18); tests after the merge, producing a verified integration commit (T19).
- **Persistence (T22):** attempts, processes, test runs and integration results, with checkpoints.

## Technical notes
- **New modules:** `workspace/process.py` and `workspace/discovery.py`.
- **Tester role:** gains a run step through the process service.
- **New tables:** `worktrees`, `attempts`, `processes`, `test_runs`, added by schema migration v3→v4.
- **Unchanged:** decisions D5–D7 stay; D10 and D11 are replaced by T18 and T05.

## Dependencies
M01, M02, M03-T07 and T10 (file ownership and plan fields) for T17.

## Verification
Temporary local git repositories in every integration test. Fixture repositories (Python, Node, Make) for discovery and test runs. Process tests use small, cross-platform Python child scripts. Credentials are needed only for the opt-in T24.

## Completion criteria
Every task is `[x]` except T24, which follows M02-T18. Prompt 3's completion criteria 1–12 are demonstrated end to end on the mock provider, including running real tests in a fixture repository.
