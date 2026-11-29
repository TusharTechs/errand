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

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse

PAGE = Path(__file__).with_name("dashboard.html")


def build_app(runner) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    token = secrets.token_urlsafe(16)

    def guard(req: Request) -> None:
        origin = req.headers.get("origin", "")
        if origin and not origin.startswith(("http://127.0.0.1", "http://localhost")):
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
                    except asyncio.TimeoutError:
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
        import html as _h

        f = runner.dir / "REPORT.md"
        body = _h.escape(f.read_text(encoding="utf-8")) if f.exists() else "The report is written when the run ends."
        return ("<!doctype html><meta charset='utf-8'><title>errand report</title><style>body{font:15px/1.5 system-ui;"
                "max-width:980px;margin:24px auto;padding:0 16px;background:#fff;color:#16191d}"
                "@media (prefers-color-scheme:dark){body{background:#0f1216;color:#e8ebef}}"
                f"pre{{white-space:pre-wrap}}</style><pre>{body}</pre>")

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
