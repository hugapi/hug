"""Apply the existing lender's assertions to the same ledger as the native desk."""

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_lending as original


class Browser(original.Lending):
    def setUp(self):
        self.root = Path.cwd()
        self.db = self.root / "loans.sqlite3"
        self.url = urlsplit(sys.stdin.read())
        if (
            self.url.scheme != "http"
            or self.url.hostname != "127.0.0.1"
            or not self.url.port
        ):
            raise ValueError("Expected a loopback address")
        driver = self.enterContext(sync_playwright())
        engine = getattr(driver, os.getenv("GUIBUILDER_BROWSER", "chromium"))
        self.browser = self.enterContext(engine.launch())

    def lend(self):
        checkout = self.desk(self.url, "/")
        self.shelf(checkout, "Available")
        self.fill(checkout, 72418)
        self.submit(checkout, "Lend tool")
        self.shelf(checkout, "On loan")

    def design(self):
        page = self.enterContext(self.browser.new_page())
        page.set_default_timeout(6000)
        page.goto(self.url.geturl())
        frame = page.frame_locator("#preview")
        for name in ("checkout", "returns"):
            if name == "returns":
                page.locator("#project").press("Enter")
            page.get_by_role("dialog").get_by_role("button", name=name).press("Enter")
            expect(page.locator("#function")).to_have_text(name)
            expect(frame.get_by_text(original.GENERAL, exact=True)).to_have_count(1)
            expect(frame.get_by_text(original.SPECIFIC, exact=True)).to_have_count(
                int(name == "returns")
            )
            expect(frame.locator("form,script")).to_have_count(0)
            for secret in ("72418", "Fruit picker"):
                expect(frame.locator("body")).not_to_contain_text(secret)

    def desktop(self):
        hug = Path(os.environ["HUG_PYTHON"]).with_name("hug" + original.SUFFIX)
        job = subprocess.run(
            [hug, "ui", "--native", "drive.py"],
            timeout=25,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(job.returncode, 0, job.stderr)
        self.assertTrue((self.root / "handoff.checked").exists(), job.stderr)

    def handoff(self):
        checkout = self.desk(self.url, "/")
        returns = self.desk(self.url, "/returns", 320)
        self.fill(returns, 72418)
        self.shelf(returns, "On loan")
        expect(returns.get_by_text(original.SPECIFIC, exact=True)).to_be_visible()
        checkout.get_by_role("link", name="Older", exact=True).press("Enter")
        expect(checkout.get_by_role("table")).to_contain_text("Tile cutter")
        expect(checkout.get_by_role("table")).not_to_contain_text("Bike pump")
        self.shelf(returns, "On loan")
        self.assertEqual(self.record(), [(72418, "Fruit picker", 0)])
        # Retain the browser's filled slip while the desktop completes both writes.
        self.desktop()
        expected = [(72418, "Fruit picker", 1), (72419, "Fruit picker", 0)]
        self.assertEqual(self.record(), expected)
        expect(returns.get_by_role("textbox", name="Slip", exact=True)).to_have_value(
            "72418"
        )
        self.submit(returns, "Record return", 403)
        self.assertEqual(self.record(), expected)
        checkout.get_by_role("link", name="Refresh", exact=True).press("Enter")
        expect(checkout.get_by_role("table")).to_contain_text("Tile cutter")
        checkout.get_by_role("link", name="Newest", exact=True).press("Enter")
        self.shelf(checkout, "On loan")

    def close_loan(self):
        returns = self.desk(self.url, "/returns")
        self.shelf(returns, "On loan")
        self.fill(returns, 72419)
        self.submit(returns, "Record return")
        self.shelf(returns, "Available")
        self.assertEqual(
            self.record(), [(72418, "Fruit picker", 1), (72419, "Fruit picker", 1)]
        )


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "fixtures":
        print(
            json.dumps(
                {
                    key: getattr(original, key).decode()
                    for key in ("ORIGINAL", "ADAPTED", "INSERTED", "PER_USE", "UPDATED")
                }
            )
        )
    else:
        test = Browser(mode)
        try:
            test.setUp()
            getattr(test, mode)()
        finally:
            test.doCleanups()
