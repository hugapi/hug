"""A shared writer remains inert in review and focuses its own field on success."""

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_form_section_runtime import APP, AUTH, PLACED, TITLE, WRITER
from test_runtime import HUG, RUNTIME, SUFFIX, server


class SharedAction(unittest.TestCase):
    def test_repair_both_uses_from_a_stale_page(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = root / "file.py"
        app.write_bytes(PLACED)
        (root / "auth.py").write_bytes(AUTH)
        (root / "notes.py").write_bytes(
            b"def save_note(item: str, message: str, *, _actor: str) -> str: raise AssertionError\n"
        )
        pw = self.enterContext(sync_playwright())
        browser = getattr(pw, os.getenv("GUIBUILDER_BROWSER", "chromium")).launch()
        self.addCleanup(browser.close)
        with (
            server(
                root, HUG, "design", "file.py", "--no-open", python=sys.executable
            ) as url,
            browser.new_page() as p,
        ):
            p.set_default_timeout(5000)
            p.goto(url.geturl())
            d = p.get_by_role("dialog")
            d.get_by_role("button", name=re.compile("^desk\\b")).press("Enter")
            p.get_by_role("button", name="Manage page").press("Enter")
            d.get_by_role("button", name="Repair shared form").press("Enter")
            d.get_by_label("Python helper").select_option("note_form")
            d.get_by_label("Missing input name").fill("note")
            d.get_by_label("New input name").fill("message")
            d.get_by_role("button", name="Review change").press("Enter")
            expect(
                d.get_by_label("Preview affected page").locator("option")
            ).to_have_count(2)
            expect(d.locator("pre")).to_contain_text('focus_on_success="message"')
            self.assertEqual(app.read_bytes(), PLACED)
            d.get_by_role("checkbox").check()
            d.get_by_role("button", name="Save page change").press("Enter")
            expect(d).to_be_hidden()
            expect(
                p.frame_locator("#preview").get_by_text(TITLE, exact=True)
            ).to_be_visible()
            self.assertIn(b'clear_on_success=["message"]', app.read_bytes())

    def test_keyboard_insert_disclosure_and_success_focus(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = root / "file.py"
        app.write_bytes(APP)
        (root / "auth.py").write_bytes(AUTH)
        (root / "notes.py").write_bytes(WRITER)
        log = root / "notes.jsonl"
        pw = self.enterContext(sync_playwright())
        browser = getattr(pw, os.getenv("GUIBUILDER_BROWSER", "chromium")).launch()
        self.addCleanup(browser.close)
        with (
            server(
                root, HUG, "design", "file.py", "--no-open", python=sys.executable
            ) as url,
            browser.new_page() as p,
        ):
            p.goto(url.geturl())
            d = p.get_by_role("dialog")
            d.get_by_role("button", name=re.compile("^desk\\b")).press("Enter")
            p.get_by_role("button", name="Manage page").press("Enter")
            d.get_by_role("button", name="Insert component").press("Enter")
            d.get_by_role("combobox", name="Component", exact=True).select_option(
                "section"
            )
            d.get_by_label("Section function").select_option("note_form")
            for fact in [
                "save_note · notes.py:5",
                "item, note",
                "Clear on success",
                "Focus on success",
                "receives the current account",
            ]:
                expect(d).to_contain_text(fact)
            d.get_by_label("title · Heading").fill(TITLE)
            d.get_by_role("button", name="Review insertion").press("Enter")
            expect(d.locator(".review-block")).to_contain_text("loans.note")
            expect(
                d.frame_locator("iframe").locator("form, input, button")
            ).to_have_count(0)
            self.assertEqual(app.read_bytes(), APP)
            d.get_by_role("checkbox").check()
            d.get_by_role("button", name="Save page change").press("Enter")
            expect(d).to_be_hidden()
            self.assertEqual(app.read_bytes(), PLACED)
            p.frame_locator("#preview").get_by_text(TITLE, exact=True).click()
            expect(p.locator("#properties")).to_contain_text("save_note")
            p.get_by_role("button", name="Accessibility and behavior").press("Enter")
            expect(d).to_contain_text("Clear note. Focus note.")
            d.get_by_role("button", name="Submit · save_note").press("Enter")
            expect(p.locator('#tree [data-key="0.1"]')).to_be_focused()
            self.assertFalse(log.exists())
        with (
            server(
                root,
                Path(RUNTIME).with_name("hug" + SUFFIX),
                "dev",
                "file.py",
                python=RUNTIME,
            ) as url,
            browser.new_page(extra_http_headers={"Authorization": "test writer"}) as p,
        ):
            p.set_default_timeout(5000)
            self.assertEqual(p.goto(url.geturl().rstrip("/") + "/desk").status, 200)
            item = p.locator('[name="item"]')
            note = p.locator('[name="note"]')
            item.fill("Plane")
            note.fill("Sharpen")
            p.get_by_role("button", name="Save & continue").press("Enter")
            expect(note).to_have_value("")
            expect(note).to_be_focused()
            expect(item).to_have_value("Plane")
            self.assertEqual(
                log.read_text().splitlines(), ['["Lin", "Plane", "Sharpen"]']
            )


if __name__ == "__main__":
    unittest.main()
