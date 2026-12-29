"""Edit synthetic samples from the keyboard without a submission destination."""

import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

if __package__:
    from .test_shipping import ui_server
else:
    from test_shipping import ui_server


APP = '''from pathlib import Path
from typing import Annotated, Literal

import hug

Path("imported").touch()

def _default():
    Path("evaluated").touch()
    return "default@example.net"

def calculate_shipping(
    tags: list[str],
    method: Literal["standard", "express"] = "express",
    notify: bool = True,
    email: Annotated[str, hug.Email()] = _default(),
    note: Annotated[str, hug.TextArea(rows=3)] = "sensitive default",
    *, _secret: str = "private text"
):
    """Edit a fictional order."""
    Path("data.txt").write_text(note)
'''

SETTINGS = """[calculate_shipping]
order = ["email", "note", "tags", "method", "notify"]
button = "Send order"

[calculate_shipping.fields.note]
label = "Delivery instructions"
hint = 'Text only <img src="/lost">'
"""


class InertPreview(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.settings = self.root / "file.hug.toml"
        self.settings.write_text(SETTINGS, encoding="utf-8")
        (self.root / "file.py").write_text(APP, encoding="utf-8")
        (self.root / "data.txt").write_text("original", encoding="utf-8")
        self.url = self.enterContext(ui_server(self.root, "--preview"))
        self.browser = launch_browser(self.enterContext(sync_playwright()))
        self.addCleanup(self.browser.close)

    def check_files(self, settings):
        self.assertEqual(
            {p.name: p.read_text(encoding="utf-8") for p in self.root.iterdir()},
            {"file.py": APP, "file.hug.toml": settings, "data.txt": "original"},
        )

    def open_page(self, scripts):
        page = self.browser.new_page(
            java_script_enabled=scripts,
            viewport={"width": 320, "height": 600},
            service_workers="block",
        )
        self.addCleanup(page.close)
        page.set_default_timeout(5000)
        requests = []

        def local_only(route):
            request = route.request
            requests.append((request.method, request.url, request.post_data))
            if request.method == "GET" and request.url == self.url:
                route.continue_()
            else:
                route.abort()

        page.context.route("**/*", local_only)
        response = page.goto(self.url)
        self.assertEqual(response.status, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        policy = response.headers["content-security-policy"]
        self.assertIn("default-src 'none'", policy)
        self.assertIn("form-action 'none'", policy)
        expect(page.get_by_text("Preview only.", exact=True)).to_be_visible()
        expect(
            page.locator("form, [formaction], [type=hidden], script, img")
        ).to_have_count(0)
        for hidden in (
            "private text",
            "_secret",
            "sensitive default",
            "default@example.net",
        ):
            self.assertNotIn(hidden, page.content())
        return page, requests

    def test_keyboard_edits_only_change_the_local_controls(self):
        for scripts in (True, False):
            with self.subTest(scripts=scripts):
                self.edit_samples(scripts)

    def edit_samples(self, scripts):
        page, requests = self.open_page(scripts)

        def tab(role, name):
            control = page.get_by_role(role, name=name)
            page.keyboard.press("Tab")
            expect(control).to_be_focused()
            return control

        email = tab("textbox", "Email")
        expect(email).to_have_value("sample@example.org")
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type("draft@example.org")
        page.keyboard.press("Enter")
        expect(email).to_have_value("draft@example.org")

        note = tab("textbox", "Delivery instructions")
        expect(note).to_have_accessible_description('Text only <img src="/lost">')
        expect(note).to_have_attribute("rows", "3")
        expect(note).to_have_value("Example")
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type("Private")
        page.keyboard.press("Enter")
        page.keyboard.type("draft")
        expect(note).to_have_value("Private\ndraft")

        tag = tab("textbox", "Tags 1")
        expect(tag).to_have_value("Example")
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type("fragile")
        page.keyboard.press("Enter")
        expect(tag).to_have_value("fragile")
        expect(page.get_by_role("button", name="Remove Tags 1")).to_be_disabled()
        expect(page.get_by_role("button", name="Add Tags")).to_be_disabled()

        method = tab("combobox", "Method")
        expect(method).to_have_value("express")
        page.keyboard.press("s")
        expect(method).to_have_value("standard")
        notify = tab("checkbox", "Notify")
        expect(notify).not_to_be_checked()
        page.keyboard.press("Space")
        expect(notify).to_be_checked()
        expect(page.get_by_role("button", name="Send order")).to_be_disabled()
        expect(page.get_by_text("Example result", exact=True)).to_be_visible()
        self.assertEqual(page.url, self.url)
        self.assertEqual(page.context.storage_state(), {"cookies": [], "origins": []})
        self.assertEqual(requests, [("GET", self.url, None)])
        self.check_files(SETTINGS)

    def test_invalid_settings_replace_old_content_and_offer_keyboard_recovery(self):
        page, requests = self.open_page(True)
        page.get_by_role("textbox", name="Email").fill("draft@example.org")
        invalid = (
            SETTINGS
            + '\n[calculate_shipping.fields._secret]\nlabel = "private label"\n'
        )
        self.settings.write_text(invalid, encoding="utf-8")
        response = page.reload()
        self.assertEqual(response.status, 400)
        self.assertEqual(response.headers["cache-control"], "no-store")
        expect(page.get_by_role("heading", name="Preview unavailable")).to_be_visible()
        expect(page.locator("input, select, textarea, button")).to_have_count(0)
        for hidden in (
            "private label",
            "_secret",
            "Delivery instructions",
            "draft@example.org",
        ):
            self.assertNotIn(hidden, page.content())
        self.check_files(invalid)

        repaired = SETTINGS.replace("Delivery instructions", "Order note")
        self.settings.write_text(repaired, encoding="utf-8")
        page.keyboard.press("Tab")
        expect(page.get_by_role("link", name="refresh the preview")).to_be_focused()
        with page.expect_response(self.url) as navigation:
            page.keyboard.press("Enter")
        self.assertEqual(navigation.value.status, 200)
        expect(page.get_by_role("textbox", name="Order note")).to_have_value("Example")
        expect(page.get_by_role("textbox", name="Email")).to_have_value(
            "sample@example.org"
        )
        self.assertEqual(requests, [("GET", self.url, None)] * 3)
        self.check_files(repaired)


class InertFileInput(unittest.TestCase):
    def test_preview_never_opens_a_picker_or_submits_a_file(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "file.py").write_text(
            "from typing import Annotated\n"
            "import hug\n"
            "raise AssertionError('preview must not import')\n"
            "def upload(png: Annotated[bytes, hug.File(max_bytes=24_000, accept='image/png')]): pass\n",
            encoding="utf-8",
        )
        url = self.enterContext(ui_server(root, "--preview", target="upload"))
        browser = launch_browser(self.enterContext(sync_playwright()))
        self.addCleanup(browser.close)
        for scripts in (True, False):
            with self.subTest(scripts=scripts):
                page = browser.new_page(java_script_enabled=scripts)
                self.addCleanup(page.close)
                requests = []
                pickers = []
                page.on(
                    "request",
                    lambda request, requests=requests: requests.append(
                        (request.method, request.url)
                    ),
                )
                page.on("filechooser", lambda picker, seen=pickers: seen.append(picker))
                page.goto(url)
                picker = page.locator('input[type="file"]')
                expect(picker).to_be_disabled()
                self.assertIsNone(picker.get_attribute("name"))
                expect(page.locator("body")).to_contain_text("24000 bytes")
                expect(page.locator("body")).to_contain_text("image/png")
                expect(page.locator("form, script")).to_have_count(0)
                page.keyboard.press("Tab")
                expect(picker).not_to_be_focused()
                page.keyboard.press("Enter")
                self.assertEqual(pickers, [])
                self.assertEqual(requests, [("GET", url)])
