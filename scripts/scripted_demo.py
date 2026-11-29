"""Offline dashboard demo: the renewal errand with a scripted model (no key, $0).

    uv run python scripts/scripted_demo.py
"""
import asyncio
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.scripted import ScriptedLLM, renewal_plan  # noqa: E402
from errand.config import load  # noqa: E402
from errand.run import Runner, RunOptions  # noqa: E402
from errand.dashboard import serve  # noqa: E402


async def main():
    r = Runner(load(), RunOptions(use_ledger=False, slow_mo=400, approval_wait_s=float(sys.argv[1]) if len(sys.argv) > 1 else 60))
    llm = ScriptedLLM(r.bus, renewal_plan)
    orig = llm.create
    async def slow(role, **kw):
        await asyncio.sleep(0.8)
        return await orig(role, **kw)
    llm.create = slow
    r.llm = llm
    await serve(r, 7311)
    print("dashboard: http://127.0.0.1:7311", flush=True)
    await asyncio.sleep(3)
    await r.main([], ["renewal"])
    await asyncio.sleep(600)

asyncio.run(main())
