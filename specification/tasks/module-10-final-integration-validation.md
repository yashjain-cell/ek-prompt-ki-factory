# M10 — Final integration & validation: tasks

Spec: [../modules/10-final-integration-validation.md](../modules/10-final-integration-validation.md). Source: Prompt 1 ("independently executable without Claude Code or another prohibited frontier model", portable setup); the completion criteria of Prompts 3–7.

### [!] M10-T01 — Real-model end-to-end runs on fixture repositories
- **Description:** With the official models (M02-T18), run complete projects from requirement to COMPLETED on at least a Python fixture repo and a Node fixture repo. Record tokens, durations, test results and the deliverable.
- **Outcome:** Proof that the whole factory works on real models.
- **Depends on:** M02-T18 (blocked: credentials), M05, M08-T01
- **Verification:** Reports from both runs are saved under `specification/validation/`.

### [!] M10-T02 — Tune prompts and output handling for real models
- **Description:** Adjust role prompts, JSON extraction or repair, and per-model settings based on how the real models actually behave. Measure the schema-validation failure rate per role and per model before and after.
- **Outcome:** A low invalid-output rate on the official models.
- **Depends on:** M02-T18, M10-T01
- **Verification:** Recorded failure rates before and after.

### [ ] M10-T03 — Concurrency and endurance test
- **Description:** Several projects and many tasks at once, using the mock provider. Check that memory, file handles, child processes, worktrees and database size stay bounded, and that nothing deadlocks.
- **Outcome:** Stable for a full buildathon session.
- **Depends on:** M02-T19, M05
- **Verification:** The endurance test script and its results are recorded.

### [ ] M10-T04 — Portable setup and start verified on a fresh clone
- **Description:** On Windows and on Linux or macOS: clone, run setup, start, open the dashboard, run a mock project. Fix anything the scripts get wrong.
- **Outcome:** Prompt 1: "portable setup and startup scripts"; "do not assume a particular operating system".
- **Depends on:** M01-T02, M07-T16
- **Verification:** A checklist with dates for each operating system.

### [ ] M10-T05 — Independence and policy compliance check
- **Description:** Confirm that runtime code calls no prohibited or paid model, that there are no hardcoded model ids, URLs or keys (grep plus config review), that the app runs without Claude Code installed, and that the competition-mode policy tests pass.
- **Outcome:** Prompt 1 compliance rules, verified.
- **Depends on:** M02-T03
- **Verification:** A compliance checklist with evidence.

### [?] M10-T06 — Operator documentation
- **Description:** README, configuration reference, runbook (start, stop, recover, reload config, handle BLOCKED projects), troubleshooting, and the onboarding steps for the organizers' models.
- **Outcome:** An operator can run FactoryX without reading the code.
- **Depends on:** all modules
- **Verification:** —
- **Notes:** The README covers setup, config, the API, guarantees, git workspaces and config reload for M01–M04. There's no runbook or troubleshooting guide yet.

### [ ] M10-T07 — Full regression
- **Description:** All backend and frontend tests pass, plus the opt-in real-provider tests once credentials exist.
- **Outcome:** A release candidate.
- **Depends on:** all modules
- **Verification:** Test run outputs recorded with dates.

### [!] M10-T08 — Buildathon dry run
- **Description:** A full rehearsal under competition conditions: official models only, competition mode on, reporting adapter live, using a requirement plus a change request in the middle of the run.
- **Outcome:** Ready for the buildathon.
- **Depends on:** M02-T18, M08-T05, M10-T01
- **Verification:** The dry-run report is saved.
