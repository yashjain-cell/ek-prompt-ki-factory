"""Model registry (configuration) and the FREE_ONLY eligibility policy.

Configuration comes from models.json plus an optional competition allowlist file; nothing is
hardcoded. Eligibility is decided per model before every request by `Registry.eligibility()`.
"""
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from ..errors import PolicyViolation

# Name tokens that may never run as competition runtime models (plus any token starting "gpt").
# This is a *ban* list only: a name is never used to conclude that a model is free.
BANNED_FAMILIES = {"claude", "anthropic", "gpt", "o1", "o3", "o4"}

ProviderKind = Literal["openai", "openrouter", "groq", "nvidia", "ollama", "mock"]


class Provider(BaseModel):
    name: str
    kind: ProviderKind = "openai"      # which adapter talks to it (see adapters.py)
    base_url_env: str | None = None    # env var holding the base URL (never hardcoded)
    api_key_env: str | None = None     # env var holding the API key
    local: bool = False                # runs on this machine/network: allowed for confidential projects

    @property
    def base_url(self) -> str:
        return os.environ.get(self.base_url_env, "").rstrip("/") if self.base_url_env else ""

    @property
    def api_key(self) -> str:
        return os.environ.get(self.api_key_env, "") if self.api_key_env else ""

    @property
    def is_local(self) -> bool:
        return self.local or self.kind == "ollama"

    @property
    def configured(self) -> bool:
        if self.kind == "mock":
            return True
        return bool(self.base_url) and (self.is_local or bool(self.api_key))


class Limits(BaseModel):
    """Provider-side limits as documented/assigned to you. Used for proactive pacing; never invented."""
    rpm: int | None = None             # requests per minute
    rpd: int | None = None             # requests per day
    tpm: int | None = None             # tokens per minute
    tpd: int | None = None             # tokens per day (also acts as the per-model token budget)


class ModelSpec(BaseModel):
    id: str                            # provider-side model id
    provider: str
    family: str = ""
    free: bool | None = None           # operator attestation; None = not attested. Never inferred from the name.
    tier: int = Field(2, ge=1, le=3)   # size/cost class: 1 light & fast ... 3 heavy
    capabilities: list[str] = []       # task kinds: analyze, plan, code, test, review
    context_tokens: int = 8192
    coding: int = Field(3, ge=1, le=5)
    reasoning: int = Field(3, ge=1, le=5)
    tool_calling: bool = False
    limits: Limits = Limits()

    @property
    def key(self) -> str:
        return f"{self.provider}:{self.id}"


class Budgets(BaseModel):
    """Token budgets (prompt + completion, actual or estimated). None = unlimited."""
    shared_tokens_per_day: int | None = None
    per_project_tokens: int | None = None
    per_task_tokens: int | None = None
    per_role_tokens: dict[str, int] = {}   # per agent role, per project


class Eligibility(BaseModel):
    ok: bool
    basis: str      # why allowed (allowlist, provider_pricing, local_provider, operator_attested, paid_allowed)
                    # or why blocked (banned_family, not_in_allowlist, paid_per_provider_pricing, ...)


def _banned(m: ModelSpec) -> bool:
    tokens = re.split(r"[^a-z0-9]+", f"{m.family} {m.id}".lower())
    return any(t in BANNED_FAMILIES or t.startswith("gpt") for t in tokens)


class Registry:
    def __init__(self, providers: list[Provider], models: list[ModelSpec], *, competition_mode: bool,
                 allow_paid: bool, allowlist: list[str] | None = None, budgets: Budgets | None = None):
        self.providers = {p.name: p for p in providers}
        self.competition_mode = competition_mode
        self.free_only = competition_mode or not allow_paid
        self.allowlist = set(allowlist) if allowlist is not None else None
        self.budgets = budgets or Budgets()
        for m in models:
            if m.provider not in self.providers:
                raise ValueError(f"model {m.id}: unknown provider {m.provider}")
        self.models = models

    @classmethod
    def load(cls, path: Path, *, competition_mode: bool, allow_paid: bool,
             allowlist_path: Path | None = None) -> "Registry":
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        providers = [Provider(**p) for p in data.get("providers", [])]
        models = [ModelSpec(**m) for m in data.get("models", [])]
        entries = data.get("allowlist")
        if allowlist_path is not None:
            # the competition-provided file overrides any allowlist in models.json
            if not allowlist_path.is_file():
                raise ValueError(f"allowlist file not found: {allowlist_path}")
            entries = json.loads(allowlist_path.read_text(encoding="utf-8"))
        allowlist = None
        if entries is not None:
            allowlist, known = [], {m.key: m for m in models}
            for e in entries:
                if isinstance(e, str):
                    provider, _, mid = e.partition(":")
                    if not mid:
                        raise ValueError(f"allowlist entry {e!r} must be 'provider:model_id'")
                    e = {"provider": provider, "id": mid}
                key = f"{e['provider']}:{e['id']}"
                allowlist.append(key)
                if key in known:                      # allowlist overrides catalogue values
                    known[key] = known[key].model_copy(update={k: v for k, v in e.items() if k not in ("provider", "id")})
                else:                                 # allowlist may add models absent from models.json
                    known[key] = ModelSpec(**{"capabilities": ["analyze", "plan", "code", "test", "review"], **e})
            models = list(known.values())
        return cls(providers, models, competition_mode=competition_mode, allow_paid=allow_paid,
                   allowlist=allowlist, budgets=Budgets(**data.get("budgets", {})))

    @classmethod
    def from_settings(cls, settings) -> "Registry":
        return cls.load(settings.registry_path, competition_mode=settings.competition_mode,
                        allow_paid=settings.allow_paid, allowlist_path=settings.allowlist_path)

    # ---------------------------------------------------------------- versioning
    def _snapshot(self) -> dict:
        """Everything that affects model selection, minus secrets."""
        return {"providers": {n: {**p.model_dump(), "configured": p.configured} for n, p in self.providers.items()},
                "models": {m.key: m.model_dump() for m in self.models},
                "allowlist": sorted(self.allowlist) if self.allowlist is not None else None,
                "budgets": self.budgets.model_dump()}

    @property
    def version(self) -> str:
        return hashlib.sha256(json.dumps(self._snapshot(), sort_keys=True).encode()).hexdigest()[:12]

    def diff(self, new: "Registry") -> dict:
        a, b = self._snapshot(), new._snapshot()
        out = {}
        for kind in ("providers", "models"):
            old, cur = a[kind], b[kind]
            out[kind] = {"added": sorted(cur.keys() - old.keys()), "removed": sorted(old.keys() - cur.keys()),
                         "changed": sorted(k for k in old.keys() & cur.keys() if old[k] != cur[k])}
        out["allowlist_changed"] = a["allowlist"] != b["allowlist"]
        out["budgets_changed"] = a["budgets"] != b["budgets"]
        return out

    # ---------------------------------------------------------------- policy
    def eligibility(self, m: ModelSpec, verified_free: bool | None = None,
                    pricing_verifiable: bool = False) -> Eligibility:
        """FREE_ONLY policy. verified_free: provider catalogue evidence (True free, False paid, None unknown).
        pricing_verifiable: the provider exposes pricing, so attestation alone is not enough."""
        provider = self.providers[m.provider]
        if self.competition_mode and _banned(m):
            return Eligibility(ok=False, basis="banned_family")
        if provider.kind == "mock" and self.competition_mode:
            return Eligibility(ok=False, basis="mock_not_allowed_in_competition")
        if self.allowlist is not None:
            if m.key in self.allowlist:
                return Eligibility(ok=True, basis="allowlist")
            if self.competition_mode:
                return Eligibility(ok=False, basis="not_in_allowlist")
        if not self.free_only:
            return Eligibility(ok=True, basis="paid_allowed")
        if verified_free is False:
            return Eligibility(ok=False, basis="paid_per_provider_pricing")
        if provider.kind == "mock" or provider.is_local:
            return Eligibility(ok=True, basis="local_provider")
        if verified_free is True:
            return Eligibility(ok=True, basis="provider_pricing")
        if pricing_verifiable:
            # provider publishes pricing but we have not (yet) seen it: cannot verify -> block
            return Eligibility(ok=False, basis="free_eligibility_unverified")
        if m.free is True:
            return Eligibility(ok=True, basis="operator_attested")
        return Eligibility(ok=False, basis="free_eligibility_unverified")

    def get(self, key: str) -> ModelSpec | None:
        return next((m for m in self.models if m.key == key), None)

    def check(self, key: str, local_only: bool = False, **evidence) -> Eligibility:
        """Gate for a single model; raises PolicyViolation when it may not run."""
        m = self.get(key)
        if m is None:
            raise PolicyViolation(f"{key} not in registry", model=key)
        e = self.eligibility(m, **evidence)
        if not e.ok:
            raise PolicyViolation(f"{key}: {e.basis}", model=key, basis=e.basis)
        if local_only and not self.providers[m.provider].is_local:
            raise PolicyViolation(f"{key}: confidential project, provider is not local", model=key)
        return e
