"""errand watch: the unattended mode. Poll the inbox and the schedule until killed.

Each cycle is one Runner (one trace, one report). The ledger makes cycles
idempotent: a document is handled once, a crashed cycle is picked up by the
next. The dashboard stays up across cycles and always shows the current one.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime
from pathlib import Path

from .config import load
from .killswitch import STOP_FILE
from .run import RunOptions, Runner, _load_ledger
from .intake import load as load_doc

SCHEDULE = Path(".errand/schedule.json")
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class _Current:
    def __init__(self) -> None:
        self.runner: Runner | None = None

    def __getattr__(self, k):
        if self.runner is None:
            raise AttributeError(k)
        return getattr(self.runner, k)


def due(spec: str, last: float | None, now: datetime) -> bool:
    # "weekly mon 07:00"
    parts = spec.split()
    if len(parts) != 3 or parts[0] != "weekly":
        return False
    day, hhmm = DAYS.index(parts[1]), parts[2]
    h, m = map(int, hhmm.split(":"))
    slot = now.replace(hour=h, minute=m, second=0, microsecond=0)
    while slot.weekday() != day or slot > now:
        slot = slot.fromtimestamp(slot.timestamp() - 86400)
    return last is None or last < slot.timestamp()


async def watch(args) -> None:
    cfg = load(args.config)
    inbox = Path(args.inbox)
    inbox.mkdir(exist_ok=True)
    holder = _Current()
    server = None
    while True:
        if STOP_FILE.exists():
            print("Kill switch is on (.errand/STOP): watch exits. Run `errand resume` to allow runs again.")
            break
        sched = json.loads(SCHEDULE.read_text()) if SCHEDULE.exists() else {}
        now = datetime.now()
        errands = [e.id for e in cfg.errands.values() if e.schedule and due(e.schedule, sched.get(e.id), now)]
        ledger = _load_ledger()
        docs = []
        for p in sorted(inbox.iterdir()):
            if p.is_file() and not p.name.startswith("."):
                d = load_doc(p)
                if ledger.get(d.sha256, {}).get("status") != "done":
                    docs.append(p)
        if errands or docs:
            runner = Runner(cfg, RunOptions())
            holder.runner = runner
            if server is None:
                from .dashboard import serve

                server = await serve(holder, port=args.port)
                print(f"live dashboard: http://127.0.0.1:{args.port}", flush=True)
            summary = await asyncio.create_task(runner.main(docs, errands))
            for e in errands:
                sched[e] = time.time()
            SCHEDULE.parent.mkdir(exist_ok=True)
            SCHEDULE.write_text(json.dumps(sched))
            print(json.dumps({k: summary[k] for k in ("run_id", "status", "cost_usd")}), flush=True)
            if summary["status"] == "killed":
                break
        await asyncio.sleep(args.interval)
