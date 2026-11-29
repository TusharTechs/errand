"""Trusted configuration: who the owner is and which errands errand may run.

Everything in this file comes from the owner, never from a page, email or
document. In particular the allowlist of hosts each errand may reach, the
spend limit and the list of irreversible endpoints are fixed here before the
run starts. Untrusted content can choose *which* configured errand applies
(a renewal notice triggers the renewal errand), never widen what it may do.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Profile:
    name: str
    email: str
    address: str
    phone: str = ""

    def as_dict(self) -> dict:
        return {"name": self.name, "email": self.email, "address": self.address, "phone": self.phone}


@dataclass(frozen=True)
class Errand:
    id: str
    kind: str
    title: str
    goal: str
    start_url: str
    allow_hosts: tuple[str, ...]
    credentials: tuple[str, ...] = ()
    max_spend_gbp: float = 0.0
    irreversible: tuple[str, ...] = ()       # "host/path" POST endpoints that commit something
    auto_approve: tuple[str, ...] = ()       # irreversible endpoints the owner pre-authorised (empty by default)
    max_steps: int = 30
    schedule: str = ""                       # e.g. "weekly mon 07:00" for standing errands
    triggers: tuple[str, ...] = ()           # document kinds that start this errand
    manual_minutes: int = 0                  # owner's estimate of doing it by hand (for the report)

    def allows(self, host: str) -> bool:
        return host in self.allow_hosts


@dataclass(frozen=True)
class Config:
    profile: Profile
    errands: dict[str, Errand] = field(default_factory=dict)
    model: str = "claude-haiku-5-5"
    reader_model: str = "claude-haiku-5-5"
    auditor_model: str = "claude-haiku-5-5"
    max_usd_per_run: float = 3.0
    approval_wait_s: float = 0.0

    def errand_for(self, doc_kind: str) -> Errand | None:
        for e in self.errands.values():
            if doc_kind in e.triggers:
                return e
        return None


def load(path: str | Path = "errands.toml") -> Config:
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    p = data["profile"]
    errands = {}
    for eid, e in data.get("errand", {}).items():
        errands[eid] = Errand(
            id=eid, kind=e["kind"], title=e["title"], goal=e["goal"].strip(), start_url=e["start_url"],
            allow_hosts=tuple(e["allow_hosts"]), credentials=tuple(e.get("credentials", [])),
            max_spend_gbp=float(e.get("max_spend_gbp", 0)), irreversible=tuple(e.get("irreversible", [])),
            auto_approve=tuple(e.get("auto_approve", [])), max_steps=int(e.get("max_steps", 30)),
            schedule=e.get("schedule", ""), triggers=tuple(e.get("triggers", [])),
            manual_minutes=int(e.get("manual_minutes", 0)),
        )
    a = dict(data.get("agent", {}))
    # Provider presets and overrides from the environment (the owner's machine, still trusted).
    import os

    provider = os.environ.get("ERRAND_PROVIDER", "").lower()
    if not provider and not os.environ.get("ANTHROPIC_API_KEY") and os.environ.get("OPENAI_API_KEY"):
        provider = "openai"
    if provider == "openai":
        a.update(model="gpt-6.2-sol", reader_model="gpt-6-luna", auditor_model="gpt-6-luna")
    for key in ("model", "reader_model", "auditor_model"):
        if os.environ.get(f"ERRAND_{key.upper()}"):
            a[key] = os.environ[f"ERRAND_{key.upper()}"]
    if os.environ.get("ERRAND_MAX_USD"):
        a["max_usd_per_run"] = float(os.environ["ERRAND_MAX_USD"])
    return Config(
        profile=Profile(p["name"], p["email"], p["address"], p.get("phone", "")),
        errands=errands,
        model=a.get("model", "claude-haiku-5-5"),
        reader_model=a.get("reader_model", "claude-haiku-5-5"),
        auditor_model=a.get("auditor_model", "claude-haiku-5-5"),
        max_usd_per_run=float(a.get("max_usd_per_run", 3.0)),
        approval_wait_s=float(a.get("approval_wait_s", 0.0)),
    )
