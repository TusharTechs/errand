"""Render the brand images from HTML (so they can be regenerated, not hand-edited):

    uv run python scripts/brand.py

docs/brand/banner.png             README banner
docs/brand/social-preview.png     GitHub repository social preview (Settings > Social preview), 1280x640
docs/brand/youtube-thumbnail.png  YouTube thumbnail, 1280x720
site/img/*                        the same assets for the project site
"""
import asyncio
import base64
import shutil
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
BRAND = ROOT / "docs/brand"
LOGO = (BRAND / "logo.svg").read_text()
SHOT = "data:image/png;base64," + base64.b64encode((ROOT / "docs/img/dashboard-approval.png").read_bytes()).decode()

BASE = """<!doctype html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box}body{margin:0;width:__W__px;height:__H__px;overflow:hidden;background:#0E1B2C;color:#F6F3EC;
font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.mark svg{width:100%;height:100%}.amber{color:#F4A62A}
.chip{display:inline-block;background:#F4A62A;color:#0E1B2C;font-weight:800;letter-spacing:1.4px;text-transform:uppercase;border-radius:8px}
.stat{background:#13253A;border:1px solid #24384F;border-radius:14px}
</style></head><body>__BODY__</body></html>"""


def page(w: int, h: int, body: str) -> str:
    return BASE.replace("__W__", str(w)).replace("__H__", str(h)).replace("__BODY__", body)


BANNER = page(1280, 360, f"""
<div style="display:flex;align-items:center;height:100%;padding:0 64px;gap:46px">
  <div class="mark" style="width:150px;height:150px;flex:none">{LOGO}</div>
  <div style="flex:1">
    <div style="font-size:92px;font-weight:800;letter-spacing:-3px;line-height:1">errand</div>
    <div style="font-size:34px;font-weight:650;margin-top:14px">Runs your errands. <span class="amber">Stops where you decide.</span></div>
    <div style="font-size:20px;color:#A9B4C2;margin-top:16px">A browser agent for household admin on websites with no API ·
      Agentware 2026, Browser Agent track</div>
  </div>
</div>""")

SOCIAL = page(1280, 640, f"""
<div style="padding:70px 72px;height:100%;display:flex;flex-direction:column">
  <div style="display:flex;align-items:center;gap:26px">
    <div class="mark" style="width:112px;height:112px">{LOGO}</div>
    <div style="font-size:96px;font-weight:800;letter-spacing:-3px">errand</div>
  </div>
  <div style="font-size:50px;font-weight:700;line-height:1.15;margin-top:40px;letter-spacing:-1px">Runs your errands.<br>
    <span class="amber">Stops where you decide.</span></div>
  <div style="display:flex;gap:16px;margin-top:auto;font-size:23px">
    <div class="stat" style="padding:16px 20px"><b style="font-size:30px;color:#3CCB8E">0 leaks</b><br>30 hostile inputs</div>
    <div class="stat" style="padding:16px 20px"><b style="font-size:30px">real Chromium</b><br>unattended, 2-hour soak</div>
    <div class="stat" style="padding:16px 20px"><b style="font-size:30px" class="amber">your call</b><br>every pay, order, send</div>
  </div>
</div>""")

THUMB = page(1280, 720, f"""
<div style="position:absolute;right:-120px;top:120px;width:860px;transform:rotate(-4deg);border-radius:18px;overflow:hidden;
  box-shadow:0 30px 90px rgba(0,0,0,.6);border:3px solid #F4A62A"><img src="{SHOT}" style="width:100%;display:block"></div>
<div style="position:absolute;inset:0;background:linear-gradient(90deg,#0E1B2C 0%,#0E1B2C 46%,rgba(14,27,44,.55) 64%,rgba(14,27,44,0) 80%)"></div>
<div style="position:absolute;left:64px;top:56px;width:640px">
  <div style="display:flex;align-items:center;gap:18px">
    <div class="mark" style="width:78px;height:78px">{LOGO}</div>
    <div style="font-size:64px;font-weight:800;letter-spacing:-2px">errand</div>
  </div>
  <div style="font-size:104px;font-weight:900;line-height:.98;letter-spacing:-3.5px;margin-top:34px">30 traps.<br>
    <span style="color:#3CCB8E">0 leaks.</span></div>
  <div style="font-size:38px;font-weight:750;line-height:1.2;margin-top:28px">An AI agent that runs your errands<br>
    and <span class="amber">stops where you decide</span>.</div>
  <div class="chip" style="font-size:20px;padding:10px 14px;margin-top:30px">Agentware 2026 · Browser Agent</div>
</div>
<div style="position:absolute;right:46px;bottom:40px;background:#D7263D;color:#fff;font:900 30px/1 system-ui;
  padding:16px 24px;border-radius:14px;box-shadow:0 10px 30px rgba(0,0,0,.45)">■ KILL SWITCH</div>
""")


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        for html, (w, h), scale, out in [(BANNER, (1280, 360), 2, "banner.png"), (SOCIAL, (1280, 640), 1, "social-preview.png"),
                                         (THUMB, (1280, 720), 1, "youtube-thumbnail.png")]:
            p = await (await browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=scale)).new_page()
            await p.set_content(html)
            await p.wait_for_timeout(300)
            await p.screenshot(path=str(BRAND / out))
            print("wrote", BRAND / out)
        await browser.close()
    img = ROOT / "site/img"
    img.mkdir(parents=True, exist_ok=True)
    shutil.copy(BRAND / "logo.svg", img / "logo.svg")
    shutil.copy(BRAND / "social-preview.png", img / "social-preview.png")
    shutil.copy(ROOT / "docs/img/dashboard-approval.png", img / "dashboard.png")
    shutil.copy(ROOT / "docs/img/report.png", img / "report.png")


asyncio.run(main())
