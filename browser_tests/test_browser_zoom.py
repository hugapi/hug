"""Opt-in, real Chromium tab zoom in a fresh temporary profile."""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

if __package__:
    from .test_shipping import shipping_server, ui_server
else:
    from test_shipping import shipping_server, ui_server

BOARD = Path(__file__).resolve().parents[1] / "examples/board/board.py"


@unittest.skipUnless(
    os.environ.get("HUG_BROWSER_ZOOM") == "1", "requires full Playwright Chromium"
)
class BrowserZoom(unittest.TestCase):
    def zoomed(self, url, *, scripts=True):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        extension = root / "zoom"
        extension.mkdir()
        manifest = {
            "name": "Test tab zoom",
            "version": "1.0",
            "manifest_version": 3,
            "background": {"service_worker": "zoom.js"},
        }
        (extension / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (extension / "zoom.js").write_text(
            "chrome.runtime.onInstalled.addListener(() => {});", encoding="utf-8"
        )
        playwright = self.enterContext(sync_playwright())
        context = playwright.chromium.launch_persistent_context(
            root / "profile",
            channel="chromium",
            executable_path=os.environ.get("HUG_ZOOM_CHROMIUM"),
            headless=True,
            no_viewport=True,
            java_script_enabled=scripts,
            args=[
                "--window-size=640,860",
                f"--disable-extensions-except={extension}",
                f"--load-extension={extension}",
            ],
        )
        self.addCleanup(context.close)
        worker = next(iter(context.service_workers), None) or context.wait_for_event(
            "serviceworker", timeout=5000
        )
        page = context.pages[0]
        page.goto(url)
        self.assertEqual(page.evaluate("innerWidth"), 640)
        before = page.evaluate("devicePixelRatio")
        factors = worker.evaluate("""async () => {
            const [tab] = await chrome.tabs.query({active: true});
            const before = await chrome.tabs.getZoom(tab.id);
            await chrome.tabs.setZoom(tab.id, 2);
            return [before, await chrome.tabs.getZoom(tab.id)];
        }""")
        self.assertEqual(factors, [1, 2])
        page.wait_for_function("innerWidth === 320", timeout=5000)
        self.assertAlmostEqual(page.evaluate("devicePixelRatio"), before * 2)
        self.check_layout(page)
        return page

    def check_layout(self, page):
        self.assertEqual(page.evaluate("[innerWidth, visualViewport.scale]"), [320, 1])
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)

    def tab_to(self, page, field):
        page.keyboard.press("Tab")
        expect(field).to_be_focused()
        expect(field).to_be_in_viewport()

    def shipping(self, scripts):
        page = self.zoomed(self.enterContext(shipping_server()), scripts=scripts)
        weight = page.get_by_label("Weight")
        self.tab_to(page, weight)
        page.keyboard.press("Enter")
        summary = page.get_by_role("region", name="Check your submission")
        expect(summary).to_be_focused()
        expect(summary).to_be_in_viewport()
        expect(weight).to_have_accessible_description("Weight is required.")
        self.check_layout(page)
        self.tab_to(page, summary.get_by_role("link"))
        page.keyboard.press("Enter")
        expect(weight).to_be_focused()
        expect(weight).to_be_in_viewport()
        page.keyboard.type("10")
        page.keyboard.press("Enter")
        result = page.get_by_role("region", name="Result", exact=True)
        expect(result.get_by_text("12.5", exact=True)).to_be_in_viewport()
        expect(summary).to_have_count(0)
        expect(weight).not_to_have_attribute("aria-invalid", "true")
        self.check_layout(page)

    def test_shipping_correction(self):
        self.shipping(True)

    def test_shipping_correction_without_scripts(self):
        self.shipping(False)

    def test_board_keyboard_save_and_linked_refresh(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copy(BOARD, root)
        page = self.zoomed(
            self.enterContext(ui_server(root, "--web", target="board.py"))
        )
        email = page.get_by_label("Email")
        text = page.get_by_label("Text")
        self.tab_to(page, email)
        page.keyboard.type("reader@example.org")
        self.tab_to(page, text)
        page.keyboard.type("Bring library books")
        action = page.get_by_role("button", name="Create Post")
        self.tab_to(page, action)
        writes = []
        page.on(
            "request",
            lambda req: writes.append(req.method) if req.method == "POST" else None,
        )
        page.keyboard.press("Enter")
        table = page.get_by_role("table")
        expect(table).to_contain_text("Bring library books")
        expect(table).not_to_contain_text("reader@example.org")
        expect(email).to_have_value("reader@example.org")
        expect(text).to_have_value("")
        expect(text).to_be_focused()
        expect(text).to_be_in_viewport()
        self.check_layout(page)
        page.keyboard.type("Keep this draft")
        self.tab_to(page, action)
        self.tab_to(page, page.get_by_role("region", name="Recent Posts rows"))
        refresh = page.get_by_role("link", name="Refresh")
        self.tab_to(page, refresh)
        with page.expect_response(
            lambda response: "x-hug-table" in response.request.headers,
            timeout=5000,
        ) as refreshed:
            page.keyboard.press("Enter")
        self.assertEqual(refreshed.value.status, 200)
        expect(page.locator(".announce")).to_have_text("Table refreshed.")
        expect(refresh).to_be_focused()
        expect(refresh).to_be_in_viewport()
        expect(text).to_have_value("Keep this draft")
        expect(table).to_contain_text("Bring library books")
        self.assertEqual(writes, ["POST"])
        self.check_layout(page)
