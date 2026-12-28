"""Exercise HOPE 331's ordinary one-function program on the installed HTML host."""

import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser
from test_shipping import ui_server


class Greeting(unittest.TestCase):
    def test_unannotated_name_preserves_literal_text(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = root / "file.py"
        original = b'def greeting(name):\n    return f"Hello {name}"\n'
        source.write_bytes(original)
        with (
            ui_server(root, target="greeting") as url,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
        ):
            page = browser.new_page()
            page.goto(url)
            name = page.get_by_role("textbox", name="Name")
            result = page.locator("#hug-result")
            expect(result).to_have_count(0)
            for value in ("007", "  Ada  ", ""):
                with self.subTest(value=value):
                    name.fill(value)
                    name.press("Enter")
                    expect(result).to_be_visible()
                    self.assertEqual(result.text_content(), f"Hello {value}")
                    expect(name).to_have_value(value)
        self.assertEqual(source.read_bytes(), original)
