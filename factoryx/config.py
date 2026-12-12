"""All runtime configuration comes from environment variables (optionally a .env file)."""
import os
from dataclasses import dataclass, field
from pathlib import Path


_DOTENV_KEYS: set[str] = set()     # keys whose current value came from .env (not the real environment)


def load_dotenv(path: Path) -> None:
    """Apply .env. Real environment variables always win. Safe to call again on reload:
    keys that came from .env are updated, and removed from the environment if deleted from .env."""
    # ponytail: minimal KEY=VALUE parser, no quoting/multiline; swap for python-dotenv if needed
    values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip()
    for k in _DOTENV_KEYS - values.keys():
        os.environ.pop(k, None)
        _DOTENV_KEYS.discard(k)
    for k, v in values.items():
        if k in os.environ and k not in _DOTENV_KEYS:
            continue
        os.environ[k] = v
        _DOTENV_KEYS.add(k)


def _bool(v: str) -> bool:
    return v.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    home: Path                       # workspace root: db, logs, lock, (later) worktrees
    registry_path: Path
    competition_mode: bool = True    # True => free models only, banned families rejected
    allow_paid: bool = False         # explicit opt-in, never in competition mode
    max_concurrency: int = 3         # concurrent agent executions, across all projects
    max_retries: int = 3             # attempts per task before the phase fails
    request_timeout: float = 120.0   # seconds per provider request
    max_output_tokens: int = 4096
    shutdown_timeout: float = 10.0
    max_processes: int = 4           # concurrent child processes (tests, builds, ...)
    process_timeout: float = 600.0   # default seconds per command; the tree is killed after it
    install_policy: str = "lockfile"  # dependency installs before checks: lockfile | allow | deny
    max_repairs: int = 2             # repair attempts per failing check before blocking (0 = no self-healing)
    max_project_repairs: int = 5     # repair attempts per project before blocking
    allowlist_path: Path | None = None   # competition-provided model allowlist (overrides models.json)
    model_refresh_seconds: float = 900   # provider catalogue/quota refresh interval; 0 disables
    router_max_rounds: int = 2           # extra backoff rounds when all candidates failed transiently
    backoff_base: float = 1.0            # seconds; exponential with jitter, capped by backoff_cap
    backoff_cap: float = 30.0
    breaker_threshold: int = 3           # consecutive failures before a model's circuit opens
    breaker_open_seconds: float = 30.0   # first open period; doubles on repeated opens (max 600s)
    host: str = "127.0.0.1"
    port: int = 8700
    floor_url: str = ""                  # Factory Floor events endpoint; empty = reporting off
    floor_token: str = ""                # team token (secret)
    floor_interval: float = 60.0         # seconds between heartbeats
    auto_deliver: bool = False           # true = after a clean delivery, merge into deliver_branch and push (no human)
    deliver_branch: str = "main"
    floor_dry_run: bool = False          # true = log messages to logs/floor.jsonl only, send nothing
    db_path: Path = field(init=False)
    log_path: Path = field(init=False)

    def __post_init__(self):
        if self.competition_mode and self.allow_paid:
            raise ValueError("FACTORYX_ALLOW_PAID cannot be true in competition mode")
        if self.max_concurrency < 1 or self.max_retries < 1 or self.max_processes < 1:
            raise ValueError("max_concurrency, max_retries and max_processes must be >= 1")
        if self.max_repairs < 0 or self.max_project_repairs < 0:
            raise ValueError("FACTORYX_MAX_REPAIRS and FACTORYX_MAX_PROJECT_REPAIRS must be >= 0")
        if self.install_policy not in ("lockfile", "allow", "deny"):
            raise ValueError("FACTORYX_INSTALL_POLICY must be lockfile, allow or deny")
        object.__setattr__(self, "db_path", self.home / "factoryx.db")
        object.__setattr__(self, "log_path", self.home / "logs" / "events.jsonl")

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(Path(".env"))
        e = os.environ.get
        return cls(
            home=Path(e("FACTORYX_HOME", ".factoryx")).resolve(),
            registry_path=Path(e("FACTORYX_MODEL_REGISTRY", "models.json")).resolve(),
            competition_mode=_bool(e("FACTORYX_COMPETITION_MODE", "true")),
            allow_paid=_bool(e("FACTORYX_ALLOW_PAID", "false")),
            max_concurrency=int(e("FACTORYX_MAX_CONCURRENCY", "3")),
            max_retries=int(e("FACTORYX_MAX_RETRIES", "3")),
            request_timeout=float(e("FACTORYX_REQUEST_TIMEOUT", "120")),
            max_output_tokens=int(e("FACTORYX_MAX_OUTPUT_TOKENS", "4096")),
            shutdown_timeout=float(e("FACTORYX_SHUTDOWN_TIMEOUT", "10")),
            max_processes=int(e("FACTORYX_MAX_PROCESSES", "4")),
            process_timeout=float(e("FACTORYX_PROCESS_TIMEOUT", "600")),
            install_policy=e("FACTORYX_INSTALL_POLICY", "lockfile"),
            max_repairs=int(e("FACTORYX_MAX_REPAIRS", "2")),
            max_project_repairs=int(e("FACTORYX_MAX_PROJECT_REPAIRS", "5")),
            allowlist_path=Path(e("FACTORYX_MODEL_ALLOWLIST")).resolve() if e("FACTORYX_MODEL_ALLOWLIST") else None,
            model_refresh_seconds=float(e("FACTORYX_MODEL_REFRESH_SECONDS", "900")),
            router_max_rounds=int(e("FACTORYX_ROUTER_MAX_ROUNDS", "2")),
            backoff_base=float(e("FACTORYX_BACKOFF_BASE", "1")),
            backoff_cap=float(e("FACTORYX_BACKOFF_CAP", "30")),
            breaker_threshold=int(e("FACTORYX_BREAKER_THRESHOLD", "3")),
            breaker_open_seconds=float(e("FACTORYX_BREAKER_OPEN_SECONDS", "30")),
            host=e("FACTORYX_HOST", "127.0.0.1"),
            port=int(e("FACTORYX_PORT", "8700")),
            floor_url=e("FACTORY_FLOOR_URL", ""),
            floor_token=e("FACTORY_FLOOR_TOKEN", ""),
            floor_interval=float(e("FACTORY_FLOOR_INTERVAL", "60")),
            auto_deliver=_bool(e("FACTORYX_AUTO_DELIVER", "false")),
            deliver_branch=e("FACTORYX_DELIVER_BRANCH", "main"),
            floor_dry_run=_bool(e("FACTORY_FLOOR_DRY_RUN", "false")),
        )
