"""Run errand's model roles on OpenAI models (gpt-*) as well as Claude.

The navigator, reader and auditor speak one message format (Anthropic
Messages: content blocks, tool_use / tool_result). This adapter translates a
request to Chat Completions with strict function tools, and translates the
reply back into the same message type, so everything downstream (policy,
trace, cassette, replay) is identical whichever provider ran it.
"""

from __future__ import annotations

import json
from typing import Any

from anthropic.types.beta import BetaMessage

EFFORT = {"low": "low", "medium": "medium", "high": "high", "xhigh": "high", "max": "high"}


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


def to_openai(params: dict) -> dict:
    msgs: list[dict] = []
    sys = params.get("system")
    if sys:
        msgs.append({"role": "system", "content": sys if isinstance(sys, str) else _text_of(sys)})
    for m in params["messages"]:
        role, content = m["role"], m["content"]
        if role == "user":
            if isinstance(content, str):
                msgs.append({"role": "user", "content": content})
                continue
            texts = []
            for b in content:
                if b.get("type") == "tool_result":
                    c = _text_of(b.get("content", ""))
                    if b.get("is_error"):
                        c = "ERROR: " + c
                    msgs.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": c})
                elif b.get("type") == "text":
                    texts.append(b["text"])
            if texts:
                msgs.append({"role": "user", "content": "\n".join(texts)})
        elif role == "assistant":
            blocks = content if isinstance(content, list) else [{"type": "text", "text": content}]
            text = "\n".join(b["text"] for b in blocks if b.get("type") == "text" and b.get("text"))
            calls = [{"id": b["id"], "type": "function",
                      "function": {"name": b["name"], "arguments": json.dumps(b.get("input", {}))}}
                     for b in blocks if b.get("type") == "tool_use"]
            out = {"role": "assistant", "content": text or None}
            if calls:
                out["tool_calls"] = calls
            msgs.append(out)
    req: dict = {"model": params["model"], "messages": msgs,
                 "max_completion_tokens": params.get("max_tokens", 8000), "store": False}
    if params.get("tools"):
        req["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                                          "parameters": t["input_schema"], "strict": True}}
                        for t in params["tools"]]
    oc = params.get("output_config") or {}
    if oc.get("format", {}).get("type") == "json_schema":
        req["response_format"] = {"type": "json_schema",
                                  "json_schema": {"name": "output", "schema": oc["format"]["schema"], "strict": True}}
    if oc.get("effort"):
        req["reasoning_effort"] = EFFORT.get(oc["effort"], "medium")
    return req


def from_openai(resp: Any) -> BetaMessage:
    ch = resp.choices[0]
    msg = ch.message
    content: list[dict] = []
    stop = {"tool_calls": "tool_use", "stop": "end_turn", "length": "max_tokens",
            "content_filter": "refusal"}.get(ch.finish_reason, "end_turn")
    if getattr(msg, "refusal", None):
        content.append({"type": "text", "text": msg.refusal})
        stop = "refusal"
    if msg.content:
        content.append({"type": "text", "text": msg.content})
    for tc in msg.tool_calls or []:
        try:
            args = json.loads(tc.function.arguments or "{}")
        except json.JSONDecodeError:
            args = {"_invalid_json": tc.function.arguments}
        content.append({"type": "tool_use", "id": tc.id, "name": tc.function.name, "input": args})
    if any(b["type"] == "tool_use" for b in content):
        stop = "tool_use"
    u = resp.usage
    cached = getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
    return BetaMessage.model_validate({
        "id": resp.id, "type": "message", "role": "assistant", "model": resp.model, "content": content,
        "stop_reason": stop, "stop_sequence": None,
        "usage": {"input_tokens": (u.prompt_tokens or 0) - cached, "output_tokens": u.completion_tokens or 0,
                  "cache_read_input_tokens": cached, "cache_creation_input_tokens": 0}})
