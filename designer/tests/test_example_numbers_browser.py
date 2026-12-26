"""Preserve scalar kinds and signed zero through the installed web editor."""

import json
import os
import sys
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, Project, server

SOURCE = b"""from pathlib import Path
Path(__file__).with_name("imported").touch()

def home(amount: float, discount: float, count: int, note: str | None=None, extra: str | None=None, notify: bool=True):
    Path(__file__).with_name("called").touch()
"""
PRICES = {
    "amount": -0.0,
    "count": (1 << 53) - 1,
    "discount": 10.0,
    "note": None,
    "notify": False,
}


class Numbers(Project):
    @classmethod
    def setUpClass(cls):
        tools = sync_playwright().start()
        cls.addClassCleanup(tools.stop)
        cls.browser = getattr(
            tools, os.getenv("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def open(self, inputs=PRICES, expected=-0.0, source=SOURCE):
        self.source.write_bytes(source)
        self.path = self.source.with_suffix(".home.examples.json")
        if inputs is not None:
            case = {
                "id": "prices",
                "name": "Prices",
                "inputs": inputs,
                "expectation": {"kind": "returns", "value": expected},
            }
            self.original = (
                json.dumps({"version": 1, "cases": [case]}, indent=2) + "\n"
            ).encode()
            self.path.write_bytes(self.original)
        url = self.enterContext(
            server(
                self.project,
                HUG,
                "design",
                "--web",
                "home",
                "--no-open",
                python=sys.executable,
            )
        )
        page = self.enterContext(self.browser.new_page())
        page.set_default_timeout(5000)
        errors = []
        self.addCleanup(self.assertEqual, errors, [])
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on(
            "request",
            lambda r: (
                None
                if r.url.startswith(f"http://{url.netloc}/")
                else errors.append("external request")
            ),
        )
        page.goto(url.geturl())
        page.locator("#try").click()
        self.dialog = page.get_by_role("dialog")
        self.edit = page.get_by_role("button", name="Edit example")
        self.review = self.dialog.get_by_role("button", name="Review example")
        self.diff = self.dialog.get_by_role("region", name="Proposed changes")
        self.amount = self.dialog.get_by_label("amount · float")
        self.count = self.dialog.get_by_label("count · int")
        self.discount = self.dialog.get_by_label("discount · float")
        self.result = self.dialog.get_by_role("textbox", name="Expected value")
        return page

    def save(self):
        button = self.dialog.get_by_role("button", name="Save example")
        expect(button).to_be_disabled()
        self.dialog.get_by_role("checkbox", name="I checked the change").check()
        button.click()
        expect(self.dialog).to_be_hidden()
        self.assertCountEqual(self.project.iterdir(), [self.path, self.source])

    def test_rename_changes_only_the_name(self):
        self.open()
        self.edit.press("Enter")
        expect(self.amount).to_have_value("-0.0")
        expect(self.discount).to_have_value("10.0")
        expect(self.count).to_have_value(str(PRICES["count"]))
        expect(self.result).to_have_value("-0.0")
        expect(self.dialog.get_by_label("note input")).to_have_value("null")
        expect(self.dialog.get_by_label("extra input")).to_have_value("omit")
        self.dialog.get_by_label("Example name").fill("Renamed")
        self.review.press("Enter")
        expect(self.diff).to_contain_text("Renamed")
        self.assertEqual(self.path.read_bytes(), self.original)
        self.save()
        # JSON-decoded equality alone would accept -0.0 == 0 and 10.0 == 10.
        self.assertEqual(
            self.path.read_bytes(), self.original.replace(b"Prices", b"Renamed")
        )

    def test_new_values_preserve_explicit_floats_and_reject_unsafe_numbers(self):
        page = self.open(None)
        page.get_by_role("button", name="New example").click()
        self.dialog.get_by_label("Example ID").fill("shipping")
        self.discount.fill("1e1")
        self.count.fill("9007199254740993")
        self.dialog.get_by_label("Expected outcome").select_option("number")
        self.result.fill("10.0")
        for value in ('0,"extra":1', "1e500", "1e-999"):
            self.amount.fill(value)
            self.review.click()
            expect(self.dialog.get_by_role("alert")).to_contain_text("finite number")
        self.amount.fill("-0.0")
        self.review.click()
        expect(self.dialog.get_by_role("alert")).to_contain_text("exact integer")
        self.assertFalse(self.path.exists())
        self.count.fill("0")
        self.review.click()
        for text in ('"amount": -0.0', '"discount": 10.0', '"value": 10.0'):
            expect(self.diff).to_contain_text(text)
        self.save()
        self.edit.click()
        expect(self.amount).to_have_value("-0.0")
        expect(self.discount).to_have_value("10.0")
        expect(self.count).to_have_value("0")
        expect(self.result).to_have_value("10.0")

    def test_unsafe_saved_integer_is_withheld(self):
        p = self.open(PRICES | {"count": 9007199254740993})
        expect(p.locator("#properties")).to_contain_text("outside the exact range")
        expect(self.edit).to_have_count(0)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_browser_without_precise_number_support_cannot_replace_numbers(self):
        page = self.open()
        page.evaluate("JSON.rawJSON = undefined")
        self.edit.click()
        self.review.click()
        expect(self.dialog.get_by_role("alert")).to_contain_text("cannot preserve")
        expect(self.diff).to_have_count(0)
        page.keyboard.press("Escape")
        page.evaluate("""() => {
            const parse = JSON.parse;
            JSON.parse = (text, revive) => parse(text, revive && ((k, v) => revive(k, v)));
        }""")
        self.edit.click()
        expect(self.dialog.get_by_role("alert")).to_contain_text("cannot preserve")
        expect(self.review).to_have_count(0)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_browser_without_precise_number_support_can_still_rename_text(self):
        page = self.open(
            {"label": "10.0"}, False, b"def home(label: str): raise AssertionError\n"
        )
        page.evaluate("JSON.rawJSON = undefined")
        self.edit.click()
        self.dialog.get_by_label("Example name").fill("Text")
        self.review.click()
        expect(self.diff).to_contain_text("Text")
        self.save()
        self.assertEqual(
            self.path.read_bytes(), self.original.replace(b"Prices", b"Text")
        )


if __name__ == "__main__":
    unittest.main()
