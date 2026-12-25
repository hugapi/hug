"""Verify saved form and table edits with the Rust proposal and installed worker."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

PROJECT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(PROJECT / "tests"), *sys.path]):
    from test_generated_options import BOARD, GENERATOR
    from test_runtime import server


@unittest.skipUnless(GENERATOR, "Set HUG_OPTIONS_FIXTURE to options_fixture")
class BoardOptions(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        result = subprocess.run(
            [Path(GENERATOR).resolve()],
            cwd=root,
            input=json.dumps({"board.py": BOARD.read_text(encoding="utf-8")}),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
            timeout=10,
        )
        draft = json.loads(result.stdout)
        self.assertEqual(set(draft), {"board.py"})
        (root / "board.py").write_text(draft["board.py"], encoding="utf-8")
        host = self.enterContext(server(root, "board.py", dev=True))
        self.url = f"http://{host}/"
        self.browser = launch_browser(self.enterContext(sync_playwright()))
        self.addCleanup(self.browser.close)

    def test_enhanced_board(self):
        self.exercise(scripts=True)

    def test_native_board(self):
        self.exercise(scripts=False)

    def exercise(self, scripts):
        page = self.browser.new_page(
            java_script_enabled=scripts, viewport={"width": 320, "height": 680}
        )
        page.goto(self.url)
        email = page.get_by_label("Email")
        text = page.get_by_label("Text")
        summary = page.get_by_role("region", name="Check your submission")
        table = page.get_by_role("table")
        older = page.get_by_role("link", name="Older")
        page.keyboard.press("Tab")
        expect(email).to_be_focused()
        page.keyboard.type("ada")
        page.keyboard.press("Tab")
        expect(text).to_be_focused()
        page.keyboard.type("First note")
        page.keyboard.press("Enter")
        expect(summary).to_be_focused()
        expect(table).to_have_count(0)
        expect(email).to_have_attribute("aria-invalid", "true")
        expect(text).to_have_value("First note")
        page.keyboard.press("Tab")
        expect(summary.get_by_role("link")).to_be_focused()
        page.keyboard.press("Enter")
        expect(email).to_be_focused()
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type("ada@example.org")

        def submit_note(note):
            page.keyboard.press("Enter")
            expect(table.get_by_role("cell").first).to_have_text(note)
            expect(table.get_by_role("cell")).to_have_count(2)
            expect(table.get_by_role("columnheader")).to_have_text(["Text", "Created"])
            expect(email).to_be_focused()
            expect(email).to_have_value("")
            expect(text).to_have_value("")
            expect(summary).to_have_count(0)
            expect(page.locator('[aria-invalid="true"]')).to_have_count(0)
            self.assertNotIn("@example.org", table.inner_text())

        submit_note("First note")
        expect(older).to_have_count(0)
        page.keyboard.type("lin@example.org")
        page.keyboard.press("Tab")
        page.keyboard.type("Second note")
        submit_note("Second note")
        expect(page.locator("[data-seconds]")).to_have_count(0)

        for control in (
            text,
            page.get_by_role("button", name="Create Post"),
            page.get_by_role("region", name="Recent Posts rows"),
            page.get_by_role("link", name="Refresh"),
            older,
        ):
            page.keyboard.press("Tab")
            expect(control).to_be_focused()
        page.keyboard.press("Enter")
        expect(table.get_by_role("cell").first).to_have_text("First note")
        expect(table.get_by_role("cell")).to_have_count(2)
        expect(older).to_have_count(0)
        page.get_by_role("link", name="Newest").press("Enter")
        expect(table.get_by_role("cell").first).to_have_text("Second note")
