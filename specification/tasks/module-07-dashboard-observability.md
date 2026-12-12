# M07 — Dashboard & observability: tasks

Spec: [../modules/07-dashboard-observability.md](../modules/07-dashboard-observability.md). Source: Prompt 7 (all sections); Prompt 1 objective 7.

Frontend: built 2026-12-11 in `frontend/` (all 11 panels; panels whose backend doesn't exist yet say so). Backend: REST, `/ws`, `/api/model-calls`, `/api/audit`.

### [?] M07-T01 — Backend read APIs for the dashboard
- **Description:** Endpoints the dashboard needs:
  - Progress (M03-T13).
  - Per-agent history.
  - Task list with filtering and search.
  - Model statistics (M02-T21).
  - Token analytics as time series, broken down per model, agent and task.
  - Quality (M05-T10).
  - Change requests (M06).
  - Human-decision queue (M07-T13).
  - Final report (M08-T02).
- **Outcome:** Every dashboard panel reads real data.
- **Depends on:** the tasks listed
- **Verification:** Added `GET /api/model-calls` (per-call token rows) and `GET /api/audit` (human actions), checked in `tests/test_api.py`. Still missing: quality (M05), change requests (M06) and final report (M08).
- **Notes:** Already available: health, projects, tasks, events (`?after=` cursor), models with policy verdicts, agent roles and live runs, usage totals, config, and project and task controls.

### [x] M07-T02 — Frontend scaffold and live data layer
- **Description:** React, TypeScript, Vite and Material UI, dark theme by default. A typed API client. A WebSocket client that reconnects automatically and catches up after reconnecting or a page refresh, using the persisted event cursor (`/events?after=<last id>`), so no events are lost.
- **Outcome:** Prompt 7 technical requirements: reconnect, resync, no lost events.
- **Depends on:** M01-T19
- **Verification:** `frontend/` (React 18, TS, Vite 5, MUI 6, dark). `src/live.ts` LiveFeed: WS + `/events?after=` catch-up on every (re)connect, dedupe by id, exponential backoff. `src/logic.test.ts` › LiveFeed reconnect and catch-up (no lost events, no duplicates, resumes from cursor).

### [?] M07-T03 — Overview panel
- **Description:** Factory status, current stage, task counts by status, active agents, elapsed time, estimated time remaining (labelled as an estimate), tokens actual vs estimated, active models, git commits, and test pass/fail statistics.
- **Outcome:** Prompt 7 §1.
- **Depends on:** M07-T01, M07-T02
- **Verification:** Overview built from real data; “Tests passed / failed” now comes from the latest test round (— when no runner printed counts). No component test with fixtures yet.

### [?] M07-T04 — Agent control centre
- **Description:** A card per agent: role, model, provider, current task, status, actual tokens, start time, last activity, files modified and last result. Clicking a card opens its logs and task history.
- **Outcome:** Prompt 7 §2.
- **Depends on:** M07-T01, M04-T13
- **Verification:** Agent cards + history/log dialog from tasks, `/api/agents`, model calls and events. No component test yet; richer per-agent results wait on M04-T13.

### [x] M07-T05 — Task Kanban board
- **Description:** Columns BACKLOG, READY, IN PROGRESS, REVIEW, TESTING, BLOCKED and COMPLETED, mapped from real task and phase status. Cards show priority, complexity, dependencies, agent, model, token budget vs actual, duration and acceptance criteria. Filtering and search are supported.
- **Outcome:** Prompt 7 §3.
- **Depends on:** M03-T07, M07-T02
- **Verification:** Kanban with 7 columns, search and agent filter. `logic.test.ts` › kanban column mapping, filtering and search. Priority/budget shown only when the plan provides them (M03-T07).

### [x] M07-T06 — Pipeline visualization
- **Description:** REQUIREMENT → ANALYSIS → SPECIFICATION → PLANNING → DEVELOPMENT → INTEGRATION → TESTING → REVIEW → SECURITY → DELIVERY, highlighting the actual current stage (mapped from the project phase and task progress).
- **Outcome:** Prompt 7 §4.
- **Depends on:** M07-T02
- **Verification:** 10-stage pipeline; SPECIFICATION and SECURITY shown as n/a (no backend phase yet); holds and terminal states labelled. `logic.test.ts` › pipeline stage.

### [?] M07-T07 — Model intelligence centre
- **Description:** Per model: provider, name, free eligibility, availability, assignments, actual tokens, request count, rate-limit status, latency, last error, and remaining quota (shown only when known). Enable/disable controls (M02-T24), provider configuration status, and a reload button.
- **Outcome:** Prompt 7 §5.
- **Depends on:** M02-T24, M02-T21
- **Verification:** Model table with all Prompt 7 fields, provider config status, reload and catalogue refresh (audited). Enable/disable is shown disabled until M02-T24 adds backend support.

### [?] M07-T08 — Token analytics
- **Description:** Total input and output tokens; tokens per model, per agent and per task; estimated vs actual; consumption over time; usage per provider.
- **Outcome:** Prompt 7 §6.
- **Depends on:** M07-T01
- **Verification:** Totals, actual vs estimated, per model/provider/agent/task, over time (single-hue bars with hover tooltips). Aggregations tested in `logic.test.ts`; no component test yet.

### [x] M07-T09 — Activity centre
- **Description:** A live, chronological event feed (agent started, task completed, model switched, rate limited, commit, test, review, error, change request, human intervention) with filtering by event type and agent.
- **Outcome:** Prompt 7 §7.
- **Depends on:** M07-T02
- **Verification:** Live feed with Prompt 7 categories derived from real event types, filters by type and actor. `logic.test.ts` › activity categories.

### [ ] M07-T10 — Change request panel
- **Description:** Submit a change request, then view its impact analysis: affected, new and preserved tasks, and execution status.
- **Outcome:** Prompt 7 §8.
- **Depends on:** M06-T01, M06-T08
- **Verification:** Panel present but disabled, with an explicit “not produced by the backend yet (M06)” notice.

### [?] M07-T11 — Quality centre
- **Description:** Build status, test results, lint status, security findings, review findings, and acceptance criteria split into failed and verified.
- **Outcome:** Prompt 7 §9.
- **Depends on:** M05-T10
- **Verification:** Quality tab shows the latest round of real checks (status per kind, command, counts, duration, reason, output) from `/api/projects/{id}/test-runs`; `latestRound()` tested in `logic.test.ts`. Since step 6, a Code review section shows the latest review round from the REVIEWING phase: counts by severity, summary, and each finding with file:line, message and requirement (`latestReview()` tested in `logic.test.ts`). Since step 7, the Quality gate section shows each planned task's verdict (VERIFIED / UNVERIFIED / BLOCKED), every condition with its detail, and each acceptance criterion with the reviewer's verdict and evidence, from `GET /api/projects/{id}/quality`. Security findings still show an explicit M05-T05 notice.

### [?] M07-T12 — Factory controls
- **Description:** Start, pause, resume and stop safely; submit a requirement; submit a change request; view the final report. Destructive or irreversible actions ask for confirmation. Every action sends `actor` and `reason`.
- **Outcome:** Prompt 7 §10.
- **Depends on:** M07-T02
- **Verification:** Start/pause/resume/stop (confirm + reason + actor), submit requirement (new project). `ui.test.tsx` › Controls (confirmation, real endpoint, actor+reason). Since step 8: "View final report" opens the live Markdown report, and a COMPLETED project offers "Approve merge" into a named branch (confirm + reason + actor; `ui.test.tsx` › Controls › a completed project links its report and merges only on approval). Change requests wait on M06.

### [?] M07-T13 — Human intervention centre
- **Description:** A queue of decisions that genuinely need a human (projects BLOCKED with a reason, failed tasks with exhausted retries, review findings needing a call), plus the full audit list of human actions (time, actor, reason, action).
- **Outcome:** Prompt 7 §11.
- **Depends on:** M07-T01, M01-T21
- **Verification:** Decision queue (blocked/failed projects, blocked tasks and tasks out of retries) with resume/cancel/retry actions; audit table from `/api/audit`. Queue logic tested in `logic.test.ts`; audit API in `tests/test_api.py`. No component test yet.

### [?] M07-T14 — Loading, error and empty states; no mock metrics
- **Description:** Every panel handles loading, error and empty states. No operational metric is ever shown from static or mock data. Data from mock providers (M02-T19) is visibly labelled as mock.
- **Outcome:** Prompt 7: "never fabricate progress or model metrics".
- **Depends on:** M07-T03 to M07-T13
- **Verification:** Every panel goes through `Section` (loading/error/empty; tested in `ui.test.tsx`); mock-provider data is labelled; missing sources show a notice instead of numbers. Not every panel has its own state test.

### [?] M07-T15 — Frontend tests for key interactions
- **Description:** Tests covering controls, Kanban filtering, WebSocket reconnect and catch-up, and the change request submission flow.
- **Outcome:** Prompt 7: "test the important interactions".
- **Depends on:** M07-T12
- **Verification:** `npm test`: 25 passing (controls, Kanban filter/mapping, reconnect/catch-up, confirmations). Change request flow waits on M06.

### [x] M07-T16 — Single-command run: FastAPI serves the built dashboard
- **Description:** FastAPI serves the built dashboard from `frontend/dist`, and the setup scripts build it, so one start command runs everything. The backend keeps running when the browser closes, which M01-T19 already guarantees.
- **Outcome:** Portable startup (Prompt 1).
- **Depends on:** M07-T02, M01-T02
- **Verification:** FastAPI mounts `frontend/dist` at `/` (after `/api` and `/ws`); setup scripts build it when npm is present. Smoke run 2026-12-11: one server on one port served `/`, assets and the API while a mock-provider project ran to BLOCKED @ TESTING.
