# M10 — Final integration & validation

**Purpose:** Prove the whole factory works on real models, on more than one OS, under load and within the competition rules, and rehearse the buildathon.
**Sources:** Prompt 1 ("independently executable without Claude Code", portable, no OS assumptions); the completion criteria of Prompts 3–7.
**Tasks:** [../tasks/module-10-final-integration-validation.md](../tasks/module-10-final-integration-validation.md)
**Status:** Not started. Three tasks are blocked on the organizers' models.

## Functionality
- Real-model end-to-end runs on Python and Node fixture repositories.
- Prompt and JSON-handling tuning against the official models, with measured failure rates.
- An endurance test with the mock provider: resource usage stays bounded and nothing deadlocks.
- Setup verified from a fresh clone on Windows and on Linux or macOS.
- A compliance check: no prohibited or paid models, nothing hardcoded, runs without Claude Code.
- Operator documentation (runbook, troubleshooting).
- A full regression run.
- A buildathon dry run with a change request in the middle.

## Dependencies
Every other module. **M02-T18 (official models and credentials) is the hard external dependency.**

## Completion criteria
Every M10 task is `[x]`, with reports saved under `specification/validation/`. FactoryX is then declared buildathon-ready.
