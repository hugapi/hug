"""A second edit of the published example changes the generated controls."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import browser_name, launch_browser

if __package__:
    from .test_shipping import ui_server
else:
    from test_shipping import ui_server


EDITED = '''from typing import Literal


def calculate_shipping(
    weight: float,
    international: bool = True,
    speed: Literal["standard", "express"] = "standard",
):
    """Calculate the cost of shipping a package
    with an optional express surcharge.

    Implementation details stay out of the form.
    """
    return weight * (4.50 if international else 1.25) + (8 if speed == "express" else 0)
'''


class ShippingEditTests(unittest.TestCase):
    def test_second_edit_and_keyboard_recovery(self):
        with tempfile.TemporaryDirectory() as folder, sync_playwright() as playwright:
            browser = launch_browser(playwright)
            try:
                page = browser.new_page(
                    java_script_enabled=False, viewport={"width": 320, "height": 568}
                )
                source = Path(folder) / "file.py"
                shutil.copy(
                    Path(__file__).resolve().parents[1] / "examples/shipping/file.py",
                    source,
                )
                with ui_server(folder) as url:
                    page.goto(url)
                    expect(
                        page.get_by_role("checkbox", name="International")
                    ).not_to_be_checked()
                    expect(page.get_by_role("combobox")).to_have_count(0)

                # Restart explicitly. This checks the signature edit independently
                # of any automatic reload mechanism.
                source.write_text(EDITED, encoding="utf-8")
                with ui_server(folder) as url:
                    page.goto(url)
                    self.check_edited_form(page)
            finally:
                browser.close()

    def check_edited_form(self, page):
        expect(page.locator("header p")).to_have_text(
            "Calculate the cost of shipping a package with an optional express surcharge."
        )
        weight = page.get_by_label("Weight")
        international = page.get_by_role("checkbox", name="International")
        speed = page.get_by_role("combobox", name="Speed")
        result = page.get_by_role("region", name="Result")
        expect(international).to_be_checked()
        expect(speed).to_have_value("standard")
        expect(speed.get_by_role("option")).to_have_text(["standard", "express"])

        page.keyboard.press("Tab")
        expect(weight).to_be_focused()
        page.keyboard.press("Tab")
        expect(international).to_be_focused()
        page.keyboard.press("Space")
        page.keyboard.press("Tab")
        expect(speed).to_be_focused()
        page.keyboard.press("ArrowDown")
        expect(speed).to_have_value("express")
        page.keyboard.press("Tab")
        expect(page.get_by_role("button", name="Calculate Shipping")).to_be_focused()
        page.keyboard.press("Enter")

        summary = page.locator("#hug-errors")
        expect(summary).to_be_focused()
        expect(result).to_have_count(0)
        expect(international).not_to_be_checked()
        expect(speed).to_have_value("express")
        page.keyboard.press("Tab")
        expect(summary.get_by_role("link")).to_be_focused()
        page.keyboard.press("Enter")
        expect(weight).to_be_focused()
        if browser_name() == "webkit":
            # See WebKitFragmentTests. Restore the editing selection.
            page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type("heavy")
        page.keyboard.press("Enter")
        expect(weight).to_have_value("heavy")
        expect(weight).to_have_attribute("aria-invalid", "true")
        expect(summary).to_be_focused()
        page.keyboard.press("Tab")
        page.keyboard.press("Enter")
        expect(weight).to_be_focused()
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type("10")
        page.keyboard.press("Enter")
        expect(result.locator("pre")).to_have_text("20.5")
        expect(summary).to_have_count(0)
        expect(international).not_to_be_checked()
        expect(speed).to_have_value("express")
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
        if directory := os.environ.get("HUG_SCREENSHOTS"):
            page.screenshot(path=Path(directory) / "shipping-edit.png", full_page=True)
        expect(result).not_to_be_focused()
        expect(result).to_have_attribute("aria-live", "polite")
        expect(result.locator("pre")).to_be_in_viewport(ratio=1)
        page.keyboard.press("Tab")
        expect(weight).to_be_focused()


if __name__ == "__main__":
    unittest.main()
