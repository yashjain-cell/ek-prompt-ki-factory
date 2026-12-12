# M06 — Change request intelligence engine: tasks

Spec: [../modules/06-change-request-engine.md](../modules/06-change-request-engine.md). Source: Prompt 6 (all sections); Prompt 1 objective 9.

Nothing in this module is implemented yet.

### [ ] M06-T01 — Change request entity and API
- **Description:** A `change_requests` table (id, project, text, actor, status, created, resulting specification version) and the endpoint `POST /api/projects/{id}/change-requests`. Change requests are accepted in any active phase and while paused. Each one is stored separately from the original requirement.
- **Outcome:** Prompt 6, steps 1–2.
- **Depends on:** M03-T06
- **Verification:** API test: a change request is stored and evented while the project keeps running.

### [ ] M06-T02 — Specification versioning and traceability
- **Description:** Every change request produces a new immutable specification version. The links requirement → task → commit → test run are kept and can be queried.
- **Outcome:** Prompt 6: "maintain versioned specifications … traceable relationship between requirements, tasks, code changes and tests".
- **Depends on:** M03-T06, M04-T22, M05-T02
- **Verification:** Test: trace a requirement through to its commits and test runs.

### [ ] M06-T03 — Impact analysis
- **Description:** Compare the old and new specification and find the requirements that were added, changed or removed. Map them to impacted tasks, files and dependencies using task requirement links, the files tasks declared, the files they actually changed, and the dependency graph. Decide which work to **preserve**, which is **obsolete**, which needs **rework**, and what is **new**. An LLM proposes the analysis; a deterministic check validates it against the actual task and file data.
- **Outcome:** Prompt 6, steps 3–8.
- **Depends on:** M06-T02, M03-T08
- **Verification:** Unit tests on fixture plans: a change touching one feature marks only that feature's tasks.

### [ ] M06-T04 — Pause only the affected work
- **Description:** Pause (or cancel, if obsolete) only the tasks that are impacted, including running agents. Unaffected tasks keep running.
- **Outcome:** Prompt 6, steps 11 and 13: "never restart the entire project unnecessarily".
- **Depends on:** M06-T03, M03-T15
- **Verification:** Test: while several agents run, a change request pauses one of them and the others finish.

### [ ] M06-T05 — Apply the task diff and update the dependency graph
- **Description:** Add new tasks, cancel obsolete ones (with a reason), re-prioritize, and rework impacted tasks. Verified work is preserved. Uncommitted work in affected worktrees is kept as a preserved worktree (M04-T05), never discarded.
- **Outcome:** Prompt 6, steps 9–10, and "do not discard uncommitted changes".
- **Depends on:** M06-T03, M03-T14, M04-T05
- **Verification:** Integration test: verified tasks stay done; obsolete ones are cancelled; new ones are scheduled with correct dependencies.

### [ ] M06-T06 — Agent reassignment
- **Description:** Agents freed by cancelled or paused tasks are given to ready tasks, through the scheduler.
- **Outcome:** Prompt 6, step 12.
- **Depends on:** M06-T05
- **Verification:** Covered by the M06-T10 scenario test.

### [ ] M06-T07 — Impacted tests and regression run
- **Description:** After the change is implemented, run the tests linked to impacted requirements, plus the full regression suite.
- **Outcome:** Prompt 6, step 14.
- **Depends on:** M05-T01, M06-T02
- **Verification:** Test: impacted tests are selected and run.

### [ ] M06-T08 — Change impact report
- **Description:** A per-change-request report: requirement diff, impacted, preserved, cancelled and new tasks, affected files, tests run and their results, and the final status.
- **Outcome:** Prompt 6, step 15.
- **Depends on:** M06-T03, M06-T07
- **Verification:** Snapshot test.

### [ ] M06-T09 — Change request events
- **Description:** Events for: change request received, impact analysis started, impact analysis completed, tasks added, tasks cancelled, tasks reprioritized, agents reassigned, execution resumed, and change request verified.
- **Outcome:** Prompt 6: dashboard events.
- **Depends on:** M06-T01
- **Verification:** Event sequence asserted in the M06-T10 test.

### [ ] M06-T10 — Scenario test: change request during multi-agent execution
- **Description:** Several agents are running when a change request arrives. Show that the unaffected tasks continue and complete, and only the impacted ones are re-planned.
- **Outcome:** Prompt 6: "demonstrate that unaffected tasks continue and only impacted tasks are replanned".
- **Depends on:** M06-T04, M06-T05
- **Verification:** The scenario test passes.
