"""Run on the laptop that shows the form: `uv run python -m filler` (BOLO_API_URL, default http://localhost:8000)."""

import asyncio
import json
import logging
import os

import httpx
import websockets
from playwright.async_api import async_playwright

from .runner import Runner, sign_in

API = os.getenv("BOLO_API_URL", "http://localhost:8000")


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=False,
                                          args=["--start-maximized"])
        ctx = await browser.new_context(no_viewport=True)
        tok = (os.getenv("BOLO_SERVICE_TOKEN") or "").strip()
        headers = {"Authorization": f"Bearer {tok}"} if tok else {}
        async with httpx.AsyncClient(base_url=API, timeout=20, headers=headers) as api:
            runner = Runner(api, ctx.new_page)
            while True:
                try:
                    token = await sign_in(api)
                    ws_url = API.replace("http", "ws", 1) + "/ws" + (f"?token={token}" if token else "")
                    async with websockets.connect(ws_url, origin=API.replace(":8000", ":3000")) as ws:
                        logging.info("Filler connected to %s, waiting for a call on an imported form", API)
                        async for msg in ws:
                            try:
                                await runner.handle(json.loads(msg))
                            except Exception as exc:  # noqa: BLE001 - keep following calls
                                logging.warning("filler step failed: %s", exc)
                except (OSError, websockets.WebSocketException) as exc:
                    logging.warning("Bolo not reachable (%s); retrying in 3 s", exc)
                    await asyncio.sleep(3)


if __name__ == "__main__":
    asyncio.run(main())
