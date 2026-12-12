"""The orchestrator: single authority over execution state.

Every state change goes through here (and Store, which persists it together with its event).
API handlers and agents never write state directly."""
import asyncio
import logging
import os
import time
from pathlib import Path

from ..agents.roles import ROLES
from ..agents.runner import run_code_task, run_plain_task
from ..config import Settings, load_dotenv
from ..errors import (BudgetExhausted, FactoryError, InstanceLocked, InvalidRequest, InvalidTransition, NoModelAvailable,
                      PhaseBlocked, PhaseFailed)
from ..events import EventBus
from ..providers.router import ModelRouter
from ..providers.registry import Registry
from ..storage.store import Store
from ..workspace.git import Workspaces
from ..workspace.process import ProcessRunner
from .lifecycle import ACTIVE, HOLD, TASK_OPEN
from .phases import PHASE_HANDLERS

log = logging.getLogger("factoryx.orchestrator")
HUMAN_TASK_TARGETS = {"pending", "blocked", "cancelled", "done"}


class _Interrupted(Exception):
    """Phase stopped because the project left it (pause/cancel/human) or we are shutting down."""


def _lock_file(path: Path):
    """Exclusive OS lock so two orchestrators never drive the same workspace (duplicate execution)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise InstanceLocked(f"another FactoryX orchestrator holds {path}", lock=str(path))
    return f


class Orchestrator:
    Interrupted = _Interrupted      # phase handlers raise it to stop cleanly (pause, human move, shutdown)

    def __init__(self, settings: Settings, store: Store, bus: EventBus, router: ModelRouter,
                 phases: dict | None = None):
        self.settings, self.store, self.bus, self.router = settings, store, bus, router
        router.on_event = self._router_event
        self._refresher: asyncio.Task | None = None
        self.phases = dict(PHASE_HANDLERS if phases is None else phases)
        self.drivers: dict[str, asyncio.Task] = {}     # project id -> phase driver
        self.running: dict[str, asyncio.Task] = {}     # task id -> agent execution
        self.agents: dict[str, dict] = {}              # task id -> live agent info
        self.sem = asyncio.Semaphore(settings.max_concurrency)
        self.workspaces = Workspaces(settings.home)
        self.processes = ProcessRunner(
            store, self.bus.publish, max_concurrent=settings.max_processes, owned_root=self.workspaces.root,
            secret_env_names=lambda: {p.api_key_env for p in self.router.registry.providers.values() if p.api_key_env})
        self.started = self.stopping = False
        self._lock = None

    # ------------------------------------------------------------------ persistence helpers
    def _project_to(self, pid, new, actor, **kw) -> dict:
        p, ev = self.store.transition_project(pid, new, actor=actor, **kw)
        self.bus.publish(ev)
        return p

    def _task_to(self, tid, new, actor, **kw) -> dict:
        t, ev = self.store.transition_task(tid, new, actor=actor, **kw)
        self.bus.publish(ev)
        return t

    def create_tasks(self, pid, phase, specs, actor="orchestrator") -> list[dict]:
        tasks, evs = self.store.create_tasks(pid, phase, specs, actor)
        self.bus.publish(*evs)
        return tasks

    # ------------------------------------------------------------------ lifecycle of the orchestrator
    async def start(self) -> None:
        self._lock = _lock_file(self.settings.home / "orchestrator.lock")
        self.started = True
        recovered = []
        for p in self.store.list_projects():
            for t in self.store.list_tasks(p["id"]):
                if t["status"] == "running":   # we crashed mid-execution; the attempt counts
                    exhausted = t["attempts"] >= self.settings.max_retries
                    self._task_to(t["id"], "failed" if exhausted else "pending", "orchestrator",
                                  reason="interrupted by restart", error={"code": "interrupted"})
                    recovered.append(t["id"])
        resumed = [p["id"] for p in self.store.list_projects(ACTIVE)]
        self.bus.publish(self.store.add_event("orchestrator.started", "orchestrator",
                                              {"recovered_tasks": recovered, "resumed_projects": resumed}))
        for pid in resumed:
            self._spawn(pid)
        if self.settings.model_refresh_seconds > 0:
            self._refresher = asyncio.create_task(self._refresh_loop(), name="model-refresh")

    async def _refresh_loop(self) -> None:
        """Keep model availability, verified pricing and quota info current."""
        while True:
            try:
                await self.router.refresh()
            except Exception:
                log.exception("model catalogue refresh failed")
            await asyncio.sleep(self.settings.model_refresh_seconds)

    def _router_event(self, type: str, data: dict) -> None:
        self.bus.publish(self.store.add_event(type, "router", data, project_id=data.get("project_id"),
                                              task_id=data.get("task_id")))

    async def shutdown(self) -> None:
        """Stop dispatching, let in-flight agents finish up to shutdown_timeout, then cancel the rest
        (their tasks go back to pending without consuming an attempt). Project phases are untouched,
        so the next start resumes them."""
        self.stopping = True
        if self._refresher:
            self._refresher.cancel()
        if self.running:
            await asyncio.wait(list(self.running.values()), timeout=self.settings.shutdown_timeout)
        drivers = list(self.drivers.values())
        for d in drivers:
            d.cancel()
        if drivers:
            await asyncio.wait(drivers, timeout=self.settings.shutdown_timeout)
        self.bus.publish(self.store.add_event("orchestrator.stopped", "orchestrator", {}))
        if self._lock:
            self._lock.close()
            self._lock = None
        self.started = False

    def status(self) -> dict:
        return {"started": self.started, "stopping": self.stopping,
                "active_drivers": sorted(self.drivers), "running_tasks": len(self.running),
                "max_concurrency": self.settings.max_concurrency}

    # ------------------------------------------------------------------ commands (human/API)
    def create_project(self, name, repo_path, requirement, confidential, actor) -> dict:
        p, ev = self.store.create_project(name, repo_path, requirement, confidential, actor)
        self.bus.publish(ev)
        return p

    async def start_project(self, pid, actor) -> dict:
        p = self._project_to(pid, "ANALYZING", actor, reason="started", expect="IDLE")
        self._spawn(pid)
        return p

    async def pause(self, pid, actor, reason) -> dict:
        # in-flight agents finish and their results are kept; nothing new is dispatched
        return self._project_to(pid, "PAUSED", actor, reason=reason)

    async def resume(self, pid, actor, reason) -> dict:
        p = self.store.get_project(pid)
        if p["status"] not in HOLD:
            raise InvalidTransition(f"project is {p['status']}, not paused/blocked", current=p["status"])
        d = (p["error"] or {}).get("details", {})
        if d.get("cause") == "no_model_available" and not self.router.usable(
                d["capability"], d["min_tier"], d["local_only"]):
            raise NoModelAvailable("still no usable model for this project; fix models.json/.env and "
                                   "POST /api/config/reload before resuming", **d)
        p = self._project_to(pid, p["resume_phase"], actor, reason=reason, expect=p["status"])
        self._spawn(pid)
        return p

    async def cancel(self, pid, actor, reason) -> dict:
        p = self._project_to(pid, "CANCELLED", actor, reason=reason)
        if (d := self.drivers.get(pid)) and not d.done():
            d.cancel()
            await asyncio.wait([d], timeout=self.settings.shutdown_timeout)
        self.bus.publish(*self.store.cancel_open_tasks(pid, actor, f"project cancelled: {reason}"))
        return p

    async def reload_config(self, actor, reason) -> dict:
        """Validate-then-swap. Policy mode (competition/allow_paid) is fixed for the process lifetime.
        Running agent calls keep the model they already reached; any later fallback attempt is
        re-authorized against the new registry, so a reload can only narrow, never widen, choices."""
        load_dotenv(Path(".env"))
        try:
            new = Registry.from_settings(self.settings)
        except Exception as e:      # keep serving with the old registry
            raise InvalidRequest(f"model configuration invalid, nothing changed: {e}",
                                 path=str(self.settings.registry_path))
        old = self.router.registry
        diff = old.diff(new)
        self.router.set_registry(new)
        unblockable = []
        for p in self.store.list_projects({"BLOCKED"}):
            d = (p["error"] or {}).get("details", {})
            if d.get("cause") == "no_model_available" and self.router.usable(
                    d["capability"], d["min_tier"], d["local_only"]):
                unblockable.append(p["id"])
        info = {"from_version": old.version, "to_version": new.version, "diff": diff, "reason": reason,
                "running_tasks": sorted(self.running), "resumable_projects": unblockable,
                "usable_models": [m.key for m in self.router.usable()]}
        self.bus.publish(self.store.add_event("config.reloaded", actor, info))
        return info

    async def merge_delivery(self, pid, target, actor, reason) -> dict:
        """Explicit human approval: bring a COMPLETED project's integration branch into one of the user's
        branches (fast-forward or normal merge, never force). Recorded as a human intervention."""
        p = self.store.get_project(pid)
        if p["status"] != "COMPLETED":
            raise InvalidTransition(f"project is {p['status']}; only a COMPLETED delivery can be merged",
                                    current=p["status"])
        result = await self.workspaces.merge_into(p, target)
        self.bus.publish(self.store.add_event("delivery.merged", actor, {**result, "reason": reason}, pid))
        return result

    async def ensure_workspace(self, project) -> dict:
        ws = await self.workspaces.ensure_integration(project)
        if project.get("workspace") != ws:
            self.bus.publish(self.store.set_workspace(project["id"], ws, "orchestrator"))
        return self.store.get_project(project["id"])

    async def human_task_transition(self, tid, status, actor, reason, evidence=None) -> dict:
        if status not in HUMAN_TASK_TARGETS:
            raise InvalidTransition(f"humans may set tasks to {sorted(HUMAN_TASK_TARGETS)}", requested=status)
        t = self._task_to(tid, status, actor, reason=reason, evidence=evidence)
        if (run := self.running.get(tid)):
            run.cancel()     # the execution sees the task is no longer 'running' and leaves it alone
        return t

    # ------------------------------------------------------------------ phase driving
    def _spawn(self, pid) -> None:
        if self.stopping or ((d := self.drivers.get(pid)) and not d.done()):
            return        # one driver per project, ever
        task = asyncio.create_task(self._drive(pid), name=f"drive:{pid}")
        self.drivers[pid] = task
        task.add_done_callback(lambda t: self.drivers.pop(pid, None) if self.drivers.get(pid) is t else None)

    def _settle(self, pid, phase, new, err: FactoryError) -> None:
        try:
            self._project_to(pid, new, "orchestrator", reason=err.message, error=err.to_dict(), expect=phase)
        except InvalidTransition:
            pass          # a human moved the project meanwhile; their decision stands

    async def _drive(self, pid) -> None:
        while not self.stopping:
            project = self.store.get_project(pid)
            phase = project["status"]
            if phase not in ACTIVE:
                return
            handler = self.phases.get(phase)
            try:
                if handler is None:
                    raise PhaseBlocked(f"phase {phase} has no executor yet", phase=phase)
                nxt = await handler(self, project)
            except _Interrupted:
                return
            except PhaseBlocked as e:
                return self._settle(pid, phase, "BLOCKED", e)
            except FactoryError as e:
                return self._settle(pid, phase, "FAILED", e)
            except Exception as e:
                log.exception("phase %s of project %s crashed", phase, pid)
                return self._settle(pid, phase, "FAILED", FactoryError(f"internal error: {e!r}"))
            try:
                self._project_to(pid, nxt, "orchestrator", reason=f"{phase} complete", expect=phase)
            except InvalidTransition:
                return

    async def run_phase_tasks(self, pid, phase) -> None:
        """Run every task of this phase to completion: dependency-ordered, concurrency-bounded,
        retried within budget. Returns when all are done/cancelled; raises otherwise."""
        inflight: set[asyncio.Task] = set()
        error: FactoryError | None = None
        try:
            while True:
                live = (error is None and not self.stopping
                        and self.store.get_project(pid)["status"] == phase)
                if live:
                    try:
                        dispatched = self._dispatch_ready(pid, phase, inflight)
                    except FactoryError as e:
                        error, live = e, False
                    else:
                        if not inflight:
                            open_ = [t for t in dispatched if t["status"] in TASK_OPEN]
                            if not open_:
                                return
                            raise PhaseBlocked("remaining tasks can never run (unmet dependencies)",
                                               tasks=[t["id"] for t in open_])
                if not live and not inflight:
                    raise error or _Interrupted()
                done, inflight = await asyncio.wait(inflight, return_when=asyncio.FIRST_COMPLETED)
                for d in done:
                    if not d.cancelled() and d.exception() and error is None:
                        error = d.exception()
        finally:
            for t in inflight:
                t.cancel()
            if inflight:
                await asyncio.gather(*inflight, return_exceptions=True)

    def _dispatch_ready(self, pid, phase, inflight: set) -> list[dict]:
        for t in self.store.list_tasks(pid, phase):
            if t["status"] == "blocked":
                raise PhaseBlocked(f"task '{t['title']}' is blocked", task_id=t["id"])
            if t["status"] == "failed":
                if t["attempts"] >= self.settings.max_retries:
                    raise PhaseFailed(f"task '{t['title']}' failed after {t['attempts']} attempts",
                                      task_id=t["id"], last_error=t["error"])
                self._task_to(t["id"], "pending", "orchestrator", reason="retry",
                              max_retries=self.settings.max_retries)
        tasks = self.store.list_tasks(pid, phase)
        for t in tasks:
            if (t["status"] == "pending" and t["id"] not in self.running
                    and all(self.store.get_task(d)["status"] == "done" for d in t["contract"]["depends_on"])):
                run = asyncio.create_task(self._execute(t), name=f"task:{t['id']}")
                self.running[t["id"]] = run
                run.add_done_callback(lambda _, tid=t["id"]: self.running.pop(tid, None))
                inflight.add(run)
        return tasks

    # ------------------------------------------------------------------ one agent execution
    async def _execute(self, t: dict) -> None:
        tid = t["id"]
        role = ROLES.get(t["role"])
        if role is None:
            raise PhaseBlocked(f"no agent registered for role '{t['role']}'", task_id=tid, role=t["role"])
        async with self.sem:
            project = self.store.get_project(t["project_id"])
            if self.stopping or project["status"] != t["phase"]:
                return                                     # paused/cancelled while queued
            claimed = self.store.claim_task(tid, "orchestrator")
            if claimed is None:
                return                                     # already claimed: never run twice
            self.bus.publish(claimed[1])
            actor = f"agent:{role.name}"
            self.agents[tid] = {"task_id": tid, "project_id": project["id"], "role": role.name,
                                "title": t["title"], "started_at": time.time()}
            try:
                if role.workspace:
                    result, evidence, model_id = await run_code_task(self.router, self.workspaces, project, t, role)
                else:
                    result, evidence, model_id = await run_plain_task(self.router, project, t, role)
            except asyncio.CancelledError:
                self._interrupted(tid)
                raise
            except (NoModelAvailable, BudgetExhausted) as e:
                self._safe_task_to(tid, "pending", "orchestrator", reason=e.code, refund=True, error=e.to_dict())
                raise PhaseBlocked(e.message, cause=e.code, **e.details)
            except FactoryError as e:
                return self._safe_task_to(tid, "failed", actor, reason=e.code, error=e.to_dict())
            except Exception as e:
                log.exception("task %s crashed", tid)
                return self._safe_task_to(tid, "failed", actor, reason="internal_error",
                                          error={"code": "internal_error", "message": repr(e)})
            finally:
                self.agents.pop(tid, None)
            self._safe_task_to(tid, "done", actor, reason=evidence["kind"], evidence=evidence,
                               result=result, model_id=model_id)

    def _safe_task_to(self, tid, new, actor, **kw) -> None:
        try:
            self._task_to(tid, new, actor, **kw)
        except InvalidTransition as e:      # a human changed the task while the agent ran
            log.info("task %s: dropped %s transition: %s", tid, new, e.message)

    def _interrupted(self, tid) -> None:
        t = self.store.get_task(tid)
        if t["status"] != "running":
            return                          # a human already decided this task's state
        if self.store.get_project(t["project_id"])["status"] == "CANCELLED":
            self._task_to(tid, "cancelled", "orchestrator", reason="project cancelled")
        else:                               # shutdown: not the task's fault, give the attempt back
            self._task_to(tid, "pending", "orchestrator", reason="interrupted by shutdown", refund=True)
