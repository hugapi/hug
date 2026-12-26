"""Load a reviewed case at phone width and repair a denied submission."""

import shutil
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser
from test_shipping import PROJECT, ui_server


class ShippingBounds(unittest.TestCase):
    def test_choose_repair_and_submit_at_phone_width(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = shutil.copytree(PROJECT / "examples/invariants", folder / "quote")
        script = root / "file.py"
        script.write_text(
            "from pathlib import Path\n"
            + script.read_text().replace(
                "    return weight",
                '    with Path("calls").open("a") as log:\n        print(weight, file=log)\n    return weight',
            )
        )
        with (
            ui_server(root, target="quote_shipping") as url,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
            browser.new_context(
                viewport={"width": 360, "height": 740}, java_script_enabled=False
            ) as context,
        ):
            page = context.new_page()
            page.goto(url)
            page.locator("summary", has_text="Examples").press("Enter")
            with context.expect_page() as popup:
                page.get_by_role("link", name="Empty", exact=True).press("Enter")
            form = popup.value
            field = form.get_by_role("textbox", name="Weight")
            expect(field).to_have_value("0")
            expect(field).to_have_accessible_description("Must be at least 0.")
            field.fill("-1")
            field.press("Enter")
            expect(field).to_have_attribute("data-code", "outside_bounds")
            expect(field).to_have_value("-1")
            self.assertFalse((root / "calls").exists())
            self.assertTrue(
                form.evaluate("document.documentElement.scrollWidth <= innerWidth")
            )
            form.locator('a[href="#hug-field-weight"]').press("Enter")
            expect(field).to_be_focused()
            field.fill("0")
            field.press("Enter")
            expect(form.locator("#hug-result")).to_have_text("0.0")
            self.assertEqual((root / "calls").read_text().splitlines(), ["0.0"])
