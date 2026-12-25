"""Keyboard and landmark regressions, plus optional offline axe-core scans.

For the extended checks install axe-core@4.10.3 outside the checkout and set
HUG_AXE_JS to the absolute path of its axe.min.js. The tests fetch no scripts.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

PROJECT = Path(__file__).resolve().parents[1]
EXAMPLES = PROJECT / "examples"
AXE = os.environ.get("HUG_AXE_JS")

# Reuse the installed-wheel harness, including its Windows process cleanup.
with patch.object(sys, "path", [str(PROJECT / "tests"), *sys.path]):
    from test_runtime import HUG, server


class AccessibilityTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        playwright = self.enterContext(sync_playwright())
        self.browser = launch_browser(playwright)
        self.addCleanup(self.browser.close)
        self.page = self.browser.new_page(viewport={"width": 320, "height": 820})

    def open_server(self, target, *, dev=True):
        host = self.enterContext(server(self.root, target, dev=dev))
        self.page.goto(f"http://{host}/")

    def scan(self, state):
        if not AXE:
            return
        page = self.page
        if not page.evaluate("typeof window.axe === 'object'"):
            page.evaluate(Path(AXE).read_text(encoding="utf-8"))
        self.assertEqual(page.evaluate("axe.version"), "4.10.3")
        issues = page.evaluate("""async () => {
            const report = await axe.run(document);
            return report.violations.map(rule => ({
                rule: rule.id, selectors: rule.nodes.map(node => node.target)
            }));
        }""")
        self.assertEqual(issues, [], state)

    def test_board_landmarks_after_first_post(self):
        shutil.copy(EXAMPLES / "board/board.py", self.root)
        self.open_server("board.py")
        page = self.page
        self.scan("empty board")
        page.get_by_role("button", name="Create Post").click()
        expect(page.get_by_role("region", name="Check your submission")).to_be_focused()
        self.scan("board validation")
        page.get_by_label("Email").fill("ada@example.org")
        page.get_by_label("Text").fill("First message")
        page.get_by_role("button", name="Create Post").click()
        expect(page.get_by_role("table")).to_contain_text("First message")
        expect(page.get_by_label("Text")).to_be_focused()
        expect(
            page.get_by_role("region", name="Recent Posts", exact=True)
        ).to_have_count(1)
        self.scan("populated board")

    @unittest.skipUnless(importlib.util.find_spec("jinja2"), "install hug[templates]")
    def test_blog_skip_link(self):
        shutil.copytree(EXAMPLES / "blog", self.root / "blog")
        self.open_server("blog/blog.py")
        page = self.page
        for path in ("/", "/about"):
            if path != "/":
                page.get_by_role("link", name="About").click()
                page.wait_for_url("**/about")
            page.keyboard.press("Tab")
            expect(page.get_by_role("link", name="Skip to content")).to_be_focused()
            page.keyboard.press("Enter")
            expect(page.get_by_role("main")).to_be_focused()
            self.assertTrue(
                page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            )
            self.scan(f"blog {path}")

    @unittest.skipUnless(AXE, "set HUG_AXE_JS for offline axe-core scans")
    def test_shipping_and_exported_docs(self):
        shutil.copy(EXAMPLES / "shipping/file.py", self.root)
        self.open_server("calculate_shipping", dev=False)
        page = self.page
        self.scan("shipping")
        page.get_by_role("button").click()
        expect(page.get_by_role("region", name="Check your submission")).to_be_focused()
        self.scan("shipping validation")
        page.get_by_label("Weight").fill("10")
        page.get_by_role("button").click()
        expect(page.get_by_role("region", name="Result")).to_be_visible()
        self.scan("shipping result")

        site = self.root / "site"
        subprocess.run(
            [HUG, "docs", ".", "--build", site], cwd=PROJECT, check=True, timeout=20
        )
        page.context.set_offline(True)
        for path in (
            "index.html",
            "docs/1.-first-steps/index.html",
            "reference/examples/shipping/file/calculate_shipping/index.html",
        ):
            page.goto((site / path).as_uri())
            self.scan(path)
        page.keyboard.press("/")
        page.get_by_role("searchbox").fill("shipping")
        expect(page.locator("#hug-matches a").first).to_be_visible()
        self.scan("open search results")
