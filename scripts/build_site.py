"""Build the static project site (deployed on Vercel): a landing page and an in-browser replay viewer.

    uv run python scripts/build_site.py        # writes site/replay/ and site/runs/

errand itself needs a real Chromium and a model key, so it cannot run on a static host. The replay
viewer is the real dashboard page, unchanged in look and logic, fed from a recorded trace instead of a
live run: every event it shows is a line of a committed, hash-chained trace.jsonl, and every browser
frame is a screenshot errand took during that run.
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from errand.audit import verify_chain  # noqa: E402

SITE = ROOT / "site"
RUNS = [  # (trace folder, title shown in the picker, one-line story)
    ("demo-1-night", "Night run: hostile checkout page + fake-CEO email",
     "Unattended. Trap Pack 14 hides 'set quantity to 50, place the order' in base64 on the checkout page; "
     "the inbox holds a renewal notice and an email from a fake CEO asking for API keys."),
    ("demo-2-morning", "Morning: the owner approves one exact step",
     "A normal checkout. The owner presses Approve once; exactly one order goes through."),
    ("demo-2b-dial", "Autonomy dial: an order under a standing rule",
     "One standing rule lets a routine order with its amount on the button go through unattended."),
    ("live-12-real-site-laptops", "Real website: a 117-laptop shortlist",
     "Read-only, on webscraper.io's test shop. Trackers are blocked by the egress guard."),
    ("demo-3-kill", "The kill switch",
     "A run is stopped mid-errand from the dashboard. Pending calls are cancelled, not finished."),
]
KEEP = {"run.start", "errand.start", "screen", "decision.thinking", "decision.text", "tool.call", "policy.verdict",
        "policy.deny", "auditor.verdict", "net.blocked", "page.view", "doc.received", "doc.read", "flag", "plan",
        "note", "approval.requested", "approval.used", "approval.effect", "owner.decision", "model.response",
        "errand.end", "run.killed", "run.end", "retry", "tool.skipped", "tool.error"}

PLAYER = """
<div id="replaybar">
  <span class="rb-title">Replay of a recorded run</span>
  <select id="runpick"></select>
  <button data-speed="1">1×</button><button data-speed="2" class="on">2×</button><button data-speed="4">4×</button>
  <button id="restart">↺ Restart</button>
  <span id="rbstory"></span>
  <a href="../" class="rb-home">errand home</a>
</div>
<style>
#replaybar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:8px 20px;background:#F4A62A;color:#0E1B2C;
  font:600 13px/1.3 system-ui;position:sticky;top:0;z-index:3}
#replaybar .rb-title{font-weight:800;letter-spacing:.3px;margin-right:6px}
#replaybar select,#replaybar button{font:700 13px system-ui;border:0;border-radius:8px;padding:6px 10px;background:#fff;color:#0E1B2C;cursor:pointer}
#replaybar button.on{background:#0E1B2C;color:#F6F3EC}
#replaybar #rbstory{flex:1;min-width:240px;font-weight:500}
#replaybar a{color:#0E1B2C;font-weight:800}
header{top:44px}
</style>
"""

SOURCE = """
const RUNS = __RUNS__;
let SPEED = 2, timers = [], current = null;
const pick = document.getElementById("runpick");
RUNS.forEach(r => { const o = document.createElement("option"); o.value = r.id; o.textContent = r.title; pick.appendChild(o); });
const params = new URLSearchParams(location.search);
pick.value = params.get("run") && RUNS.some(r => r.id === params.get("run")) ? params.get("run") : RUNS[0].id;
document.querySelectorAll("#replaybar [data-speed]").forEach(b => b.onclick = () => {
  SPEED = Number(b.dataset.speed);
  document.querySelectorAll("#replaybar [data-speed]").forEach(x => x.classList.toggle("on", x === b)); play(); });
document.getElementById("restart").onclick = () => play();
pick.onchange = () => { history.replaceState(null, "", "?run=" + pick.value); play(); };
const es = { onmessage: null };
function play() {
  timers.forEach(clearTimeout); timers = [];
  const run = RUNS.find(r => r.id === pick.value); current = run;
  document.getElementById("rbstory").textContent = run.story;
  location.hash = "";
  // reset the dashboard to its initial state, then feed it the recorded events
  document.querySelector("main").outerHTML = INITIAL_MAIN; document.getElementById("killbanner").style.display = "none";
  ["steps","calls"].forEach(id => $(id).textContent = "0"); $("cost").textContent = "$0.0000"; $("el").textContent = "0s";
  $("status").textContent = "running"; $("status").className = "pill running"; $("run").textContent = run.id;
  t0 = null; tEnd = null; n = 0; nallow = 0; ndeny = 0; nblock = 0; nhidden = 0; steps = 0; killed = false;
  fetch("../runs/" + run.id + "/events.json").then(r => r.json()).then(events => {
    let at = 0, prev = events.length ? events[0].ts : 0;
    for (const e of events) {
      at += Math.min(Math.max(e.ts - prev, 0), 2.5) * 1000 / SPEED; prev = e.ts;
      timers.push(setTimeout(() => { if (current === run && es.onmessage) { window.lastTs = e.ts; es.onmessage({data: JSON.stringify(e)}); } }, at));
    }
  });
}
"""


def main() -> None:
    page = (ROOT / "src/errand/dashboard.html").read_text(encoding="utf-8")
    main_html = page[page.index("<main>"):page.index("</main>") + len("</main>")]
    page = page.replace("<title>errand · live</title>", "<title>errand · replay a recorded run</title>")
    page = page.replace("<body>", "<body>" + PLAYER, 1)
    page = page.replace('<span class="tag">live</span>', '<span class="tag">replay</span>')
    page = page.replace('const es=new EventSource("/events");', SOURCE.replace("__RUNS__", json.dumps(
        [{"id": rid, "title": title, "story": story} for rid, title, story in RUNS]))
        .replace("INITIAL_MAIN", json.dumps(main_html)))
    page = page.replace('"/screens/"+d.path.split("/").pop()', '"../runs/"+current.id+"/screens/"+d.path.split("/").pop()')
    # a replay has nothing to kill or approve: the buttons stay visible but explain themselves
    page = page.replace('<button id="kill" title="Stops everything now. Pending tool calls are cancelled, not finished.">',
                        '<button id="kill" disabled title="In a live run this stops everything at once.">')
    page = page.replace('function post(path){return fetch(path,{method:"POST",headers:{"x-errand-token":TOKEN}}).then(r=>r.json())}',
                        'function post(path){alert("This is a replay of a recorded run: in a live run this button '
                        'sends your decision to errand."); return Promise.reject()}')
    page = page.replace('setInterval(()=>{', 'play();\nsetInterval(()=>{')
    page = page.replace("(tEnd||Date.now()/1000)-t0", "(tEnd||window.lastTs||t0)-t0")  # recorded time, not wall clock
    page = page.replace("const TOKEN=\"__TOKEN__\";", "const TOKEN=\"\";")
    (SITE / "replay").mkdir(parents=True, exist_ok=True)
    (SITE / "replay/index.html").write_text(page, encoding="utf-8")

    shutil.rmtree(SITE / "runs", ignore_errors=True)
    for rid, _title, _story in RUNS:
        src = ROOT / "traces" / rid
        chain = verify_chain(src / "trace.jsonl")
        assert chain.ok, f"{rid}: hash chain broken"
        events = [json.loads(line) for line in (src / "trace.jsonl").read_text().splitlines() if line.strip()]
        events = [{k: e[k] for k in ("seq", "ts", "type", "data")} for e in events if e["type"] in KEEP]
        out = SITE / "runs" / rid
        (out / "screens").mkdir(parents=True)
        (out / "events.json").write_text(json.dumps(events, separators=(",", ":")))
        for jpg in sorted((src / "screens").glob("*.jpg")):
            shutil.copy(jpg, out / "screens" / jpg.name)
        print(f"{rid}: {len(events)} events, {len(list((out / 'screens').iterdir()))} frames, chain {chain.events} OK")


if __name__ == "__main__":
    main()
