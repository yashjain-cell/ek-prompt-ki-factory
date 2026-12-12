# FactoryX

An autonomous multi-agent software factory. It takes a requirement and a repository, then plans,
implements, tests, reviews and repairs code using free open-weight models from several providers
(OpenRouter, Groq, NVIDIA API Catalog, Ollama). It runs standalone and needs no Claude or GPT runtime.

## Quick reference

| Component | Prerequisites | Install command (repo root) | Start command | Local URL |
|---|---|---|---|---|
| Backend (API + orchestrator) | Python 3.11+, Git | `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1` | `.\.venv\Scripts\python -m factoryx` | http://127.0.0.1:8700/api/health |
| Frontend (dashboard) | Node.js 18+ with npm | included in the setup script (`npm install` + `npm run build`) | nothing extra: the backend serves the built dashboard | http://127.0.0.1:8700 |
| Frontend dev server (optional, only to edit the UI) | Node.js 18+ with npm | same as above | `cd frontend; npm run dev` | http://localhost:5173 |
| Database | none: SQLite is built into Python | none: created automatically | starts with the backend | file: `.factoryx\factoryx.db` |
| AI model providers | an API key for at least one of OpenRouter, Groq or NVIDIA, or a local Ollama | configure `.env` + `models.json` (step 4) | external services, nothing to start (Ollama: run it yourself) | n/a |

**How many terminals?** One for normal use: the backend serves both the API and the dashboard on
port 8700. Open a second terminal only if you are changing the frontend and want hot reload
(`npm run dev`). No other services (database server, queue, Docker) are needed.

## Installation guide

Commands below are for **Windows PowerShell**, run from the **repository root** (the folder that
contains `README.md`, `pyproject.toml` and `scripts\`) unless a step says otherwise. macOS/Linux
equivalents are given where they differ.

### Step 1: Install the prerequisites

| Tool | Version | Why it's needed | Check it (any terminal) |
|---|---|---|---|
| Git | any recent version (tested with 2.52) | FactoryX works in git branches and worktrees of the repository you give it | `git --version` |
| Python | **3.11 or newer** (`pyproject.toml`; tested with 3.13) | runs the backend | `python --version` |
| Node.js + npm | Node **18 or newer** (needed by Vite 5; tested with Node 22 / npm 10) | builds and serves the dashboard | `node --version` and `npm --version` |
| A model provider | — | the agents call AI models. Free tiers work. Without one you can still start everything and use the offline `mock` provider (step 4c) | — |

Windows notes:
- When installing Python, tick **"Add python.exe to PATH"**. If `python --version` opens the
  Microsoft Store or isn't found, Python isn't on PATH yet; re-run the installer or reopen the terminal.
- Node.js from nodejs.org includes npm.

### Step 2: Get the code

```powershell
git clone <repository-url> software-factory
cd software-factory
```

`<repository-url>` is the URL of wherever your team hosts this repository (ask whoever gave you
access). If you already have the folder, just `cd` into it.

**Verify:** `Test-Path pyproject.toml` prints `True`.

### Step 3: Install the dependencies

**Option A: setup script (recommended).** One command does everything below in Option B:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

macOS/Linux: `sh scripts/setup.sh`

What it does, in order:
1. creates a Python virtual environment in `.venv\` (an isolated copy of Python for this project);
2. installs the backend and its dependencies (FastAPI, Uvicorn, Pydantic, httpx, pytest) into it;
3. creates `.env` from `.env.example` and `models.json` from `models.example.json`, **only if they don't exist yet** (your edits are never overwritten);
4. runs `npm install` and `npm run build` in `frontend\`, producing `frontend\dist\` (the built dashboard).

**Expected output:** the last line starts with `Setup done. Edit .env and models.json, then:`.

**Option B: manual steps** (same result; useful if the script fails part-way):

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
if (-not (Test-Path models.json)) { Copy-Item models.example.json models.json }
cd frontend
npm install
npm run build
cd ..
```

**Verify:**
- `.\.venv\Scripts\python -c "import factoryx; print('ok')"` prints `ok`
- `Test-Path frontend\dist\index.html` prints `True`

**Common errors:**
- *"running scripts is disabled on this system"*: you ran `.\scripts\setup.ps1` directly; use the
  `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1` form above (it applies to that one run only).
- *"npm not found: dashboard not built (API still works)"*: Node.js is missing or not on PATH.
  Install it, open a new terminal, then run `cd frontend; npm install; npm run build; cd ..`.

### Step 4: Configure

Two files, both in the repository root, both ignored by git (they hold your keys and model choices):

| File | Created from | Holds |
|---|---|---|
| `.env` | `.env.example` | provider URLs and API keys, plus FactoryX settings |
| `models.json` | `models.example.json` | which providers and model ids the agents may use |

> `.env` is read from the **current directory** when the backend starts. Always start the backend
> from the repository root, otherwise it runs with default settings and finds no models.

#### 4a. `.env`: provider keys (mandatory for real runs)

Open `.env` in an editor. Fill in **only the providers you use**; a provider with no URL (or no
key, except Ollama) is simply inactive.

| Variable | What to put |
|---|---|
| `OPENROUTER_BASE_URL`, `OPENROUTER_API_KEY` | `https://openrouter.ai/api/v1` and your OpenRouter key |
| `GROQ_BASE_URL`, `GROQ_API_KEY` | `https://api.groq.com/openai/v1` and your Groq key |
| `NVIDIA_BASE_URL`, `NVIDIA_API_KEY` | `https://integrate.api.nvidia.com/v1` and your NVIDIA API Catalog key |
| `OLLAMA_BASE_URL` | the root URL of your local Ollama server (no key) |

Replace any key values already in the file with **your own** keys. Never commit `.env` or paste
keys into issues or chat.

#### 4b. `.env`: FactoryX settings (optional, defaults work)

| Variable | Default | Meaning |
|---|---|---|
| `FACTORYX_HOST` / `FACTORYX_PORT` | `127.0.0.1` / `8700` | where the backend listens. The dev server's proxy (`frontend\vite.config.ts`) expects 8700 |
| `FACTORYX_HOME` | `.factoryx` | data folder: database, logs, worktrees, deliveries |
| `FACTORYX_MODEL_REGISTRY` | `models.json` | model config file |
| `FACTORYX_MODEL_ALLOWLIST` | empty | optional competition allowlist file (replaces the allowlist in `models.json`) |
| `FACTORYX_COMPETITION_MODE` | `true` | free models only, banned model families, `mock` refused. **Restart to change** |
| `FACTORYX_ALLOW_PAID` | `false` | must stay `false` while competition mode is `true` (otherwise the backend refuses to start). **Restart to change** |
| `FACTORYX_MAX_CONCURRENCY` / `FACTORYX_MAX_RETRIES` | `3` / `3` | parallel agent tasks / retries per task |
| `FACTORYX_REQUEST_TIMEOUT` / `FACTORYX_MAX_OUTPUT_TOKENS` | `120` / `4096` | per model call |
| `FACTORYX_MAX_PROCESSES` / `FACTORYX_PROCESS_TIMEOUT` | `4` / `600` | test/build processes run on your code: max concurrent / seconds |
| `FACTORYX_INSTALL_POLICY` | `lockfile` | dependency installs before checks: `lockfile`, `allow` or `deny` |
| `FACTORYX_MAX_REPAIRS` / `FACTORYX_MAX_PROJECT_REPAIRS` | `2` / `5` | self-healing attempts per failing check / per project (0 = off) |
| `FACTORYX_SHUTDOWN_TIMEOUT` | `10` | seconds to wait for running work on shutdown |
| `FACTORYX_MODEL_REFRESH_SECONDS`, `FACTORYX_ROUTER_MAX_ROUNDS`, `FACTORYX_BACKOFF_BASE`, `FACTORYX_BACKOFF_CAP`, `FACTORYX_BREAKER_THRESHOLD`, `FACTORYX_BREAKER_OPEN_SECONDS` | `900`, `2`, `1`, `30`, `3`, `30` | model router tuning (see [Model intelligence engine](#model-intelligence-engine)) |

#### 4c. `models.json`: choose models (mandatory for real runs)

- Replace every `REPLACE-...` id with an exact model id from your provider (or from the
  competition organisers).
- Remove the providers and models you don't use.
- The `*_env` fields name the `.env` variables a provider reads; keep them matching step 4a.
- Field meanings (`free`, `tier`, `coding`, `reasoning`, `capabilities`, `limits`, `budgets`)
  are explained in the `_comment` entries inside `models.example.json`.

**No keys yet? Try it offline:** keep the `mock` provider and its `canned` model, and set
`FACTORYX_COMPETITION_MODE=false` in `.env`. Mock answers are canned and labelled `mock`; use
this to explore the dashboard, not to build real software.

**Applying changes later:** edits to `.env` and `models.json` can be applied without a restart
(see [Reload configuration](#step-10-stop-restart-reload)), except the two settings marked
*Restart to change*.

### Step 5: Database and external services

- **Database:** nothing to install or run. FactoryX uses SQLite (a database stored in one file).
  `.factoryx\factoryx.db` is created on first start, and schema migrations run automatically on
  every start. There are no seed data or manual migration commands.
- **Other data in `.factoryx\`:** `logs\events.jsonl` (event log), `worktrees\` (agents' git
  working copies), `deliveries\<project-id>\` (patches and reports). Don't edit or delete it while
  the backend runs; deleting it erases all projects.
- **External services:** the model providers you configured, reached over HTTPS, so the machine
  needs internet access to them. Ollama, if used, must be installed and running locally before you
  start projects.

### Step 6: Start the backend

From the repository root (terminal 1):

```powershell
.\.venv\Scripts\python -m factoryx
```

macOS/Linux: `.venv/bin/python -m factoryx`

**Expected:** JSON log lines appear, one of them containing
`Uvicorn running on http://127.0.0.1:8700`. The command keeps running and doesn't return to the
prompt; leave this terminal open. On start it opens the database, takes an exclusive lock on
`.factoryx\orchestrator.lock` (so only one backend runs per data folder), and refreshes the
provider model catalogues.

### Step 7: Start the frontend

**Normal use: nothing to start.** The backend serves the dashboard built in step 3
(`frontend\dist`) at http://127.0.0.1:8700.

**Only if you are changing the frontend code** (terminal 2, backend still running):

```powershell
cd frontend
npm run dev
```

**Expected:** Vite prints `Local: http://localhost:5173/`. Open that URL; changes to
`frontend\src` reload instantly. The dev server forwards `/api` and `/ws` to the backend on port 8700.

To update the dashboard served on port 8700 after frontend changes: `cd frontend; npm run build`,
then refresh the browser (restart the backend only if `frontend\dist` didn't exist when it started).

### Step 8: Verify the installation

1. **Backend health** (new terminal):
   ```powershell
   Invoke-RestMethod http://127.0.0.1:8700/api/health
   ```
   Look at `status`:

   | `status` | Dashboard chip | Meaning | What to do |
   |---|---|---|---|
   | `ok` | **Factory ready** (green) | database, orchestrator and at least one usable model are up | nothing: ready |
   | `degraded` | **No AI model available** (orange) | running, but no model can be used | check step 4 and [Troubleshooting](#troubleshooting) |
   | `down` | **Factory not running** (orange) | database or orchestrator not up | check the backend terminal for errors |
   | no answer | **Server offline** (red) | backend not running or not reachable | start it (step 6) |

2. **Models:** `Invoke-RestMethod http://127.0.0.1:8700/api/models` lists every configured model
   with its eligibility, availability and last error.
3. **Dashboard:** open http://127.0.0.1:8700. The chip at the top should read **Factory ready**.
   The **How it works** guide inside the dashboard explains every screen.

### Step 9: Access the factory

| What | URL |
|---|---|
| Dashboard | http://127.0.0.1:8700 |
| REST API | http://127.0.0.1:8700/api/... (all endpoints listed under [API](#api)) |
| Interactive API docs (FastAPI) | http://127.0.0.1:8700/docs |
| Live event stream (WebSocket) | ws://127.0.0.1:8700/ws |
| Frontend dev server (optional) | http://localhost:5173 |

**First project:** in the dashboard, open **New project** and enter a name, the path of a git
repository on this machine (or an **empty folder** to build a new app from scratch), and the
requirement in plain words (paste the requirement document's text). Then press **Start**. The
run ends at `COMPLETED` with a patch and report in `.factoryx\deliveries\<project-id>\` and a
branch `factoryx/<project-id>/integration` in your repository. Your own branches change only when
you approve a merge (`POST /api/projects/{id}/merge`). Details: [Git workspaces](#git-workspaces-milestone-3).

### Step 10: Stop, restart, reload

| Task | Command |
|---|---|
| Stop the backend | `Ctrl+C` in its terminal (graceful: running work is shut down cleanly) |
| Stop the backend from another terminal | `Stop-Process -Id (Get-NetTCPConnection -LocalPort 8700 -State Listen).OwningProcess` |
| Is the backend running? | `Get-NetTCPConnection -LocalPort 8700 -State Listen` (no output = not running) |
| Restart the backend (needed after Python code changes, competition mode or `FACTORYX_ALLOW_PAID`) | stop it, then from the repo root `.\.venv\Scripts\python -m factoryx` |
| Reload configuration (`.env` + `models.json`) without a restart | `Invoke-RestMethod -Method Post http://127.0.0.1:8700/api/config/reload -ContentType 'application/json' -Body '{"actor":"me","reason":"config change"}'` |
| Stop the frontend dev server | `Ctrl+C` in its terminal, or `Stop-Process -Id (Get-NetTCPConnection -LocalPort 5173 -State Listen).OwningProcess` |
| Update after pulling new code | `.\.venv\Scripts\python -m pip install -e ".[dev]"`, then `cd frontend; npm install; npm run build; cd ..`, then restart the backend |

A reload is validated first; if the new config is invalid nothing changes. Projects that were
that were running when the backend stopped continue automatically when it starts again; a task
interrupted mid-run is retried (it counts as one attempt). Paused or blocked projects stay as they are.

**Typical day:** terminal 1 `.\.venv\Scripts\python -m factoryx`; terminal 2 only when editing the
UI: `cd frontend; npm run dev`; when done, `Ctrl+C` in each (frontend first).

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `python` not found, or it opens the Microsoft Store | Python not installed or not on PATH | install Python 3.11+ with "Add python.exe to PATH", reopen the terminal |
| `running scripts is disabled on this system` | PowerShell execution policy | `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1` |
| Setup prints `npm not found: dashboard not built` | Node.js missing | install Node.js 18+, reopen the terminal, `cd frontend; npm install; npm run build` |
| http://127.0.0.1:8700 returns `{"detail":"Not Found"}` | `frontend\dist` didn't exist when the backend started | `cd frontend; npm run build`, then restart the backend |
| Backend exits with `error while attempting to bind on address ('127.0.0.1', 8700)` | port 8700 in use (often a backend that's already running) | stop it (step 10), or set another `FACTORYX_PORT` in `.env` (the dev server proxy still expects 8700) |
| Backend exits with `another FactoryX orchestrator holds ...orchestrator.lock` | a second backend is using the same `FACTORYX_HOME` | stop the other one; only one backend per data folder |
| Backend exits with `FACTORYX_ALLOW_PAID cannot be true in competition mode` | conflicting settings | set `FACTORYX_ALLOW_PAID=false`, or `FACTORYX_COMPETITION_MODE=false` |
| Health is `degraded` / chip **No AI model available** | no usable model: missing key, `REPLACE-...` ids left in `models.json`, model not free, or the provider is unreachable | check `GET /api/models` for each model's last error; fix `.env`/`models.json`, then reload (step 10) |
| Model errors mention `getaddrinfo failed` or `ConnectError` | no network/DNS access to the provider (offline, proxy, VPN) | check internet access to the provider's URL |
| `.env` changes seem ignored | backend started from another folder, or not reloaded | start from the repo root; reload or restart (competition mode and `FACTORYX_ALLOW_PAID` need a restart) |
| Chip shows **Server offline** | backend not running, or the dev server can't reach port 8700 | start the backend (step 6); check step 8 |
| Creating a project fails with `repo_path is not a directory` | wrong path | use an absolute path to an existing folder |
| Project `BLOCKED`: `repo_path must be a git repository or an empty folder` | the folder has files but isn't a git repository | run `git init` and commit the files there, or use an empty folder |
| Project `BLOCKED`: `no_model_available` | no usable model when it started | configure a model, reload, then resume the project |

## Running the tests

| What | Command | Directory |
|---|---|---|
| Backend tests (no network; model endpoints are simulated) | `.\.venv\Scripts\python -m pytest` | repo root |
| Frontend tests | `npm test` | `frontend\` |

## Status

The roadmap, task tracking and verified progress live in [`specification/`](specification/README.md).
Update the progress numbers with `python scripts/spec_progress.py`.

## Layout

```
factoryx/
  config.py, errors.py, events.py      settings from env; structured errors; event fan-out + JSON logs
  core/lifecycle.py                    project + task state machines (pure rules)
  core/orchestrator.py                 single authority: drives phases, dispatches agents, recovery, shutdown
  core/phases.py                       phase handlers: ANALYZING, PLANNING, EXECUTING, INTEGRATING
  core/contracts.py                    TaskContract (agent input) + validated output schemas
  agents/roles.py                      agent registry: role -> capability, min tier, output schema
  agents/runner.py                     runs one role on one contract through the router, validates output
  providers/registry.py                model registry config + FREE_ONLY eligibility policy + allowlist + budgets
  providers/adapters.py                OpenRouter / Groq / NVIDIA / Ollama / generic / mock adapters; error classes
  providers/router.py                  ModelRouter: complexity routing, fallback, circuit breakers, backoff,
                                       rate limits, budgets, catalogue refresh, per-model stats
  providers/context.py                 token optimization: dedupe, relevant-file retrieval, fitting, summarization
  storage/store.py                     SQLite; every transition + its event in one transaction; schema migrations
  workspace/git.py                     integration branch, per-task worktrees, safe change application, merges
  workspace/process.py                 safe command execution: argv only, cwd confinement, denylist, timeouts,
                                       process-tree kill, output caps, secret scrubbing/redaction, recorded runs
  workspace/discovery.py               toolchain discovery: test/build/lint/type-check commands from manifests,
                                       Makefiles and instruction files, each with source and confidence
  workspace/checks.py                  runs discovered checks; PASSED / FAILED / BLOCKED / NOT_RUN from real runs only
  api/app.py                           REST + /ws (thin; delegates all state changes)
```

## Lifecycle

`IDLE → ANALYZING → PLANNING → EXECUTING → INTEGRATING → TESTING → REVIEWING → DELIVERING → COMPLETED`.
TESTING and REVIEWING can loop back to EXECUTING.

The other states:
- **Holds:** `PAUSED` and `BLOCKED`. Resuming returns the project to `resume_phase`.
- **Terminal:** `FAILED` and `CANCELLED`.

Rules for project phases:
- Each active phase has a **handler**. A handler creates its tasks idempotently, runs them, and
  returns the next phase. Creating tasks idempotently is what makes restarts safe.
- A phase **with no handler** moves the project to `BLOCKED` with an explicit reason. Execution is
  never faked. Today the project runs ANALYZING through TESTING for real (TESTING runs the repo's
  own tests, build, lint and type-check on the integrated code) and REVIEWING (an independent
  reviewer judges the full diff), then DELIVERING (a patch and the final report under
  `FACTORYX_HOME/deliveries/<id>`) and reaches `COMPLETED`. Merging into one of your branches happens
  only when you approve it (`POST /api/projects/{id}/merge`).
  Failing checks start self-healing: a `debugger` agent gets the real output and the affected files,
  its fix is merged, and every check re-runs (TESTING → EXECUTING → INTEGRATING → TESTING). After
  `FACTORYX_MAX_REPAIRS` attempts per failing check (default 2) or `FACTORYX_MAX_PROJECT_REPAIRS` per
  project (default 5), it stops at `BLOCKED @ TESTING` with the full repair history.
  Critical or major review findings are repaired the same way (REVIEWING → EXECUTING → … → a fresh
  review of the new commit), within the same limits. A quality gate then labels every planned task
  VERIFIED, UNVERIFIED (evidence missing) or BLOCKED (evidence against it).

Tasks move `pending → running → done|failed|…`:
- **Running:** a task reaches `running` only through an atomic claim, so it is never executed twice.
- **Done:** a task reaches `done` only with evidence attached, for example the validated output
  schema, model, call id and token counts.
- **Retries:** a failed task retries up to `FACTORYX_MAX_RETRIES` times, then the phase is `FAILED`.

## Guarantees and how they're enforced

| Requirement | Mechanism |
|---|---|
| State persisted, every transition evented | `Store.transition_*` writes the state change and its event in one SQLite transaction |
| Single authority | Every state change goes through `Orchestrator`; the API only validates and delegates |
| Recovery after restart | On start, tasks left `running` by a crash are re-queued (the crashed attempt counts toward the retry limit), and projects in active phases are re-driven |
| No duplicate execution | Atomic `pending→running` claim, one driver per project, and an OS file lock so only one orchestrator can use a workspace |
| Concurrency limit | Global semaphore (`FACTORYX_MAX_CONCURRENCY`) around agent executions |
| Cancellation | In-flight agent calls are cancelled, then open tasks are set to `cancelled` |
| Graceful shutdown | Stop dispatching, wait up to `FACTORYX_SHUTDOWN_TIMEOUT`, then interrupt. Interrupted tasks go back to `pending` without losing an attempt |
| Pause | Dispatching stops, and agents already running finish with their results kept |
| Dashboard disconnect | WS clients are read-only subscribers. Slow ones have their oldest queued events dropped; disconnected ones are removed. Neither stops execution |
| Structured errors | `{"error": {"code", "message", "details"}}` on every API error; tasks and projects store the same structure |
| Model policy (FREE_ONLY) | Eligibility is checked again, against the current config, just before every request. A model may only run if it's free on one of these grounds: the competition allowlist, provider pricing (OpenRouter), running locally (Ollama), or the operator marking it free. Freeness is never inferred from a model's name. If eligibility can't be verified, the model is blocked. Claude, GPT and o-series models are banned in competition mode. Confidential projects may only use local providers. The basis for each decision is recorded on every request |
| Honest usage | Token counts are labelled ACTUAL or ESTIMATED; failed calls record no tokens. Remaining quota is shown only as the provider reported it, never invented |
| Human actions audited | Every endpoint that changes state requires `actor`, and those that take an action also require `reason`. Each action is logged as an event with actor `human:<actor>` |

## Git workspaces (milestone 3)

- **Repository requirement:** `repo_path` must be a git repository (with or without commits) or an
  **empty folder**. A folder with files that isn't a git repo stops at `BLOCKED @ EXECUTING`.
  - **Empty folder (greenfield):** FactoryX runs `git init` there, then builds everything from the requirement.
  - **No commits yet:** the integration branch starts from an empty-tree commit object that FactoryX
    creates itself; your `HEAD` stays unborn. An approved merge into that branch
    (e.g. `main`) fast-forwards it, so the delivery becomes its first history.
- **Integration branch:** when EXECUTING starts, FactoryX creates `factoryx/<project>/integration`
  from the repo's current `HEAD`. That commit is recorded as `base_commit`, and the branch is
  checked out in a worktree under `FACTORYX_HOME/worktrees/<project>/integration`.
- **Task worktrees:** each coder or tester task gets a fresh worktree on
  `factoryx/<project>/task-<id>`, branched from the integration tip. Because of that, a task
  starts with its dependencies' code already merged in.
- **What an agent sees and changes:**
  - **Input:** the full content of the task's planned files, up to set size limits, plus the
    list of files in the repo.
  - **Output:** complete files to write or delete.
- **Safety checks**, applied all-or-nothing before anything is written:
  - Paths must stay inside the worktree, and `.git` can't be touched.
  - An existing file can only be overwritten or deleted if the agent was shown its **full**
    content. Anything truncated or not shown can't be rewritten.
  - Writes have a size cap.
- **Commit and merge:** each task's changes are committed and then merged `--no-ff` into the
  integration branch. Merges run one at a time per repository. A conflict aborts the merge
  cleanly and fails the task with `merge_conflict`; its retry starts from the new integration tip.
- **Evidence:** a task reaches `done` only with its commit sha, merge sha and changed files
  recorded. INTEGRATING then checks in git that every one of those merges is on the
  integration branch.
- **Crash recovery:**
  - **Merged but not recorded:** if the process crashed after a task's merge but before it was
    recorded, the merge is found (by a `factoryx-merge:` trailer in the merge commit) and the
    task is marked `done` without running again.
  - **Leftover worktrees:** stale worktrees are cleaned up.
  - **Mid-merge integration worktree:** a merge left half-finished there is aborted, then the
    worktree is reset to its last commit.
- **Never touched:** your checked-out branch, `HEAD` and working tree, and any ref outside
  `factoryx/`. FactoryX never pushes. It only removes or resets its own worktrees and branches.
- **Repo hooks:** agent commits skip repository hooks (`--no-verify`), so the repository's own
  code is never run implicitly. Running repository code is the job of the TESTING phase.

## Model intelligence engine

Every agent reaches a model through one interface: `ModelRouter.complete(RouteRequest)`.

**Providers.** Each provider in `models.json` has a `kind`:

| Kind | Base URL variable points at | What FactoryX reads from it |
|---|---|---|
| `openrouter` | `.../api/v1` | model list with **pricing** (free = prompt and completion price `"0"`); `/key` quota (`free_model_daily_requests`, `limit_remaining`); 402 means quota exhausted |
| `groq` | `.../openai/v1` | model list (`active`, `context_window`); `x-ratelimit-*` headers (requests per day, tokens per minute) |
| `nvidia` | `.../v1` | chat. No model list or rate data is documented, so availability is reported as *unknown* rather than assumed |
| `ollama` | the server root | `/api/tags` and `/api/show` (context length). Local, so free |
| `openai` | any OpenAI-compatible `/v1` | `/models` when available |
| `mock` | — | canned, offline, labelled `mock`. **Refused in competition mode** |

A provider is active only when its URL (and key, unless it's local) is set.

**Routing.** Each task is classified SIMPLE, MEDIUM, COMPLEX or CRITICAL. The planner can set this directly; otherwise it's derived from the role, the scope and risk keywords.
- **Hard filters:**
  - free-only eligibility
  - capability and minimum tier
  - context window (including limits learned from context-length errors)
  - tool calling, when required
  - availability (catalog)
  - provider and model circuit breakers
  - cooldowns and exhausted quotas
  - proactive `rpm`, `rpd`, `tpm` and `tpd` pacing
  - token budgets
- **Ranking:**
  - SIMPLE and MEDIUM tasks prefer the cheapest adequate model.
  - COMPLEX and CRITICAL tasks prefer the strongest model, by coding or reasoning skill.
  - Ties break on historical performance (schema-valid outputs and call success per model and role), then latency against the task's deadline.

**Fallback.**
- **Failures handled:** rate limits (429), quota exhaustion (429 quota or 402), timeouts, outages (5xx, connection errors), unsupported operations (404 and "not supported"), context-length errors, and auth failures (401 or 403, which open the whole provider's circuit).
- **What carries over:** the **same** request moves to the next compatible model: instructions, context, checkpoint and output format.
- **Retries:** transient failures get bounded rounds of exponential backoff with jitter. A circuit breaker opens a failing model and later lets a single trial request through (half-open).

**Token optimization.**
- **Accounting:** actual vs ESTIMATED counts, and cached prompt tokens.
- **Budgets:** shared per day, per project, per task, per role, and per model per day (`limits.tpd`). Hitting a budget blocks the project for an operator decision.
- **Prompt shaping:** compact JSON; repeated context removed; relevant files retrieved for coding tasks; compressible context fitted to the largest usable model.
- **Summarization:** when a conversation doesn't fit any model, it's summarized.
- **Prompt caching:** a stable system-prompt prefix lets providers that cache prompts automatically reuse it.

## Model configuration reload

`POST /api/config/reload {actor, reason}` re-reads `.env`, `models.json` and the allowlist file without a restart:
- **Validated first:** if the new config is invalid, nothing changes and the old one stays active.
- **Atomic swap:** the new config replaces the old in one step, and a `config.reloaded` event records the version change and the diff.
- **Running requests:** each fallback attempt re-fetches the model's config by key and re-checks it, so a reload can only narrow what a running request may use. A model that was removed or became paid is refused before it's ever contacted.
- **Not reloadable:** competition mode and `FACTORYX_ALLOW_PAID` need a restart.
- **`.env` handling:** real environment variables always take precedence over `.env`.
- **Blocked projects:** a project `BLOCKED` with `no_model_available` or `budget_exhausted` doesn't resume on its own. `resume` is refused until a usable model exists.

## API

| Method | Path | |
|---|---|---|
| GET | /api/health | `ok` / `degraded` (no usable model) / `down`, plus database, orchestrator, models, providers and recent failures |
| GET | /api/models | per model: eligibility and basis, availability, circuit, rate-limit and quota state, latency, last error, requests, tokens (actual and estimated) |
| POST | /api/models/refresh | `{actor, reason}`: re-read provider catalogs and quota |
| GET | /api/budgets | configured token budgets and today's shared usage |
| GET | /api/agents, /api/usage | agent roles and live runs; token usage labelled ACTUAL or ESTIMATED |
| GET | /api/model-calls | `?project_id=`: per-call token accounting rows (no prompt content), for token analytics |
| GET | /api/processes | `?task_id=` or `?project_id=`: commands run (redacted argv, status, exit code, output tail) |
| GET | /api/projects/{id}/toolchain | discovered test/build/lint/type-check commands for the project's repo (runs nothing) |
| GET | /api/projects/{id}/test-runs | `?round=`: every check run (status, counts, output tail, commit tested) |
| GET | /api/projects/{id}/quality | Quality gate for the current integration commit: per task VERIFIED / UNVERIFIED / BLOCKED, each condition and acceptance criterion with its evidence |
| GET | /api/projects/{id}/report | Final run report built from stored data (`?format=md` for Markdown) |
| POST | /api/projects/{id}/merge | `{target_branch, actor, reason}`: human-approved merge of a COMPLETED delivery (fast-forward or normal merge, never force) |
| GET | /api/audit | every human action, newest first |
| GET | /api/config | active config version and execution settings |
| POST | /api/config/reload | `{actor, reason}`: validate and apply `.env` + `models.json` |
| POST | /api/projects | create (`name, repo_path, requirement, confidential, actor`) |
| GET | /api/projects, /api/projects/{id}, /api/projects/{id}/events?after=N | |
| POST | /api/projects/{id}/start, /pause, /resume, /cancel | body `{actor, reason}` |
| GET | /api/tasks/{id} | |
| POST | /api/tasks/{id}/transition | operator override: `pending`, `blocked`, `cancelled` or `done` (needs evidence). Allowed even after retries run out; needs `actor` and `reason`, and is logged as `human:<actor>` |
| WS | /ws | live event stream |

## Missing configuration

- **Model credentials and ids:** put them in `.env` and `models.json`, then call
  `POST /api/config/reload`; no restart needed. Until a usable model is configured,
  `/api/health` reports `degraded`, and a started project stops at `BLOCKED` with
  `no_model_available`.
- **Development without credentials:** use the `mock` provider (see `models.example.json`) with
  `FACTORYX_COMPETITION_MODE=false`. Every mock output is labelled `mock`, and the mock provider is
  refused in competition mode.
- **Not confirmed from provider docs** (to check against live endpoints, task M02-T25):
  - NVIDIA: whether `GET /v1/models` exists, and which auth header it uses (Bearer is assumed).
  - Ollama: whether non-streaming OpenAI-compatible responses include usage counts. Without them,
    tokens are recorded as ESTIMATED.
- **Competition reporting endpoint and format:** not provided yet. The reporting adapter will be
  built against the real spec.
