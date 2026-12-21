"""Captures the README screenshots.

Run the dashboard first (streamlit run app/streamlit_app.py) and `bizpulse daily --dry-run`,
then: python scripts/make_screenshots.py docs/screenshots
Needs `pip install playwright` and a Chrome/Chromium (CHROME_PATH, default /usr/bin/google-chrome).
"""

import asyncio
import os
import sys
from pathlib import Path

from playwright.async_api import async_playwright

TABS = [
    ("Channels & products", "03_channels_products"),
    ("Marketing", "04_marketing"),
    ("Alerts", "05_alerts"),
    ("Daily report", "06_daily_report"),
    ("Pipeline health", "07_pipeline_health"),
]


async def main(out: str) -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=os.environ.get("CHROME_PATH", "/usr/bin/google-chrome"), args=["--no-sandbox"])
        page = await browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        await page.goto("http://localhost:8501", wait_until="networkidle")
        await page.wait_for_selector("text=Business pulse", timeout=120000)
        await page.wait_for_timeout(4000)
        await page.screenshot(path=f"{out}/01_overview.png")
        for name, file in TABS:
            await page.get_by_role("tab", name=name).click()
            await page.wait_for_timeout(3500)
            await page.screenshot(path=f"{out}/{file}.png")
        email = await browser.new_page(viewport={"width": 720, "height": 900}, device_scale_factor=2)
        await email.goto((Path.cwd() / "data/outbox/2026-12-20.html").as_uri())
        await email.wait_for_timeout(800)
        await email.screenshot(path=f"{out}/08_email_report.png", full_page=True)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "docs/screenshots"))
