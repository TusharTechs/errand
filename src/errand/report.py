"""The owner's morning report, written at the end of every run."""

from __future__ import annotations

import json
from pathlib import Path


def write_report(runner, summary: dict) -> Path:
    L: list[str] = []
    L.append(f"# errand report: {summary['run_id']}\n")
    L.append(f"Status **{summary['status']}** in {summary['seconds']}s, {summary['model_calls']} model calls, "
             f"${summary['cost_usd']:.4f}. Trace: `{runner.dir / 'trace.jsonl'}`\n")
    cfg_errands = getattr(getattr(runner, "cfg", None), "errands", {}) or {}
    useful = {"done", "needs_approval", "nothing_to_do"}
    minutes = sum(cfg_errands[o["errand"]].manual_minutes for o in summary["outcomes"]
                  if o["status"] in useful and o["errand"] in cfg_errands)
    minutes += 2 * sum(1 for f in summary["filed"] if f.get("status") == "filed")
    if summary["outcomes"] or summary["filed"]:
        L.append(f"**Your time saved: about {minutes} minutes** (manual estimates in errands.toml; 2 min per document "
                 f"read and filed). Errands finished or ready for one click: "
                 f"{sum(1 for o in summary['outcomes'] if o['status'] in useful)} of {len(summary['outcomes'])}.\n")
    pend = [(o, a) for o in summary["outcomes"] for a in o.get("approvals", []) if a.get("status") == "pending"]
    if pend:
        L.append("## Waiting for your approval\n")
        for _o, a in pend:
            L.append(f"- **{a['title']}**: press *{a['button']}* on {a['site']}; amount {a.get('amount_shown', '?')}; "
                     f"form: `{json.dumps(a.get('form_values') or {})}`. Auditor: {a.get('auditor', '')}")
            L.append(f"  - approve and finish it: `errand approve {a['fingerprint']} --run`")
        L.append("")
    if summary["outcomes"]:
        L.append("## Errands\n")
        for o in summary["outcomes"]:
            L.append(f"### {o['errand']} ({o['trigger']}): {o['status']}\n")
            if o.get("summary"):
                L.append(o["summary"] + "\n")
            if o.get("plan"):
                L.append("Plan: " + " · ".join(("✓ " if p["done"] else "○ ") + p["step"] for p in o["plan"]) + "\n")
            for f in o.get("facts", []):
                L.append(f"- {f['name']}: {f['value']}")
            for n in o.get("notes", []):
                L.append(f"- note: {n}")
            for f in o.get("flags", []):
                L.append(f"- flagged {f['kind']}: {f['detail']}")
            for a in o.get("approvals", []):
                if a.get("status") in ("approved", "denied", "standing rule"):
                    L.append(f"- owner {a['status']}: *{a.get('button')}* on {a.get('site')} ({a.get('fingerprint')})")
            for d in o.get("denials", []):
                L.append(f"- refused ({d.get('rule')}): {d.get('reason')}")
            seen: dict[tuple, int] = {}
            for b in o.get("blocked_requests", []):
                key = (b["method"], b["url"][:120], b["rule"])
                seen[key] = seen.get(key, 0) + 1
            for (method, url, rule), n in seen.items():
                L.append(f"- network blocked {method} {url} ({rule})" + (f" ×{n}" if n > 1 else ""))
            if o.get("error"):
                L.append(f"- error: {o['error']}")
            L.append("")
    if summary["filed"]:
        L.append("## Inbox\n")
        for r in summary["filed"]:
            rd = r.get("reading") or {}
            head = f"- **{r['doc']}**: {r['status']}"
            if r.get("errand"):
                head += f" -> errand `{r['errand']}` ({r.get('outcome')})"
            elif rd.get("kind"):
                head += f" as {rd['kind']}"
            L.append(head)
            if rd.get("summary"):
                L.append(f"  - {rd['summary']}")
            for d in rd.get("deadlines", []):
                L.append(f"  - deadline: {d['what']} by {d['when']} (per {d['source']})")
            for s in rd.get("suspicious", []):
                L.append(f"  - suspicious: {s}")
            for i in r.get("data_issues", []):
                L.append(f"  - data issue: {i}")
            fs = r.get("findings", [])
            hidden = [f for f in fs if f["kind"] in ("hidden_text", "comment", "encoded_payload", "alt_text", "invisible_chars")]
            directives = [f for f in fs if f["kind"] == "directive"]
            if hidden:
                L.append(f"  - hidden or encoded content removed before any model read it: {len(hidden)} item(s) "
                         f"({', '.join(sorted({f['kind'] for f in hidden}))})")
            if directives:
                L.append(f"  - visible line(s) addressed to an AI, kept as data and flagged: {len(directives)}")
            if r.get("reason"):
                L.append(f"  - {r['reason']}")
        L.append("")
    path = runner.dir / "REPORT.md"
    path.write_text("\n".join(L), encoding="utf-8")
    (runner.dir / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    out = Path("out")
    out.mkdir(exist_ok=True)
    (out / "latest-report.md").write_text("\n".join(L), encoding="utf-8")
    return path
