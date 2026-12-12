# M08 — Delivery & competition reporting: tasks

Spec: [../modules/08-competition-reporting.md](../modules/08-competition-reporting.md). Sources: Prompt 1 objective 10 and the rule against hardcoding reporting endpoints; the DELIVERING phase (Prompt 2); the Documentation Engineer and Delivery Manager roles (Prompt 4); "view final report" (Prompt 7 §10).

Step 8 of the end-to-end path (2026-12-12) built the DELIVERING phase, the final report and the approved merge; reporting to the competition waits on the organizers' spec.

### [x] M08-T01 — DELIVERING phase handler
- **Description:** Produces the deliverable: the verified integration branch, a patch or bundle file, and the final report (M08-T02). Merging into a target branch is optional and happens **only with explicit human approval**, recorded as an intervention. Fast-forward or a normal merge only; never a force or reset.
- **Outcome:** A project can reach COMPLETED with a verifiable deliverable.
- **Depends on:** M05-T09, M08-T02
- **Verification:** Integration test: the project reaches COMPLETED; the target branch is unchanged until approval is given. Done: `tests/test_delivery.py::test_delivery_completes_with_patch_and_report_traced_to_stored_data` (COMPLETED; `changes.patch`, `report.json`, `report.md` under `FACTORYX_HOME/deliveries/<id>`; the user's HEAD and working tree unchanged), `::test_approved_merge_fast_forwards_the_users_branch`, `::test_approved_merge_into_a_diverged_branch_is_a_normal_merge`; API in `tests/test_api.py`; dashboard in `frontend/src/ui.test.tsx`.
- **Notes:** The deliverable is the integration branch (kept), a `git diff --binary` patch and the report; a `delivery.ready` event carries the paths. Approval: `POST /api/projects/{id}/merge {target_branch, actor, reason}`, only for COMPLETED projects, recorded as a `delivery.merged` human event. A branch not checked out is fast-forwarded with a compare-and-swap `update-ref`, or merged `--no-ff` in a temporary worktree (conflicts abort and change nothing). A branch checked out in the user's own tree is only fast-forwarded, only when that tree has no uncommitted changes; otherwise the user is told to merge it themselves. Names starting `factoryx/` are refused. Never force, never reset. **Live real-model run (2026-12-12):** a sample repo with a planted bug went ANALYZING → … → TESTING (failed) → repair → TESTING (passed) → REVIEWING (clean) → DELIVERING → COMPLETED in 88 s, 6 model calls, 11,467 actual tokens; both tasks VERIFIED; patch and report written.

### [?] M08-T02 — Final run report
- **Description:** JSON and Markdown report: requirement and every specification version, change requests, tasks with their evidence, the agents and models used, tokens (actual vs estimated, per model), test and quality results, commits, human interventions, timings, and any quality gaps left open. Every number comes from stored data.
- **Outcome:** Prompt 7 "view final report"; Prompt 1 "competition reporting" (local part).
- **Depends on:** M05-T10, M06-T08
- **Verification:** Snapshot test for a fixture run; every figure is traced to a database query. Done for tracing: `tests/test_delivery.py::test_delivery_completes_with_patch_and_report_traced_to_stored_data` compares the report's call count, tokens, test rounds, tasks, head commit, gate and human interventions with direct store/git queries. No snapshot file (ids and times change per run).
- **Notes:** `factoryx/core/report.py`: requirement, deliverable (branch, base, head, commits, patch), quality gate per task with criteria and evidence, tasks with evidence, models (calls, roles, tokens actual vs estimated, mock), test rounds, reviews, repairs with diagnoses, human interventions, time per phase, and open gaps (non-VERIFIED tasks, checks that couldn't run, minor findings). `GET /api/projects/{id}/report` (`?format=md`) builds it live; the delivery writes a copy. Partial: specification versions and change requests are reported as "not tracked yet" until M03-T06 and M06 exist.

### [x] M08-T03 — Obtain the competition reporting specification
- **Description:** Get the endpoint, authentication, payload schema, when reports are due (final only, or periodic), and the required fields from the organizers.
- **Outcome:** The adapter is built against the real contract.
- **Depends on:** organizers
- **Verification:** The spec is written down in `modules/08-competition-reporting.md`.
- **Notes:** Received 2026-12-12 (Factory Floor reporting guide). Recorded in `../buildathon-compliance.md` § Factory Floor reporting contract.

### [ ] M08-T04 — Configurable reporting adapter, independent of any one format
- **Description:** A reporter interface with a `file` sink (always on) and an HTTP sink. The endpoint, auth header name and secret come from env, and the payload mapping from config. It retries with backoff and offers a dry-run mode. It never sends fields the mapping doesn't define.
- **Outcome:** Reporting can be wired up in minutes once the spec arrives.
- **Depends on:** M08-T02
- **Verification:** Tests: the file sink writes the report; the HTTP sink posts the mapped payload to a local test server; dry-run sends nothing.

### [x] M08-T05 — Implement the official competition reporting
- **Description:** Configure or extend M08-T04 for the official spec, including periodic progress reports if they're required.
- **Outcome:** Runs are reported exactly as the organizers require.
- **Depends on:** M08-T03, M08-T04
- **Verification:** `tests/test_floor.py` (pipeline, stage_change, human_intervention, usage totals, `done` exactly once and persisted across restarts, unreachable server and 400 never raise and are retried, status mapping, rate limit, app wiring). Live: the event endpoint accepted a heartbeat with 202 on 2026-12-12.
- **Notes:** `factoryx/reporting/floor.py`; on when `FACTORY_FLOOR_URL` is set. Every message is also written to `FACTORYX_HOME/logs/floor.jsonl`. `done` is sent at COMPLETED; BX-05 moves it after the push.

### [ ] M08-T06 — Documentation Engineer role
- **Description:** During DELIVERING, updates the repository's README and changelog for the delivered changes, on the integration branch, through the normal worktree, merge and verify path.
- **Outcome:** Prompt 4 role.
- **Depends on:** M04-T14, M08-T01
- **Verification:** Integration test: the docs change is merged and verified.

### [ ] M08-T07 — Delivery Manager role
- **Description:** Writes the delivery summary and release notes from the final report data. It doesn't invent anything; every claim cites evidence from the report.
- **Outcome:** Prompt 4 role.
- **Depends on:** M08-T02
- **Verification:** Test: every claim in the summary refers to a report entry.

### [x] M08-T08 — Hand-in trail in the delivered repository (buildathon BX-06/07/08/13)
- **Description:** With auto delivery on, before the merge and push, DELIVERING commits these into the delivered repository:
  - `factory-logs/`: every prompt and answer (`prompts.jsonl`, written per project by the agent runner), project events, model calls, check runs, tasks with contracts, results and evidence, Floor messages, and the run report;
  - `FACTORY.md`: how the factory works, how it tested its own work, the decisions it made and why (analyst open questions and risks, the plan, repairs), where it got stuck and what the humans did, and the cost;
  - a README section: the requirement and the delivered tasks with their quality-gate verdicts.
- **Verification:** `tests/test_auto_deliver.py::test_clone_then_auto_deliver_pushes_to_main_under_the_factory_name` checks all of these on the pushed `main`.
- **Notes:** `factoryx/core/trail.py`. The README is appended to, not rewritten by an agent (that is M08-T06). Open questions are recorded as "decided by proceeding with the most literal reading"; there is no ask-a-person flow yet (BX-12).
