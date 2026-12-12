# Architecture

This describes the code **as it is today** (verified 2026-12-11), then the components still planned, then the decision log.

## Current layout

```
factoryx/
  __main__.py              entrypoint: JSON logging + uvicorn (lifespan runs orchestrator start/shutdown)
  config.py                Settings from env/.env; reloadable .env (real env wins)
  errors.py                FactoryError hierarchy: stable code + HTTP status + details
  events.py                EventBus (JSONL log + thread-safe WS fan-out), JSON log formatter
  core/
    lifecycle.py           project + task state machines (pure rules)
    orchestrator.py        single authority: phase driver, scheduler, agent dispatch, recovery,
                           pause/resume/cancel, shutdown, config reload, instance lock
    phases.py              phase handlers: ANALYZING, PLANNING, EXECUTING, INTEGRATING
    contracts.py           TaskContract (agent input) + output schemas (Analysis, Plan, Code)
  agents/
    roles.py               agent registry: analyst, planner, coder, tester
    runner.py              run_agent (prompt → provider → validated output); plain and workspace tasks
  providers/
    registry.py            model registry config, FREE_ONLY eligibility, allowlist, budgets, version + diff
    adapters.py            OpenRouter / Groq / NVIDIA / Ollama / generic / mock adapters; error classification
    router.py              ModelRouter (the single model interface): complexity routing, fallback with request
                           transfer, backoff + jitter, circuit breakers, rate limits, budgets, catalogue refresh, stats
    context.py             token optimization: estimation, dedupe, relevant files, fitting, summarization
  storage/
    store.py               SQLite (WAL): projects, tasks, events, model_calls; migrations
  workspace/
    git.py                 integration branch, task worktrees, safe change application, merges
  api/
    app.py                 FastAPI REST + /ws; error envelope; lifespan wiring
scripts/                   setup.sh, setup.ps1, spec_progress.py
tests/                     pytest: units, router, orchestrator, API, workspace and reload (58 tests)
specification/             this roadmap
```

Runtime dependencies: `fastapi`, `uvicorn[standard]`, `pydantic`, `httpx`. Dev dependency: `pytest`. The `git` CLI must be on PATH.

## Runtime flow

```
HTTP/WS client ──► api/app.py ──► Orchestrator (sole writer of state)
                                     │
             ┌───────────────────────┼──────────────────────────────┐
             ▼                       ▼                              ▼
       phase driver (1/project)  scheduler: run_phase_tasks     reload_config
       ANALYZING → PLANNING →    deps + semaphore + retries     validate → swap
       EXECUTING → INTEGRATING   atomic claim per task          registry
       → (TESTING: no handler → BLOCKED)
                                     │
                                     ▼  _execute(task)
                        role.workspace? ──no──► run_plain_task ──► ModelRouter
                             │yes                                   │ classify complexity, budgets,
                             ▼                                      │ FREE_ONLY re-check per attempt,
                                                                    │ rank, fallback, backoff, breakers
                        run_code_task:                              ▼
                        worktree from integration tip      provider adapters (OpenRouter, Groq,
                                                           NVIDIA, Ollama, generic, mock)
                        → read files (bounded)
                        → agent → safe apply → commit
                        → serialized merge (per-repo lock)
                                     │
                                     ▼
                     Store: state change + event in one transaction
                                     │
                                     ▼
                     EventBus.publish → logs/events.jsonl + WS subscribers
```

## Data model (SQLite, schema v4)

| Table | Holds |
|---|---|
| `projects` | id, name, repo_path, requirement, confidential, status (phase), resume_phase, error (JSON), workspace (JSON: base_commit, branch, path) |
| `tasks` | id, project_id, phase, role, title, contract (JSON), status, attempts, model_id, result (JSON), evidence (JSON), error (JSON) |
| `events` | append-only: ts, project_id, task_id, type, actor (`system`, `orchestrator`, `agent:<role>`, `human:<name>`), data |
| `model_calls` | every request: ts, project, task, role, provider, model, complexity, eligibility basis, prompt/completion/cached tokens, tokens_estimated (ACTUAL vs ESTIMATED), duration, ok, error_kind, error, output_valid, mock |

Planned tables: `worktrees` (M04-T04), `attempts`, `processes`, `test_runs` (M04-T22, M05-T02), `specifications` and `change_requests` (M03-T06, M06-T01), `model_state` for enable/disable (M02-T24). Router runtime state (circuits, cooldowns, minute windows, catalogue) is in memory and rebuilt after a restart; daily limits and history come from `model_calls`.

## State machines

- **Project:** `IDLE → ANALYZING → PLANNING → EXECUTING → INTEGRATING → TESTING → REVIEWING → DELIVERING → COMPLETED`.
  - **Loops:** TESTING→EXECUTING and REVIEWING→EXECUTING.
  - **Holds:** PAUSED and BLOCKED, which resume to `resume_phase`.
  - **Terminal:** FAILED, CANCELLED and COMPLETED.
- **Task:** `pending → running` (atomic claim only) `→ done | failed | blocked | cancelled | pending (release)`.
  - `done` requires evidence.
  - `failed → pending` is bounded by the retry budget, except for operator overrides (D4).
  - Planned for M05: a `verified` / `unverified` quality status per task.

## Components still to come

| Component | Module | Fits in |
|---|---|---|
| Process execution service | M04-T10 | `workspace/process.py`; `git()` re-based onto it |
| Toolchain discovery | M04-T11 | `workspace/discovery.py`; reused by the analyst and tester |
| Test runner and reports | M04-T15, M05-T02 | Tester role + `test_runs` |
| TESTING, REVIEWING, DELIVERING handlers | M05, M08 | `core/phases.py` |
| Specification and change-request engine | M03-T05/T06, M06 | new `core/spec.py`, `core/changes.py` |
| Enable/disable models, `models check` | M02-T24, M02-T17 | `providers/router.py` + API |
| Reporting adapter | M08-T04 | `reporting/` |
| Dashboard | M07 | `frontend/` (React/Vite), served by FastAPI |

## Decision log

| # | Decision | Why | Status |
|---|---|---|---|
| D1 | One process, SQLite with one connection and a lock, and an OS instance lock per workspace | Simple and portable, with no duplicate orchestrators; enough for a single-machine factory | Active |
| D2 | A state change and its event are written in one transaction | Guarantees "every transition generates an event" | Active |
| D3 | No usable model → project BLOCKED, the task is released without using an attempt, and resume is refused until a model exists | Config problems need a person to fix them, not retries | **Approved by operator** |
| D4 | Operators may override a task even after its retries are exhausted; `actor` and `reason` are required and the action is audited | Operators need an escape hatch | **Approved by operator** |
| D5 | Agents return whole files; they may only rewrite files whose full content they were shown; changes are all-or-nothing | Free models are unreliable at producing diffs; prevents destroying unseen code | Active |
| D6 | Agent commits use `--no-verify` (repository hooks are skipped) | Repository code must never run implicitly; TESTING runs it deliberately | Active. Operator may revisit |
| D7 | A config reload can only narrow choices; competition and paid-model settings are fixed for the process lifetime | A running task can't be switched to a paid or incompatible model | Active |
| D8 | ~~OpenAI-compatible only~~ → one adapter per provider kind (OpenRouter, Groq, NVIDIA, Ollama, generic, mock), built from each provider's documented contract; anything undocumented is treated as unknown | Prompt 3 | Active (replaced 2026-12-11) |
| D9 | A phase without a handler blocks the project with an explicit reason | Never fake execution | Active |
| D10 | Conflicts are handled today by retrying the task from the new integration tip | Simple and correct; a conflict-resolution agent (M04-T18) comes later | Interim |
| D11 | Task worktrees are deleted after every attempt, including failed ones | Interim simplification; Prompt 3 asks to keep failed ones (M04-T05) | **To change** |
| D12 | FREE_ONLY eligibility comes from four sources: allowlist, provider pricing (OpenRouter), a local provider, or operator attestation. Attestation is accepted only where the provider publishes no pricing. Anything unverifiable is blocked, and names are never used as evidence | Prompt 3 strict free-model enforcement | Active |
| D13 | Budget exhaustion (shared, project, task, role) blocks the project without using up a retry, like D3. Hitting a per-model limit means falling back to another model instead | Budgets are operator decisions | Active |
| D14 | "Unknown" is not "blocked" for availability: a provider with no model listing (e.g. NVIDIA) keeps its models usable. It **is** blocked for free eligibility when the provider publishes pricing (D12) | Don't invent provider capabilities, but don't disable useful providers either | Active |
| D15 | Router state (circuits, cooldowns) lives in memory; history and daily usage come from the DB | Simple; after a restart a recovering provider gets a fresh try | Active |
