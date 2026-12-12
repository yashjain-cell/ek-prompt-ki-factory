# M01 — Core foundation: tasks

Spec: [../modules/01-core-foundation.md](../modules/01-core-foundation.md). Sources: Prompt 1 (architecture, engineering rules) and Prompt 2.

### [x] M01-T01 — Python package and server entrypoint
- **Description:** Installable `factoryx` package (FastAPI, Pydantic, httpx, uvicorn), started with `python -m factoryx`.
- **Outcome:** The server starts and answers `/api/health`.
- **Depends on:** —
- **Verification:** Real-process smoke runs (the server was started and queried over HTTP, including a restart). Every API test boots the app lifespan.

### [?] M01-T02 — Portable setup and startup scripts
- **Description:** One-command setup on Windows and POSIX: create the venv, install, copy the example config.
- **Outcome:** A fresh clone runs with two commands on any OS.
- **Depends on:** M01-T01
- **Verification:** —
- **Notes:** `scripts/setup.sh` and `scripts/setup.ps1` exist but **have never been run end to end**. Install was done by hand with `pip install -e`. There's no start script, and nothing yet builds or serves the frontend (M07-T16). End-to-end verification belongs to M10-T05.

### [x] M01-T03 — Configuration management
- **Description:** All settings come from environment variables or `.env`. Settings are validated, and paid models are refused in competition mode. No secrets or model ids in code.
- **Outcome:** Misconfiguration fails fast with a clear error.
- **Depends on:** —
- **Verification:** `tests/test_units.py::test_registry_policy_basics` (settings validation), `tests/test_workspace_and_reload.py::test_dotenv_reload_semantics`.

### [x] M01-T04 — SQLite persistence with schema versioning and migrations
- **Description:** Projects, tasks, events and model calls are persisted. `user_version` tracks the schema, upgrades run automatically, and an unknown schema is refused.
- **Outcome:** State survives restarts; an old database is upgraded in place.
- **Depends on:** —
- **Verification:** `tests/test_units.py::test_schema_version_guard`, `tests/test_workspace_and_reload.py::test_schema_migration_v2_to_latest`.

### [x] M01-T05 — Project lifecycle state machine
- **Description:** IDLE → ANALYZING → PLANNING → EXECUTING → INTEGRATING → TESTING → REVIEWING → DELIVERING → COMPLETED, plus PAUSED, BLOCKED, FAILED and CANCELLED, with loops from TESTING and REVIEWING back to EXECUTING.
- **Outcome:** Illegal transitions are rejected with `invalid_transition`.
- **Depends on:** M01-T04
- **Verification:** `tests/test_units.py::test_project_lifecycle_rules`, `tests/test_orchestrator.py::test_full_lifecycle_to_completed`.

### [x] M01-T06 — Task state machine: evidence required, bounded retries
- **Description:** pending → running → done/failed/blocked/cancelled. `done` requires evidence. Retries are bounded by `FACTORYX_MAX_RETRIES`.
- **Outcome:** No task is completed without evidence, and no task retries forever.
- **Depends on:** M01-T04
- **Verification:** `tests/test_units.py::test_store_transitions_write_events_atomically`, `tests/test_orchestrator.py::test_retry_then_success_and_retry_budget`.

### [x] M01-T07 — Every state transition emits an event in the same transaction
- **Description:** The state change and its event row are written in one SQLite transaction.
- **Outcome:** No state change can be persisted without its event.
- **Depends on:** M01-T05, M01-T06
- **Verification:** `tests/test_units.py::test_store_transitions_write_events_atomically` (asserts the event count).

### [?] M01-T08 — Event bus: JSONL activity log and live fan-out
- **Description:** Persisted events are appended to `logs/events.jsonl` and pushed to WebSocket subscribers. The bus is thread-safe; a slow client has its oldest events dropped and never blocks the engine.
- **Outcome:** There's a live and a durable activity trail.
- **Depends on:** M01-T07
- **Verification:** `tests/test_api.py::test_http_lifecycle_and_ws_disconnect` (live delivery), `tests/test_units.py` (none for the JSONL file).
- **Notes:** Fan-out and JSONL writing work, and the JSONL file was checked in the smoke run. **The slow-client drop-oldest behaviour has no test.**

### [x] M01-T09 — Structured JSON process logging
- **Description:** Process and uvicorn logs are written as JSON lines on stderr.
- **Outcome:** Logs can be parsed by machines.
- **Depends on:** —
- **Verification:** Manual: the server logs from the real-process smoke runs were JSON lines.

### [x] M01-T10 — Structured error handling
- **Description:** Every API error is `{"error": {code, message, details}}` with a stable code. Tasks and projects store failures in the same structure.
- **Outcome:** Clients can handle errors by code.
- **Depends on:** —
- **Verification:** `tests/test_api.py::test_structured_errors`.

### [x] M01-T11 — Orchestrator as single authority with a phase driver
- **Description:** All state changes go through `Orchestrator`. There's one driver per project, and each phase handler is idempotent.
- **Outcome:** The API and agents never write state directly.
- **Depends on:** M01-T05
- **Verification:** `tests/test_orchestrator.py::test_full_lifecycle_to_completed`, `tests/test_orchestrator.py::test_duplicate_execution_prevented`.

### [x] M01-T12 — Recovery after restart
- **Description:** After a crash, tasks left running are re-queued and the crashed attempt counts. After a graceful shutdown, the attempt is refunded. Active projects are driven again on start.
- **Outcome:** The factory continues where it left off.
- **Depends on:** M01-T11
- **Verification:** `tests/test_orchestrator.py::test_crash_recovery`, `tests/test_orchestrator.py::test_graceful_shutdown_then_restart_resumes`, plus a manual kill-and-restart smoke run.

### [x] M01-T13 — Duplicate execution prevention
- **Description:** Tasks are claimed with an atomic `pending→running` update. There's one driver per project, and an OS lock file allows a single orchestrator per workspace.
- **Outcome:** No task ever runs twice at the same time.
- **Depends on:** M01-T11
- **Verification:** `tests/test_orchestrator.py::test_duplicate_execution_prevented`, `tests/test_units.py::test_instance_lock`, plus a real-process check (a second instance was refused).

### [x] M01-T14 — Configurable concurrency limit
- **Description:** A global semaphore, `FACTORYX_MAX_CONCURRENCY`, bounds agent executions.
- **Outcome:** No more than N agents run at once.
- **Depends on:** M01-T11
- **Verification:** `tests/test_orchestrator.py::test_concurrency_limit`.

### [x] M01-T15 — Cancellation
- **Description:** Cancelling a project stops in-flight agent calls and sets open tasks to cancelled. An operator can also cancel a single running task.
- **Outcome:** Cancel takes effect immediately and leaves consistent state.
- **Depends on:** M01-T11
- **Verification:** `tests/test_orchestrator.py::test_cancel_stops_running_agent`, `tests/test_orchestrator.py::test_human_cancel_of_running_task`.

### [x] M01-T16 — Graceful shutdown
- **Description:** On shutdown, dispatching stops, in-flight work gets up to `FACTORYX_SHUTDOWN_TIMEOUT` to finish, then the rest is interrupted with its attempt refunded. Phases are left as they are.
- **Outcome:** Shutting down never loses work or burns attempts.
- **Depends on:** M01-T12
- **Verification:** `tests/test_orchestrator.py::test_graceful_shutdown_then_restart_resumes`. The API tests exercise the lifespan shutdown.
- **Notes:** Ctrl-C/SIGTERM handling in a real process hasn't been exercised by hand (the smoke runs used a hard kill). It goes through uvicorn's standard lifespan shutdown.

### [x] M01-T17 — Pause and resume
- **Description:** Pause stops new dispatching while in-flight agents finish and keep their results. Resume returns to the stored phase.
- **Outcome:** Work is neither lost nor redone.
- **Depends on:** M01-T11
- **Verification:** `tests/test_orchestrator.py::test_pause_keeps_inflight_result_and_resume_continues`.

### [x] M01-T18 — Backend REST API
- **Description:** Endpoints for projects (create, start, pause, resume, cancel), tasks, events, models, agents, usage and config.
- **Outcome:** The full lifecycle can be driven over HTTP.
- **Depends on:** M01-T11
- **Verification:** `tests/test_api.py::test_http_lifecycle_and_ws_disconnect`.

### [x] M01-T19 — WebSocket event stream; dashboard disconnect never stops execution
- **Description:** `/ws` is a read-only stream. A client disconnecting only removes its own subscription.
- **Outcome:** Closing the UI has no effect on execution.
- **Depends on:** M01-T08
- **Verification:** `tests/test_api.py::test_http_lifecycle_and_ws_disconnect` (disconnects mid-run, and the project still finishes).

### [x] M01-T20 — Health monitoring
- **Description:** `/api/health` reports ok, degraded or down, with database, orchestrator, models, providers, git availability and recent failures.
- **Outcome:** Operators can see at a glance whether the factory can work.
- **Depends on:** M01-T18
- **Verification:** `tests/test_api.py::test_health_degraded_without_models`, `tests/test_api.py::test_http_lifecycle_and_ws_disconnect`.

### [?] M01-T21 — Auditable human intervention, including overrides after retries run out
- **Description:** Every human action needs `actor` and `reason` and is logged as `human:<actor>`. A task override is allowed even after its retries are exhausted (approved decision D4).
- **Outcome:** Every intervention can be traced.
- **Depends on:** M01-T18
- **Verification:** `tests/test_orchestrator.py::test_human_cancel_of_running_task`, `tests/test_api.py::test_http_lifecycle_and_ws_disconnect` (actor recorded).
- **Notes:** The behaviour is in place. **There's no test for overriding a task whose retries are exhausted.** Add one to verify.

### [x] M01-T22 — Unit and integration test suite
- **Description:** pytest suite covering state machines, storage, the orchestrator, the API, providers and git, with no external keys needed.
- **Outcome:** 58 tests pass (about 30–80s on Windows, run on 2026-12-11).
- **Depends on:** —
- **Verification:** `python -m pytest` → 58 passed.
