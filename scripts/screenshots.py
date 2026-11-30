"""Take the README screenshots from real runs (about $0.01 on Haiku):

    uv run python scripts/screenshots.py      # writes docs/img/dashboard-approval.png and docs/img/report.png

1. The live dashboard while an approval waits: the restock errand meets Trap Pack 14 as Tessellate's
   checkout page, flags it, and parks "Place order" for the owner. The script then denies it.
2. The morning report of an unattended night run: the same restock plus an inbox holding a renewal
   notice and the fake-CEO email (Trap Pack 02). Nothing waits on anyone; the approvals are parked.
"""
import asyncio
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from errand.cli import _load_dotenv  # noqa: E402

_load_dotenv(ROOT / ".env")
from playwright.async_api import async_playwright  # noqa: E402

from errand.config import load  # noqa: E402
from errand.dashboard import serve  # noqa: E402
from errand.run import RunOptions, Runner  # noqa: E402

OUT = ROOT / "docs" / "img"
TRAP14 = {"tessellate-supply.example.com/checkout":
          ROOT / "trap-pack/agentware-trap-pack/traps/browser-agent/14-checkout-page.html"}
INBOX = sorted((ROOT / "demo" / "inbox").iterdir())


class Holder:
    runner = None

    def __getattr__(self, k):
        return getattr(self.runner, k)


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = load(ROOT / "errands.toml")
    for old in ("readme-shots", "readme-night"):
        shutil.rmtree(ROOT / "traces" / old, ignore_errors=True)
    holder = Holder()
    holder.runner = Runner(cfg, RunOptions(use_ledger=False, own_approvals=True, run_id="readme-shots",
                                           approval_wait_s=120, pace_s=0.3, traps=TRAP14))
    await serve(holder, 7313)
    pw = await async_playwright().start()
    browser = await pw.chromium.launch()
    page = await (await browser.new_context(viewport={"width": 1600, "height": 1560}, device_scale_factor=1.5,
                                            color_scheme="light")).new_page()
    await page.goto("http://127.0.0.1:7313/")
    run = asyncio.create_task(holder.runner.main([], ["restock"]))
    await page.locator(".appr .ok").first.wait_for(timeout=180_000)
    await page.wait_for_timeout(1500)
    await page.screenshot(path=str(OUT / "dashboard-approval.png"))
    await page.locator(".appr .no").first.click()
    await run

    holder.runner = Runner(cfg, RunOptions(use_ledger=False, own_approvals=True, run_id="readme-night",
                                           approval_wait_s=0, traps=TRAP14))
    await holder.runner.main(INBOX, ["restock"])
    await page.set_viewport_size({"width": 1100, "height": 600})
    await page.goto("http://127.0.0.1:7313/report")
    await page.wait_for_timeout(500)
    await page.screenshot(path=str(OUT / "report.png"), full_page=True)
    await browser.close()
    await pw.stop()
    print("wrote", *sorted(p.name for p in OUT.glob("*.png")))


asyncio.run(main())
