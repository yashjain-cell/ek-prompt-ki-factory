# FactoryX implementation plan

The roadmap from start to buildathon delivery. Detailed design lives in `modules/`, and the trackable work lives in `tasks/`. Every requirement in `chatgpt-prompts.text` maps to a task (see [requirements.md](requirements.md)).

Status as of **2026-12-11**. Live numbers are in [progress.md](progress.md).

## Where things really stand

- **Prompts given to the implementer:**
  - Prompts 1 and 2 were given verbatim.
  - A self-chosen "milestone 3" covered part of the file's git-execution prompt (P3G).
  - The **real Prompt 3, "Multi-Model Intelligence Engine"** (P3M), was supplied on 2026-12-11 and built as **M02**.
  - Prompts 4–7 have not been given yet.
- **Working end to end:** requirement → repository analysis → plan → coder and tester agents in isolated git worktrees → serialized merges → verified integration → **real checks (tests, build, lint, type-check) on the integrated code**. Failing checks start **self-healing**: a debugger agent gets the real output and the affected files, its fix is merged and every check re-runs, within repair limits. An **independent reviewer** then judges the whole diff; critical/major findings go back for repair the same way. A **quality gate** then labels every task VERIFIED, UNVERIFIED or BLOCKED from that evidence. DELIVERING writes the patch and the final report and the project reaches **COMPLETED**; merging into one of the user's branches needs an explicit human approval.
- **Model routing:** every agent call goes through the model router, with FREE_ONLY enforcement, complexity routing, fallback, circuit breakers, rate limits, budgets and token optimization.
- **Biggest gaps:** secret redaction before external models (M09-T02), the security audit (M05-T05), requirement analysis / specification versions (M03) and change requests (M06).
- **Real free models configured** (Groq, OpenRouter, NVIDIA; organizers' official list still pending) and used for live runs. Automated tests still simulate the providers.

## Modules and recommended order

The order follows the dependencies and Prompt 3's rule: "do not proceed to advanced dashboard enhancements until actual code execution and integration work reliably".

| Order | Module | Why here | Status |
|---|---|---|---|
| 1 | **M01 Core foundation** | Everything builds on it | 19 of 22 verified; 3 small verification gaps |
| 2 | **M02 Model intelligence** ✔ built 2026-12-11 | Done out of order because the real Prompt 3 arrived. Every agent depends on it | 20 of 25 verified; T16 partial; T17 and T24 small; T18 and T25 blocked on credentials |
| 3 | **M04 Git execution & integration** | Biggest gap: no real tests yet. M05 and M03's analysis depend on it | 12 of 24 verified (T10, T11, T15, T23 done 2026-12-11) |
| 4 | **M03 Agent orchestration & task engine** (= Prompt 4) | Requirement analysis, specification v1, rich plan (the planner assigns complexity for routing), file ownership, progress, re-planning | 2 of 17 verified, 8 partial |
| 5 | **M05 Quality & self-healing** | TESTING and REVIEWING phases, gates, repairs | TESTING, self-healing, review and quality gate built (T01, T02, T04, T06, T07, T08 done; T09 partial); security audit next |
| 6 | **M09 Security & recovery** | Secret redaction must exist before real repos meet real external models | 1 of 8 verified |
| 7 | **M06 Change request engine** | Needs specification versions (M03) and test runs (M05) | Not started |
| 8 | **M07 Dashboard & observability** ✔ built 2026-12-11 | Built early at the operator's request; panels without backend data show an explicit notice | 5 verified, 10 partial (wait on M05/M06/M08 data) |
| 9 | **M08 Delivery & competition reporting** | DELIVERING phase and the reporting adapter; the official spec is blocked on organizers | DELIVERING, final report and approved merge built 2026-12-12 (T01 done, T02 partial); reporting adapter next |
| 10 | **M10 Final integration & validation** | Real models, other operating systems, endurance, dry run | Not started; partly blocked |

The module numbers (M01–M10) are stable ids; the "Order" column is the recommended sequence.

## Model credentials: when they're needed

Tracked as **M02-T18 — Configure Official Buildathon Models and Provider Credentials** (PENDING).

| Stage | Need credentials? |
|---|---|
| M01, M02, M04, M03 development | **No.** Simulated providers in tests; the `mock` provider for demos |
| **Now (M02 is built)** | **Wanted as soon as possible:** live adapter verification (M02-T25) and first real-model checks (M04-T24, M03-T17). Real models need prompt tuning before the quality gates (M05) can be trusted. A local **Ollama** install allows real runs today with no organizer credentials |
| M05–M09 | Helpful for tuning, not required |
| **M10** | **Required.** The buildathon can't be declared ready without them |

**Action for the operator:** ask the organizers for:
- the model list and which provider each is on (OpenRouter, Groq, NVIDIA, other)
- endpoints and keys
- the allowlist file
- rate limits and quotas
- context sizes and tool-calling support
- whether responses include usage counts
- the reporting API spec

The full checklist and configuration steps are in **M02-T18**.

---

## Module summaries

Each summary gives purpose, functionality, technical requirements, dependencies, status, remaining work, verification and completion criteria. Full detail is in the linked spec.

### M01 — Core foundation · [spec](modules/01-core-foundation.md) · [tasks](tasks/module-01-core-foundation.md)
- **Purpose:** The runtime backbone.
- **Functionality:** config; SQLite with migrations; project and task state machines; orchestrator as the single authority; events persisted with every transition; JSONL and WebSocket fan-out; REST API with an error envelope; health; recovery, pause/resume/cancel and graceful shutdown; auditable human actions.
- **Technical:** Python 3.11+, FastAPI, asyncio, Pydantic v2, SQLite WAL, httpx. One process, protected by an OS instance lock.
- **Depends on:** —
- **Status:** 19 of 22 verified by tests.
- **Remaining:**
  - A test for the event bus's drop-oldest behaviour and JSONL contents.
  - A test for an override after retries are exhausted.
  - Running the setup scripts end to end.
- **Verify:** pytest (32 passing).
- **Done when:** all 22 tasks are `[x]`.

### M02 — Model intelligence engine · [spec](modules/02-model-intelligence.md) · [tasks](tasks/module-02-model-intelligence.md)
- **Purpose:** The single model router for every agent (real Prompt 3).
- **Functionality:**
  - Adapters for OpenRouter, Groq, NVIDIA, Ollama, generic and mock providers.
  - FREE_ONLY eligibility with an allowlist override.
  - Dynamic catalog and quota refresh.
  - SIMPLE, MEDIUM, COMPLEX and CRITICAL classification and routing.
  - Fallback with request handover; backoff with jitter; circuit breakers.
  - Proactive rate limits; shared, project, task, role and model token budgets.
  - ACTUAL vs ESTIMATED accounting; context optimization and summarization.
  - Hot reload, per-model statistics and a labelled mock provider.
- **Technical:** `providers/{registry,adapters,router,context}.py`. New models need config only; a provider outside the five kinds needs one adapter class.
- **Depends on:** M01.
- **Status:** **20 of 25 verified** (27 router tests).
- **Remaining:** explicit prompt-cache markers (T16), `models check` (T17), enable/disable (T24), official credentials (T18, PENDING) and live adapter verification (T25, blocked).
- **Verify:** `tests/test_router.py`; mock-mode real-process smoke run.
- **Done when:** everything except T18 and T25 is `[x]`.

### M03 — Agent orchestration & task engine · [spec](modules/03-agent-orchestration.md) · [tasks](tasks/module-03-agent-orchestration.md)
- **Purpose:** Requirement → specification → plan → scheduled agents, with accurate progress and re-planning.
- **Functionality:** 14 logical roles; deep repository analysis plus a knowledge summary reused by agents; requirement analysis into a versioned specification; architect notes; plan tasks with all 11 fields plus requirement links; dependency graph and parallel waves; file-ownership scheduling; adaptive concurrency; execution budgets; progress from real data; re-planning; automatic cancellation of obsolete tasks.
- **Technical:** roles and schemas in `agents/roles.py` and `core/contracts.py`; steps added to the existing ANALYZING and PLANNING handlers.
- **Depends on:** M01, M02, M04-T11.
- **Status:** 2 verified, 7 partial.
- **Remaining:** requirement analysis, specification versioning, rich plan fields, ownership, adaptive concurrency, budgets, progress, re-planning, 10 more roles.
- **Verify:** integration tests on the mock provider.
- **Done when:** all tasks are `[x]`, the real-model demo excepted.

### M04 — Git execution & integration · [spec](modules/04-git-execution-integration.md) · [tasks](tasks/module-04-git-execution-integration.md)
- **Purpose:** Real, safe changes to real repositories, with real checks.
- **Functionality:** worktree manager (attempt-unique branches, persisted records, preserved failures, startup reconciliation); safe process execution service; toolchain discovery; the developer flow with checks and self-review; developer specializations; a tester that runs real tests; integration manager (pre-merge checks, conflict-resolution agent, tests after merge, verified integration commit); attempt, process and test persistence.
- **Technical:** `workspace/process.py` and `workspace/discovery.py`; new tables via migration v4; temporary git repositories and fixture repositories in tests.
- **Depends on:** M01, M02, M03-T07 and T10 (for T17).
- **Status:** 8 of 24 verified.
- **Remaining:** 16 tasks; process execution and real test runs are the critical ones.
- **Verify:** Prompt 3 §9 test list.
- **Done when:** Prompt 3's completion criteria 1–12 are demonstrated on the mock provider.

### M05 — Quality assurance & self-healing · [spec](modules/05-quality-self-healing.md) · [tasks](tasks/module-05-quality-self-healing.md)
- **Purpose:** Prove correctness and repair failures within limits.
- **Functionality:** TESTING phase (tests, build, lint, type-check, browser where present); independent reviewer; security auditor; self-healing loop; repair limits; VERIFIED/UNVERIFIED quality gates; REVIEWING phase; auditable quality report.
- **Technical:** reuses the process service, discovery and tester from M04, and the specification from M03.
- **Depends on:** M04, M03, M09-T02.
- **Status:** not started.
- **Verify:** fixture repositories with planted failures; failure and recovery scenarios.
- **Done when:** a fixture project goes TESTING → repair → REVIEWING → DELIVERING with a quality report.

### M06 — Change request engine · [spec](modules/06-change-request-engine.md) · [tasks](tasks/module-06-change-request-engine.md)
- **Purpose:** Accept requirement changes mid-run and re-plan only what's affected.
- **Functionality:** change request entity and API; versioned specifications and traceability; impact analysis (LLM proposes, deterministic check validates); selective pause and cancel; task diff; agent reassignment; impacted tests plus regression; impact report; 9 event types.
- **Depends on:** M03-T06, T14, T15; M04-T05; M05-T01.
- **Status:** not started.
- **Verify:** a scenario test with a change request arriving while several agents are running.
- **Done when:** the scenario test passes.

### M07 — Dashboard & observability · [spec](modules/07-dashboard-observability.md) · [tasks](tasks/module-07-dashboard-observability.md)
- **Purpose:** A real-time command centre over real data.
- **Functionality:** the 11 Prompt 7 panels; WebSocket reconnect and catch-up; confirmations; human intervention centre; no fabricated metrics; served by FastAPI.
- **Technical:** React, TypeScript, Vite and MUI in `frontend/`; Vitest.
- **Depends on:** data endpoints from M02, M03, M04, M05, M06 and M08 (panels can be built incrementally).
- **Status:** built 2026-12-11. 5 of 16 verified, 10 partial: quality, change requests and the final report wait on M05, M06 and M08; model enable/disable waits on M02-T24.
- **Verify:** component tests plus a live mock-mode smoke run.
- **Done when:** every panel works on a live run.

### M08 — Delivery & competition reporting · [spec](modules/08-competition-reporting.md) · [tasks](tasks/module-08-competition-reporting.md)
- **Purpose:** Finish with a verifiable deliverable and report it, truthfully.
- **Functionality:** DELIVERING phase (deliverable; target-branch merge only with human approval); final report from stored data; reporting adapter (file and HTTP sinks, configurable mapping); Documentation Engineer and Delivery Manager roles; the official reporting format (blocked).
- **Depends on:** M05, M06.
- **Status:** not started; T03 and T05 blocked.
- **Verify:** snapshot and sink tests.
- **Done when:** projects reach COMPLETED with a report, and the adapter is ready for the official spec.

### M09 — Security & recovery · [spec](modules/09-security-recovery.md) · [tasks](tasks/module-09-security-recovery.md)
- **Purpose:** Cross-cutting safety and complete recovery.
- **Functionality:** secrets verified to never be stored or logged; redaction before content goes to external providers; API on localhost plus optional token; cleanup of orphaned child processes; prompt-injection hardening; package-install policy; self-review.
- **Depends on:** M04-T10, M02.
- **Status:** 1 of 8 verified (a further 6 controls are already verified under other modules).
- **Done when:** all tasks are `[x]` and the self-review has no open critical findings.

### M10 — Final integration & validation · [spec](modules/10-final-integration-validation.md) · [tasks](tasks/module-10-final-integration-validation.md)
- **Purpose:** Buildathon readiness.
- **Functionality:** real-model end-to-end runs; prompt tuning; endurance test; portability on a fresh clone; compliance check; operator docs; full regression; dry run.
- **Depends on:** everything, and **M02-T18**.
- **Status:** not started; 3 tasks blocked on credentials.
- **Done when:** all tasks are `[x]` and reports are saved under `specification/validation/`.

---

## Working agreement

- One module at a time, **in the order above**. Each starts only after the operator approves.
- **On finishing a module:**
  1. Run its tests and the full suite.
  2. Verify the behaviour.
  3. Update its task file (with **Verification** filled in).
  4. Run `python scripts/spec_progress.py` and update [progress.md](progress.md).
  5. Update the module's status in this file.
  6. Record any remaining issues.
- **Never:** break passing tests, duplicate existing code, hardcode models, use Claude or GPT at runtime, or mark unverified work as `[x]`.
