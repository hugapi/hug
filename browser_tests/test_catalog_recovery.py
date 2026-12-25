"""Submit the same paged catalog as the installed adapter checks, using a keyboard."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

if __package__:
    from .test_shipping import ui_server
else:
    from test_shipping import ui_server

with patch.object(
    sys, "path", [str(Path(__file__).resolve().parents[1] / "tests"), *sys.path]
):
    from test_parity_matrix import CATALOG


class CatalogRecovery(unittest.TestCase):
    def test_keep_choice_and_correct_the_count(self):
        with sync_playwright() as playwright, launch_browser(playwright) as browser:
            for scripts in (False, True):
                with (
                    self.subTest(scripts=scripts),
                    tempfile.TemporaryDirectory() as folder,
                ):
                    root = Path(folder)
                    (root / "app.py").write_text(CATALOG)
                    with (
                        ui_server(folder, target="catalog") as url,
                        browser.new_context(java_script_enabled=scripts) as context,
                    ):
                        self.correct(context.new_page(), url, root / "calls")

    def correct(self, page, url, calls):
        page.goto(url)
        count = page.get_by_label("Count")
        shelf = page.get_by_role("combobox", name="Shelf")
        page.keyboard.press("Tab")
        expect(count).to_be_focused()
        page.keyboard.press("Tab")
        expect(shelf).to_be_focused()
        page.keyboard.press("End")
        expect(shelf).to_have_value("archive")
        page.keyboard.press("Tab")
        expect(page.get_by_role("button", name="Catalog")).to_be_focused()
        page.keyboard.press("Enter")
        summary = page.get_by_role("region", name="Check your submission")
        expect(summary).to_be_focused()
        expect(count).to_have_accessible_description("Count is required.")
        expect(shelf).to_have_value("archive")
        self.assertFalse(calls.exists())
        page.keyboard.press("Tab")
        expect(summary.get_by_role("link")).to_be_focused()
        page.keyboard.press("Tab")
        expect(count).to_be_focused()
        page.keyboard.type("1")
        page.keyboard.press("Enter")
        result = page.locator("#hug-result")
        expect(result).to_be_visible()
        self.assertEqual(
            json.loads(result.inner_text()),
            {"items": [{"title": "<archive 0>"}], "next_cursor": None},
        )
        expect(summary).to_have_count(0)
        self.assertNotIn("private-marker", page.content())
        self.assertEqual(calls.read_text(), "!")
