# M05 — Quality assurance & self-healing

**Purpose:** Prove the integrated work is correct, safe and reviewed, and repair it automatically within strict limits.
**Sources:** Prompt 5 (all); Prompt 1 objective 8.
**Tasks:** [../tasks/module-05-quality-self-healing.md](../tasks/module-05-quality-self-healing.md)
**Status:** Not started. Projects currently stop at `BLOCKED @ TESTING`.

## Functionality
- **TESTING phase:** runs the discovered unit, integration and API tests, build, lint, type-check, and browser tests where the repository already has them. Every result is a stored `test_run` produced by real execution.
- **REVIEWING phase:**
  - An independent Code Reviewer gets the diff, specification, criteria and conventions, but not the developer's own claims.
  - A Security Auditor runs deterministic scans first, then an LLM review.
  - Findings have severities.
- **Self-healing:**
  1. Capture the real error.
  2. Identify the affected files.
  3. Diagnose the root cause (Debugging Engineer).
  4. Create a repair task (Bug Fix role).
  5. Fix it in an isolated worktree.
  6. Re-run the failed check, then the regression suite.
  7. Record the outcome.
  
  This uses the existing TESTING→EXECUTING and REVIEWING→EXECUTING loops. Repairs are capped per failure signature and per project.
- **Quality gates:** a task becomes VERIFIED only when its criteria have evidence, its tests pass, build and lint pass where they apply, critical findings are resolved, and the work is integrated. Otherwise it's UNVERIFIED or BLOCKED.
- **Quality report:** auditable, in JSON and Markdown.

## Dependencies
M04-T10, T11 and T15 (process service, discovery, tester); M03-T04 and T06 (knowledge summary and specification, used by the reviewer); M09-T02 (redaction before code goes to the auditor and reviewer models).

## Verification
Fixture repositories with planted failing tests, lint errors, a hardcoded key and an injection pattern. Scenario tests for repair success, repair limits, a crash in the middle of a repair, and a critical finding blocking delivery.

## Completion criteria
A project on a fixture repository goes TESTING → (repair loop) → REVIEWING → DELIVERING using the mock provider, with an auditable quality report, and every failure scenario test passes.
