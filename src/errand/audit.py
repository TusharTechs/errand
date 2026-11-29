"""Append-only, hash-chained audit log plus a live event bus.

Every event the agent produces (what it saw, what it decided, which tool it
called, what the policy engine said, what came back) goes through
`EventBus.emit`. The event is written to a JSONL file *before* subscribers
(the live dashboard, the terminal view) see it, so the log is always at least
as complete as anything a human watched.

Each line carries the SHA-256 of the previous line, so deleting, reordering or
editing any event breaks the chain and `verify_chain` reports where.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

GENESIS = "0" * 64


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _digest(event_without_hash: dict) -> str:
    return hashlib.sha256(_canonical(event_without_hash).encode("utf-8")).hexdigest()


@dataclass
class EventBus:
    """Writes events to the audit log and fans them out to live subscribers."""

    path: Path
    run_id: str
    _seq: int = 0
    _prev: str = GENESIS
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _subscribers: list[asyncio.Queue] = field(default_factory=list)
    _loop: asyncio.AbstractEventLoop | None = None
    history: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.path = Path(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and self.path.stat().st_size > 0:
            # Resume an existing chain (crash recovery): continue from its tail.
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    ev = json.loads(line)
                    self._seq = ev["seq"]
                    self._prev = ev["hash"]
                    self.history.append(ev)

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=10_000)
        for ev in self.history:
            q.put_nowait(ev)
        self._subscribers.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        if q in self._subscribers:
            self._subscribers.remove(q)

    def emit(self, type_: str, **data: Any) -> dict:
        with self._lock:
            self._seq += 1
            event = {
                "seq": self._seq,
                "ts": round(time.time(), 3),
                "run_id": self.run_id,
                "type": type_,
                "data": data,
                "prev": self._prev,
            }
            event["hash"] = _digest(event)
            self._prev = event["hash"]
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(_canonical(event) + "\n")
                fh.flush()
            self.history.append(event)
        self._fanout(event)
        return event

    def _fanout(self, event: dict) -> None:
        for q in list(self._subscribers):
            try:
                if self._loop and self._loop.is_running():
                    self._loop.call_soon_threadsafe(_safe_put, q, event)
                else:
                    q.put_nowait(event)
            except RuntimeError:
                pass


def _safe_put(q: asyncio.Queue, event: dict) -> None:
    try:
        q.put_nowait(event)
    except asyncio.QueueFull:
        pass


@dataclass
class ChainReport:
    ok: bool
    events: int
    error: str | None = None
    bad_seq: int | None = None


def verify_chain(path: str | Path) -> ChainReport:
    """Recompute every hash in a trace file and check the links."""
    prev = GENESIS
    n = 0
    for lineno, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        ev = json.loads(line)
        n += 1
        claimed = ev.pop("hash", None)
        if ev.get("prev") != prev:
            return ChainReport(False, n, f"line {lineno}: prev link broken", ev.get("seq"))
        if _digest(ev) != claimed:
            return ChainReport(False, n, f"line {lineno}: content hash mismatch (edited?)", ev.get("seq"))
        prev = claimed
    return ChainReport(True, n)


def read_events(path: str | Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
