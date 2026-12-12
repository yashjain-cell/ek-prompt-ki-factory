# M07 — Dashboard & observability

**Purpose:** A real-time command centre over the real backend: observe everything, control the factory, and handle the decisions that need a human.
**Sources:** Prompt 7 (all); Prompt 1 objective 7.
**Tasks:** [../tasks/module-07-dashboard-observability.md](../tasks/module-07-dashboard-observability.md)
**Status:** Frontend not started. The backend foundation (REST, `/ws`, persisted events with an `?after=` cursor, controls) is ready; several read endpoints are missing (T01).

## Functionality
- **Stack:** React, TypeScript, Vite and Material UI, dark theme by default. Built once and served by FastAPI, so one command starts everything.
- **Panels:**
  - **Overview**
  - **Agent control centre**
  - **Kanban** (7 columns)
  - **Pipeline** (10 stages)
  - **Model intelligence centre** (with enable/disable)
  - **Token analytics**
  - **Activity centre**
  - **Change requests**
  - **Quality centre**
  - **Factory controls** (with confirmations)
  - **Human intervention centre** (decision queue plus audit)
- **Live data:**
  - WebSocket with automatic reconnect.
  - After a reconnect or page refresh, fetch the events missed since the last event id, so nothing is lost.
  - The backend keeps running when the UI closes (already guaranteed).
- **Honesty:** no static or mock operational data. Estimates are labelled. Data from mock providers is labelled as mock. Every panel has loading, error and empty states.

## Dependencies
- **Backend data:**
  - M02-T24, M02-T21: model statistics and controls.
  - M03-T07, M03-T13: plan fields and progress.
  - M04-T13: agent results.
  - M05-T10: quality data.
  - M06: change request data.
  - M08-T02: final report.
- **Ordering:** panels can be built incrementally as each data source lands. The Overview, Activity, Controls and Pipeline panels only need M01 plus T01's progress endpoint.

## Verification
Vitest and Testing Library for components (column mapping, filters, confirmations, reconnect and catch-up), plus a smoke run against a live backend with the mock provider.

## Completion criteria
Every M07 task is `[x]`. Every Prompt 7 panel reads real API data and works on a live mock-mode run, and `npm test` passes.
