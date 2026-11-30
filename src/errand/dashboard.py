"""Live monitoring: what the agent sees, decides and does, as it happens.

Served on 127.0.0.1 only, from inside the agent's process, by FastAPI with
Server-Sent Events. Shows the live browser screen, every decision and tool
call with its policy verdict, blocked network requests, cost so far, the
approval queue, and a kill button. POSTs need the per-run token embedded in
the page and a same-origin request, so another site open in your browser
cannot press the buttons.
"""

from __future__ import annotations

import asyncio
import json
import secrets
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse

PAGE = Path(__file__).with_name("dashboard.html")
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
LOGO_SVG = ('<svg viewBox="0 0 64 64" aria-hidden="true"><rect width="64" height="64" rx="16" fill="#0E1B2C" '
            'stroke="#2A3B52" stroke-width="2"/><path d="M14 46 H24 a8 8 0 0 0 8 -8 V30 a8 8 0 0 1 8 -8 H43" '
            'fill="none" stroke="#F6F3EC" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>'
            '<circle cx="14" cy="46" r="5" fill="#F6F3EC"/><circle cx="50" cy="22" r="8.5" fill="#F4A62A"/>'
            '<circle cx="50" cy="22" r="3.2" fill="#0E1B2C"/></svg>')
FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' "
           "height='64' rx='16' fill='%230E1B2C'/%3E%3Cpath d='M14 46 H24 a8 8 0 0 0 8 -8 V30 a8 8 0 0 1 8 -8 H43' "
           "fill='none' stroke='%23F6F3EC' stroke-width='5.5' stroke-linecap='round'/%3E%3Ccircle cx='14' cy='46' "
           "r='5' fill='%23F6F3EC'/%3E%3Ccircle cx='50' cy='22' r='8.5' fill='%23F4A62A'/%3E%3C/svg%3E")


def _is_local(hostport: str) -> bool:
    """True only for exactly localhost / 127.0.0.1 / ::1 (any port); not 127.0.0.1.evil.com."""
    return (urlsplit("//" + hostport).hostname or "") in LOCAL_HOSTS


def build_app(runner) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    token = secrets.token_urlsafe(16)

    @app.middleware("http")
    async def local_only(req: Request, call_next):
        # DNS rebinding: a hostile page can point its own name at 127.0.0.1, but cannot fake Host.
        if not _is_local(req.headers.get("host", "")):
            from fastapi.responses import PlainTextResponse

            return PlainTextResponse("errand dashboard answers only on localhost", status_code=403)
        return await call_next(req)

    def guard(req: Request) -> None:
        origin = req.headers.get("origin", "")
        if origin and not _is_local(urlsplit(origin).netloc):
            raise HTTPException(403, "cross-origin request refused")
        if req.headers.get("x-errand-token") != token:
            raise HTTPException(403, "missing or wrong token")

    @app.get("/", response_class=HTMLResponse)
    async def index():
        return PAGE.read_text(encoding="utf-8").replace("__TOKEN__", token).replace("__RUN__", runner.run_id)

    @app.get("/events")
    async def events(req: Request):
        q = runner.bus.subscribe()

        async def gen():
            try:
                while True:
                    if await req.is_disconnected():
                        break
                    try:
                        ev = await asyncio.wait_for(q.get(), timeout=15)
                        yield f"data: {json.dumps(ev, default=str)}\n\n"
                    except TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                runner.bus.unsubscribe(q)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"cache-control": "no-cache", "x-accel-buffering": "no"})

    @app.get("/screens/{name}")
    async def screen(name: str):
        p = (runner.dir / "screens" / name).resolve()
        if p.parent != (runner.dir / "screens").resolve() or not p.exists() or p.suffix != ".jpg":
            raise HTTPException(404)
        return FileResponse(p, media_type="image/jpeg", headers={"cache-control": "no-store"})

    @app.get("/report", response_class=HTMLResponse)
    async def report():
        from markdown_it import MarkdownIt

        f = runner.dir / "REPORT.md"
        text = f.read_text(encoding="utf-8") if f.exists() else "The report is written when the run ends."
        # the report quotes page-derived text: raw HTML stays escaped, unsafe link schemes are refused
        body = MarkdownIt("commonmark", {"html": False}).render(text)
        return ("<!doctype html><meta charset='utf-8'><title>errand · report</title>"
                f"<link rel='icon' href='{FAVICON}'><style>"
                ":root{--bg:#F6F3EC;--panel:#fff;--ink:#0E1B2C;--mute:#5B6675;--line:#E6E0D4;--chip:#F1ECE2;--amber:#F4A62A}"
                "@media (prefers-color-scheme:dark){:root{--bg:#0A121D;--panel:#101C2B;--ink:#ECE7DD;--mute:#93A0B0;"
                "--line:#1E2B3C;--chip:#172536}}"
                "body{font:15px/1.6 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;margin:0;background:var(--bg);color:var(--ink)}"
                ".top{background:#0E1B2C;color:#F6F3EC;padding:14px 28px;display:flex;align-items:center;gap:12px;"
                "font-weight:800;font-size:20px;letter-spacing:-.3px}.top svg{width:30px;height:30px}"
                ".top span{font:700 11px/1 system-ui;letter-spacing:1.2px;text-transform:uppercase;color:#0E1B2C;"
                "background:#F4A62A;padding:4px 7px;border-radius:6px}"
                "article{max-width:980px;margin:22px auto 40px;padding:24px 32px;background:var(--panel);"
                "border:1px solid var(--line);border-radius:16px}"
                "h1{font-size:24px;margin-top:0}h2{font-size:18px;margin-top:28px;border-bottom:1px solid var(--line);"
                "padding-bottom:5px}h2:first-of-type{color:#B86E00}h3{font-size:16px;margin-top:22px}"
                "code{background:var(--chip);padding:1px 6px;border-radius:6px;font-size:13px;word-break:break-word}"
                f"li{{margin:3px 0}}</style><div class='top'>{LOGO_SVG}errand <span>morning report</span></div>"
                f"<article>{body}</article>")

    @app.get("/state")
    async def state():
        return {"run_id": runner.run_id, "status": runner.status, "cost_usd": round(runner.llm.usage.usd, 4),
                "calls": runner.llm.usage.calls, "budget_usd": runner.llm.max_usd, "pending": runner.book.pending,
                "current": runner.current}

    @app.post("/kill")
    async def kill(req: Request):
        guard(req)
        runner.kill.pull("dashboard kill button")
        return {"ok": True}

    @app.post("/approve/{fp}")
    async def approve(fp: str, req: Request):
        guard(req)
        ok = runner.signal.decide(fp, "approve")
        runner.bus.emit("owner.decision", fingerprint=fp, decision="approve", via="dashboard", ok=ok)
        return {"ok": ok}

    @app.post("/deny/{fp}")
    async def deny(fp: str, req: Request):
        guard(req)
        runner.signal.decide(fp, "deny")
        runner.bus.emit("owner.decision", fingerprint=fp, decision="deny", via="dashboard")
        return {"ok": True}

    return app


async def serve(runner, port: int = 7311) -> uvicorn.Server:
    config = uvicorn.Config(build_app(runner), host="127.0.0.1", port=port, log_level="warning", lifespan="off")
    server = uvicorn.Server(config)
    asyncio.get_running_loop().create_task(server.serve())
    for _ in range(50):
        if server.started:
            break
        await asyncio.sleep(0.05)
    return server
