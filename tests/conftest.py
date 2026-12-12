"""Test doubles stand in for the *network* only: a scripted OpenAI-compatible endpoint behind an
httpx MockTransport. The real provider client, agent runner, parser and orchestrator all run."""
import asyncio
import json
import os
import subprocess
import sys
import time

import httpx
import pytest

from factoryx.config import Settings
from factoryx.core.orchestrator import Orchestrator
from factoryx.events import EventBus
from factoryx.providers.router import ModelRouter
from factoryx.providers.registry import Registry
from factoryx.storage.store import Store

ANALYSIS = {"summary": "Small Python repo", "tech_stack": ["python"], "relevant_files": ["app.py"]}
PLAN = {"summary": "Two steps", "tasks": [
    {"title": "Add endpoint", "role": "coder", "objective": "Add /hello",
     "acceptance_criteria": ["GET /hello returns 200"], "files": ["app.py"]},
    {"title": "Test endpoint", "role": "tester", "objective": "Cover /hello",
     "acceptance_criteria": ["test passes"], "files": ["app.py"], "depends_on": [0]}]}
CODE = {"summary": "add hello", "changes": [
    {"path": "app.py", "action": "write", "content": "print('hi')\n\ndef hello():\n    return 'hello'\n"}]}
TEST = {"summary": "test hello", "changes": [
    {"path": "tests/test_app.py", "action": "write", "content": "from app import hello\n\n"
     "def test_hello():\n    assert hello() == 'hello'\n"}]}

REVIEW_OK = {"summary": "Meets the requirement", "findings": [
    {"severity": "minor", "file": "app.py", "line": 1, "message": "stray print at import time"}],
    "criteria": [{"id": "C1", "met": True, "evidence": "app.py:3 def hello"},
                 {"id": "C2", "met": True, "evidence": "tests/test_app.py passes in the test round"}]}

MODELS = {
    "providers": [{"name": "fx", "base_url_env": "FX_URL", "api_key_env": "FX_KEY"},
                  {"name": "lan", "base_url_env": "FX_LOCAL_URL", "api_key_env": "FX_LOCAL_KEY", "local": True}],
    "models": [
        {"id": "strong:free", "provider": "fx", "free": True, "tier": 3,
         "capabilities": ["analyze", "plan", "code", "test", "review"], "context_tokens": 32000},
        {"id": "backup:free", "provider": "fx", "free": True, "tier": 3,
         "capabilities": ["analyze", "plan", "code", "test", "review"], "context_tokens": 32000},
    ]}


class FakeProvider:
    def __init__(self):
        self.script: dict[str, list] = {"analyst": [ANALYSIS], "planner": [PLAN],   # last item repeats
                                        "coder": [CODE], "tester": [TEST], "reviewer": [REVIEW_OK]}
        self.fail: dict[str, list[int]] = {}       # model id -> HTTP statuses to return first
        self.delay = 0.0
        self.gate: asyncio.Event | None = None     # if set, calls block until it is set
        self.calls: list[tuple[str, str]] = []
        self.bodies: list[dict] = []
        self.inflight = self.max_inflight = 0
        self.omit_usage = False
        self.transport = httpx.MockTransport(self.handle)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        model = body["model"]
        role = body["messages"][0]["content"].split("\n", 1)[0].removeprefix("ROLE: ")
        self.calls.append((model, role))
        self.bodies.append(body)
        self.inflight += 1
        self.max_inflight = max(self.max_inflight, self.inflight)
        try:
            if self.gate:
                await self.gate.wait()
            await asyncio.sleep(self.delay)
        finally:
            self.inflight -= 1
        if self.fail.get(model):
            return httpx.Response(self.fail[model].pop(0), headers={"retry-after": "30"}, json={"error": "x"})
        queue = self.script[role]
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        content = item if isinstance(item, str) else json.dumps(item)
        resp = {"choices": [{"message": {"content": content}}]}
        if not self.omit_usage:
            resp["usage"] = {"prompt_tokens": 100, "completion_tokens": 20}
        return httpx.Response(200, json=resp)

    def calls_for(self, role):
        return [c for c in self.calls if c[1] == role]


@pytest.fixture
def fake():
    return FakeProvider()


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("FX_URL", "http://fake.test/v1")
    monkeypatch.setenv("FX_KEY", "k")
    # TESTING runs the fixture repo's tests with `python` from PATH: make that this venv's (it has pytest)
    monkeypatch.setenv("PATH", os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""))
    (tmp_path / "models.json").write_text(json.dumps(MODELS))
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("print('hi')\n")
    (repo / "README.md").write_text("# demo\n")
    git_commit_all(repo, "initial")
    return tmp_path


def git(repo, *args) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo,
                          check=True, capture_output=True, text=True).stdout.strip()


def git_commit_all(repo, msg):
    if not (repo / ".git").exists():
        git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)


def make_settings(home, **kw) -> Settings:
    kw.setdefault("shutdown_timeout", 2.0)
    kw.setdefault("model_refresh_seconds", 0)       # no background catalogue refresh in tests
    kw.setdefault("backoff_base", 0.01)
    kw.setdefault("backoff_cap", 0.05)
    return Settings(home=home, registry_path=home / "models.json", **kw)


async def make_orch(home, fake, phases=None, **kw) -> Orchestrator:
    s = make_settings(home, **kw)
    store = Store(s.db_path)
    router = ModelRouter(Registry.from_settings(s), store, timeout=5, max_output_tokens=256,
                         transport=fake.transport, max_rounds=s.router_max_rounds,
                         backoff_base=s.backoff_base, backoff_cap=s.backoff_cap)
    o = Orchestrator(s, store, EventBus(s.log_path), router, phases)
    await o.start()
    return o


async def close_orch(o: Orchestrator) -> None:
    await o.shutdown()
    await o.router.aclose()
    o.store.db.close()


async def until(pred, timeout=90.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition not reached in time")


def sync_until(pred, timeout=90.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("condition not reached in time")
