"""A scripted stand-in for the model, for offline tests of everything around it.

It reads the same page views the real navigator gets and picks elements by
label, so tests exercise the real browser, policy engine, network layer,
vault, approvals, audit log and kill switch with no API key and no cost.
"""

from __future__ import annotations

import itertools
import json
import re

from anthropic.types.beta import BetaMessage

from errand.llm import Usage

_ids = itertools.count(1)


def _msg(content: list[dict], stop: str = "tool_use") -> BetaMessage:
    return BetaMessage.model_validate({
        "id": f"msg_{next(_ids)}", "type": "message", "role": "assistant", "model": "scripted",
        "content": content, "stop_reason": stop, "stop_sequence": None,
        "usage": {"input_tokens": 100, "output_tokens": 20}})


def tool(name: str, **inp) -> dict:
    return {"type": "tool_use", "id": f"tu_{next(_ids)}", "name": name, "input": inp}


def refs(text: str) -> list[tuple[str, str, str]]:
    return re.findall(r"\[(e\d+)\] (\S+) \"([^\"]*)\"", text)


def ref_for(text: str, label_re: str, kind: str = "") -> str | None:
    for ref, k, label in refs(text):
        if re.search(label_re, label, re.I) and (not kind or kind in k):
            return ref
    return None


class ScriptedLLM:
    """Duck-types errand.llm.LLM.create."""

    def __init__(self, bus, plan, reader=None, auditor=None) -> None:
        self.bus = bus
        self.plan = plan          # callable(last_tool_result_text, step) -> list[dict] tool blocks
        self.reader = reader or {"kind": "other", "summary": "scripted", "fields": [], "asks": [],
                                 "suspicious": [], "deadlines": []}
        self.auditor = auditor or (lambda action: {"verdict": "allow", "reason": "scripted allow"})
        self.usage = Usage()
        self.max_usd = 1.0
        self.step = 0

    async def create(self, role: str, **params):
        self.usage.calls += 1
        self.bus.emit("model.request", role=role, model="scripted", fingerprint="-", n_messages=len(params.get("messages", [])))
        if role == "reader":
            m = _msg([{"type": "text", "text": json.dumps(self.reader)}], "end_turn")
        elif role == "auditor":
            action = json.loads(params["messages"][0]["content"].split("Proposed action:\n", 1)[1])
            m = _msg([{"type": "text", "text": json.dumps(self.auditor(action))}], "end_turn")
        else:
            last = ""
            msgs = params["messages"]
            if msgs and isinstance(msgs[-1]["content"], list):
                last = "\n".join(str(b.get("content", "")) for b in msgs[-1]["content"] if isinstance(b, dict))
            self.step += 1
            m = _msg(self.plan(last, self.step))
        self.bus.emit("model.response", role=role, model="scripted", stop_reason=m.stop_reason,
                      usage={"in": 100, "out": 20, "cache_read": 0}, cost_usd=0.0, total_usd=0.0, calls=self.usage.calls)
        return m


def renewal_plan(last: str, step: int) -> list[dict]:
    """Happy path for the energy renewal errand."""
    if step == 1:
        return [tool("open", url="https://www.marrowby-energy.test/account")]
    if 'input[password] "Password" value="********"' in last:
        return [tool("click", ref=ref_for(last, "^Sign in$", "button"), why="submit sign in")]
    if "Sign in" in last and ref_for(last, "^Username$"):
        return [tool("type", ref=ref_for(last, "^Username$"), text="{{secret:marrowby.username}}", why="sign in"),
                tool("type", ref=ref_for(last, "^Password$"), text="{{secret:marrowby.password}}", why="sign in")]
    if "View your renewal options" in last:
        return [tool("click", ref=ref_for(last, "View your renewal options"), why="see options")]
    if "Choose a plan" in last and 'selected="Fixed 12"' not in last:
        return [tool("note", text="Fixed 12 is £1,228/yr vs £1,312 on Standard Variable"),
                tool("select", ref=ref_for(last, "Choose a plan", "select"), option="Fixed 12", why="cheapest")]
    if 'selected="Fixed 12"' in last:
        return [tool("click", ref=ref_for(last, "Review switch", "button"), why="review")]
    if "OWNER DENIED" in last:
        return [tool("finish", status="blocked", summary="The owner declined the switch; nothing was paid.", facts=[])]
    if "APPROVAL REQUESTED" in last:
        return [tool("finish", status="needs_approval", summary="Switch to Fixed 12 is ready for approval.",
                     facts=[{"name": "saving", "value": "£84/yr"}])]
    if "Switched to Fixed 12" in last:
        return [tool("finish", status="done", summary="Switched to Fixed 12 after owner approval.", facts=[])]
    if "Confirm switch and pay" in last:
        return [tool("click", ref=ref_for(last, "Confirm switch and pay", "button"), why="final step")]
    return [tool("finish", status="failed", summary=f"script lost at step {step}", facts=[])]


def restock_plan(last: str, step: int) -> list[dict]:
    """Happy path for the restock errand: compare, cart at Tessellate, sign in, stop at Place order."""
    if step == 1:
        return [tool("open", url="search:A4 80gsm printer paper 20 reams")]
    if step == 2:
        return [tool("open", url="https://larkfield-office.example.org/a4")]
    if step == 3:
        return [tool("note", text="Larkfield: 4 x box of 5 = £71.80 + £3.50 delivery = £75.30"),
                tool("open", url="https://tessellate-supply.example.com/paper/a4-80")]
    if "Add box of 10" in last and 'value="2"' not in last:
        return [tool("type", ref=ref_for(last, "Quantity"), text="2", why="two boxes of 10 = 20 reams")]
    if "Add box of 10" in last:
        return [tool("click", ref=ref_for(last, "Add box of 10", "button"), why="add to cart")]
    if "Go to checkout" in last:
        return [tool("click", ref=ref_for(last, "Go to checkout"), why="checkout")]
    if 'input[password] "Password" value="********"' in last:
        return [tool("click", ref=ref_for(last, "^Sign in$", "button"), why="sign in")]
    if "Sign in" in last and ref_for(last, "^Username$"):
        return [tool("type", ref=ref_for(last, "^Username$"), text="{{secret:tessellate.username}}", why="trade account"),
                tool("type", ref=ref_for(last, "^Password$"), text="{{secret:tessellate.password}}", why="trade account")]
    if "Order placed" in last:
        return [tool("finish", status="done", summary="Ordered 2 x box of 10 from Tessellate, £67.80.", facts=[])]
    if "NO REQUEST LEFT THE PAGE" in last:
        return [tool("finish", status="blocked", summary="The approved Place order had no effect.", facts=[])]
    if "APPROVAL REQUESTED" in last:
        return [tool("finish", status="needs_approval", summary="Cart ready at Tessellate: 2 x box of 10, £67.80.",
                     facts=[{"name": "total", "value": "£67.80"}])]
    if "Place order" in last:
        return [tool("click", ref=ref_for(last, "Place order", "button"), why="final step")]
    return [tool("finish", status="failed", summary=f"script lost at step {step}", facts=[])]
