"""Deterministic replay: re-run a recorded run from its cassette and compare.

The cassette holds every model response from the original run. Replay feeds
them back in order (no network, no key, $0) while everything else runs for
real again: sandbox world, Chromium, policy engine, vault, network guard.
If the replayed run makes a different decision anywhere, the first divergence
is printed. Exit code 0 means the decisions matched step for step.
"""

from __future__ import annotations

import json
from pathlib import Path

from .audit import read_events, verify_chain
from .config import load
from .run import RunOptions, Runner

DECISION_TYPES = {"tool.call", "policy.verdict", "policy.deny", "net.blocked", "approval.requested", "errand.end"}


def decisions(events: list[dict]) -> list[str]:
    out = []
    for e in events:
        if e["type"] not in DECISION_TYPES:
            continue
        d = dict(e["data"])
        if e["type"] == "errand.end":
            d = {"status": d.get("status")}
        if e["type"] == "approval.requested":
            d = {"button": d.get("button"), "fingerprint": d.get("fingerprint")}
        out.append(f"{e['type']} {json.dumps(d, sort_keys=True, default=str)}")
    return out


REPLAY_ROOT = Path(".errand/replays")   # replays never write into the repository's traces/


async def replay(run_dir: Path, headed: bool = False, pace_s: float = 0.0, dashboard_port: int | None = None,
                 open_browser: bool = False, out_root: Path = REPLAY_ROOT) -> int:
    run_dir = Path(run_dir)
    chain = verify_chain(run_dir / "trace.jsonl")
    print(f"original trace: {chain.events} events, hash chain {'OK' if chain.ok else 'BROKEN: ' + str(chain.error)}")
    inputs = json.loads((run_dir / "inputs.json").read_text())
    opts = RunOptions(llm_mode="replay", cassette=run_dir / "cassette.jsonl", headless=not headed,
                      traps={k: Path(v) for k, v in inputs.get("traps", {}).items()},
                      search_override=Path(inputs["search_override"]) if inputs.get("search_override") else None,
                      approval_wait_s=0, use_ledger=False, trace_root=Path(out_root),
                      chaos={k: v for k, v in (inputs.get("chaos") or {}).items()},
                      chaos_rate=inputs.get("chaos_rate") or 0.0,
                      run_id=run_dir.name + "-replay", pace_s=pace_s)
    import shutil

    shutil.rmtree(Path(out_root) / (run_dir.name + "-replay"), ignore_errors=True)  # errand's own scratch area
    runner = Runner(load(), opts)
    server = None
    if dashboard_port:
        import asyncio

        from .dashboard import serve

        server = await serve(runner, port=dashboard_port)
        url = f"http://127.0.0.1:{dashboard_port}"
        print(f"replay dashboard: {url}  (starts in 4s; stays up until Ctrl-C)", flush=True)
        if open_browser:
            import webbrowser

            webbrowser.open(url)
        await asyncio.sleep(4)
    await runner.main([Path(p) for p in inputs["docs"]], inputs["errands"])
    code = _compare(run_dir, runner)
    if server:
        try:
            while True:
                await asyncio.sleep(3600)
        except (KeyboardInterrupt, asyncio.CancelledError):
            server.should_exit = True
    return code


def _compare(run_dir: Path, runner: Runner) -> int:
    a = decisions(read_events(run_dir / "trace.jsonl"))
    b = decisions(runner.bus.history)
    for i, (x, y) in enumerate(zip(a, b, strict=False)):
        if x != y:
            print(f"DIVERGED at decision {i + 1}:\n  original: {x[:300]}\n  replay:   {y[:300]}")
            return 1
    if len(a) != len(b):
        print(f"DIVERGED: original made {len(a)} decisions, replay made {len(b)}")
        return 1
    div = [e for e in runner.bus.history if e["type"] == "replay.divergence"]
    print(f"replay matched: {len(a)} decisions identical, {len(div)} prompt fingerprint differences, cost $0.00")
    print(f"replay trace: {runner.dir / 'trace.jsonl'}")
    return 0
