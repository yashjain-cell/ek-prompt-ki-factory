"""HTTP + WebSocket API. Thin: validates input, delegates every state change to the orchestrator."""
import logging
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import __version__
from ..agents.roles import ROLES
from ..config import Settings
from ..core import gate, report
from ..core.orchestrator import Orchestrator
from ..reporting.floor import FloorReporter
from ..errors import FactoryError, InvalidRequest
from ..events import EventBus
from ..providers.router import ModelRouter
from ..providers.registry import Registry
from ..storage.store import Store
from ..workspace.discovery import discover

log = logging.getLogger("factoryx.api")
DASHBOARD = Path(__file__).resolve().parents[2] / "frontend" / "dist"


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    repo_path: str | None = None   # a local git repository or empty folder, or:
    repo_url: str | None = None    # a (private) repository to clone; HTTPS auth from GITHUB_TOKEN
    requirement: str = Field(min_length=1)
    confidential: bool = False     # True => only providers marked local may see its code
    actor: str = Field(min_length=1, max_length=100)


class HumanAction(BaseModel):
    actor: str = Field(min_length=1, max_length=100)   # who, for the audit trail
    reason: str = Field(min_length=1)


class MergeIn(HumanAction):
    target_branch: str = Field(min_length=1, max_length=200)


class TaskTransitionIn(HumanAction):
    status: str
    evidence: dict | None = None


def create_app(settings: Settings, transport: httpx.AsyncBaseTransport | None = None,
               phases: dict | None = None, floor_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    """transport/phases are injection points for tests; production uses the defaults."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = Store(settings.db_path)
        router = ModelRouter(Registry.from_settings(settings), store, timeout=settings.request_timeout,
                             max_output_tokens=settings.max_output_tokens, transport=transport,
                             max_rounds=settings.router_max_rounds, backoff_base=settings.backoff_base,
                             backoff_cap=settings.backoff_cap, breaker_threshold=settings.breaker_threshold,
                             breaker_open_s=settings.breaker_open_seconds)
        orch = Orchestrator(settings, store, EventBus(settings.log_path), router, phases)
        app.state.store, app.state.orch = store, orch
        await orch.start()
        floor = None
        if settings.floor_url:
            floor = FloorReporter(orch, settings.floor_url, settings.floor_token, settings.floor_interval,
                                  transport=floor_transport, dry_run=settings.floor_dry_run)
            floor.start()
        app.state.floor = floor
        try:
            yield
        finally:
            await orch.shutdown()
            if floor:
                await floor.stop()
            await router.aclose()
            store.db.close()

    app = FastAPI(title="FactoryX", version=__version__, lifespan=lifespan)

    @app.exception_handler(FactoryError)
    async def _factory_error(_: Request, e: FactoryError):
        return JSONResponse({"error": e.to_dict()}, status_code=e.status)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, e: RequestValidationError):
        return JSONResponse({"error": {"code": "validation_error", "message": "invalid request",
                                       "details": {"errors": e.errors()}}}, status_code=422)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, e: Exception):
        log.exception("unhandled API error")
        return JSONResponse({"error": {"code": "internal_error", "message": "internal error",
                                       "details": {}}}, status_code=500)

    def orch(r: Request) -> Orchestrator:
        return r.app.state.orch

    # ---------------------------------------------------------------- health & registries
    @app.get("/api/health")
    async def health(r: Request):
        st, o = r.app.state.store, orch(r)
        reg = o.router.registry
        try:
            db_ok = st.ping()
        except Exception:
            db_ok = False
        usable = len(o.router.usable())
        status = "ok" if db_ok and o.started and usable else ("degraded" if db_ok and o.started else "down")
        return {"status": status, "version": __version__, "competition_mode": settings.competition_mode,
                "config_version": reg.version, "git": shutil.which("git") is not None,
                "db": "ok" if db_ok else "error", "orchestrator": o.status(),
                "models": {"total": len(reg.models), "usable": usable, "free_only": reg.free_only,
                           "allowlist": sorted(reg.allowlist) if reg.allowlist is not None else None,
                           "last_refresh": o.router.last_refresh},
                "providers": [{"name": p.name, "configured": p.configured, "local": p.local}
                              for p in reg.providers.values()],
                "recent_model_failures": st.recent_call_failures(5)}

    @app.get("/api/models")
    async def models(r: Request):
        """Registry + live routing state: eligibility, availability, circuit, rate limits, usage, quota."""
        return orch(r).router.stats()

    @app.post("/api/models/refresh")
    async def refresh_models(body: HumanAction, r: Request):
        """Re-read provider catalogues (availability, verified pricing, context) and quota info."""
        return await orch(r).router.refresh()

    @app.get("/api/budgets")
    async def budgets(r: Request):
        reg, st = orch(r).router.registry, r.app.state.store
        now = time.time()
        return {"configured": reg.budgets.model_dump(),
                "shared_tokens_used_today": st.tokens_used(since=now - now % 86400)}

    @app.get("/api/agents")
    async def agents(r: Request):
        return {"roles": [role.describe() for role in ROLES.values()],
                "active": list(orch(r).agents.values())}

    @app.get("/api/config")
    async def config(r: Request):
        return {"config_version": orch(r).router.registry.version, "registry_path": str(settings.registry_path),
                "competition_mode": settings.competition_mode, "allow_paid": settings.allow_paid,
                "max_concurrency": settings.max_concurrency, "max_retries": settings.max_retries}

    @app.post("/api/config/reload")
    async def reload_config(body: HumanAction, r: Request):
        """Re-read .env and models.json. Invalid config is rejected and the old one stays active."""
        return await orch(r).reload_config(f"human:{body.actor}", body.reason)

    @app.get("/api/usage")
    async def usage(r: Request):
        return r.app.state.store.usage()

    @app.get("/api/model-calls")
    async def model_calls(r: Request, project_id: str | None = None, limit: int = 5000):
        return r.app.state.store.list_model_calls(project_id, min(max(limit, 1), 20000))

    @app.get("/api/processes")
    async def processes(r: Request, task_id: str | None = None, project_id: str | None = None, limit: int = 200):
        if not (task_id or project_id):
            raise InvalidRequest("task_id or project_id is required")
        return r.app.state.store.list_processes(task_id, project_id, min(max(limit, 1), 1000))

    @app.get("/api/audit")
    async def audit(r: Request, limit: int = 500):
        return r.app.state.store.human_actions(min(max(limit, 1), 5000))

    # ---------------------------------------------------------------- projects
    @app.post("/api/projects", status_code=201)
    async def create_project(body: ProjectIn, r: Request):
        if bool(body.repo_path) == bool(body.repo_url):
            raise InvalidRequest("give exactly one of repo_path or repo_url")
        if body.repo_url:
            repo = await orch(r).workspaces.clone(body.repo_url)
        else:
            repo = Path(body.repo_path).expanduser().resolve()
        if not repo.is_dir():
            raise InvalidRequest("repo_path is not a directory", repo_path=str(repo))
        return orch(r).create_project(body.name, str(repo), body.requirement, body.confidential,
                                      f"human:{body.actor}")

    @app.get("/api/projects")
    async def list_projects(r: Request):
        return r.app.state.store.list_projects()

    @app.get("/api/projects/{pid}")
    async def get_project(pid: str, r: Request):
        st = r.app.state.store
        return {**st.get_project(pid), "tasks": st.list_tasks(pid)}

    @app.get("/api/projects/{pid}/events")
    async def events(pid: str, r: Request, after: int = 0, limit: int = 500):
        r.app.state.store.get_project(pid)
        return r.app.state.store.list_events(pid, after, min(limit, 1000))

    @app.get("/api/projects/{pid}/toolchain")
    async def toolchain(pid: str, r: Request):
        """Test/build/lint/type-check commands found in the project's repository (read-only; runs nothing)."""
        p = r.app.state.store.get_project(pid)
        root = (p.get("workspace") or {}).get("path") or p["repo_path"]     # integration tip once it exists
        return {"root": root, "commands": [c.to_dict() for c in discover(root)]}

    @app.get("/api/projects/{pid}/test-runs")
    async def test_runs(pid: str, r: Request, round: int | None = None):
        r.app.state.store.get_project(pid)
        return r.app.state.store.list_test_runs(pid, round)

    @app.get("/api/projects/{pid}/quality")
    async def quality(pid: str, r: Request):
        """Quality gate per task for the current integration commit, computed from the stored evidence."""
        return await gate.evaluate(orch(r), r.app.state.store.get_project(pid))

    @app.get("/api/projects/{pid}/report")
    async def final_report(pid: str, r: Request, format: str = "json"):
        """The run report built now from stored data (the copy written at delivery is in deliveries/)."""
        rep = await report.build(orch(r), r.app.state.store.get_project(pid))
        return PlainTextResponse(report.markdown(rep), media_type="text/markdown; charset=utf-8") \
            if format == "md" else rep

    @app.post("/api/projects/{pid}/merge")
    async def merge_delivery(pid: str, body: MergeIn, r: Request):
        return await orch(r).merge_delivery(pid, body.target_branch, f"human:{body.actor}", body.reason)

    @app.post("/api/projects/{pid}/start")
    async def start(pid: str, body: HumanAction, r: Request):
        return await orch(r).start_project(pid, f"human:{body.actor}")

    @app.post("/api/projects/{pid}/pause")
    async def pause(pid: str, body: HumanAction, r: Request):
        return await orch(r).pause(pid, f"human:{body.actor}", body.reason)

    @app.post("/api/projects/{pid}/resume")
    async def resume(pid: str, body: HumanAction, r: Request):
        return await orch(r).resume(pid, f"human:{body.actor}", body.reason)

    @app.post("/api/projects/{pid}/cancel")
    async def cancel(pid: str, body: HumanAction, r: Request):
        return await orch(r).cancel(pid, f"human:{body.actor}", body.reason)

    # ---------------------------------------------------------------- tasks
    @app.get("/api/tasks/{tid}")
    async def get_task(tid: str, r: Request):
        return r.app.state.store.get_task(tid)

    @app.post("/api/tasks/{tid}/transition")
    async def task_transition(tid: str, body: TaskTransitionIn, r: Request):
        return await orch(r).human_task_transition(tid, body.status, f"human:{body.actor}",
                                                   body.reason, body.evidence)

    # ---------------------------------------------------------------- live events
    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        """Read-only stream. Disconnecting only drops this subscriber; execution is unaffected."""
        await socket.accept()
        bus = socket.app.state.orch.bus
        q = bus.subscribe()
        try:
            while True:
                await socket.send_json(await q.get())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            bus.unsubscribe(q)

    # Built dashboard (npm run build in frontend/). Mounted last so /api and /ws win.
    if DASHBOARD.is_dir():
        app.mount("/", StaticFiles(directory=DASHBOARD, html=True), name="dashboard")

    return app
