"""Keyboard access to the authenticated issue tracker through the installed server."""

import os
import secrets
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

PROJECT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(PROJECT / "tests"), *sys.path]):
    from test_runtime import server


class TrackerTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for file in ("issues.py", "tracker.py"):
            shutil.copy(PROJECT / "examples/issues" / file, root)
        self.ada = secrets.token_hex(32)
        self.lin = secrets.token_hex(32)
        with patch.dict(
            os.environ, ISSUES_ADA_TOKEN=self.ada, ISSUES_LIN_TOKEN=self.lin
        ):
            host = self.enterContext(server(root, "tracker.py", dev=True))
        self.url = f"http://{host}/"
        playwright = self.enterContext(sync_playwright())
        self.browser = launch_browser(playwright)
        self.addCleanup(self.browser.close)

    def inbox(self, token, *, enhanced=True):
        page = self.browser.new_page(
            java_script_enabled=enhanced, viewport={"width": 320, "height": 820}
        )
        page.set_extra_http_headers({"Authorization": f"Bearer {token}"})
        self.assertEqual(page.goto(self.url).status, 200)
        expect(page.get_by_role("heading", name="Issue tracker")).to_be_visible()
        return page

    def test_denied_refresh_restores_keyboard_focus(self):
        page = self.inbox(self.ada)
        page.keyboard.press("Tab")
        page.keyboard.type("Review receipts")
        page.keyboard.press("Enter")
        expect(page.get_by_role("table")).to_contain_text("Review receipts")
        expect(page.get_by_label("Title")).to_be_focused()
        page.keyboard.press("Tab")
        expect(page.get_by_role("button", name="Open issue")).to_be_focused()
        page.keyboard.press("Tab")
        expect(page.get_by_role("region", name="My Issues rows")).to_be_focused()
        page.keyboard.press("Tab")
        expect(page.get_by_role("link", name="Refresh")).to_be_focused()
        page.set_extra_http_headers({})
        page.keyboard.press("Enter")
        message = page.get_by_text("This table is no longer available.")
        expect(message).to_be_visible()
        self.assertNotIn("Review receipts", page.content())
        expect(message).to_be_focused()
        expect(page.locator(".announce")).not_to_contain_text("Cannot display")
        page.keyboard.press("Shift+Tab")
        expect(page.get_by_role("button", name="Open issue")).to_be_focused()
        self.scan(page)

    def scan(self, page):
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
        if path := os.environ.get("HUG_AXE_JS"):
            if not page.evaluate("typeof window.axe === 'object'"):
                page.evaluate(Path(path).read_text(encoding="utf-8"))
            self.assertEqual(page.evaluate("axe.version"), "4.10.3")
            self.assertEqual(
                page.evaluate(
                    "async () => (await axe.run()).violations.map(v => v.id)"
                ),
                [],
            )

    def test_keyboard_correction_and_private_rows(self):
        for token, enhanced, issue, private in (
            (self.ada, True, "Review receipts", "File expenses"),
            (self.lin, False, "File expenses", "Review receipts"),
        ):
            with self.subTest(enhanced=enhanced):
                page = self.inbox(token, enhanced=enhanced)
                expect(page.get_by_text("No entries yet.")).to_be_visible()
                field = page.get_by_role("textbox", name="Title")
                page.keyboard.press("Tab")
                expect(field).to_be_focused()
                page.keyboard.type("   ")
                page.keyboard.press("Tab")
                expect(page.get_by_role("button", name="Open issue")).to_be_focused()
                page.keyboard.press("Enter")
                summary = page.get_by_role("region", name="Check your submission")
                expect(summary).to_be_focused()
                expect(field).to_have_attribute("aria-invalid", "true")
                expect(page.get_by_role("table")).to_have_count(0)
                if enhanced:
                    self.scan(page)
                page.keyboard.press("Tab")
                link = summary.get_by_role("link")
                expect(link).to_be_focused()
                expect(field).to_have_accessible_description(link.inner_text())
                page.keyboard.press("Enter")
                expect(field).to_be_focused()
                page.keyboard.press("ControlOrMeta+a")
                page.keyboard.type(issue)
                page.keyboard.press("Enter")
                table = page.get_by_role("table")
                expect(table.get_by_role("cell")).to_have_text([issue, "open", "1"])
                expect(field).to_be_focused()
                expect(field).to_have_value("")
                expect(field).to_have_accessible_description("")
                expect(summary).to_have_count(0)
                self.assertNotIn(private, page.content())
                self.assertNotIn(token, page.content())
                if enhanced:
                    self.scan(page)
        again = self.inbox(self.ada)
        self.assertNotIn("File expenses", again.content())
        expect(again.get_by_role("table")).to_contain_text("Review receipts")

    def test_missing_credentials_deny_reads_and_writes(self):
        guest = self.browser.new_page()
        self.assertEqual(guest.goto(self.url).status, 403)
        expect(guest.get_by_role("form")).to_have_count(0)
        ada = self.inbox(self.ada)
        self.assertEqual(ada.request.get(self.url + "issues").status, 404)
        ada.keyboard.press("Tab")
        ada.keyboard.type("Review receipts")
        ada.keyboard.press("Enter")
        expect(ada.get_by_role("table")).to_contain_text("Review receipts")
        expect(ada.get_by_label("Title")).to_be_focused()
        ada.keyboard.type("My unsaved draft")
        ada.set_extra_http_headers({})
        with ada.expect_response(
            lambda response: response.request.method == "POST"
        ) as denied:
            ada.keyboard.press("Enter")
        self.assertEqual(denied.value.status, 403)
        expect(ada.get_by_text("Form unavailable.", exact=False)).to_be_focused()
        expect(ada.get_by_label("Title")).to_have_value("My unsaved draft")
        self.assertNotIn("Review receipts", ada.content())
        self.scan(ada)
        again = self.inbox(self.ada)
        expect(again.get_by_role("cell")).to_have_text(["Review receipts", "open", "1"])

    def test_late_denial_preserves_the_editing_caret(self):
        page = self.inbox(self.ada)
        pending = []
        page.set_extra_http_headers({})
        page.route(self.url, lambda event: pending.append(event))
        refresh = page.get_by_role("link", name="Refresh")
        with page.expect_request(lambda req: "x-hug-table" in req.headers):
            refresh.press("Enter")

        # Leave the request pending while the user starts a different task.
        page.keyboard.press("Shift+Tab")
        page.keyboard.press("Shift+Tab")
        field = page.get_by_label("Title")
        expect(field).to_be_focused()
        page.keyboard.type("Check size")
        for _ in " size":
            page.keyboard.press("ArrowLeft")
        pending.pop().continue_()

        expect(page.locator(".announce")).to_have_text("Cannot display My Issues.")
        expect(field).to_be_focused()
        page.keyboard.type(" the")
        expect(field).to_have_value("Check the size")
