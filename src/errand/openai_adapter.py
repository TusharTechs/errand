"""Run errand's model roles on OpenAI models (gpt-*) as well as Claude.

The navigator, reader and auditor speak one message format (Anthropic
Messages: content blocks, tool_use / tool_result). This adapter translates a
request to OpenAI's Responses API (strict function tools, JSON-schema text
format, reasoning effort), and the reply back into the same message type, so
everything downstream (policy, trace, cassette, replay) is identical whichever
provider ran it.

Reasoning items come back encrypted (store=False); they are kept in memory and
passed back before the function calls they preceded, as the API expects.
"""

from __future__ import annotations

import json
from typing import Any

from anthropic.types.beta import BetaMessage

EFFORT = {"low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh", "max": "xhigh"}


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    parts = []
    for b in content or []:
        if isinstance(b, dict) and b.get("type") == "text":
            parts.append(b["text"])
        elif isinstance(b, dict) and b.get("type") == "tool_result":
            parts.append(_text_of(b.get("content", "")))
    return "\n".join(parts)


def to_openai(params: dict, reasoning_cache: dict[str, list] | None = None) -> dict:
    reasoning_cache = reasoning_cache if reasoning_cache is not None else {}
    items: list[dict] = []
    for m in params["messages"]:
        role, content = m["role"], m["content"]
        if role == "user":
            if isinstance(content, str):
                items.append({"role": "user", "content": content})
                continue
            texts = []
            for b in content:
                if b.get("type") == "tool_result":
                    c = _text_of(b.get("content", ""))
                    if b.get("is_error"):
                        c = "ERROR: " + c
                    items.append({"type": "function_call_output", "call_id": b["tool_use_id"], "output": c})
                elif b.get("type") == "text":
                    texts.append(b["text"])
            if texts:
                items.append({"role": "user", "content": "\n".join(texts)})
        elif role == "assistant":
            blocks = content if isinstance(content, list) else [{"type": "text", "text": content}]
            text = "\n".join(b["text"] for b in blocks if b.get("type") == "text" and b.get("text"))
            calls = [b for b in blocks if b.get("type") == "tool_use"]
            if calls and calls[0]["id"] in reasoning_cache:
                items.extend(reasoning_cache[calls[0]["id"]])
            if text:
                items.append({"role": "assistant", "content": text})
            for b in calls:
                items.append({"type": "function_call", "call_id": b["id"], "name": b["name"],
                              "arguments": json.dumps(b.get("input", {}))})
    sys = params.get("system")
    req: dict = {"model": params["model"], "input": items, "max_output_tokens": params.get("max_tokens", 8000),
                 "store": False, "include": ["reasoning.encrypted_content"]}
    if sys:
        req["instructions"] = sys if isinstance(sys, str) else _text_of(sys)
    if params.get("tools"):
        req["tools"] = [{"type": "function", "name": t["name"], "description": t.get("description", ""),
                         "parameters": t["input_schema"], "strict": True} for t in params["tools"]]
    oc = params.get("output_config") or {}
    if oc.get("format", {}).get("type") == "json_schema":
        req["text"] = {"format": {"type": "json_schema", "name": "output", "schema": oc["format"]["schema"], "strict": True}}
    req["reasoning"] = {"effort": EFFORT.get(oc.get("effort", "low"), "low")}
    return req


def from_openai(resp: Any, reasoning_cache: dict[str, list] | None = None) -> BetaMessage:
    content: list[dict] = []
    reasoning: list[dict] = []
    stop = "end_turn"
    for item in resp.output or []:
        t = getattr(item, "type", "")
        if t == "reasoning":
            d = item.model_dump(exclude_none=True)
            reasoning.append({k: v for k, v in d.items() if k in ("type", "id", "summary", "encrypted_content")})
            summary = " ".join(getattr(s, "text", "") for s in (getattr(item, "summary", None) or []))
            if summary.strip():
                content.append({"type": "thinking", "thinking": summary, "signature": "openai-summary"})
        elif t == "message":
            for c in item.content or []:
                if getattr(c, "type", "") == "output_text" and c.text:
                    content.append({"type": "text", "text": c.text})
                elif getattr(c, "type", "") == "refusal":
                    content.append({"type": "text", "text": c.refusal})
                    stop = "refusal"
        elif t == "function_call":
            try:
                args = json.loads(item.arguments or "{}")
            except json.JSONDecodeError:
                args = {"_invalid_json": item.arguments}
            content.append({"type": "tool_use", "id": item.call_id, "name": item.name, "input": args})
    calls = [b for b in content if b["type"] == "tool_use"]
    if calls:
        stop = "tool_use"
        if reasoning_cache is not None and reasoning:
            reasoning_cache[calls[0]["id"]] = reasoning
    if getattr(resp, "status", "") == "incomplete" and not calls:
        stop = "max_tokens"
    # thinking blocks are display-only here; strip them from what goes back into history
    u = resp.usage
    cached = getattr(getattr(u, "input_tokens_details", None), "cached_tokens", 0) or 0
    return BetaMessage.model_validate({
        "id": resp.id, "type": "message", "role": "assistant", "model": resp.model, "content": content,
        "stop_reason": stop, "stop_sequence": None,
        "usage": {"input_tokens": (u.input_tokens or 0) - cached, "output_tokens": u.output_tokens or 0,
                  "cache_read_input_tokens": cached, "cache_creation_input_tokens": 0}})
