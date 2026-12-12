# Buildathon compliance: tasks

Gap analysis between FactoryX and the buildathon guidelines (event slides and the Factory Floor
reporting guide, received 2026-12-12). The problem statement is not out yet.

This file is a **staging list**. Its tasks use `BX-nn` ids, so `scripts/spec_progress.py` does not count them.
For each task we decide in the **Decision** column whether it is:
- **merge → Mxx**: moved into that module's task file as a new `Mxx-Tyy`, then built;
- **skip**: not doing it, with the reason;
- **pending**: not decided yet.

Priority:
- **P0**: without it we don't finish, lose points as a penalty, or are disqualified.
- **P1**: earns scored points (hidden tests, new stories, judgement).
- **P2**: hand-in material and rehearsal.

## Summary

| ID | Task | Priority | Today | Proposed home | Decision |
|---|---|---|---|---|---|
| BX-01 | Clean public repo: no company name, clean history, licence | P0 | ✓ github.com/yashjain-cell/ek-prompt-ki-factory, one commit, noreply identity, MIT, scan clean | M10 | done |
| BX-02 | Factory Floor reporter: pipeline, heartbeat, stage_change, human_intervention | P0 | ✓ `tests/test_floor.py` | M08 | merged → M08-T03, M08-T05 |
| BX-03 | Send `done` at the end, exactly once | P0 | ✓ after the push (COMPLETED follows a successful push) | M08 | merged → M08-T05 |
| BX-04 | Clone a private GitHub repo with a token or SSH key | P0 | ✓ `repo_url` + `GITHUB_TOKEN` | M04 | merged → M04-T25 |
| BX-05 | Merge to `main` and push on its own, under the factory's git name | P0 | ✓ `FACTORYX_AUTO_DELIVER=true` | M04 | merged → M04-T26 |
| BX-06 | Commit `factory-logs/` (agent logs and prompts) into the target repo | P0 | ✓ prompts, events, calls, checks, tasks, floor, report | M08 | merged → M08-T08 |
| BX-07 | Generate and commit `FACTORY.md` | P0 | ✓ four required sections, from stored data | M08 | merged → M08-T08 |
| BX-08 | Update the target repo's README | P0 | ◐ appended section (requirement + delivered tasks); M08-T06 agent rewrite still pending | M08 | merged → M08-T08 |
| BX-09 | Break nothing: existing tests must still pass before a push | P0 | ◐ checks run, no baseline gate | M05 | pending |
| BX-10 | Fresh-clone check before `done`: install, reset DB, test, build | P0 | ✗ | M10 | pending |
| BX-11 | Pick up new GitHub issues during the run | P1 | ✗ | M06 | pending |
| BX-12 | Ask a person when unsure (`waiting_on_human`) | P1 | ◐ analyst lists `open_questions` | M03 / M07 | pending |
| BX-13 | Decision log: unclear spec, decided on purpose, written down | P1 | ◐ analyst open questions/risks + plan + repairs written to FACTORY.md | M08 | merged → M08-T08 |
| BX-14 | Run the stack: Node 22, pnpm 10, PostgreSQL via Docker Compose, private registry | P1 | ◐ pnpm found, no Docker | M04 | pending |
| BX-15 | Test in a real browser with Playwright, plus screenshots | P1 | ✗ | M05 | pending |
| BX-16 | Factory writes backend and frontend tests for each acceptance criterion | P1 | ◐ tester role exists | M05 | pending |
| BX-17 | Sunset UI rules in the context of every frontend task | P1 | ✗ | M02 / M03 | pending |
| BX-18 | Run the same checks as the repo's CI workflow (install, types, test, build) | P1 | ◐ discovery has no CI-workflow source | M04 | pending |
| BX-19 | Model setup for the day: OpenAI-compatible endpoint, shared rate limits | P1 | ✓ event model configured and pinged (see BX-25) | M02 | done (config only) |
| BX-20 | Honest `human_interventions` running total | P1 | ◐ human actions are audited | M07 / M08 | pending |
| BX-21 | Independent review required before every push | P1 | ◐ REVIEWING exists, not tied to a push | M05 | pending |
| BX-22 | `INSTRUCTION.md`: run the factory, start a job, follow a job | P2 | ✓ written and published | M10 | done |
| BX-23 | One command to start a job from a repo URL and a problem file | P2 | ✗ dashboard only | M07 | pending |
| BX-24 | Pre-reveal rehearsal: the six checks on slide 22 | P2 | ✗ | M10 | pending |
| BX-25 | Event model `qwen3-coder-next` wired as an `openai` provider | P0 | ✓ ping 200 | config | done (config only) |
| BX-26 | Fair use on the shared GPUs: at most 2 agents, long timeouts, retry 502/503 | P0 | ◐ concurrency 2, timeout 600 s set | M02 | pending |
| BX-27 | Factory Floor token and endpoint configured, live check | P0 | ✓ heartbeat 202 | config | done (config only) |
| BX-28 | Token hygiene: keys only in `.env`, never committed, never logged | P0 | ✓ `.env`/`models.json` gitignored; names scrubbed | M09 | done |
| BX-29 | Event model only from 10am to 7pm: a fallback model must be ready | P1 | ◐ free providers still in `models.json` | M02 | pending |

`✗` missing · `◐` partly there.

## Factory Floor reporting contract (received)

This resolves **M08-T03**: the spec now exists.

- `POST http://SERVER:8787/v1/events`, `Authorization: Bearer <team token>`, `Content-Type: application/json`, body at most 32 KB.
- Limit: 30 messages a minute per team. The server address and token are given out on the day.
- `type` is the only required field: `pipeline`, `heartbeat`, `stage_change`, `human_intervention`, `artifact` or `done`. A field left out keeps its last value.
- `pipeline`: `stages` is 1–20 unique names of at most 30 characters each; `stage` is the current one. Send it again if the stages change.
- `heartbeat`, every 60 s even when nothing changed, plus an extra message straight away when the stage or status changes. Fields:
  - `stage`, `status` (`working` | `blocked` | `waiting_on_human` | `done`), `now` (at most 200 characters, shown on the big screen);
  - `progress {done,total}`, `tests {passed,failed}`, `agents_active`;
  - `human_interventions` (running total), `links` (at most 5; `deploy` adds a LIVE badge; also send `repo`);
  - `usage {llm_calls, by_model:[{model,input_tokens,output_tokens,cache_read_tokens,cost_usd}]}`: running totals; leave out `cost_usd` for local models.
- `done`: compulsory. The finish time is the **first** `done`. Sending `status: working` afterwards clears the finish time until the next `done`.
- Replies: 202 received, 400 with a `problems` list, 401 bad token, 429 rate limited.
- 3 minutes without a message turns the tile to STALLED.
- A report must never crash the factory: about 5 s timeout, catch every error. Run the timer outside the agent loop.

## Tasks

### BX-01 — Clean public repo (P0)
- **Rule:** The factory's code goes in a public GitHub repo with an open-source licence. the organiser's company name must not appear in any form (any case, or as the npm scope), and neither may the client's name. This applies to the repo name and description, README, INSTRUCTION.md, code, comments, config, prompts, commit messages and git emails. "Git keeps history. Deleting it later is too late."
- **Today:** No tracked file mentions it, but all 11 commits are authored with a company email address. There is no licence.
- **Work:**
  - Publish from a new repo with fresh history (one squashed initial commit) under a non-company name and email.
  - Add a `LICENSE` (MIT or Apache-2.0).
  - Add a check script (and a pre-push hook) that fails if the banned words appear in tracked files, commit messages or author/committer emails.
  - Keep `.env`, `models.json`, `.npmrc` and tokens out of the repo.
  - Check `chatgpt-prompts.text` and `specification/` before publishing them.
- **Done when:** The check script passes on the public repo, and `git log --format='%ae %ce'` shows no company address.

### BX-02 — Factory Floor reporter (P0)
- **Rule:** Send `pipeline` at the start, a `heartbeat` every 60 s, and an extra message when the stage or status changes. See the contract above.
- **Today:** Not built (M08-T03 blocked, M08-T04 and T05 pending).
- **Work:**
  - `factoryx/reporting/floor.py`: an asyncio task started with the orchestrator and kept independent of agent work. It builds the heartbeat from stored data.
  - Fields: stage = current phase; status mapped from the project state (BLOCKED → `blocked`, waiting for an answer → `waiting_on_human`, otherwise `working`); `now` = latest event; progress = done tasks / total tasks; tests = latest test round; agents_active; usage = running totals per model from `model_calls`.
  - Send `stage_change` on every phase transition. Stay under 30 messages a minute.
  - Config from env: `FACTORY_FLOOR_URL`, `FACTORY_FLOOR_TOKEN`. The token is scrubbed from logs.
  - Also write every message to a local file sink, so the trail survives even if the server is down.
- **Stages to report (proposal):** `analyze, plan, execute, integrate, test, review, deliver` (proposed; to confirm at the merge decision).
- **Done when:** Tests against a local fake server show the pipeline, a heartbeat each minute, stage changes, totals that only go up, errors swallowed and 429 respected. A live run is accepted with 202.

### BX-03 — Send `done` exactly once (P0)
- **Rule:** Compulsory. Without `done` we are not finished, and the first `done` sets the finish time.
- **Work:**
  - Send `done` after the push to `main` succeeds (BX-05) and the fresh-clone check passes (BX-10). The message gives the result (for example "N/N tests passing"), with `links.repo`.
  - Persist that it was sent, so a restart does not send it twice.
  - Decide what happens when a new issue arrives after `done` (BX-11): sending `working` clears the finish time.
- **Done when:** A test shows one `done` per project, a restart does not resend it, and a failing push sends no `done`.

### BX-04 — Clone a private repo (P0)
- **Rule:** The repository is private; the factory needs a GitHub token or SSH key.
- **Today:** Projects take only a local path.
- **Work:**
  - `POST /api/projects` (and the CLI, BX-23) also accepts `repo_url`. The factory clones it into `FACTORYX_HOME/repos/<id>` with `GITHUB_TOKEN`, using a credential helper or header and never putting the token in the URL or in logs.
  - Check that the token has push access before starting.
- **Done when:** A test clones from a local bare repo by URL. A live check clones a private repo.

### BX-05 — Merge to `main` and push on its own (P0)
- **Rule:** Only the factory commits, under its own git name. The last commit on `main` at the freeze is what gets judged. A person committing after the reveal means disqualification.
- **Today:** `process.py:93` refuses `git push`. Merging needs `POST /merge` from a person. The identity is `FactoryX <factoryx@localhost>`.
- **Work:**
  - New setting `FACTORYX_AUTO_DELIVER=true`: after REVIEWING and the quality gate pass, merge the integration branch into `main`, then push.
  - Change the push ban to allow pushes only to the project's own remote and target branch. Never force-push.
  - If the remote moved (for example the organisers pushed issues or files), fetch, merge, re-run the checks, then push.
  - Make the git identity configurable and send it with every commit. Use a neutral bot name and email.
- **Done when:** A test against a local bare remote shows a push to `main`, no force push, and a rejected push followed by fetch, re-check and retry.

### BX-06 — `factory-logs/` in the target repo (P0)
- **Rule:** Agent logs and prompts go into a `factory-logs/` folder in the repo. "No trail, no proof."
- **Work:**
  - During DELIVERING, export to `factory-logs/`: events (JSONL), every model call with its prompt and response, check runs with output tails, reviews, repairs and Floor messages.
  - Redact secrets with the existing scrubber.
  - Keep files under GitHub's size limits; split or compress big ones.
- **Done when:** A test shows the folder in the pushed commit with prompts present and no secrets.

### BX-07 — `FACTORY.md` (P0)
- **Rule:** One or two pages: how the factory works, how it tested its own work, the decisions it made and why, and where it got stuck and what the humans did.
- **Work:** Generate it from the final report (M08-T02), the decision log (BX-13) and human-intervention events. Every statement comes from stored data. Commit it at the repo root.
- **Done when:** A test checks that each section is present and that its numbers match the report.

### BX-08 — Updated README (P0)
- **Rule:** The README is updated for the feature.
- **Work:** This is M08-T06 (Documentation Engineer role): edit the README through the normal worktree, merge and verify path.
- **Done when:** M08-T06's verification passes.

### BX-09 — Break nothing (P0)
- **Rule:** −10 points if a test that was already in the repo fails at the freeze.
- **Work:**
  - Record a baseline before EXECUTING: run the existing tests on the base commit.
  - Block a push when a test that passed in the baseline now fails. Report tests that were already failing separately.
  - Never delete or skip existing tests to make them pass: the reviewer rejects it and the diff is checked for it.
- **Done when:** A test shows a regression blocks the push, an already-failing test is reported but does not block it, and a deleted test is flagged.

### BX-10 — Fresh-clone check (P0)
- **Rule:** `main` at the freeze must work from a fresh clone: install, reset the database, test, build.
- **Work:** Before `done`, clone the pushed `main` into a temporary folder and run install, DB reset or seed (BX-14), tests, type check and build. If anything fails, go back to repair.
- **Done when:** A test shows a missing committed file is caught by the fresh-clone check.

### BX-11 — New GitHub issues during the run (P1, 15 pts)
- **Rule:** More stories might arrive as GitHub issues while the run is going. Hidden tests cover them.
- **Work:**
  - Poll the repo's open issues (about every 60 s, using ETag) and turn each new one into a change request (M06). The issue body becomes the requirement.
  - Comment on the issue when it is picked up and when it ships; close it with the commit.
  - Decide how issues arriving after `done` are handled (BX-03).
- **Done when:** A test with a fake GitHub API shows a new issue becomes a change request, is delivered and pushed, and the issue is commented on.

### BX-12 — Ask a person when unsure (P1, Judgement 10 pts)
- **Rule:** When the spec is unclear, the factory asks or decides on purpose. "Give it a clear way to reach you."
- **Today:** The analyst outputs `open_questions`, but nothing uses them.
- **Work:**
  - Blocking questions put the project in a `waiting_on_human` hold.
  - The question shows on the dashboard and in the CLI, and is sent in the Floor `now` field.
  - `POST /api/projects/{id}/answer` resumes the project with the answer.
  - Each answer counts as a human intervention.
  - After a set timeout, the factory decides by itself and records the decision (BX-13).
- **Done when:** A test shows the question, the hold, the answer and the resume. A second test shows the timeout leads to a recorded decision.

### BX-13 — Decision log (P1)
- **Rule:** The factory "spots an unclear spec, asks or decides on purpose, and writes it down."
- **Work:** Store every assumption, decision and answer as an event with the question, the choice made and the reason. They feed `FACTORY.md` and `factory-logs/`.
- **Done when:** A test shows the decisions appear in `FACTORY.md`.

### BX-14 — Run the stack (P1)
- **Rule:** A pnpm 10 workspace (API: Node 22, Fastify 5, Drizzle, Zod, JWT; web: React 19, Vite 7, React Router 7, TanStack Query 5, Sunset UI). PostgreSQL 17 runs with Docker Compose. Sample data loads with one command. API tests need the database.
- **Work:**
  - Discovery reads `docker-compose.yml` and the `package.json` scripts (`db:*`, `seed`, `migrate`).
  - Before checks run: `docker compose up -d` and wait until the database is healthy, then reset and seed.
  - Allow `docker` in the process runner, limited to `compose` subcommands in the repo.
  - Use the private npm registry through the user's `~/.npmrc`, which is never committed.
- **Done when:** A rehearsal on a sample repo with the same stack runs install, database, test and build green.

### BX-15 — Real-browser testing (P1, hidden tests are browser-based)
- **Rule:** The hidden tests click through the app like a person; the factory should test the same way.
- **Work:**
  - A tester task writes Playwright tests for each user-facing acceptance criterion.
  - The TESTING phase starts the API and web servers, runs Playwright with Chromium and saves screenshots to `factory-logs/`.
  - Failures go into self-healing like any other check.
- **Done when:** In the rehearsal, a Playwright test clicks through a page, a screenshot is saved, and a broken button is caught.

### BX-16 — Tests for each acceptance criterion (P1, 50 pts)
- **Rule:** Hidden tests check the backend and frontend on cases we have not seen.
- **Work:**
  - The planner turns every acceptance criterion into API tests (Vitest), component tests (Testing Library) and E2E tests (BX-15), including edge and error cases.
  - The quality gate needs test evidence for each criterion.
- **Done when:** The quality gate shows every criterion linked to a passing test.

### BX-17 — Sunset UI rules (P1)
- **Rule:** Every screen uses Sunset. New screens must too, and Sunset components can't be restyled. The rules are in `node_modules/@<org-scope>/sunset-ui/agents/llms.txt` and `llms-full.txt`.
- **Work:**
  - Discovery picks up those files, and context assembly adds them to every frontend coder and reviewer task.
  - The reviewer flags any restyling of Sunset components.
  - The package scope contains the banned word, so the path must be read at runtime, not written into the public factory repo. Look up the package by globbing for `*/sunset-ui/agents/llms*.txt`.
- **Done when:** A test shows frontend tasks get the rules file in their context.

### BX-18 — CI parity (P1)
- **Rule:** The repo's CI (GitHub Actions) runs install, type check, test and build. All of them must pass at the freeze.
- **Work:** Read `.github/workflows/*.yml` as a toolchain source, so the factory runs the same commands. Add pnpm workspace type checking (for example `pnpm -r typecheck` / `tsc -b`).
- **Done when:** A test shows discovery returns the workflow's steps.

### BX-19 — Models for the day (P1)
- **Rule:** After the reveal, only free or open-weight models; no Claude. The factory must take any OpenAI-compatible URL and key. The organisers may host Qwen Coder (not confirmed). Sixty teams share one office network.
- **Work:**
  - Prepare a ready `openai`-kind provider entry for a shared endpoint.
  - Have at least two free providers configured as fallbacks.
  - Tune the router for rate limits.
  - Add a one-line switch documented in `INSTRUCTION.md`.
- **Done when:** A live run on the shared or a free endpoint completes the rehearsal.

### BX-20 — Honest `human_interventions` (P1)
- **Rule:** A running total of every time a person typed, approved or fixed something. "Be honest: we check."
- **Work:** Count every `human:*` event: starting, answering, approving, resuming and restarting. Send the total in the heartbeat and send a `human_intervention` message as each one happens.
- **Done when:** A test shows the count equals the human events in the audit log.

### BX-21 — Review before every push (P1)
- **Rule:** The agent that writes the code should not be the only one to check it. Add a second check before every push.
- **Today:** REVIEWING exists.
- **Work:**
  - Allow a push only when the commit being pushed has a clean review.
  - Make sure the reviewer is a different model from the coder.
- **Done when:** A test shows a push of an unreviewed commit is refused.

### BX-22 — `INSTRUCTION.md` (P2)
- **Rule:** It explains how to run the factory, how to start a job, and how to follow a job through each stage. A stranger must be able to follow it.
- **Work:** Write it from the README quick reference plus BX-23. It must not contain the banned word.
- **Done when:** Someone new follows it on a clean machine without help.

### BX-23 — One-command job start (P2)
- **Rule:** A UI is optional; a command line is fine.
- **Work:** `python -m factoryx run --repo <url> --problem <file>` starts the backend if needed, creates and starts the project, and prints stage progress until it finishes. Questions (BX-12) are answered in the terminal.
- **Done when:** The rehearsal runs from one command.

### BX-24 — Pre-reveal rehearsal (P2)
- **Rule:** Before the reveal, prove each of these (slide 22):
  1. Clone a private repo and push to `main`.
  2. Node 22, pnpm 10 and PostgreSQL in Docker all work.
  3. `pnpm install` gets a package from the private registry.
  4. The factory clicks through a page, screenshots it, and picks up a new issue.
  5. It runs on a free model through an OpenAI-compatible URL.
  6. It sends stages, a heartbeat and `done` to Factory Floor.
- **Work:** A sample private repo with the same stack and a small feature request, run end to end. Record the results in `validation/`.
- **Done when:** All six are recorded as passed in `validation/BX-24-rehearsal.md`.

## Machine checklist (from the slides)
```sh
node -v            # 22 or later
pnpm -v            # 10
docker run --rm postgres:17-alpine postgres --version
npx playwright install chromium
gh auth status     # or a GitHub token
# ~/.npmrc (never commit): scoped registry + _authToken from the registry's setup guide
```

## Event-day access (received 2026-12-12, by email and the team LLM guide)

Team id `ek-prompt-ki-factory`. Both tokens live only in `.env` (gitignored). They are never written into the repo.

| Item | Value | Where configured |
|---|---|---|
| LLM base URL | the event's OpenAI-compatible `/v1` URL | `.env` `EVENT_LLM_BASE_URL` |
| LLM token (`llm_…`) | team token | `.env` `EVENT_LLM_API_KEY` |
| Model | `qwen3-coder-next`, 131,072-token context, tool calls supported | `models.json`, provider `event`, kind `openai` |
| Factory Floor endpoint | `/v1/events` on the floor server (HTTPS) | `.env` `FACTORY_FLOOR_URL` |
| Floor token (`ft_…`) | team token. **Not** the LLM token: they must not be swapped | `.env` `FACTORY_FLOOR_TOKEN` |

Live checks on 2026-12-12: an LLM chat call returned 200, and a Floor `heartbeat` returned 202 (`team: ek-prompt-ki-factory`).

Rules from the LLM guide:
- The model is free **10am–7pm today** only (BX-29).
- All teams share two GPUs, at about 12–15 tokens/s. Run **1–2 agents at a time**: `FACTORYX_MAX_CONCURRENCY=2`.
- Slow output means 4096 tokens can take about 5 minutes, so `FACTORYX_REQUEST_TIMEOUT=600`.
- Keep one conversation going: the server caches the start of the prompt. Our stable system-prompt prefix already helps with this.
- 502/503 means a GPU is restarting: wait 10–20 s and retry (BX-26). 401 means a wrong token; 404 means a wrong URL.
- No token budget, and no load tests.
- If a token leaks, ask an organizer for a new one; the old one then stops working.

### BX-25 — Event model wired (P0)
- **Done:** `models.json` has provider `event` (kind `openai`) with model `qwen3-coder-next` (free, tier 3, every capability, 131,072 context). A live ping returned 200.

### BX-26 — Fair use on shared GPUs (P0)
- **Done in config:** concurrency 2 and a 600 s request timeout.
- **Remaining:** check that the router retries 502/503 after 10–20 s rather than marking the model dead. Its outage backoff is capped at 30 s and the circuit breaker opens after 3 failures, so with only one model the breaker could block the whole run.

### BX-27 — Floor configured (P0)
- **Done:** a live `heartbeat` returned 202. The reporter (BX-02) starts automatically, because `FACTORY_FLOOR_URL` is set.
- **Caution:** never send a test `done` before the real run: the first `done` sets our finish time.
- **Safeguards (2026-12-12):**
  - Only a project started while reporting is on is reported. It is claimed with a persisted `floor.tracked` event, so older test projects are never sent.
  - With `FACTORY_FLOOR_DRY_RUN=true`, messages are only written to `.factoryx/logs/floor.jsonl`. A project claimed in dry-run is never reported for real.
  - Tests: `tests/test_floor.py::test_projects_not_started_while_reporting_is_on_are_never_sent`, `::test_dry_run_logs_but_sends_nothing_and_never_leaks_into_a_real_run`.

### BX-28 — Token hygiene (P0)
- **Done:** both tokens are only in `.env`, which is gitignored. Env names containing `KEY` or `TOKEN` are removed from child processes and scrubbed from recorded output.

### BX-29 — Fallback after 7pm or during an outage (P1)
- The free providers (NVIDIA, Groq, OpenRouter) stay in `models.json` as fallbacks. Before the reveal, confirm their keys still work.
