# M01 — Core foundation

**Purpose:** The runtime backbone: configuration, persistence, the two state machines, the orchestrator as the single authority, events, the API and WebSocket, health, recovery and shutdown.
**Sources:** Prompt 1 (architecture, engineering rules), Prompt 2.
**Tasks:** [../tasks/module-01-core-foundation.md](../tasks/module-01-core-foundation.md)
**Status:** In progress. 19 of 22 tasks verified; the 3 open tasks are small verification gaps.

## Functionality
- Settings come from env and `.env` and are validated at startup.
- SQLite storage with schema versioning and automatic migrations.
- Project lifecycle `IDLE…COMPLETED` with PAUSED, BLOCKED, FAILED and CANCELLED, and loops from TESTING and REVIEWING back to EXECUTING.
- Task lifecycle with mandatory evidence and a retry budget.
- Orchestrator: one driver per project; dependency-aware, concurrency-bounded scheduling; atomic task claims; recovery after a crash or graceful stop; pause, resume and cancel; graceful shutdown.
- Events written in the same transaction as the state change, then published to a JSONL activity log and WebSocket subscribers.
- REST API with a structured error envelope; health endpoint.
- Every human action requires `actor` (and `reason` where it changes something), logged as `human:<actor>`.

## Technical notes
See [../architecture.md](../architecture.md). Key decisions: D1, D2, D3, D4, D9.

## Dependencies
None. Every other module builds on this one.

## Remaining work
1. A test for the event bus's slow-client drop-oldest behaviour and for JSONL contents (M01-T08).
2. A test for an operator overriding a task whose retries are exhausted (M01-T21).
3. Running the setup scripts end to end, and a start script (M01-T02, finished in M10-T04 and M07-T16).

## Verification
`python -m pytest` (58 tests) covers every `[x]` item; the task file names each test.

## Completion criteria
Every M01 task is `[x]`: the two missing tests are written and pass, and the setup scripts have been run from a clean checkout on at least one OS.
