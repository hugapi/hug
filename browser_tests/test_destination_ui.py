"""A loopback form invokes the selected operation over its private socket."""

import os
import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

tests = Path(__file__).resolve().parents[1] / "tests"
with patch.object(sys, "path", [str(tests), *sys.path]):
    fixtures = runpy.run_path(str(tests / "test_destination_ui.py"))
destination = fixtures["destination"]
listening = fixtures["listening"]


@unittest.skipUnless(os.name == "posix", "Unix socket trial")
class BrowserDestination(unittest.TestCase):
    def launch(self, operation):
        client, args, self.calls = self.enterContext(destination(operation))
        self.endpoint = Path(args[2])
        url = self.enterContext(listening(client, "web", "--html", "--no-open", *args))
        self.assertRegex(url, r"^http://127\.0\.0\.1:\d+/")
        driver = self.enterContext(sync_playwright())
        browser = self.enterContext(launch_browser(driver))
        page = browser.new_page(
            java_script_enabled=False, viewport={"width": 360, "height": 760}
        )
        page.goto(url)
        self.assertFalse(self.calls.exists())
        self.assertFalse(self.calls.with_name("imported").exists())
        self.assertNotIn(str(client.parent), page.content())
        return page

    def test_greeting_without_source(self):
        page = self.launch("greeting")
        name = page.get_by_role("textbox", name="Name")
        value = "<strong>007</strong>"
        name.fill(value)
        name.press("Enter")
        result = page.locator("#hug-result")
        expect(result).to_have_text(f"Hello {value}")
        expect(result.locator("strong")).to_have_count(0)
        self.assertEqual(self.calls.read_text().splitlines(), ["called"])

    def test_quote_with_reviewed_source(self):
        page = self.launch("quote_shipping")
        weight = page.get_by_role("textbox", name="Weight")
        weight.fill("-1")
        weight.press("Enter")
        expect(weight).to_have_value("-1")
        expect(weight).to_have_attribute("data-code", "outside_bounds")
        self.assertFalse(self.calls.exists())
        weight.fill("0")
        weight.press("Enter")
        expect(page.locator("#hug-result")).to_have_text("0.0")
        page.get_by_role("checkbox", name="International").check()
        weight.fill("10")
        weight.press("Enter")
        expect(page.locator("#hug-result")).to_have_text("45.0")
        self.assertEqual(self.calls.read_text().splitlines(), ["called", "called"])

    def test_changed_source_does_not_dispatch_an_open_draft_or_retry_locally(self):
        page = self.launch("quote_shipping")
        weight = page.get_by_role("textbox", name="Weight")
        weight.fill("10")
        source = self.calls.with_name("file.py")
        source.write_text(source.read_text().replace("weight", "kilograms"))
        with page.expect_response(
            lambda reply: reply.request.method == "POST"
        ) as response:
            weight.press("Enter")
        self.assertGreaterEqual(response.value.status, 400)
        expect(weight).to_have_value("10")
        self.assertFalse(self.calls.exists())

    def test_disconnect_keeps_draft_until_an_explicit_submission(self):
        page = self.launch("quote_shipping")
        weight = page.get_by_role("textbox", name="Weight")
        weight.fill("10")
        paused = self.endpoint.rename(self.endpoint.with_suffix(".away"))
        with page.expect_response(
            lambda reply: reply.request.method == "POST"
        ) as response:
            weight.press("Enter")
        self.assertGreaterEqual(response.value.status, 400)
        expect(weight).to_have_value("10")
        self.assertNotIn(str(self.endpoint), page.content())
        paused.rename(self.endpoint)
        self.assertFalse(self.calls.exists())
        weight.press("Enter")
        expect(page.locator("#hug-result")).to_have_text("12.5")
        self.assertEqual(self.calls.read_text().splitlines(), ["called"])
