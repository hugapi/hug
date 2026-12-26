"""Get a fresh review after failure using only Tab and Enter without scripting."""

import math
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

if __package__:
    from .test_library_browser import library_browser
else:
    from test_library_browser import library_browser


class LibraryKeyboard(unittest.TestCase):
    @unittest.skipUnless(
        getattr(math, "__file__", None), "No file-backed math extension"
    )
    def test_missing_compiled_function(self):
        self.recover("math.missing_example", "inspect", "Inspection unavailable")

    def test_failed_open_requires_another_deliberate_approval(self):
        with tempfile.TemporaryDirectory() as project:
            Path(project, "estimates.py").write_text("""
from pathlib import Path
imports = Path(__file__).with_name("imports")
with imports.open("a") as stream:
    stream.write("x")
if imports.read_text() == "x":
    raise RuntimeError("private-canary")

def quote(weight: int):
    Path(__file__).with_name("called").touch()
    return weight * 1.25
""")
            self.recover("estimates.quote", "open", "Form unavailable", project)

    def recover(self, target, action, heading, project=None):
        with (
            library_browser(target, project=project) as url,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
            browser.new_context(java_script_enabled=False) as context,
        ):
            posts = []

            def record(response):
                if response.request.method == "POST":
                    posts.append((response.url, response.status, response.headers))

            context.on("response", record)
            page = context.new_page()
            page.goto(url)
            initial = page.locator('input[name="review"]').input_value()
            failed = self.approve(page)
            self.assertEqual(
                [(u, status) for u, status, _ in posts], [(url + action, 422)]
            )
            expect(failed).to_have_title(heading)
            expect(failed.get_by_role("heading", name=heading)).to_be_visible()
            self.assertIn("no-store", posts[0][2]["cache-control"])
            self.assertIn("default-src 'none'", posts[0][2]["content-security-policy"])
            for value in (initial, target, "private-canary"):
                self.assertNotIn(value, failed.content())
            failed.keyboard.press("Tab")
            expect(
                failed.get_by_role("link", name="Return to the library")
            ).to_be_focused()
            failed.keyboard.press("Enter")
            expect(failed).to_have_url(url)
            self.assertNotEqual(
                initial, failed.locator('input[name="review"]').input_value()
            )
            self.assertEqual(len(posts), 1)
            if project:
                imports = Path(project, "imports")
                self.assertEqual(imports.read_text(), "x")
                ready = self.approve(failed)
                expect(ready.get_by_role("heading", name="Form ready")).to_be_visible()
                self.assertEqual(imports.read_text(), "xx")
                self.assertFalse(Path(project, "called").exists())

    @staticmethod
    def approve(page):
        for _ in range(4):
            page.keyboard.press("Tab")
        expect(page.get_by_role("button", name="Trust and")).to_be_focused()
        with page.context.expect_page() as popup:
            page.keyboard.press("Enter")
        popup.value.wait_for_load_state()
        return popup.value
