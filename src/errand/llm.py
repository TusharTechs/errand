"""Model access with cost accounting, hard budgets, and record/replay.

Modes
-----
live    call the Claude API.
record  call the Claude API and also save every response to a cassette.
replay  answer every call from a cassette, no network, no key, no cost.
        If the request the controller builds differs from the recorded one,
        the divergence is reported as an audit event (that is the point of
        replay: same inputs, same decisions, or we say exactly where not).

Budgets are enforced here, in code, not by asking the model to stop: when the
next call would cross `max_usd` or `max_calls` the call raises BudgetExceeded.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import anthropic

from .audit import EventBus

# USD per million tokens (input, output). Cache reads bill at 0.1x input,
# cache writes at 1.25x input.
PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    # OpenAI (cache reads are billed by the adapter's usage mapping at 0.1x like Claude's)
    "gpt-6.2-sol": (2.00, 10.00),
    "gpt-6.1-sol": (2.00, 10.00),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6-luna": (0.10, 0.50),
}

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class BudgetExceeded(Exception):
    pass


class ReplayMiss(Exception):
    pass


class ModelUnavailable(Exception):
    """The provider refused or failed after retries (quota, auth, outage). The run carries on without it."""


def _jsonable(obj: Any) -> Any:
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json", exclude_none=True)
    if isinstance(obj, list):
        return [_jsonable(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    return obj


def request_fingerprint(params: dict) -> str:
    keep = {k: params.get(k) for k in ("model", "system", "messages", "tools", "output_config")}
    blob = json.dumps(_jsonable(keep), sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0
    usd: float = 0.0


@dataclass
class LLM:
    bus: EventBus
    mode: str = "live"  # live | record | replay
    cassette: Path | None = None
    max_usd: float = 2.00
    max_calls: int = 120
    fallbacks: bool = True
    usage: Usage = field(default_factory=Usage)
    _client: Any = None
    _tape: list[dict] = field(default_factory=list)
    _tape_pos: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._oa = None
        if self.mode == "replay":
            if not self.cassette or not Path(self.cassette).exists():
                raise FileNotFoundError(f"replay needs a cassette, got {self.cassette}")
            self._tape = [json.loads(line) for line in Path(self.cassette).read_text().splitlines() if line.strip()]
        if self.mode == "record" and self.cassette:
            Path(self.cassette).parent.mkdir(parents=True, exist_ok=True)
            Path(self.cassette).write_text("")

    # ------------------------------------------------------------------ cost
    def _price(self, model: str, u: Any) -> float:
        pin, pout = PRICES.get(model, PRICES["claude-opus-5-5"])
        inp = getattr(u, "input_tokens", 0) or 0
        out = getattr(u, "output_tokens", 0) or 0
        cr = getattr(u, "cache_read_input_tokens", 0) or 0
        cw = getattr(u, "cache_creation_input_tokens", 0) or 0
        return (inp * pin + cr * pin * 0.1 + cw * pin * 1.25 + out * pout) / 1_000_000

    def _account(self, model: str, usage: Any) -> float:
        # a replay answers from the cassette: tokens are counted, but nothing is spent
        cost = 0.0 if self.mode == "replay" else self._price(model, usage)
        self.usage.calls += 1
        self.usage.input_tokens += getattr(usage, "input_tokens", 0) or 0
        self.usage.output_tokens += getattr(usage, "output_tokens", 0) or 0
        self.usage.cache_read += getattr(usage, "cache_read_input_tokens", 0) or 0
        self.usage.cache_write += getattr(usage, "cache_creation_input_tokens", 0) or 0
        self.usage.usd += cost
        return cost

    def _guard_budget(self) -> None:
        if self.usage.calls >= self.max_calls:
            raise BudgetExceeded(f"call budget reached ({self.max_calls} model calls)")
        if self.usage.usd >= self.max_usd:
            raise BudgetExceeded(f"spend budget reached (${self.usage.usd:.3f} of ${self.max_usd:.2f})")

    # ------------------------------------------------------------------ call
    async def create(self, role: str, **params: Any) -> Any:
        """One model call. `role` names the caller (planner, reader, ...) for the trace."""
        self._guard_budget()
        fp = request_fingerprint(params)
        model = params["model"]
        self.bus.emit("model.request", role=role, model=model, fingerprint=fp,
                      n_messages=len(params.get("messages", [])))

        try:
            msg = await self._call(role, fp, model, params)
        except (BudgetExceeded, ReplayMiss):
            raise
        except Exception as e:
            if type(e).__name__ in ("CancelledError",):
                raise
            status = getattr(e, "status_code", None)
            self.bus.emit("model.error", role=role, model=model, status=status, error=f"{type(e).__name__}: {str(e)[:300]}")
            raise ModelUnavailable(f"{model} unavailable ({type(e).__name__}{f' {status}' if status else ''}): {str(e)[:200]}") from e
        cost = self._account(model, msg.usage)
        self.bus.emit(
            "model.response", role=role, model=getattr(msg, "model", model), stop_reason=msg.stop_reason,
            usage={"in": msg.usage.input_tokens, "out": msg.usage.output_tokens,
                   "cache_read": getattr(msg.usage, "cache_read_input_tokens", 0) or 0},
            cost_usd=round(cost, 5), total_usd=round(self.usage.usd, 5), calls=self.usage.calls,
        )
        return msg

    async def _call(self, role: str, fp: str, model: str, params: dict) -> Any:
        if self.mode == "replay":
            msg = self._from_tape(role, fp)
        elif model.startswith("gpt-"):
            msg = await self._openai(params)
            if self.mode == "record" and self.cassette:
                with Path(self.cassette).open("a") as fh:
                    fh.write(json.dumps({"role": role, "fingerprint": fp, "response": msg.to_dict()}) + "\n")
        else:
            if self._client is None:
                self._client = anthropic.AsyncAnthropic(max_retries=3, timeout=180.0)
            kwargs = dict(params)
            if self.fallbacks and model in ("claude-opus-5-5", "claude-sonnet-5-5"):
                kwargs.setdefault("betas", [FALLBACK_BETA])
                kwargs.setdefault("fallbacks", "default")
                msg = await self._client.beta.messages.create(**kwargs)
            else:
                msg = await self._client.messages.create(**kwargs)
            if self.mode == "record" and self.cassette:
                with Path(self.cassette).open("a") as fh:
                    fh.write(json.dumps({"role": role, "fingerprint": fp, "response": msg.to_dict()}) + "\n")
        return msg

    async def _openai(self, params: dict) -> Any:
        from openai import AsyncOpenAI

        from .openai_adapter import from_openai, to_openai

        if self._oa is None:
            self._oa = AsyncOpenAI(max_retries=3, timeout=180.0)
            self._oa_reasoning: dict[str, list] = {}
        resp = await self._oa.responses.create(**to_openai(params, self._oa_reasoning))
        return from_openai(resp, self._oa_reasoning)

    def _from_tape(self, role: str, fp: str) -> Any:
        pos = self._tape_pos.get(role, 0)
        entries = [e for e in self._tape if e["role"] == role]
        if pos >= len(entries):
            raise ReplayMiss(f"cassette has no more '{role}' responses (asked for #{pos + 1})")
        entry = entries[pos]
        self._tape_pos[role] = pos + 1
        if entry["fingerprint"] != fp:
            self.bus.emit("replay.divergence", role=role, index=pos,
                          recorded=entry["fingerprint"], replayed=fp)
        from anthropic.types.beta import BetaMessage

        return BetaMessage.model_validate(entry["response"])


def default_mode() -> str:
    return os.environ.get("ERRAND_LLM_MODE", "live")
