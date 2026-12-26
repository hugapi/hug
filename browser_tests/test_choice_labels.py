"""An explicitly empty Literal is distinct from leaving a select unanswered."""

import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

if __package__:
    from .test_shipping import ui_server
else:
    from test_shipping import ui_server

SOURCE = """from typing import Literal

def join(
    separator: Literal["", "(empty)", "Choose an option"],
    suffix: Literal["!", ""] = "",
):
    return f"[{separator}][{suffix}]"
"""


class ChoiceLabels(unittest.TestCase):
    def test_explicit_empty_uses_a_distinct_visible_option_and_submits_empty_text(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
        ):
            Path(folder, "file.py").write_text(SOURCE, encoding="utf-8")
            Path(folder, "file.hug.toml").write_text(
                '[join.fields.separator]\nlabel = "Join with"\n', encoding="utf-8"
            )
            page = browser.new_page(java_script_enabled=False)
            separator = page.get_by_role("combobox", name="Join with")
            suffix = page.get_by_role("combobox", name="Suffix")
            with ui_server(folder, "--preview", target="join") as url:
                page.goto(url)
                expect(page.locator("form")).to_have_count(0)
                expect(suffix.locator("option:checked")).to_have_text("(empty)")
                expect(suffix).to_have_value("")
            with ui_server(folder, target="join") as url:
                page.goto(url)
                expect(separator.locator("option")).to_have_text(
                    ["Choose an option 2", "(empty) 2", "(empty)", "Choose an option"]
                )
                selected = separator.locator("option:checked")
                expect(selected).to_be_disabled()
                expect(suffix.locator("option:checked")).to_have_text("(empty)")
                separator.focus()
                separator.press("Home")
                expect(selected).to_have_text("(empty) 2")
                expect(selected).to_be_enabled()
                expect(separator).to_have_value("")
                submit = page.get_by_role("button", name="Join", exact=True)
                submit.press("Enter")
                expect(page.locator("#hug-result")).to_have_text("[][]")
                separator.select_option(label="(empty)")
                submit.press("Enter")
                expect(page.locator("#hug-result")).to_have_text("[(empty)][]")
