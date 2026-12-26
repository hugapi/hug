"""Use the private browser studio to browse without importing a package."""

import os
import sys
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_library_runtime import build, snapshot
from test_runtime import HUG, Project, server


class BrowserLibrary(Project):
    @classmethod
    def setUpClass(cls):
        tools = sync_playwright().start()
        cls.addClassCleanup(tools.stop)
        cls.browser = getattr(
            tools, os.getenv("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def open_library(self, root, target):
        url = self.enterContext(
            server(
                root, HUG, "design", "--web", "--no-open", target, python=sys.executable
            )
        )
        page = self.browser.new_page()
        self.addCleanup(page.close)
        errors = []
        self.addCleanup(self.assertEqual, errors, [])
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request",
            lambda r: (
                None
                if r.url.startswith(f"http://{url.netloc}/")
                else errors.append("external request")
            ),
        )
        page.set_default_timeout(5000)
        page.goto(url.geturl())
        self.assertNotIn(url.fragment, page.url)
        return page

    def test_nested_search(self):
        f = build(self.project)
        before = snapshot(f.source)
        page = self.open_library(f.source, "parcel_ledger.calculate_shipping")
        details = page.get_by_role("region", name="Function details")
        expect(details).to_contain_text("parcel_ledger.rates.parcel.quote")
        expect(details).to_contain_text("float")
        search = page.get_by_role("searchbox")
        for term, next_module in [
            ("rates", "rates"),
            ("letters", "letters"),
            ("sheets", None),
        ]:
            search.fill(term)
            search.press("Enter")
            if next_module:
                expect(page.locator("#trail strong")).to_have_text(next_module)
        expect(details).to_contain_text("parcel_ledger.rates.letters.quote")
        page.get_by_role("button", name="rates", exact=True).click()
        expect(page.locator("#trail strong")).to_have_text("rates")
        self.assertEqual(f.imports() + f.calls(), [])
        self.assertEqual(snapshot(f.source), before)

    def test_untrusted_docstring_and_stale_module(self):
        path = self.project / "legacy_tools.py"
        path.write_text(
            'def total(items):\n    """<img src="unexpected.png">"""\n    return sum(items)\n'
        )
        page = self.open_library(self.project, "legacy_tools")
        page.get_by_role("button", name="total", exact=True).click()
        expect(page.locator("#content")).to_contain_text("<img")
        self.assertFalse(page.locator("img").count())
        page.set_viewport_size({"width": 360, "height": 620})
        self.assertTrue(
            page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        path.unlink()
        page.get_by_role("button", name="Refresh").click()
        expect(page.locator("#content")).to_contain_text("Refresh to inspect")
        page.get_by_role("searchbox").fill("total")
        expect(page.locator("#results button")).to_have_count(0)


if __name__ == "__main__":
    unittest.main()
