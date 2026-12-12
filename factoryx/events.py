"""Event fan-out (JSONL activity log + live subscribers) and structured JSON process logging.

Events are persisted by Store in the same transaction as the state change they describe;
this bus only distributes already-persisted events. Subscribers can come and go freely:
a slow or disconnected dashboard never blocks or stops execution."""
import asyncio
import json
import logging
import sys
from pathlib import Path


def _deliver(q: asyncio.Queue, ev: dict) -> None:
    if q.full():   # slow client: drop its oldest event rather than block the engine
        q.get_nowait()
    q.put_nowait(ev)


class EventBus:
    def __init__(self, log_path: Path):
        self.log_path = log_path
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self.subscribers: dict[asyncio.Queue, asyncio.AbstractEventLoop] = {}

    def publish(self, *events: dict) -> None:
        """Thread-safe. Never raises into the caller: distribution must not break execution."""
        for ev in events:
            try:
                with self.log_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(ev) + "\n")
            except OSError:
                logging.getLogger("factoryx").exception("activity log write failed")
            for q, loop in list(self.subscribers.items()):
                try:
                    loop.call_soon_threadsafe(_deliver, q, ev)
                except RuntimeError:          # subscriber's loop already closed
                    self.subscribers.pop(q, None)

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self.subscribers[q] = asyncio.get_running_loop()
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.subscribers.pop(q, None)


class JsonFormatter(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        out = {"ts": r.created, "level": r.levelname, "logger": r.name, "msg": r.getMessage()}
        if r.exc_info:
            out["exc"] = self.formatException(r.exc_info)
        return json.dumps(out)


def setup_logging(level: str = "INFO") -> None:
    h = logging.StreamHandler(sys.stderr)
    h.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[h], force=True)
