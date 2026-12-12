# INSTRUCTION.md: run FactoryX, start a job, follow it

FactoryX is an autonomous software factory. You give it a repository and a problem statement. It analyzes,
plans, writes code and tests, runs the repository's checks, repairs failures, has an independent reviewer
check the result, then merges into `main` and pushes. It runs on free or open-weight models through any
OpenAI-compatible endpoint.

## 1. Install (once)

You need Python 3.11+, Node.js 18+ and Git. Docker is only needed if the target app needs a database.

```powershell
git clone <this repository> factoryx
cd factoryx
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1     # macOS/Linux: sh scripts/setup.sh
```

This creates `.venv\`, `.env` and `models.json` (both gitignored), and builds the dashboard.

## 2. Configure the model (one line to switch)

In `.env`, point a provider at any OpenAI-compatible endpoint:

```
EVENT_LLM_BASE_URL=https://<your-endpoint>/v1
EVENT_LLM_API_KEY=<your key>
```

In `models.json`, add the provider and the model id:

```json
"providers": [{"name": "event", "kind": "openai", "base_url_env": "EVENT_LLM_BASE_URL", "api_key_env": "EVENT_LLM_API_KEY"}],
"models": [{"id": "<model-id>", "provider": "event", "free": true, "tier": 3, "coding": 5, "reasoning": 4,
            "capabilities": ["analyze", "plan", "code", "test", "review"], "context_tokens": 131072}]
```

On a shared, slow endpoint, also set `FACTORYX_MAX_CONCURRENCY=2` and `FACTORYX_REQUEST_TIMEOUT=600`.

## 3. Configure delivery and status reporting

```
FACTORYX_AUTO_DELIVER=true            # the factory merges into main and pushes by itself
FACTORYX_DELIVER_BRANCH=main
GITHUB_TOKEN=<token with push access> # for private HTTPS repos (or use SSH remotes)

FACTORY_FLOOR_URL=<status endpoint>   # optional live status board; empty = off
FACTORY_FLOOR_TOKEN=<team token>
FACTORY_FLOOR_DRY_RUN=false           # true = only log messages to .factoryx/logs/floor.jsonl
```

## 4. Start the factory

```powershell
.\.venv\Scripts\python -m factoryx
```

Check it is ready: `Invoke-RestMethod http://127.0.0.1:8700/api/health` should show `status: ok`.
The dashboard is at http://127.0.0.1:8700.

## 5. Start a job

From a repository URL (it is cloned into `.factoryx\repos\`):

```powershell
$body = @{ name = "my-job"; repo_url = "https://github.com/<owner>/<repo>.git";
           requirement = [IO.File]::ReadAllText("$PWD\problem.md"); actor = "me" } | ConvertTo-Json
$p = Invoke-RestMethod -Method Post http://127.0.0.1:8700/api/projects -ContentType 'application/json' -Body $body
Invoke-RestMethod -Method Post "http://127.0.0.1:8700/api/projects/$($p.id)/start" -ContentType 'application/json' -Body '{"actor":"me","reason":"start"}'
```

Or use a local repository: in the dashboard, open **New project**, give the path and the problem text, and
press **Start**.

## 6. Follow the job through each stage

Stages: **analyze → plan → execute → integrate → test → review → deliver**. Test and review loop back to
execute when something must be repaired.

| Where | What you see |
|---|---|
| Dashboard (http://127.0.0.1:8700) | stage, tasks, agents, live event feed, tests, tokens, quality gate |
| `GET /api/projects/<id>` | current stage and status (`BLOCKED`/`FAILED` include the reason) |
| `GET /api/projects/<id>/events` | every step, in order |
| `GET /api/projects/<id>/report?format=md` | the full run report |
| `.factoryx\logs\floor.jsonl` | every status message sent to the status board |

When the job finishes, `main` in the target repository holds the feature, the tests the factory added, an
updated README, `FACTORY.md` (how it worked, how it tested itself, its decisions, where it got stuck) and
`factory-logs/` (every prompt and answer, events, model calls and check runs).

If a job stops at `BLOCKED`, read the reason, fix the cause (for example a model key), then resume it:
`POST /api/projects/<id>/resume` with `{"actor":"me","reason":"..."}`. Every such action is recorded as a human
intervention.
