# M08 — Delivery & competition reporting

**Purpose:** Finish projects with a verifiable deliverable and a truthful final report, and report runs to the competition in whatever format the organizers specify.
**Sources:** Prompt 1 objective 10 and its rules (no hardcoded reporting endpoints; document missing competition details rather than inventing them); the DELIVERING phase (Prompt 2); Documentation Engineer and Delivery Manager roles (Prompt 4); "view final report" (Prompt 7 §10).
**Tasks:** [../tasks/module-08-competition-reporting.md](../tasks/module-08-competition-reporting.md)
**Status:** Not started. The official reporting specification is **blocked on the organizers** (T03).

## Functionality
- **DELIVERING phase:**
  - Produces the verified integration branch, a patch or bundle, the final report, documentation updates and release notes.
  - Merging into a target branch is optional and happens only with explicit, audited human approval, and never by force.
- **Final report:** built entirely from stored data. Covers specification versions, change requests, tasks with their evidence, models, tokens (actual and estimated), tests, findings, commits, interventions, timings and open gaps.
- **Reporting adapter:**
  - Sinks: a `file` sink that is always on, plus a configurable HTTP sink (endpoint and auth from env, payload mapping from config, retries, dry-run).
  - Wired to the official specification when it arrives.

## Missing configuration (to be provided by the organizers)
- Endpoint URL, authentication method, payload schema, timing (final only, or periodic), and required fields.
- Record it here when received. Until then nothing is invented.

## Dependencies
M05 (verified results), M06-T08 (impact reports), M02-T14 (token data).

## Verification
Snapshot tests for the report. HTTP sink tests against a local test server. An acceptance check against the organizers' validator once available.

## Completion criteria
Projects reach COMPLETED with a deliverable and a report. The adapter is in place and tested. T03 and T05 close when the organizers provide the spec.
