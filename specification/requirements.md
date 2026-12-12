# Requirements catalog and traceability

Every requirement from `chatgpt-prompts.text` (Prompts 1–7), the operator-supplied **Prompt 3 "Multi-Model Intelligence Engine"** (2026-12-11), and the operator's model-configuration requirements (2026-12-11), each with an id, its current status and the tasks that deliver it. A requirement's status is derived from its tasks: all `[x]` gives `[x]`; any `[x]`/`[?]` gives `[?]`; none started gives `[ ]`; waiting only on outside input gives `[!]`.

Status as of **2026-12-11**, checked against the code and a full test run (58 passed).

## Prompt history: what was actually given to the implementer

| Prompt in file | Given to Claude Code? | What was built |
|---|---|---|
| 1 — Master instructions | Yes, verbatim | Milestone 1: foundation |
| 2 — Core architecture | Yes, verbatim | Milestone 2: orchestrator, lifecycle, recovery, API, WS, health |
| 3 (in file) — titled "Multi-Model Intelligence Engine", body = git execution and integration (tracked below as **P3G**) | **No.** The operator wrote "proceed to the next implementation milestone" | Claude's own "milestone 3": worktrees, coder/tester agents, serialized merges, INTEGRATING, safe config reload. This covers **part** of P3G; the gaps are in M04. |
| 3 (supplied 2026-12-11) — **"Multi-Model Intelligence Engine"**, real body (tracked below as **P3M**) | **Yes, verbatim** | M02: provider adapters, FREE_ONLY, routing, fallback, breakers, budgets, token optimization (2026-12-11) |
| 4 — Agents and task engine | **No** | Not started as a milestone; parts exist from milestones 2–3 (see M03) |
| 5 — QA and self-healing | No | — |
| 6 — Change requests | No | — |
| 7 — Dashboard | No | — |

The file's Prompt 3 has the model-engine title but a git-execution body. The operator later supplied the real model-engine Prompt 3. Both are kept: **P3G** (git execution, ids R3.xx, module M04) and **P3M** (model engine, ids RM.xx, module M02).

## P1 — Master instructions

| ID | Requirement | Status | Tasks |
|---|---|---|---|
| R1.01 | Autonomous development from requirement to delivery | [?] | M03, M04, M05, M08-T01 |
| R1.02 | Multiple models working concurrently on different tasks | [?] | M01-T14 [x], M03-T11 |
| R1.03 | Automatic model selection by task complexity and capability | [x] | M02-T06, M02-T07 |
| R1.04 | Automatic model/provider fallback on quota exhaustion or failure | [x] | M02-T08, M02-T11 |
| R1.05 | Strict free-model-only execution during competition | [x] | M02-T02, M02-T03 |
| R1.06 | Token optimization and context management | [?] | M02-T13, M02-T14, M02-T15 [x]; M02-T16 (explicit prompt caching) |
| R1.07 | Real-time web dashboard for observability and control | [ ] | M07 |
| R1.08 | Autonomous testing, code review, security checks, defect repair | [ ] | M05 |
| R1.09 | Change requests mid-execution without restarting | [ ] | M06 |
| R1.10 | Persistent state, checkpoints, recovery, competition reporting | [?] | M01-T04 [x], M01-T12 [x], M04-T22, M08 |
| R1.11 | Backend: Python, FastAPI, AsyncIO, Pydantic, SQLite, WebSockets | [x] | M01-T01, M01-T04, M01-T19 |
| R1.12 | Frontend: React, TypeScript, Vite, Material UI | [ ] | M07-T02 |
| R1.13 | Git and git worktrees | [x] | M04-T01 |
| R1.14 | Provider adapters for OpenAI-compatible APIs | [x] | M02-T01 (other API types: M02-T04) |
| R1.15 | Structured JSON logs | [x] | M01-T09 |
| R1.16 | Configurable local workspace | [x] | M01-T03 (`FACTORYX_HOME`) |
| R1.17 | Portable setup and startup scripts | [?] | M01-T02, M07-T16, M10-T04 |
| R1.18 | Minimal dependencies; no Docker, cloud or paid services | [x] | M01-T01 (fastapi, uvicorn, pydantic, httpx) |
| R1.19 | Don't assume an OS or hardware | [?] | Verified only on Windows; M10-T04 |
| R1.20 | Secrets in environment variables | [?] | M01-T03 [x], M09-T01 |
| R1.21 | Never hardcode API keys, model names, provider URLs or reporting endpoints | [?] | M02-T01 [x], M08-T04 |
| R1.22 | Configurable model registry | [x] | M02-T01 |
| R1.23 | Never silently use paid models | [x] | M02-T02 |
| R1.24 | Never use Claude or GPT as competition runtime models | [x] | M02-T02 |
| R1.25 | Distinguish actual token usage from estimates | [x] | M02-T14 |
| R1.26 | Never fabricate remaining quota or progress | [?] | M02-T11 [x] (quota only as reported); M03-T13 (progress) |
| R1.27 | Never claim a test passed unless it really ran | [ ] | M04-T15, M05-T02 (no tests are run yet) |
| R1.28 | Never mark a task complete without evidence | [x] | M01-T06 |
| R1.29 | Isolated git worktrees for concurrent coding agents | [x] | M04-T01 |
| R1.30 | Prevent conflicting changes and uncontrolled merges | [?] | M04-T16 [x], M03-T10, M04-T17 |
| R1.31 | Bounded concurrency, retry limits, execution budgets | [?] | M01-T14 [x], M01-T06 [x], M02-T13 [x] (token budgets), M03-T12 (time budgets) |
| R1.32 | Persist all important task and execution state | [?] | M01-T04 [x], M04-T04, M04-T22 |
| R1.33 | Human intervention explicit and auditable | [?] | M01-T21, M07-T13 |
| R1.34 | Never upload confidential client code or data to external providers | [?] | M02-T23 [x], M09-T02 |
| R1.35 | No destructive git operations without safeguards | [x] | M04-T07 |
| R1.36 | Incremental milestones: explain, implement, test, fix, verify, document, report | [x] | Process; tracked in this specification |
| R1.37 | Configurable adapters where competition or model details are missing; document what's missing | [?] | M02-T18, M08-T03, M08-T04 |
| R1.38 | Runs independently of Claude Code and any prohibited model | [?] | M10-T05 (runtime has no Claude dependency; not yet formally checked) |

## P2 — Core architecture

| ID | Requirement | Status | Tasks |
|---|---|---|---|
| R2.01 | Factory orchestrator | [x] | M01-T11 |
| R2.02 | Execution lifecycle manager (IDLE…COMPLETED + PAUSED/BLOCKED/FAILED/CANCELLED) | [x] | M01-T05 |
| R2.03 | Agent registry | [x] | M03-T01 |
| R2.04 | Task registry | [x] | M01-T06 |
| R2.05 | Persistent SQLite storage | [x] | M01-T04 |
| R2.06 | Event and activity logging | [?] | M01-T07 [x], M01-T08 |
| R2.07 | Configuration management | [x] | M01-T03 |
| R2.08 | Backend REST APIs | [x] | M01-T18 |
| R2.09 | WebSocket event infrastructure | [x] | M01-T19 |
| R2.10 | Health monitoring | [x] | M01-T20 |
| R2.11 | All task states persisted | [x] | M01-T04, M01-T06 |
| R2.12 | Every state transition generates an event | [x] | M01-T07 |
| R2.13 | State recovered after a restart | [x] | M01-T12 |
| R2.14 | Agents communicate through structured task contracts | [x] | M03-T01 |
| R2.15 | Orchestrator is the single authority for execution state | [x] | M01-T11 |
| R2.16 | Dashboard disconnection never stops execution | [x] | M01-T19 |
| R2.17 | Cancellation and graceful shutdown | [x] | M01-T15, M01-T16 |
| R2.18 | Prevent duplicate task execution | [x] | M01-T13 |
| R2.19 | Structured error handling | [x] | M01-T10 |
| R2.20 | Configurable concurrency limit | [x] | M01-T14 |
| R2.21 | Unit and integration tests | [x] | M01-T22 |
| R2.22 | Clean, modular folder structure | [x] | M01 (see architecture.md) |
| R2.23 | No fake agent execution; agents backed by real providers | [x] | M02-T01, M03-T01 (the fakes live only in tests) |

## P3G — Git execution and integration (body of the file's Prompt 3)

| ID | Requirement | Status | Tasks |
|---|---|---|---|
| R3.01 | Dedicated worktree per coding task | [x] | M04-T01 |
| R3.02 | Unique branch names from project, task and **attempt** | [ ] | M04-T03 |
| R3.03 | Verify the repository is valid git | [x] | M04-T02 |
| R3.04 | Worktree created from the correct base commit | [x] | M04-T01 |
| R3.05 | Every worktree tracked in persistent storage (branch, path, base, task, status) | [ ] | M04-T04 |
| R3.06 | Cleanup after successful integration | [x] | M04-T01 |
| R3.07 | Keep failed worktrees for debugging | [ ] | M04-T05 |
| R3.08 | Recover orphaned worktrees after restart | [?] | M04-T06 |
| R3.09 | Never delete uncommitted user changes; never overwrite the original working directory | [x] | M04-T07 |
| R3.10 | Agents work only inside their own workspace | [x] | M04-T08 |
| R3.11 | Developer roles: Backend, Frontend, General, Bug Fix | [?] | M04-T14 (General exists as `coder`) |
| R3.12 | Developer flow: contract → read files → conventions → deps → implement → run checks → self-review → result | [?] | M04-T12, M03-T04 (read and implement work today) |
| R3.13 | Structured execution result (all 14 fields) | [?] | M04-T13 |
| R3.14 | Never accept claimed changes without filesystem confirmation | [x] | M04-T09 |
| R3.15 | Safe process execution service (argument arrays, cwd confined, timeouts, capture, cancel, kill, limits, recording, no secrets in logs, no destructive ops) | [ ] | M04-T10 |
| R3.16 | Works across languages and toolchains | [ ] | M04-T11 |
| R3.17 | Tester discovers test commands, runs them, reports PASSED/FAILED/BLOCKED/NOT_RUN | [ ] | M04-T11, M04-T15 |
| R3.18 | Integration manager: developers never merge directly | [x] | M04-T16 |
| R3.19 | Integration: verify completion, file ownership and conflicts, base commit | [ ] | M04-T17 |
| R3.20 | Integration: safe merge, conflict detection, no concurrent merges | [x] | M04-T16 |
| R3.21 | Conflict-resolution agent | [ ] | M04-T18 |
| R3.22 | Tests after integration; verified integration commit | [ ] | M04-T19 |
| R3.23 | No force push, destructive reset or deletion of unverified work | [?] | M04-T07 [x]; failed work is currently deleted (M04-T05) |
| R3.24 | Dependency-aware parallel execution, duplicates prevented, isolation | [x] | M03-T09, M01-T13 |
| R3.25 | Prevent conflicting file ownership | [ ] | M03-T10 |
| R3.26 | Respect provider rate limits and shared token budgets | [x] | M02-T11, M02-T12, M02-T13 |
| R3.27 | Cancel agents when their task becomes obsolete | [?] | M03-T15 |
| R3.28 | Maximum safe concurrency chosen from availability, dependencies and limits | [ ] | M03-T11 |
| R3.29 | Lifecycle connected end to end; BLOCKED when no model fits; orchestrator is the only authority | [?] | M01 [x]; TESTING onwards in M05 and M08 |
| R3.30 | Persist worktrees, branches, attempts, child processes, checkpoints, changed files, commits, test and integration results | [?] | M04-T04, M04-T22 (commits, changed files and integration events exist) |
| R3.31 | After a crash, inspect git and filesystem state; never assume an interrupted agent finished | [?] | M04-T06, M04-T21 [x] |
| R3.32 | Tests for worktrees, branches, file changes, processes, discovery, results, parallelism, conflicts, integration, recovery, lifecycle | [?] | M04-T23 |
| R3.33 | Real-provider run verified once credentials exist | [!] | M04-T24 |
| R3.34 | Completion criteria 1–12 (requirement to recovery, with real tests and token reporting) | [?] | 1–6 and 8–12 partly met; criterion 7 ("run actual tests") is not met |

## P3M — Multi-Model Intelligence Engine (operator-supplied Prompt 3, 2026-12-11)

| ID | Requirement | Status | Tasks |
|---|---|---|---|
| RM.01 | Independent adapters for OpenRouter, Groq, NVIDIA API Catalog, Ollama | [x] | M02-T04 (live check: M02-T25 [!]) |
| RM.02 | Only activate providers with valid configuration and supported models; don't assume shared models or capabilities | [x] | M02-T04, M02-T05 |
| RM.03 | Registry fields: provider, id, capabilities, context, tool calling, coding, reasoning, availability, free eligibility, rate limits, requests, input/output tokens, last error, latency, quota where exposed | [x] | M02-T01, M02-T21 |
| RM.04 | Refresh availability dynamically where provider APIs support it | [x] | M02-T05 |
| RM.05 | Complexity classification SIMPLE / MEDIUM / COMPLEX / CRITICAL | [x] | M02-T06 |
| RM.06 | Route by coding, reasoning, context, tool calling, availability, rate-limit status, history, token budget, deadline | [x] | M02-T07, M02-T13 |
| RM.07 | Cheap models for simple tasks, stronger models for complex tasks | [x] | M02-T07 |
| RM.08 | Fallback on 429, quota exhaustion, timeout, outage, unsupported operation, context length | [x] | M02-T08 |
| RM.09 | Hand over instructions, context, previous steps, checkpoint and output format; resume from the last verified checkpoint | [?] | M02-T08 [x] (router carries the checkpoint); producing checkpoints across attempts: M04-T22 |
| RM.10 | Exponential backoff with jitter, circuit breakers, bounded retries | [x] | M02-T09, M02-T10 |
| RM.11 | FREE_ONLY policy: only explicitly verified free models; never fall back to paid; never infer from the name; validate before every execution; block if unverifiable | [x] | M02-T02 |
| RM.12 | Competition allowlist overrides the default catalogue | [x] | M02-T03 |
| RM.13 | Record the selected provider and model for every request | [x] | M02-T02 (`model_calls` + evidence) |
| RM.14 | Actual provider usage when available, otherwise ESTIMATED | [x] | M02-T14 |
| RM.15 | Shared, per-model, per-task and per-agent token budgets | [x] | M02-T13 |
| RM.16 | Context compression, duplicate context detection, relevant-file retrieval, conversation summarization | [x] | M02-T15 |
| RM.17 | Prompt caching where supported | [?] | M02-T16 |
| RM.18 | Never invent remaining quota | [x] | M02-T11 |
| RM.19 | Tests for routing, model exhaustion, fallback, rate limits, free-only enforcement | [x] | `tests/test_router.py` (27 tests) |
| RM.20 | One common router interface for every agent | [x] | M02-T20 |

## P4 — Agents and task engine

| ID | Requirement | Status | Tasks |
|---|---|---|---|
| R4.01 | 14 logical roles, all using the central model engine | [?] | M03-T02 (4 of 14) |
| R4.02 | Repository analysis (structure, languages, frameworks, dependencies, architecture, API conventions, auth, components, tests, build/lint, instructions, standards; README/AGENTS.md/CLAUDE.md) | [?] | M03-T03 |
| R4.03 | Repository knowledge summary | [?] | M03-T04 |
| R4.04 | Requirement analysis (functional, non-functional, acceptance, constraints, dependencies, risks, test scenarios, ambiguities, assumptions) | [ ] | M03-T05, M03-T06 |
| R4.05 | Small executable tasks with all 11 fields | [?] | M03-T07 |
| R4.06 | Dependency graph and safe parallel groups | [?] | M03-T08 |
| R4.07 | Agents: explicit contracts, only their workspace, read before modifying, model router, structured results, changed files | [x] | M03-T01, M04-T08, M04-T09 |
| R4.08 | Agents report test evidence | [ ] | M04-T13, M04-T15 |
| R4.09 | Agents save checkpoints | [ ] | M04-T22 |
| R4.10 | Bounded async scheduling, worktrees, no duplicate execution | [x] | M03-T09, M04-T01, M01-T13 |
| R4.11 | Prevent simultaneous edits to shared files and conflicting commits | [?] | M03-T10, M04-T16 [x] |
| R4.12 | Prevent uncontrolled resource consumption | [?] | M01-T14 [x], M03-T12, M04-T10 |
| R4.13 | Central integration agent | [ ] | M04-T18 |
| R4.14 | Progress calculated from real events | [ ] | M03-T13 |
| R4.15 | Dependencies, blocked tasks, retries, cancellation | [x] | M03-T09, M01-T06, M01-T15 |
| R4.16 | Re-planning | [ ] | M03-T14 |
| R4.17 | Unit and integration tests; requirement → task → agent demo | [?] | M03-T17 |

## P5 — Quality assurance and self-healing

| ID | Requirement | Status | Tasks |
|---|---|---|---|
| R5.01 | Test engineer runs the project's own tests (unit, integration, API, build, lint, type-check, regression, browser where it applies) | [ ] | M05-T01, M05-T03 |
| R5.02 | No unnecessary new testing frameworks | [ ] | M05-T03 |
| R5.03 | Independent code review against requirements, criteria, conventions, maintainability, performance, error handling, regressions | [ ] | M05-T04 |
| R5.04 | Security auditor (credentials, secrets, shell, injection, dependencies, file operations, authn/authz, leakage) | [ ] | M05-T05 |
| R5.05 | Never upload secrets to external models | [ ] | M09-T02 |
| R5.06 | Self-healing steps 1–9 | [ ] | M05-T06 |
| R5.07 | Retry limits; no endless repair loops | [ ] | M05-T07 |
| R5.08 | Quality gates → VERIFIED; BLOCKED or UNVERIFIED when evidence is missing | [ ] | M05-T08 |
| R5.09 | Auditable quality report | [ ] | M05-T10 |
| R5.10 | Tests for failure and recovery scenarios | [ ] | M05-T11 |

## P6 — Change requests

| ID | Requirement | Status | Tasks |
|---|---|---|---|
| R6.01 | Receive and store a change request separately | [ ] | M06-T01 |
| R6.02 | Analyze the spec, diff the requirements, find impacted tasks, files and dependencies, preserved work and obsolete tasks | [ ] | M06-T03 |
| R6.03 | Generate new tasks and update the dependency graph | [ ] | M06-T05 |
| R6.04 | Pause only affected work, reassign agents, resume unaffected work | [ ] | M06-T04, M06-T06 |
| R6.05 | Run impacted tests and regression; impact report | [ ] | M06-T07, M06-T08 |
| R6.06 | Never restart unnecessarily; keep verified work; keep uncommitted changes safe; avoid conflicts | [ ] | M06-T04, M06-T05 |
| R6.07 | Versioned specs; original and every change recorded; requirement → task → code → test traceability | [ ] | M06-T02 |
| R6.08 | Change-request events (9 kinds) | [ ] | M06-T09 |
| R6.09 | Scenario test: change request during multi-agent execution | [ ] | M06-T10 |

## P7 — Dashboard

| ID | Requirement | Status | Tasks |
|---|---|---|---|
| R7.01 | React/TS/Vite/MUI, dark theme, real backend, live WebSocket | [ ] | M07-T02 |
| R7.02 | Overview metrics (16 items) | [ ] | M07-T03 |
| R7.03 | Agent control centre with drill-down | [ ] | M07-T04 |
| R7.04 | Kanban with 7 columns, task details, filter and search | [ ] | M07-T05 |
| R7.05 | Pipeline visualization (10 stages) | [ ] | M07-T06 |
| R7.06 | Model intelligence centre, enable/disable, provider config | [ ] | M07-T07, M02-T24, M02-T21 |
| R7.07 | Token analytics (8 views) | [ ] | M07-T08 |
| R7.08 | Activity centre with filters | [ ] | M07-T09 |
| R7.09 | Change request panel | [ ] | M07-T10 |
| R7.10 | Quality centre | [ ] | M07-T11 |
| R7.11 | Factory controls with confirmations | [ ] | M07-T12 |
| R7.12 | Human intervention centre with audit | [ ] | M07-T13 |
| R7.13 | Auto-reconnect, resync after reconnect or refresh, no lost events | [ ] | M07-T02 |
| R7.14 | Backend keeps running when the UI closes | [x] | M01-T19 |
| R7.15 | No fabricated metrics; loading, error and empty states | [ ] | M07-T14 |
| R7.16 | Reusable components; important interactions tested | [ ] | M07-T15 |

## OP — Operator's model-configuration requirements (2026-12-11)

| ID | Requirement | Status | Tasks |
|---|---|---|---|
| ROP.01 | Multiple providers | [x] | M02-T01 |
| ROP.02 | Configurable model ids, endpoints and credentials | [x] | M02-T01 |
| ROP.03 | Different models from different providers | [x] | M02-T01 |
| ROP.04 | Model capability configuration | [x] | M02-T01, M02-T07 |
| ROP.05 | Free-model eligibility validation, official allowlist | [x] | M02-T02, M02-T03 |
| ROP.06 | Automatic model selection | [x] | M02-T07 |
| ROP.07 | Quota tracking and automatic fallback | [x] | M02-T08, M02-T11 |
| ROP.08 | Add new providers or models without rewriting the orchestrator or agents | [x] | M02-T01, M02-T04, M02-T22 (a provider kind outside the five needs one adapter class only) |
| ROP.09 | Credentials in env or secure config; none hardcoded | [x] | M02-T01, M01-T03 |
| ROP.10 | Mock providers for development, always distinguishable from real AI | [x] | M02-T19 |
| ROP.11 | Dedicated task: configure official buildathon models (PENDING) | [ ] | M02-T18 |
| ROP.12 | Continue development without credentials | [x] | All automated tests run without keys |
| ROP.13 | No-model → BLOCKED without burning retries; explicit fix required before resume (decision D3) | [x] | `tests/test_workspace_and_reload.py::test_blocked_on_missing_model_needs_fix_then_resumes` |
| ROP.14 | Manual override even after retries run out, with name and reason, audited (decision D4) | [?] | M01-T21 (no test yet) |
| ROP.15 | Safe model config reload without restart; never switch a running task to an incompatible or paid model | [x] | M02-T22 |
