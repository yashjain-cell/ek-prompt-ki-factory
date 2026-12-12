# Task tracking

One file per module. Each task is a heading in this exact format, which `scripts/spec_progress.py`
parses to compute `../progress.md`:

```
### [x] M04-T07 — Title
```

## Status legend

| Mark | Meaning | Counts as |
|---|---|---|
| `[x]` | Completed **and verified**: an automated test or a recorded manual check proves it | verified |
| `[?]` | Partially implemented, or implemented but not yet verified. The task notes say what works and what remains | implemented, not verified |
| `[~]` | In progress | not done |
| `[ ]` | Pending | not done |
| `[!]` | Blocked on something outside the codebase (organizer input, credentials) | not done |

A task is only marked `[x]` once its **Verification** line names the test or check that proves it.
Having the file or function in place isn't enough.

## Task fields

- **Description:** what has to be built.
- **Outcome:** what is observably true once it's done.
- **Depends on:** other tasks, as `Mxx-Tyy`.
- **Verification:** how it's proven, normally a pytest node id.
- **Notes:** for `[?]` tasks, what already works and what remains.

## Updating

1. Change the mark in the task heading. Fill in **Verification** before setting `[x]`.
2. Run `python scripts/spec_progress.py` and paste its output into `../progress.md`.
3. Update the module's row in `../plan.md`.

## Files

| Module | File |
|---|---|
| M01 Core foundation | [module-01-core-foundation.md](module-01-core-foundation.md) |
| M02 Model intelligence | [module-02-model-intelligence.md](module-02-model-intelligence.md) |
| M03 Agent orchestration & task engine | [module-03-agent-orchestration.md](module-03-agent-orchestration.md) |
| M04 Git execution & integration | [module-04-git-execution-integration.md](module-04-git-execution-integration.md) |
| M05 Quality & self-healing | [module-05-quality-self-healing.md](module-05-quality-self-healing.md) |
| M06 Change request engine | [module-06-change-request-engine.md](module-06-change-request-engine.md) |
| M07 Dashboard & observability | [module-07-dashboard-observability.md](module-07-dashboard-observability.md) |
| M08 Delivery & competition reporting | [module-08-competition-reporting.md](module-08-competition-reporting.md) |
| M09 Security & recovery | [module-09-security-recovery.md](module-09-security-recovery.md) |
| M10 Final integration & validation | [module-10-final-integration-validation.md](module-10-final-integration-validation.md) |
