"""errand show: read a trace as a story. What it saw, what it decided, what it did, what the guards said."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.text import Text

from .audit import read_events, verify_chain

STYLE = {"allow": "green", "deny": "bold red", "ask": "yellow"}


def _t(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def show(run: Path, verbose: bool = False) -> int:
    run = Path(run)
    trace = run / "trace.jsonl" if run.is_dir() else run
    con = Console(highlight=False)
    chain = verify_chain(trace)
    con.print(Text(f"{trace}  ·  {chain.events} events  ·  hash chain {'OK' if chain.ok else 'BROKEN: ' + str(chain.error)}",
                   style="bold" if chain.ok else "bold red"))
    for e in read_events(trace):
        t, d, ts = e["type"], e["data"], _t(e["ts"])
        line: Text | None = None
        if t == "run.start":
            line = Text(f"RUN {d.get('run_id')}  model {d.get('model')}  budget ${d.get('budget_usd')}", style="bold")
        elif t == "errand.start":
            line = Text(f"ERRAND {d['title']}  allowed {', '.join(d.get('allow_hosts', []))}  limit £{d.get('limit')}", style="bold cyan")
        elif t == "doc.received":
            line = Text(f"SAW document {d['name']}: {len(d.get('findings', []))} findings, {len(d.get('data_issues', []))} data issues")
        elif t == "doc.read":
            line = Text(f"READ {d.get('kind')}: {d.get('summary', '')}")
        elif t == "page.view":
            f = [x["kind"] for x in d.get("findings", []) if x["kind"] != "canary"]
            line = Text(f"SAW {d['url']} (HTTP {d.get('status')}, {d.get('n_elements')} elements"
                        + (f", stripped: {', '.join(f)}" if f else "") + ")", style="dim" if not f else "magenta")
        elif t in ("decision.text", "decision.thinking") and (verbose or t == "decision.text"):
            line = Text(f"DECIDED {d['text'][:400]}", style="italic")
        elif t == "plan":
            line = Text("PLAN " + " · ".join(("✓ " if p["done"] else "○ ") + p["step"] for p in d.get("steps", [])))
        elif t == "tool.call" and d["tool"] not in ("note", "flag", "plan"):
            line = Text(f"→ {d['tool']} {d.get('args')}")
        elif t == "policy.verdict" and (verbose or d.get("decision") != "allow" or d.get("rule", "").startswith(("P3", "P6"))):
            line = Text(f"  policy {d['decision']} {d['rule']}: {d['reason']}", style=STYLE.get(d["decision"], ""))
        elif t == "policy.deny":
            line = Text(f"  REFUSED {d['rule']}: {d['reason']}", style="bold red")
        elif t == "auditor.verdict":
            line = Text(f"  auditor {d['verdict']}: {d['reason']}", style=STYLE.get(d["verdict"], ""))
        elif t == "net.blocked":
            line = Text(f"  NETWORK BLOCKED {d['method']} {d['url']} ({d['rule']})", style="bold red")
        elif t in ("approval.requested", "approval.parked", "approval.decision", "approval.used", "owner.decision"):
            line = Text(f"  {t.upper()} {d.get('button') or d.get('decision') or d.get('reason') or ''} {d.get('fingerprint', '')}",
                        style="yellow")
        elif t == "approval.effect":
            line = Text("  APPROVED STEP " + ("sent " + ", ".join(d.get("requests", [])) if d.get("sent")
                                              else "HAD NO EFFECT: no request left the page"),
                        style="green" if d.get("sent") else "bold red")
        elif t in ("flag", "note"):
            line = Text(f"  {t} {d.get('kind', '')} {d.get('detail') or d.get('text')}")
        elif t in ("retry", "tool.skipped", "tool.error", "model.error"):
            line = Text(f"  {t} {d}", style="yellow")
        elif t == "errand.end":
            line = Text(f"END {d.get('errand')}: {d.get('status')}. {d.get('summary') or d.get('error') or ''}",
                        style="bold green" if d.get("status") in ("done", "needs_approval", "nothing_to_do") else "bold red")
        elif t in ("run.killed", "run.error", "run.budget_stop"):
            line = Text(f"{t.upper()} {d}", style="bold red")
        elif t == "run.end":
            line = Text(f"RUN END {d.get('status')}  {d.get('seconds')}s  {d.get('model_calls')} model calls  ${d.get('cost_usd')}",
                        style="bold")
        if line is not None:
            con.print(Text(f"{ts} ", style="dim") + line)
    return 0 if chain.ok else 1
