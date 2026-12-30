"""Capture the exported, offline interaction, without a model or Python application server."""

import functools
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def capture(root, folder):
    folder.mkdir(exist_ok=True, parents=True)
    handler = functools.partial(SimpleHTTPRequestHandler, directory=root)
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), handler) as server,
        sync_playwright() as pw,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch()
        page = browser.new_page(
            viewport={"width": 1440, "height": 1080},
            device_scale_factor=1.4,
            reduced_motion="reduce",
        )
        page.goto(f"http://127.0.0.1:{server.server_port}/change/?kg=4&view=cli")
        page.evaluate("document.fonts.ready")
        loc = page.locator

        def take(name):
            loc(".desk").screenshot(path=folder / (name + ".png"))

        loc("#guess").select_option("same")
        loc("#inspect").click()
        expect(loc("#feedback")).to_contain_text("5.0")
        take("review")
        loc("#approve").click()
        for mode in ("cli", "http", "mcp", "desktop", "web", "tui", "phone"):
            loc(f"[data-view={mode}]").click()
            expect(loc("#amount")).to_have_text(
                "500 ¢" if mode == "phone" else "$15.00"
            )
            take(mode)
        loc("[data-view=cli]").click()
        loc("#undo").click()
        loc("#decline").click()
        take("decline")
        loc("#request").select_option("buy")
        take("buy")
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    capture(*map(Path, sys.argv[1:]))
