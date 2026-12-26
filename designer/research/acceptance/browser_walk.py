"""Optional Chromium walk through the running lending desks."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_library import APP, runtime


class DeskWalk(unittest.TestCase):
    def test_record_refresh_and_decline_duplicate(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(temp)
        shutil.copyfile(APP, root / APP.name)
        host = self.enterContext(runtime["server"](root, APP.name, dev=True))
        driver = self.enterContext(sync_playwright())
        browser = self.enterContext(driver.chromium.launch())
        checkout = browser.new_page(viewport={"width": 1260, "height": 800})
        returns = browser.new_page(viewport={"width": 320, "height": 740})
        checkout.goto(f"http://{host}/")
        returns.goto(f"http://{host}/returns")
        expect(returns.get_by_role("heading", name="Missing slip")).to_be_visible()

        def shelf(page, status):
            row = page.get_by_role("row").filter(has_text="Fruit picker")
            expect(row).to_contain_text(status)
            self.assertTrue(page.evaluate("document.body.scrollWidth <= innerWidth"))

        def submit(page, label, status):
            page.get_by_role("combobox", name="Tool").select_option("Fruit picker")
            slip = page.get_by_role("textbox", name="Slip", exact=True)
            slip.fill("72418")
            page.get_by_role("button", name=label).press("Enter")
            expect(slip).to_have_value("")
            expect(slip).to_be_focused()
            shelf(page, status)

        shelf(checkout, "Available")
        submit(checkout, "Lend tool", "On loan")
        returns.get_by_role("link", name="Refresh").click()
        shelf(returns, "On loan")
        expect(returns.get_by_role("table")).not_to_contain_text("72418")
        submit(returns, "Record return", "Available")
        checkout.get_by_role("link", name="Refresh").click()
        shelf(checkout, "Available")

        slip = returns.get_by_role("textbox", name="Slip", exact=True)
        slip.fill("72418")
        with returns.expect_response(lambda r: r.request.method == "POST") as sent:
            slip.press("Enter")
        self.assertEqual(sent.value.status, 403)
        feedback = returns.get_by_role("status").filter(has_text="Check the outcome")
        expect(feedback).to_be_focused()
        expect(returns.get_by_role("table")).to_have_count(0)
        expect(returns.get_by_role("link", name="Refresh")).to_have_count(0)
        expect(slip).to_have_value("72418")
        returns.reload()
        shelf(returns, "Available")


if __name__ == "__main__":
    unittest.main()
