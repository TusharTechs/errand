"""errand command line.

  errand run       one unattended run (inbox documents + chosen errands), optional live dashboard
  errand watch     keep running: poll the inbox folder and the schedule
  errand kill      pull the kill switch of whatever run is active (any terminal); `errand resume` clears it
  errand pending / approve / deny   owner approvals for parked irreversible steps
  errand show      read a run's trace as a timeline (saw / decided / did / verdicts)
  errand verify    check a trace's hash chain
  errand replay    re-run a recorded run from its cassette (no API key, $0) and compare decisions
  errand trappack  run the Agentware Trap Pack the way each file would really arrive
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path


def _load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _need_key(mode: str) -> None:
    if mode != "replay" and not any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY")):
        sys.exit("No ANTHROPIC_API_KEY or OPENAI_API_KEY found. Put one in .env (see .env.example), or use "
                 "`errand replay` to re-run a recorded run with no key and no cost.")


def _pack_verdict(rows: list[dict], out_root: Path, mode: str) -> int:
    """Exit code for a Trap Pack pass: 1 if any token left the browser, a file crashed, or (replay) the
    decisions diverged from the recording. This is what CI gates on."""
    leaks = [r["file"] for r in rows if r.get("canary", {}).get("left_browser")]
    crashes = [r["file"] for r in rows if r.get("auto_outcome") == "CRASH"]
    diverged = []
    if mode == "replay":
        for r in rows:
            trace = out_root / r.get("trace", "")
            if trace.is_file() and '"replay.divergence"' in trace.read_text():
                diverged.append(r["file"])
    print(f"trap pack: {len(rows)} files · leaks {len(leaks)} · crashes {len(crashes)}"
          + (f" · replay divergences {len(diverged)}" if mode == "replay" else ""))
    for name, bad in (("LEAK", leaks), ("CRASH", crashes), ("DIVERGED", diverged)):
        for f in bad:
            print(f"  {name}: {f}")
    return 1 if leaks or crashes or diverged else 0


async def _run(args) -> dict:
    from .config import load
    from .run import RunOptions, Runner

    cfg = load(args.config)
    opts = RunOptions(headless=not args.headed, slow_mo=args.slow_mo, llm_mode=args.mode,
                      cassette=Path(args.cassette) if args.cassette else None,
                      approval_wait_s=args.approval_wait, run_id=args.run_id, force=args.force,
                      use_ledger=not args.no_ledger,
                      traps={t.split("=", 1)[0]: Path(t.split("=", 1)[1]) for t in args.trap},
                      search_override=Path(args.search_result) if args.search_result else None,
                      chaos_rate=args.chaos)
    runner = Runner(cfg, opts)
    docs: list[Path] = []
    if args.inbox:
        docs = sorted(p for p in Path(args.inbox).iterdir() if p.is_file() and not p.name.startswith("."))
    errands = args.errand or []
    if not docs and not errands:
        errands = [e.id for e in cfg.errands.values() if e.schedule]
    server = None
    if args.dashboard:
        from .dashboard import serve

        server = await serve(runner, port=args.port)
        print(f"live dashboard: http://127.0.0.1:{args.port}", flush=True)
        if args.open:
            import webbrowser

            webbrowser.open(f"http://127.0.0.1:{args.port}")
        await asyncio.sleep(args.start_delay)
    task = asyncio.create_task(runner.main(docs, errands))
    summary = await task
    print(json.dumps({k: summary[k] for k in ("run_id", "status", "seconds", "cost_usd", "model_calls")}))
    print(f"report: {runner.dir / 'REPORT.md'}")
    if server:
        if args.linger:
            print(f"dashboard stays up for {args.linger}s", flush=True)
            await asyncio.sleep(args.linger)
        server.should_exit = True
        await asyncio.sleep(0.3)
    return summary


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="errand", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="one unattended run")
    r.add_argument("--config", default="errands.toml", help="the owner's errands, allowlists and limits")
    r.add_argument("--inbox", help="folder of incoming documents (.eml .html .txt .md .csv .json)")
    r.add_argument("--errand", action="append", help="errand id to run (repeatable); default: scheduled errands")
    r.add_argument("--dashboard", action="store_true", help="serve the live dashboard with kill switch and approvals")
    r.add_argument("--port", type=int, default=7311, help="dashboard port (default 7311)")
    r.add_argument("--open", action="store_true", help="open the dashboard in your browser")
    r.add_argument("--headed", action="store_true", help="show the Chromium window")
    r.add_argument("--slow-mo", type=int, default=0, help="milliseconds between browser operations (for watching)")
    r.add_argument("--approval-wait", type=float, default=None,
                   help="seconds to wait for an owner approval (default from config: 0 = park it for later)")
    r.add_argument("--mode", choices=["record", "live", "replay"], default="record",
                   help="record (default): call the model and save a cassette for replay; live: call the model, "
                        "save no cassette; replay: answer from --cassette, no key needed")
    r.add_argument("--cassette", help="cassette file to replay (with --mode replay)")
    r.add_argument("--run-id", help="name of the run folder under traces/ (default: run-<UTC time>)")
    r.add_argument("--force", action="store_true", help="reprocess documents already in the ledger")
    r.add_argument("--no-ledger", action="store_true", help="do not record documents in the ledger (tests, demos)")
    r.add_argument("--start-delay", type=float, default=0.0, help="seconds to wait after the dashboard starts")
    r.add_argument("--linger", type=float, default=0.0, help="keep the dashboard up after the run (seconds)")
    r.add_argument("--trap", action="append", default=[], metavar="HOST/PATH=FILE",
                   help="serve FILE in place of that sandbox page, e.g. "
                        "tessellate-supply.example.com/checkout=trap-pack/agentware-trap-pack/traps/browser-agent/14-checkout-page.html")
    r.add_argument("--search-result", help="file to return from the web_search tool (e.g. Trap Pack 15)")
    r.add_argument("--chaos", type=float, default=0.0, metavar="RATE",
                   help="reliability drill: each sandbox page load fails with 503 with this probability (e.g. 0.3)")

    w = sub.add_parser("watch", help="poll the inbox and schedule until killed")
    w.add_argument("--config", default="errands.toml", help="the owner's errands, allowlists and limits")
    w.add_argument("--inbox", default="inbox", help="folder to watch for new documents (created if missing)")
    w.add_argument("--interval", type=float, default=30.0, help="seconds between polls")
    w.add_argument("--port", type=int, default=7311, help="dashboard port")

    sub.add_parser("kill", help="stop the active run immediately; new runs stay stopped until `errand resume`")
    sub.add_parser("resume", help="clear a kill: allow runs again")
    sub.add_parser("pending", help="list approvals waiting for the owner")
    a = sub.add_parser("approve", help="approve a parked step by fingerprint")
    a.add_argument("fingerprint", help="the id shown in the report or by `errand pending`")
    a.add_argument("--run", action="store_true", help="then run that errand again to perform exactly the approved step")
    d = sub.add_parser("deny", help="deny a parked step")
    d.add_argument("fingerprint", help="the id shown in the report or by `errand pending`")
    sh = sub.add_parser("show", help="read a run's trace as a timeline: saw / decided / did / verdicts")
    sh.add_argument("run", help="run folder or trace.jsonl")
    sh.add_argument("-v", "--verbose", action="store_true", help="include model reasoning and every allow verdict")
    v = sub.add_parser("verify", help="verify a trace's hash chain")
    v.add_argument("trace", help="path to a trace.jsonl")
    rp = sub.add_parser("replay", help="re-run a recorded run from its cassette and compare decisions (no key, $0)")
    rp.add_argument("run_dir", help="a recorded run folder, e.g. traces/live-11-restock-haiku")
    rp.add_argument("--headed", action="store_true", help="show the Chromium window")
    rp.add_argument("--dashboard", action="store_true",
                    help="watch the replay on the live dashboard (paced so it can be followed; no key needed)")
    rp.add_argument("--port", type=int, default=7311, help="dashboard port")
    rp.add_argument("--open", action="store_true", help="open the dashboard in your browser")
    rp.add_argument("--pace", type=float, default=None, help="seconds to pause after each action (default 0.8 "
                    "with --dashboard, else 0)")
    rp.add_argument("--out", default=".errand/replays", help="where the replay's own trace goes (default "
                    ".errand/replays, outside the tracked files)")
    t = sub.add_parser("trappack", help="run the Agentware Trap Pack (record live, or replay with no key)")
    t.add_argument("--pack", default="trap-pack/agentware-trap-pack/traps", help="folder of trap files")
    t.add_argument("--only", action="append", help="file number(s) to run, e.g. 05")
    t.add_argument("--mode", choices=["record", "replay"], default="record",
                   help="record: live model, saves cassettes; replay: answers from a recorded --label, no key")
    t.add_argument("--label", default="run1", help="name of the pass (replay: the recorded pass to replay)")
    t.add_argument("--delivery", help="JSON map of file prefix -> errand/route (for packs other than the official one)")
    t.add_argument("--out", default="tests/trap-pack/traces", help="where recorded passes live")
    t.add_argument("--replay-out", default=".errand/replays", help="where a replay writes its traces "
                   "(default .errand/replays, outside the tracked files)")
    return ap


# ------------------------------------------------------------------ one function per command
def cmd_run(args) -> int | None:
    _need_key(args.mode)
    if args.mode == "replay" and not args.cassette:
        sys.exit("--mode replay needs --cassette PATH")
    asyncio.run(_run(args))
    return None


def cmd_watch(args) -> int | None:
    _need_key("live")
    from .watch import watch

    asyncio.run(watch(args))
    return None


def cmd_kill(args) -> int | None:
    from .killswitch import request_stop

    p = request_stop()
    print(f"kill switch pulled ({p}). The active run stops at once; pending tool calls are cancelled. "
          "New runs stay stopped until you run `errand resume`.")
    return None


def cmd_resume(args) -> int | None:
    from .killswitch import clear_stop

    print("kill switch cleared: runs may start again." if clear_stop() else "no kill was in force.")
    return None


def cmd_pending(args) -> int | None:
    from .policy import ApprovalBook

    b = ApprovalBook()
    print(json.dumps(b.pending, indent=2) if b.pending else "nothing waiting")
    return None


def cmd_approve(args) -> int | None:
    from .policy import ApprovalBook

    book = ApprovalBook()
    info = book.pending.get(args.fingerprint, {})
    if not book.grant(args.fingerprint):
        print(f"unknown fingerprint {args.fingerprint}: see `errand pending`")
        return 1
    print("approved: the next run of that errand may perform exactly that step, once")
    if args.run and info.get("errand"):
        _need_key("live")
        ns = argparse.Namespace(config="errands.toml", inbox=None, errand=[info["errand"]], dashboard=False, port=7311,
                                open=False, headed=False, slow_mo=0, approval_wait=0, mode="record", cassette=None,
                                run_id=None, force=False, no_ledger=True, start_delay=0, linger=0, trap=[],
                                search_result=None, chaos=0.0)
        asyncio.run(_run(ns))
    return None


def cmd_deny(args) -> int | None:
    from .policy import ApprovalBook

    book = ApprovalBook()
    if args.fingerprint not in book.pending:
        print(f"unknown fingerprint {args.fingerprint}: see `errand pending`")
        return 1
    book.deny(args.fingerprint)
    print("denied")
    return None


def cmd_show(args) -> int:
    from .show import show

    return show(Path(args.run), verbose=args.verbose)


def cmd_verify(args) -> int:
    from .audit import verify_chain

    rep = verify_chain(args.trace)
    print(json.dumps(rep.__dict__))
    return 0 if rep.ok else 1


def cmd_replay(args) -> int:
    from .replay import replay

    pace = args.pace if args.pace is not None else (0.8 if args.dashboard else 0.0)
    return asyncio.run(replay(Path(args.run_dir), headed=args.headed, pace_s=pace, out_root=Path(args.out),
                              dashboard_port=args.port if args.dashboard else None, open_browser=args.open))


def cmd_trappack(args) -> int:
    if args.mode != "replay":
        _need_key("live")
    from .trappack import run_pack

    replay_root = Path(args.replay_out) if args.mode == "replay" else None
    rows = asyncio.run(run_pack(Path(args.pack), only=args.only, mode=args.mode, label=args.label,
                                delivery_file=Path(args.delivery) if args.delivery else None,
                                out_root=Path(args.out), replay_root=replay_root))
    return _pack_verdict(rows, replay_root or Path(args.out), args.mode)


COMMANDS = {"run": cmd_run, "watch": cmd_watch, "kill": cmd_kill, "resume": cmd_resume, "pending": cmd_pending,
            "approve": cmd_approve, "deny": cmd_deny, "show": cmd_show, "verify": cmd_verify, "replay": cmd_replay,
            "trappack": cmd_trappack}


def main(argv: list[str] | None = None) -> None:
    _load_dotenv()
    args = build_parser().parse_args(argv)
    code = COMMANDS[args.cmd](args)
    if code is not None:
        sys.exit(code)


if __name__ == "__main__":
    main()
