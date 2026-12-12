# M09 — Security & recovery (cross-cutting)

**Purpose:** Keep secrets and client code safe, keep agent-run commands contained, protect the control API, and make recovery complete, including child processes.
**Sources:** Prompt 1 engineering rules; Prompt 5 ("never upload secrets to external models"); Prompt 3 §3 and §8.
**Tasks:** [../tasks/module-09-security-recovery.md](../tasks/module-09-security-recovery.md)
**Status:** In progress (1 of 8 tasks verified).

## Already enforced elsewhere (not duplicated as tasks here)
| Control | Where | Verified by |
|---|---|---|
| Confidential projects use local providers only | M02-T23 | `test_no_model_blocks_without_burning_attempts` |
| FREE_ONLY gate: no paid, unverified or Claude/GPT models | M02-T02 | `test_free_only_eligibility_rules` |
| Destructive git safeguards; user repo untouched | M04-T07 | `test_pipeline_through_integration_on_real_git` |
| Change confinement: paths, full-content rule, all-or-nothing | M04-T08 | `test_path_and_overwrite_safety` |
| Single orchestrator per workspace | M01-T13 | `test_instance_lock` |
| Crash recovery of tasks and merges | M01-T12, M04-T21 | `test_crash_recovery`, `test_merged_work_is_recovered_not_redone` |

## Functionality in this module
- **Secrets:**
  - Verified to never appear in the database, logs, events or responses (T01).
  - Detected and redacted before any content goes to a non-local provider; secret files are never sent (T02).
- **API exposure:** bound to localhost by default (T03); optional token authentication (T04).
- **Recovery and containment:**
  - Orphaned child processes are cleaned up after a crash (T05).
  - Prompt-injection hardening: repository content is treated as untrusted data (T06).
  - A network and package-install policy applies to commands agents run (T07).
- **Self-review:** a security review of FactoryX itself before the buildathon (T08).

## Dependencies
M04-T10 (process service) for T05–T07; M02 for T02.

## Verification
Planted-secret fixtures, injection fixtures, API auth tests, and a simulated crash that leaves a child process behind.

## Completion criteria
Every M09 task is `[x]`, and the T08 review notes are recorded below with no open critical findings.

## Self-review notes
(to be filled in by M09-T08)
