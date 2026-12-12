"""Factory Floor reporting: tells the event's big screen what the factory is doing.

Reports only a project that was *started while reporting is on* (claimed with a persisted `floor.tracked`
event, so a restart keeps it and older test projects are never sent): `pipeline` once, a `heartbeat` every interval (on its own
timer, independent of agent work), a `stage_change` on every phase move, a `human_intervention` on every
human action, and `done` exactly once when the project is COMPLETED (persisted, so a restart never
resends it). Every figure is read from stored data. Reporting never raises into the factory: each send
has a 5 s timeout and every error is caught. Each message is also written to logs/floor.jsonl;
with dry_run nothing goes over the network (for testing)."""
import asyncio
import json
import logging
import time
from collections import deque

import httpx

log = logging.getLogger("factoryx.floor")

STAGES = {"ANALYZING": "analyze", "PLANNING": "plan", "EXECUTING": "execute", "INTEGRATING": "integrate",
          "TESTING": "test", "REVIEWING": "review", "DELIVERING": "deliver"}
STATUS = {"PAUSED": "waiting_on_human", "BLOCKED": "blocked", "FAILED": "blocked", "CANCELLED": "blocked",
          "COMPLETED": "done"}
DOING = {"ANALYZING": "Analyzing the repository", "PLANNING": "Planning the tasks", "EXECUTING": "Writing code",
         "INTEGRATING": "Integrating the changes", "TESTING": "Running tests, types and build",
         "REVIEWING": "Reviewing the diff", "DELIVERING": "Preparing the delivery", "COMPLETED": "Delivered"}
RATE_LIMIT = 28          # messages per 60 s; the server allows 30


class FloorReporter:
    def __init__(self, orch, url: str, token: str, interval: float = 60.0,
                 transport: httpx.AsyncBaseTransport | None = None, dry_run: bool = False):
        self.orch, self.store = orch, orch.store
        self.dry_run = dry_run
        self.url, self.interval = url, interval
        self.headers = {"Authorization": f"Bearer {token}"}
        self.client = httpx.AsyncClient(timeout=5.0, transport=transport)
        self.sink = orch.settings.home / "logs" / "floor.jsonl"
        self.sent_at: deque[float] = deque()
        self.pipeline_for: str | None = None
        self.lock = asyncio.Lock()
        self.tasks: list[asyncio.Task] = []
        self.queue: asyncio.Queue | None = None

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        self.queue = self.orch.bus.subscribe()
        self.tasks = [asyncio.create_task(self._timer(), name="floor-heartbeat"),
                      asyncio.create_task(self._listen(), name="floor-events")]

    async def stop(self) -> None:
        for t in self.tasks:
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        if self.queue is not None:
            self.orch.bus.unsubscribe(self.queue)
        await self.client.aclose()

    async def _timer(self) -> None:
        while True:
            await self.tick("heartbeat")
            await asyncio.sleep(self.interval)

    async def _listen(self) -> None:
        while True:
            ev = await self.queue.get()
            try:
                await self.on_event(ev)
            except Exception:
                log.exception("floor: event handling failed")

    # ------------------------------------------------------------------ what to send
    def project(self) -> dict | None:
        return next((p for p in self.store.list_projects()
                     if any(e["data"].get("dry_run", False) == self.dry_run
                            for e in self.store.list_events_of_type(p["id"], "floor.tracked"))), None)

    def claim(self, pid: str) -> None:
        if not self.store.list_events_of_type(pid, "floor.tracked"):
            self.orch.bus.publish(self.store.add_event("floor.tracked", "reporter", {"dry_run": self.dry_run}, pid))

    @staticmethod
    def stage(p: dict) -> str:
        phase = p["status"] if p["status"] in STAGES else p["resume_phase"]
        return STAGES.get(phase, "deliver" if p["status"] == "COMPLETED" else "analyze")

    def snapshot(self, p: dict) -> dict:
        pid = p["id"]
        tasks = [t for t in self.store.list_tasks(pid) if t["status"] != "cancelled"]
        runs = self.store.list_test_runs(pid)
        last = max((r["round"] for r in runs), default=None)
        latest = [r for r in runs if r["round"] == last]
        calls = self.store.list_model_calls(pid, 1_000_000)
        by_model: dict[str, dict] = {}
        for c in calls:
            m = by_model.setdefault(c["model_id"], {"model": c["model_id"], "input_tokens": 0,
                                                    "output_tokens": 0, "cache_read_tokens": 0})
            m["input_tokens"] += c["prompt_tokens"] or 0
            m["output_tokens"] += c["completion_tokens"] or 0
            m["cache_read_tokens"] += c["cached_tokens"] or 0
        agents = [a for a in self.orch.agents.values() if a["project_id"] == pid]
        if agents:
            now = f"{agents[0]['role']}: {agents[0]['title']}"
        elif p["error"] and p["status"] in STATUS and p["status"] != "COMPLETED":
            now = f"{p['status'].lower()}: {p['error'].get('message', '')}"
        else:
            now = DOING.get(p["status"]) or DOING.get(p["resume_phase"] or "", p["status"].lower())
        snap = {"stage": self.stage(p), "status": STATUS.get(p["status"], "working"), "now": now[:200],
                "progress": {"done": sum(t["status"] == "done" for t in tasks), "total": len(tasks)},
                "agents_active": len(agents), "human_interventions": self.store.count_human_events(pid),
                "usage": {"llm_calls": len(calls), "by_model": list(by_model.values())}}
        if latest:
            snap["tests"] = {"passed": sum(r["passed"] or 0 for r in latest),
                             "failed": sum(r["failed"] or 0 for r in latest)}
        return snap

    # ------------------------------------------------------------------ sending
    async def tick(self, type: str = "heartbeat") -> None:
        """Never raises."""
        try:
            async with self.lock:
                p = self.project()
                if p is None:
                    return
                if self.pipeline_for != p["id"] and await self.send(
                        {"type": "pipeline", "stages": list(STAGES.values()), "stage": self.stage(p)}, essential=True):
                    self.pipeline_for = p["id"]
                snap = self.snapshot(p)
                await self.send({"type": type, **snap}, essential=type != "heartbeat")
                if p["status"] == "COMPLETED":
                    await self._done(p, snap)
        except Exception:
            log.exception("floor: report failed")

    async def on_event(self, ev: dict) -> None:
        if ev["type"] == "project.transition" and ev["data"].get("from") == "IDLE" and ev["data"].get("to") == "ANALYZING":
            self.claim(ev["project_id"])      # started while reporting is on: this is the project we report
        p = self.project()
        if p is None or ev.get("project_id") != p["id"]:
            return
        if ev["type"] == "project.transition":
            await self.tick("stage_change")           # sends the pipeline first for a newly claimed project
        if ev["actor"].startswith("human:"):
            d = ev["data"]
            await self.send({"type": "human_intervention", "human_interventions": self.store.count_human_events(p["id"]),
                             "message": f"{ev['actor'][6:]}: {ev['type']} {d.get('to') or ''} {d.get('reason') or ''}"
                                        .strip()[:200]}, essential=True)

    async def _done(self, p: dict, snap: dict) -> None:
        if self.store.list_events_of_type(p["id"], "floor.done_sent"):
            return
        t = snap.get("tests")
        msg = (f"{p['name']} delivered: {snap['progress']['done']}/{snap['progress']['total']} tasks done"
               + (f", tests {t['passed']} passed / {t['failed']} failed" if t else ""))
        if await self.send({"type": "done", "message": msg[:200]}, essential=True):
            self.orch.bus.publish(self.store.add_event("floor.done_sent", "reporter", {"message": msg}, p["id"]))

    async def send(self, event: dict, essential: bool = False) -> bool:
        """POST one message. True only on 2xx. Non-essential messages are skipped near the rate limit
        (the next heartbeat carries the same state). Never raises."""
        now = time.monotonic()
        while self.sent_at and now - self.sent_at[0] > 60:
            self.sent_at.popleft()
        if not essential and len(self.sent_at) >= RATE_LIMIT:
            return False
        self.sent_at.append(now)
        status, detail = None, None
        try:
            if self.dry_run:
                status, detail = 202, "dry run: not sent"
            else:
                r = await self.client.post(self.url, json=event, headers=self.headers)
                status = r.status_code
                if status >= 300:
                    detail = r.text[:500]
        except Exception as e:
            detail = repr(e)
        try:
            with self.sink.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.time(), "event": event, "status": status, "detail": detail}) + "\n")
        except OSError:
            pass
        return status is not None and 200 <= status < 300
