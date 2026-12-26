"""A sample opens an independent draft, even with scripting disabled."""

import json
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser
from test_shipping import ui_server

SOURCE = '''
from pathlib import Path

def shipping(weight: float, international: bool = False):
    """Calculate a price.
    >>> shipping(2)
    9135722268345
    """
    with Path("calls").open("a") as log:
        print(weight, international, file=log)
    return weight * (4.50 if international else 1.25)
'''

COMPANION = {
    "version": 1,
    "cases": [
        {
            "id": "overseas",
            "name": "Overseas <em>special</em> & more",
            "inputs": {"weight": 10, "international": True},
            "expectation": {"kind": "returns", "value": 8643286541278},
        }
    ],
}


class BrowserExamples(unittest.TestCase):
    def test_keyboard_load_and_explicit_submit(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "file.py").write_text(SOURCE, encoding="utf-8")
        (root / "file.shipping.examples.json").write_text(
            json.dumps(COMPANION), encoding="utf-8"
        )
        calls = root / "calls"
        with (
            ui_server(root, target="file.py:shipping") as url,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
        ):
            for scripting in (False, True):
                with (
                    self.subTest(scripting=scripting),
                    browser.new_context(java_script_enabled=scripting) as context,
                ):
                    calls.unlink(missing_ok=True)
                    posts = []
                    context.on(
                        "request",
                        lambda req, log=posts: (
                            log.append(req.url) if req.method == "POST" else None
                        ),
                    )
                    page = context.new_page()
                    page.goto(url)
                    weight = page.get_by_role("textbox", name="Weight")
                    page.keyboard.press("Tab")
                    expect(weight).to_be_focused()
                    weight.fill("17")
                    toggle = page.locator("summary", has_text="Examples")
                    toggle.focus()
                    page.keyboard.press("Enter")
                    expect(page.locator("details em")).to_have_count(0)
                    for number, (label, value, checked) in enumerate(
                        [
                            ("Example 1", "2", False),
                            (COMPANION["cases"][0]["name"], "10", True),
                        ],
                        1,
                    ):
                        link = page.get_by_role("link", name=label, exact=True)
                        expect(link).to_have_attribute("href", f"?example={number}")
                        expect(link).to_have_attribute("target", "_blank")
                        expect(link).to_have_attribute("rel", "noopener noreferrer")
                        link.focus()
                        with context.expect_page() as popup:
                            page.keyboard.press("Enter")
                        sample = popup.value
                        expect(sample).to_have_url(f"{url}?example={number}")
                        field = sample.get_by_role("textbox", name="Weight")
                        expect(field).to_have_value(value)
                        expect(
                            sample.get_by_role("checkbox", name="International")
                        ).to_be_checked(checked=checked)
                        for draft in (page, sample):
                            expect(draft.locator("#hug-result")).to_have_count(0)
                            self.assertNotIn("9135722268345", draft.content())
                            self.assertNotIn("8643286541278", draft.content())
                        self.assertEqual(posts, [])
                        self.assertFalse(calls.exists())
                        if checked:
                            field.press("Enter")
                            expect(sample.locator("#hug-result")).to_have_text("45.0")
                            self.assertEqual(posts, [url])
                            self.assertEqual(
                                calls.read_text().splitlines(), ["10.0 True"]
                            )
                        sample.close()
                        page.bring_to_front()
                        expect(weight).to_have_value("17")
                        expect(page.locator("#hug-result")).to_have_count(0)
