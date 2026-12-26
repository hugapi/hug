"""A reviewed quote is editable before its first real calculation."""

import shutil
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser
from test_shipping import PROJECT, ui_server


class QuoteExamples(unittest.TestCase):
    def test_load_calculate_and_correct_the_shared_quotes(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = shutil.copytree(PROJECT / "examples/quotes", folder / "quotes")
        with (
            ui_server(root, target="quote_shipping") as url,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
            browser.new_context() as context,
        ):
            page = context.new_page()
            page.goto(url)
            page.locator("summary", has_text="Examples").press("Enter")
            for name, value, international, price in (
                ("International", "10", True, "45.0"),
                ("Domestic", "10", False, "12.5"),
                ("Empty", "0", False, "0.0"),
                ("Negative", "-1", False, "2.5"),
            ):
                with self.subTest(name=name):
                    link = page.get_by_role("link", name=name, exact=True)
                    with context.expect_page() as popup:
                        link.press("Enter")
                    draft = popup.value
                    field = draft.get_by_role("textbox", name="Weight")
                    expect(field).to_have_value(value)
                    expect(
                        draft.get_by_role("checkbox", name="International")
                    ).to_be_checked(checked=international)
                    expect(draft.locator("#hug-result")).to_have_count(0)
                    if name == "Negative":
                        # A declared Python exception is never a saved answer.
                        expect(draft.locator("body")).not_to_contain_text("ValueError")
                        field.fill("2")
                    field.press("Enter")
                    expect(draft.locator("#hug-result")).to_have_text(price)
                    draft.close()
