"""Check exact DOM text with the installed worker and native form encoding."""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

if __package__:
    from .dev_server import DevServerTests
    from .test_shipping import ui_server
else:
    from dev_server import DevServerTests
    from test_shipping import ui_server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
# A 4 by 3 grayscale PNG. Only the third pixel of the middle row is black.
# The thumbnail has one leading blank row, indentation and a final blank row.
DOT = "iVBORw0KGgoAAAANSUhEUgAAAAQAAAADCAAAAACRn/EaAAAAF0lEQVR4nGP8z8DAwMTAwMjAxMDwnwEAEDMCBV3pwOoAAAAASUVORK5CYII="


class TextTools(unittest.TestCase):
    def open_tool(self, example, target):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copy(EXAMPLES / example / "file.py", root)
        shutil.copy(EXAMPLES / example / "file.hug.toml", root)
        url = self.enterContext(ui_server(root, target=target))
        browser = launch_browser(self.enterContext(sync_playwright()))
        self.addCleanup(browser.close)
        page = browser.new_page(
            java_script_enabled=False, viewport={"width": 320, "height": 568}
        )
        page.set_default_timeout(5000)
        page.goto(url)
        return page

    def test_image_with_blank_first_and_last_rows(self):
        prerequisites = subprocess.run(
            [
                os.environ.get("HUG_PYTHON", sys.executable),
                "-IB",
                "-c",
                "import PIL, packaging",
            ],
            capture_output=True,
            timeout=10,
            check=False,
        )
        if prerequisites.returncode:
            self.skipTest("Install Pillow and packaging in the worker environment.")
        page = self.open_tool("image_tool", "png_to_text")
        page.locator('[name="png"]').fill(DOT)
        page.get_by_role("button", name="Convert PNG to text").click()
        result = page.locator("#hug-result")
        expect(result).to_be_visible()
        # Playwright's to_have_text normalizes whitespace. It would miss lost rows.
        self.assertEqual(result.text_content(), "\n    @@\n")

    def test_csv_paste_retains_blank_rows_tabs_and_literal_markup(self):
        page = self.open_tool("csv_tool", "convert_csv")
        text = page.get_by_role("textbox", name="Text")
        expect(text).to_have_attribute("rows", "8")
        page.keyboard.press("Tab")
        expect(text).to_be_focused()
        long_cell = "é" * 180
        markup = "</pre><b>Oak & Pine</b></textarea>"
        cells = (
            '\n001\tOak, Inc.\t"line one\nline two"\n'
            f"002\t  {markup}  \t{long_cell}\n\n"
        )
        text.fill(cells)
        page.get_by_role("combobox", name="Source").select_option("tab")
        page.get_by_role("combobox", name="Target").select_option("comma")
        page.get_by_role("button", name="Convert CSV").press("Enter")

        result = page.locator("#hug-result")
        expect(result).to_be_visible()
        expected = (
            f'\n001,"Oak, Inc.","line one\nline two"\n002,  {markup}  ,{long_cell}\n'
        )
        # HTML parsing and textarea.value normalize CRLF to LF.
        self.assertEqual(result.text_content(), expected)
        self.assertEqual(text.input_value(), cells)
        expect(result.locator("*")).to_have_count(0)
        expect(result).to_have_css("white-space", "pre")
        self.assertTrue(result.evaluate("el => el.scrollWidth > el.clientWidth"))
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
        page.keyboard.press("Tab")
        expect(result).to_be_focused()
        page.keyboard.press("ArrowRight")
        deadline = time.monotonic() + 3
        while not result.evaluate("el => el.scrollLeft > 0"):
            if time.monotonic() > deadline:
                self.fail("ArrowRight did not scroll the wide result")
            time.sleep(0.05)
        page.keyboard.press("Tab")
        expect(text).to_be_focused()


class OversizedForms(DevServerTests):
    def test_native_recovery_keeps_the_page_query(self):
        self.exercise(scripts=False)

    def test_enhanced_recovery_keeps_the_local_draft(self):
        self.exercise(scripts=True)

    def exercise(self, scripts):
        self.start_dev("""
from pathlib import Path
import hug

def save(message: str):
    with Path("writes").open("a") as log:
        print(message, file=log)

@hug.page("/inbox")
def inbox(folder: str):
    return hug.column(hug.heading(folder), hug.form(save))
""")
        page = self.browser.new_page(
            java_script_enabled=scripts, viewport={"width": 320, "height": 640}
        )
        url = self.url + "inbox?folder=Work+notes"
        page.goto(url)
        field = page.get_by_label("Message")
        # This fits as plain text but not once the browser encodes the slashes.
        draft = "oversize-private-marker" + "/" * 24000
        field.fill(draft)
        with page.expect_response(lambda res: res.request.method == "POST") as rejected:
            field.press("Enter")
        self.assertEqual(rejected.value.status, 413)
        self.assertFalse((self.root / "writes").exists())

        if scripts:
            expect(
                page.get_by_role("status").filter(has_text="Form too large")
            ).to_be_focused()
            self.assertEqual(field.input_value(), draft)
            page.keyboard.press("Shift+Tab")
            expect(field).to_be_focused()
        else:
            expect(page.get_by_role("heading", name="Form too large")).to_be_visible()
            self.assertNotIn("oversize-private-marker", page.content())
            page.keyboard.press("Tab")
            expect(page.get_by_role("link", name="Open a fresh form")).to_be_focused()
            with page.expect_response(lambda res: res.request.method == "GET") as fresh:
                page.keyboard.press("Enter")
            self.assertEqual(fresh.value.url, url)
            expect(field).to_have_value("")

        expect(page.get_by_role("heading", name="Work notes")).to_be_visible()
        field.fill("short")
        field.press("Enter")
        expect(page.locator("[data-success]")).to_have_text("Saved.")
        self.assertEqual((self.root / "writes").read_text().splitlines(), ["short"])
