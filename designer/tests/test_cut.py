"""Exercise real draft layer moves with the installed editor and disposable board."""

import os
import sys
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import EXAMPLES, HUG, Project, server

BOARD = (EXAMPLES / "board/board.py").read_bytes()
MODULE = BOARD.partition(b"@hug.page")[0] + b'open("imported","w").close()\n'


class CutDraft(Project):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = getattr(
            driver, os.getenv("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        super().setUp()
        self.source.write_bytes(MODULE)
        local = self.enterContext(
            server(self.project, HUG, "design", ".", "--no-open", python=sys.executable)
        )
        self.p = page = self.enterContext(self.browser.new_page())
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        self.addCleanup(self.assertEqual, errors, [])
        page.goto(local.geturl())
        expect(page.locator("#overview")).to_be_visible()
        chooser = page.get_by_role("button", name="Browse project")
        expect(chooser).to_have_accessible_name(
            "Browse project Choose a function or page"
        )
        chooser.press("Enter")
        self.dialog = page.get_by_role("dialog")
        self.dialog.get_by_role("button", name="New page").press("Enter")
        expect(self.button("Create draft")).to_be_enabled()
        self.button("Create draft").press("Enter")
        expect(self.layer("0.0")).to_have_text("Welcome")
        self.problem = page.locator("#problem")

    def layer(self, key):
        return self.p.locator(f'#tree [data-key="{key}"]')

    def button(self, name):
        return self.p.get_by_role("button", name=name, exact=True)

    def unchanged(self):
        self.assertEqual(self.source.read_bytes(), MODULE)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_linked_form_moves_into_a_later_row_in_one_undo(self):
        page = self.p
        self.button("Add form · create_post in file.py").press("Enter")
        expect(self.layer("0.1")).to_be_focused()
        self.button("Add table · recent_posts in file.py").press("Enter")
        self.dialog.get_by_label("Public columns").fill("created, text")
        self.button("Add table").press("Enter")
        refresh = page.get_by_label("Refresh after")
        refresh.select_option("create_post_form")
        self.button("Wrap in row").press("Enter")
        expect(self.layer("0.2.0")).to_be_visible()

        self.layer("0.1").press("Control+x")
        expect(self.layer("0.1")).to_be_focused()
        expect(self.layer("0.2.0")).to_be_visible()
        self.layer("0.2").press("Enter")
        page.get_by_label("Position", exact=True).select_option("0")
        # A missing source function must not remove the form or consume the move.
        self.source.write_bytes(MODULE.replace(b"def create_post(", b"def renamed("))
        self.layer("0.2").press("Control+v")
        expect(page.locator("#notice")).to_be_visible()
        expect(self.layer("0.1")).to_be_visible()
        expect(self.button("Cancel cut")).to_be_visible()
        self.source.write_bytes(MODULE)
        page.get_by_label("Search layers").fill("row")
        self.layer("0.2").press("Control+v")
        expect(page.get_by_label("Search layers")).to_have_value("")
        # The destination row shifted left after the earlier form moved inside.
        expect(self.layer("0.1.0")).to_be_focused()
        expect(self.layer("0.1.0")).to_have_attribute("aria-current", "true")
        expect(self.button("Cancel cut")).to_have_count(0)
        self.layer("0.1.1").press("Enter")
        expect(refresh).to_have_value("create_post_form")
        page.keyboard.press("Control+z")
        expect(self.layer("0.2.0")).to_be_visible()
        expect(self.layer("0.1.0")).to_have_count(0)
        page.keyboard.press("Control+Shift+z")
        expect(self.layer("0.1.1")).to_be_visible()
        page.keyboard.press("Control+s")
        code = self.dialog.locator("pre")
        expect(code).to_contain_text("refresh_on=create_post_form.success")
        expect(code).to_contain_text("hug.row(")
        self.assertEqual(code.inner_text().count("hug.form("), 1)
        self.unchanged()
        self.dialog.get_by_role("checkbox", name="I reviewed").check()
        self.button("Save changes").press("Enter")
        expect(page.locator("#status")).to_have_text("Saved")
        saved = (self.project / "app.py").read_bytes()
        self.assertEqual(saved.count(b"create_post_form.success"), 1)
        self.assertNotIn(b"create_post_form_2", saved)
        self.layer("0.1.0").press("Control+x")
        expect(self.button("Cancel cut")).to_have_count(0)
        self.assertEqual(self.source.read_bytes(), MODULE)
        self.assertCountEqual(
            self.project.iterdir(), [self.source, self.project / "app.py"]
        )

    def test_no_empty_group_no_cycle_and_escape_preserves_the_draft(self):
        self.layer("0").press("Control+x")
        expect(self.problem).to_contain_text("child layer")
        self.layer("0.0").press("Control+x")
        expect(self.problem).to_contain_text("at least one component")
        self.button("Add row").press("Enter")
        expect(self.layer("0.1.0")).to_be_visible()
        self.layer("0.1.0").press("Enter")
        expect(self.button("Cut")).to_be_disabled()
        self.layer("0.1").press("Control+x")
        self.layer("0.1.0").press("Control+v")
        expect(self.problem).to_contain_text("outside the cut layer")
        expect(self.button("Cancel cut")).to_be_visible()
        self.layer("0.1.0").press("Escape")
        expect(self.p.locator("#notice")).to_be_hidden()
        expect(self.layer("0.1.0")).to_be_focused()
        expect(self.button("Cancel cut")).to_have_count(0)
        self.layer("0").press("Control+v")
        expect(self.layer("0.2")).to_have_count(0)
        self.p.keyboard.press("Control+z")
        expect(self.layer("0.1")).to_have_count(0)
        self.unchanged()

    def test_sibling_move_and_stale_source(self):
        self.button("Add text").press("Enter")
        expect(self.layer("0.1")).to_be_focused()
        self.layer("0.0").press("Enter")
        self.button("Cut").press("Enter")
        self.layer("0.0").press("Control+v")
        expect(self.problem).to_contain_text("different position")
        self.layer("0.1").press("Enter")
        self.button("Paste heading").press("Enter")
        expect(self.layer("0.1")).to_have_text("Welcome")
        expect(self.layer("0.1")).to_be_focused()
        self.layer("0.1").press("Control+x")
        self.layer("0.0").press("Enter")
        field = self.p.locator("#prop-text")
        # Dispatch without touching the system clipboard. Native field shortcuts
        # must remain available while a move is pending.
        self.assertTrue(
            field.evaluate("""e => e.dispatchEvent(new KeyboardEvent("keydown",
            {key:"x", ctrlKey:true, bubbles:true, cancelable:true}))""")
        )
        field.fill("Changed after selecting a cut")
        expect(self.layer("0.0")).to_have_text("Changed after selecting a cut")
        self.layer("0").press("Control+v")
        expect(self.problem).to_contain_text("Cut the layer again")
        self.button("Cancel cut").press("Enter")
        expect(self.p.locator("#notice")).to_be_hidden()
        expect(self.layer("0.1")).to_have_text("Welcome")
        self.unchanged()


if __name__ == "__main__":
    unittest.main()
