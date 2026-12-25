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

from hug._browser_fixture import browser_name, launch_browser

if __package__:
    from .test_shipping import ui_server
else:
    from test_shipping import ui_server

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

    def test_shipping_site_keyboard_and_field_errors(self):
        for source in ("file.py", "app.py"):
            shutil.copy(EXAMPLES / "shipping" / source, self.root)
        url = self.enterContext(ui_server(self.root, "--web", target="app.py"))
        self.page.goto(url)
        for enhanced in (True, False):
            with self.subTest(enhanced=enhanced):
                if enhanced:
                    page = self.page
                else:
                    page = self.browser.new_page(
                        java_script_enabled=False,
                        viewport={"width": 320, "height": 820},
                    )
                    self.addCleanup(page.close)
                    page.goto(url)
                self.exercise_shipping_site(page, enhanced)

    def exercise_shipping_site(self, page, enhanced):
        def check_state(state):
            if enhanced:
                self.assertLessEqual(
                    page.evaluate("document.documentElement.scrollWidth"), 320
                )
                self.scan(state)
            else:
                # Disable author CSS after each native navigation.
                page.evaluate(
                    "Array.from(document.styleSheets, sheet => sheet.disabled = true)"
                )

        def tab_to(control):
            page.keyboard.press("Tab")
            expect(control).to_be_focused()

        nav = page.get_by_role("navigation", name="Main")
        quote = nav.get_by_role("link", name="Quote")
        guide = nav.get_by_role("link", name="Packing guide")
        pickup = page.get_by_text("Weekday pickup closes at 4 pm.", exact=True)
        check_state("shipping site")
        expect(quote).to_have_attribute("aria-current", "page")
        tab_to(quote)
        tab_to(guide)
        page.keyboard.press("Enter")
        page.wait_for_url("**/packing")
        check_state("packing guide")
        expect(guide).to_have_attribute("aria-current", "page")
        expect(
            page.get_by_role("heading", name="Packing guide", level=1)
        ).to_be_visible()
        expect(pickup).to_be_visible()
        tab_to(quote)
        page.keyboard.press("Enter")
        page.wait_for_url("**/")
        check_state("return to quote")
        expect(pickup).to_be_visible()
        expect(
            page.get_by_role("heading", name="Shipping calculator", level=1)
        ).to_be_visible()
        expect(
            page.get_by_text("Enter the weight in kilograms, including the box.")
        ).to_be_visible()
        weight = page.get_by_label("Weight")
        international = page.get_by_role("checkbox", name="International")
        calculate = page.get_by_role("button", name="Calculate shipping")
        tab_to(quote)
        tab_to(guide)
        tab_to(weight)
        tab_to(international)
        page.keyboard.press("Space")
        tab_to(calculate)
        page.keyboard.press("Enter")

        summary = page.get_by_role("region", name="Check your submission")
        expect(summary).to_be_focused()
        expect(international).to_be_checked()
        expect(weight).to_have_attribute("aria-invalid", "true")
        link = summary.get_by_role("link")
        expect(link).to_have_attribute("href", "#" + weight.get_attribute("id"))
        expect(link).to_have_text("Weight is required.")
        expect(weight).to_have_accessible_description(link.inner_text())
        check_state("quote error")
        if enhanced:
            page.emulate_media(forced_colors="active")
            page.evaluate("document.documentElement.style.fontSize = '200%'")
            self.assertLessEqual(
                page.evaluate("document.documentElement.scrollWidth"), 320
            )
        tab_to(link)
        expect(link).to_be_in_viewport()
        page.keyboard.press("Enter")
        expect(weight).to_be_focused()
        if enhanced:
            page.emulate_media(forced_colors="none")
            page.evaluate("document.documentElement.style.removeProperty('font-size')")
        if not enhanced and browser_name() == "webkit":
            # Native fragment selection workaround in test_shipping.py.
            page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type("10")
        page.keyboard.press("Enter")
        expect(page.locator("[data-success] pre")).to_have_text("45.0")
        expect(summary).to_have_count(0)
        expect(weight).not_to_have_attribute("aria-invalid", "true")
        expect(weight).to_have_accessible_description("")
        expect(international).to_be_checked()
        if enhanced:
            expect(page.locator("[data-success]")).not_to_have_attribute(
                "role", "status"
            )
            expect(page.locator(".announce")).to_have_text(
                "Result ready for Calculate shipping."
            )
        else:
            expect(page.locator("[data-success]")).to_have_attribute("role", "status")
            expect(page.locator(".announce")).to_be_empty()
        check_state("quote result")
        if enhanced:
            weight.fill("")
            weight.press("Enter")
            expect(summary).to_be_focused()
            expect(page.locator("[data-success]")).to_have_count(0)
            expect(page.locator(".announce")).to_be_empty()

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
