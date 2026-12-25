"""Exercise the installed static docs export, including direct file:// usage."""

import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser


class DocumentationTests(unittest.TestCase):
    def build_demo_site(self):
        directory = tempfile.TemporaryDirectory(prefix="hug docs ")
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        examples = Path(__file__).resolve().parents[1] / "examples"
        shutil.copy(examples / "shipping/file.py", root)
        (root / "pyproject.toml").write_text(
            '[tool.hug.docs]\ntitle = "Parcel & Post"\n', encoding="utf-8"
        )
        (root / "README.md").write_text(
            "# Parcel & Post\n\nEstimate delivery costs for your customers.\n",
            encoding="utf-8",
        )
        (root / "docs").mkdir()
        (root / "docs/1.-shipping.md").write_text(
            "# Shipping guide\n\n"
            "Use the full weight of the packed parcel, including the box.\n\n"
            "## Get a quote\n\n"
            "Run the calculator with the packed weight and destination.\n\n"
            "```sh\nhug run calculate_shipping 10 --international\n```\n\n"
            "See [the calculator](../reference/file/calculate_shipping/) for details.\n",
            encoding="utf-8",
        )
        binary = shutil.which("hug")
        self.assertIsNotNone(binary, "Install Hug and activate its environment")
        subprocess.run(
            [binary, "docs", ".", "--build", "site"], cwd=root, check=True, timeout=15
        )
        return (root / "site/index.html").as_uri()

    def test_offline_reading_and_search(self):
        self.home = self.build_demo_site()
        with sync_playwright() as playwright:
            browser = launch_browser(playwright)
            try:
                for scripts, width in ((True, 1160), (True, 320), (False, 320)):
                    with self.subTest(scripts=scripts, width=width):
                        page = browser.new_page(
                            viewport={"width": width, "height": 820},
                            java_script_enabled=scripts,
                            offline=True,
                        )
                        errors = []
                        page.on(
                            "pageerror",
                            lambda exc, errors=errors: errors.append(str(exc)),
                        )
                        page.on(
                            "requestfailed",
                            lambda req, errors=errors: errors.append(req.url),
                        )
                        try:
                            self.read_site(page, scripts, width)
                            self.assertEqual(errors, [])
                        finally:
                            page.close()
            finally:
                browser.close()

    def build_project_site(self):
        site = Path(self.enterContext(tempfile.TemporaryDirectory())) / "site"
        subprocess.run(
            ["hug", "docs", ".", "--build", site],
            cwd=Path(__file__).resolve().parents[1],
            check=True,
            timeout=20,
        )
        return (site / "index.html").as_uri()

    def test_keyboard_search_prefers_names_over_mentions(self):
        # The real guide mentions both versions of calculate_shipping, as do
        # unrelated pages that sort earlier than the two references.
        home = self.build_project_site()
        with sync_playwright() as playwright:
            browser = launch_browser(playwright)
            try:
                page = browser.new_page(offline=True)
                page.goto(home)
                query = page.get_by_role("searchbox", name="Search docs")
                results = page.locator("#hug-matches a")
                page.keyboard.press("/")
                query.fill("install")
                expect(results.first).to_contain_text("Installation")
                page.keyboard.press("Enter")
                page.wait_for_url("**/docs/installation/index.html")
                query.fill("CALCULATE_SHIPPING")
                expect(results.first).to_contain_text("examples.shipping.file")
                expect(results.nth(1)).to_contain_text("examples.express.file")
                page.keyboard.press("ArrowDown")
                page.keyboard.press("ArrowDown")
                expect(results.nth(1)).to_be_focused()
                page.keyboard.press("Enter")
                page.wait_for_url("**/express/file/calculate_shipping/index.html")
                expect(page.get_by_role("main")).to_contain_text("--speed")
                query.fill("examples.shipping.file.calculate_shipping")
                page.keyboard.press("Enter")
                page.wait_for_url("**/shipping/file/calculate_shipping/index.html")
                expect(page.get_by_role("main")).not_to_contain_text("--speed")
                query.fill("examples/express/file.py:calculate_shipping")
                page.keyboard.press("Enter")
                page.wait_for_url("**/express/file/calculate_shipping/index.html")
            finally:
                browser.close()

    def test_first_steps_from_home_with_a_long_menu(self):
        home = self.build_project_site()
        source = Path(__file__).resolve().parents[1] / "examples/shipping/file.py"
        with sync_playwright() as playwright, launch_browser(playwright) as browser:
            for scripts in (False, True):
                with self.subTest(scripts=scripts):
                    page = browser.new_page(
                        offline=True,
                        java_script_enabled=scripts,
                        viewport={"width": 320, "height": 640},
                    )
                    page.goto(home)
                    expect(page.locator("main h1").first).to_be_in_viewport()
                    if scripts:
                        page.locator("summary").press("Enter")
                    start = page.get_by_role("link", name="First steps", exact=True)
                    expect(start).to_be_in_viewport(ratio=1)
                    start.press("Enter")
                    page.wait_for_url("**/docs/1.-first-steps/index.html")
                    expect(
                        page.get_by_role("heading", name="Start with a function")
                    ).to_be_in_viewport(ratio=1)

                    # Skip the long menu again and reach the first source
                    # listing by keyboard. Preserve indentation when copied.
                    page.keyboard.press("Tab")
                    expect(
                        page.get_by_role("link", name="Skip to content")
                    ).to_be_focused()
                    page.keyboard.press("Enter")
                    expect(page.get_by_role("main")).to_be_focused()
                    page.keyboard.press("Tab")
                    expect(
                        page.get_by_role("link", name="the Hug 3 wheel")
                    ).to_be_focused()
                    page.keyboard.press("Tab")
                    snippet = page.get_by_role("group", name="Code example").first
                    expect(snippet).to_be_focused()
                    self.assertEqual(
                        snippet.text_content(), source.read_text(encoding="utf-8")
                    )
                    self.assertLessEqual(
                        page.evaluate("document.documentElement.scrollWidth"), 320
                    )
                    self.check_horizontal_scroll(snippet)
                    if scripts:
                        page.set_viewport_size({"width": 1280, "height": 800})
                        expect(snippet).to_have_attribute("tabindex", "-1")
                        page.set_viewport_size({"width": 320, "height": 640})
                        expect(snippet).to_have_attribute("tabindex", "0")
                    page.close()

    def check_horizontal_scroll(self, region):
        region.press("ArrowRight")
        expect(region).to_be_focused()
        # Firefox can stall Playwright's property matcher on file://
        # documents with scripts off. Observe actual keyboard scrolling.
        deadline = time.monotonic() + 3
        while region.evaluate("node => node.scrollLeft") == 0:
            if time.monotonic() >= deadline:
                self.fail("ArrowRight did not scroll the focused region")
            time.sleep(0.02)

    def read_site(self, page, scripts, width):
        def check_layout(name):
            self.assertLessEqual(
                page.evaluate("document.documentElement.scrollWidth"), width
            )
            if directory := os.environ.get("HUG_SCREENSHOTS"):
                mode = "" if scripts else "-nojs"
                page.screenshot(
                    path=Path(directory) / f"docs-{width}-{name}{mode}.png",
                    full_page=True,
                )

        page.goto(self.home)
        expect(page.get_by_role("link", name="Parcel & Post")).to_be_visible()
        nav = page.get_by_role("navigation", name="Documentation")
        query = page.get_by_role("searchbox", name="Search docs")
        if scripts:
            page.keyboard.press("/")
            expect(query).to_be_focused()
            query.fill("shipping")
            results = page.locator("#hug-matches").get_by_role("link")
            expect(results).to_have_count(2)
            check_layout("search")
            page.keyboard.press("ArrowDown")
            expect(results.first).to_be_focused()
            page.keyboard.press("Escape")
            expect(query).to_be_focused()
            expect(results.first).to_be_hidden()
            query.fill("nonexistent")
            expect(page.get_by_role("status")).to_contain_text("No matches")
            query.fill("packed parcel")
            expect(results).to_have_count(1)
            page.keyboard.press("Enter")
        else:
            expect(query).not_to_be_visible()
            page.keyboard.press("Tab")
            expect(page.get_by_role("link", name="Skip to content")).to_be_focused()
            page.keyboard.press("Enter")
            expect(page.get_by_role("main")).to_be_focused()
            nav.get_by_role("link", name=re.compile("^shipping", re.IGNORECASE)).click()

        main = page.get_by_role("main")
        expect(main.get_by_role("heading", name="Shipping guide")).to_be_visible()
        check_layout("guide")
        main.get_by_role("link", name="the calculator").click()
        expect(main).to_contain_text("international")
        expect(main).to_contain_text("weight")
        check_layout("function")
        if width == 320:
            table = main.get_by_role("region", name="Parameters")
            self.check_horizontal_scroll(table)
        if scripts:
            # A nested page needs a different relative path back to its peers.
            query.fill("packed parcel")
            page.keyboard.press("Enter")
            expect(main.get_by_role("heading", name="Shipping guide")).to_be_visible()


if __name__ == "__main__":
    unittest.main()
