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
    from .test_shipping import ui_server
else:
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
