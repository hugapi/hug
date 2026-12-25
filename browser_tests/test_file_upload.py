"""One explicit native submission, with private correction and reselection."""

import re
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

if __package__:
    from .test_shipping import ui_server
else:
    from test_shipping import ui_server


APP = """
from typing import Annotated
import hug

def measure(
    picture: Annotated[bytes, hug.File(max_bytes=24_000, accept="image/png")],
    copies: int = 1,
    invert: bool = False,
):
    if copies < 1:
        raise hug.InputError("copies", "Choose one or more.")
    assert type(picture) is bytes
    return f"{len(picture)}:{copies}:{invert}"
"""
PRIVATE = b"private-pixels\x00\xff\r\n"


def picture(size):
    return {
        "name": "private-filename.png",
        "mimeType": "image/png",
        "buffer": PRIVATE.ljust(size, b"."),
    }


class FileUpload(unittest.TestCase):
    def open_form(self, *, scripts):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "file.py").write_text(APP, encoding="utf-8")
        url = self.enterContext(ui_server(root, target="measure"))
        browser = launch_browser(self.enterContext(sync_playwright()))
        self.addCleanup(browser.close)
        self.page = browser.new_page(
            java_script_enabled=scripts, viewport={"width": 320, "height": 640}
        )
        self.page.set_default_timeout(5000)
        self.page.goto(url)
        self.picker = self.page.locator('input[type="file"]')
        self.requests = []
        self.page.on("request", lambda request: self.requests.append(request.method))

    def submit(self, status):
        with self.page.expect_response(lambda r: r.request.method == "POST") as sent:
            self.page.get_by_role("button", name="Measure").press("Enter")
        self.assertEqual(sent.value.status, status)
        self.assertIn(
            "multipart/form-data; boundary=", sent.value.request.headers["content-type"]
        )
        self.assertEqual(self.requests.count("POST"), 1)
        self.requests.clear()
        expect(self.picker).to_have_value("")
        self.assertNotIn("private-filename", self.page.content())
        self.assertNotIn("private-pixels", self.page.content())
        if status == 400:
            summary = self.page.locator("#hug-errors")
            expect(summary).to_be_focused()
            expect(summary).to_contain_text("Select the file again")
            expect(self.page.locator("#hug-result")).to_have_count(0)

    def test_keyboard_select_repair_and_reselect_at_limit(self):
        self.open_form(scripts=False)
        page = self.page
        expect(self.picker).to_have_accessible_name("Picture")
        expect(self.picker).to_have_attribute("accept", "image/png")
        expect(self.picker).to_have_accessible_description(
            re.compile(
                r"Up to 24000 bytes.*image/png.*entire file.*metadata.*ignores the filename"
            )
        )
        # Arm the native chooser listener before navigating to the control.
        # Interception and the key event otherwise race on busy CI workers.
        with page.expect_file_chooser() as chooser:
            page.keyboard.press("Tab")
            expect(self.picker).to_be_focused()
            page.keyboard.press("Enter")
        chooser.value.set_files(picture(24000))
        copies = page.get_by_label("Copies")
        invert = page.get_by_role("checkbox", name="Invert")
        copies.fill("0")
        invert.press("Space")
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
        self.assertEqual(self.requests, [])
        self.submit(400)
        expect(copies).to_have_value("0")
        expect(invert).to_be_checked()
        page.get_by_role("link", name=re.compile("Copies")).press("Enter")
        expect(copies).to_be_focused()
        copies.fill("2")
        self.picker.set_input_files(picture(24000))
        self.assertEqual(self.requests, [])
        self.submit(200)
        expect(page.locator("#hug-result")).to_have_text("24000:2:True")

    def test_missing_and_oversized_file_recovery(self):
        self.open_form(scripts=True)
        self.submit(400)
        expect(self.picker).to_have_attribute("aria-invalid", "true")
        expect(self.picker).to_have_accessible_description(re.compile("Choose a file"))
        self.picker.set_input_files(picture(24001))
        self.assertEqual(self.requests, [])
        self.submit(400)
        expect(self.picker).to_have_accessible_description(
            re.compile("Choose a file of at most 24000 bytes")
        )
        self.page.get_by_role("link", name=re.compile("Picture")).press("Enter")
        expect(self.picker).to_be_focused()
        self.picker.set_input_files(picture(42))
        self.submit(200)
        expect(self.page.locator("#hug-result")).to_have_text("42:1:False")
