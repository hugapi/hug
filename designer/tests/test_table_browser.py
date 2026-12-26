"""Edit a saved table by keyboard. No application or table reader should run."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_actor_runtime import AUTH
from test_layout_runtime import BOARD
from test_runtime import HUG, server
from test_table_runtime import CHANGED, GUARDED, NOTES, SHELVES


class SavedTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = getattr(
            driver, os.environ.get("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def start(self, source=BOARD, guard=False, *, catalog=False):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Saved table "))
        )
        self.app = self.root / "app.py"
        self.app.write_bytes(source)
        if guard:
            (self.root / "auth.py").write_bytes(AUTH)
            (self.root / "tasks.py").write_bytes(NOTES)
        local = self.enterContext(
            server(
                self.root,
                HUG,
                "design",
                "." if catalog else "app.py:home",
                "--no-open",
                python=sys.executable,
            )
        )
        page = self.enterContext(self.browser.new_page())
        page.set_default_timeout(6500)
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        self.addCleanup(self.assertEqual, errors, [])
        page.goto(local.geturl())
        if not catalog:
            expect(page.locator("#function")).to_have_text("home")
        self.page = page
        self.panel = page.get_by_role("dialog")
        self.rows = self.panel.get_by_label("Rows per page", exact=True)
        self.automatic = self.panel.get_by_role("checkbox", name="Automatic refresh")
        self.seconds = self.panel.get_by_label("Refresh interval in seconds")
        self.review = self.panel.get_by_role("button", name="Review table", exact=True)
        return page

    def test_new_table_requires_explicit_columns_from_public_page_rows(self):
        actions = BOARD.split(b"@hug.page")[0]
        p = self.start(actions, catalog=True)
        expect(p.locator("#overview")).to_be_visible()
        p.get_by_role("button", name="Choose a function or page").press("Enter")
        panel = self.panel
        panel.get_by_role("button", name="New page", exact=True).press("Enter")
        panel.get_by_label("New Python file").fill("posts.py")
        create = panel.get_by_role("button", name="Create draft")
        expect(create).to_be_enabled()
        create.press("Enter")
        p.get_by_role("button", name="Add table · recent_posts in app.py").press(
            "Enter"
        )
        columns = panel.get_by_label("Public columns")
        picker = panel.get_by_role("combobox", name="Declared field")
        add = panel.get_by_role("button", name="Add column", exact=True)
        expect(columns).to_be_focused()
        expect(picker.locator("option")).to_have_text(
            ["Choose a declared field", "text", "created"]
        )
        p.set_viewport_size({"width": 320, "height": 800})
        self.assertTrue(panel.evaluate("e => e.scrollWidth <= e.clientWidth"))
        p.set_viewport_size({"width": 1280, "height": 800})
        expect(add).to_be_disabled()
        picker.select_option("created")
        expect(columns).to_have_value("")
        panel.get_by_role("button", name="Add table", exact=True).press("Enter")
        expect(panel.get_by_role("alert")).to_contain_text("at least one public column")
        expect(columns).to_be_focused()
        expect(columns).to_have_attribute("aria-invalid", "true")
        add.press("Enter")
        expect(panel.get_by_role("alert")).to_have_count(0)
        expect(columns).to_have_value("created")
        expect(picker).to_be_focused()
        expect(picker.locator('option[value="created"]')).to_be_disabled()
        columns.fill("text, ")
        expect(picker.locator('option[value="text"]')).to_be_disabled()
        picker.select_option("created")
        add.press("Enter")
        expect(columns).to_have_value("text, created")
        panel.get_by_role("button", name="Add table", exact=True).press("Enter")
        expect(p.locator("#prop-columns")).to_have_value("text, created")
        p.keyboard.press("Control+s")
        expect(panel.locator("pre")).to_contain_text('columns=["text", "created"]')
        expect(panel).not_to_contain_text("_email")
        self.assertEqual(list(self.root.iterdir()), [self.app])
        self.assertEqual(self.app.read_bytes(), actions)

    def test_insert_table_offers_declared_fields_only_for_the_selected_reader(self):
        source = b"""import hug
from pathlib import Path
from dataclasses import dataclass
Path("imported").touch()

@dataclass
class Book:
    title: str
    _owner: str
    shelf: str

def books() -> list[Book]:
    Path("called").touch()
    return []

def other():
    return [{"guessed": "private-canary"}]

@hug.page("/")
def home():
    return hug.column(hug.heading("Library"))
"""
        p = self.start(source, catalog=True)
        panel = self.panel
        panel.get_by_role("button", name="home").press("Enter")
        p.get_by_role("button", name="Manage page").press("Enter")
        panel.get_by_role("button", name="Insert component").press("Enter")
        panel.get_by_role("combobox", name="Component", exact=True).select_option(
            "table"
        )
        reader = panel.get_by_label("Table reader")
        columns = panel.get_by_label("Public columns")
        picker = panel.get_by_role("combobox", name="Declared field")
        reader.select_option(label="books · app.py")
        expect(picker.locator("option")).to_have_text(
            ["Choose a declared field", "title", "shelf"]
        )
        reader.select_option(label="other · app.py")
        expect(picker).to_have_count(0)
        expect(panel).not_to_contain_text("guessed")
        columns.fill("manual, ")
        review = panel.get_by_role("button", name="Review insertion")
        review.press("Enter")
        expect(columns).to_be_focused()
        expect(columns).to_have_attribute("aria-invalid", "true")
        expect(panel.get_by_role("alert")).to_contain_text("at least one public column")
        columns.fill("manual")
        expect(panel.get_by_role("alert")).to_have_count(0)
        expect(columns).to_have_value("manual")
        reader.select_option(label="books · app.py")
        expect(columns).to_have_value("")
        picker.select_option("shelf")
        review.press("Enter")
        expect(columns).to_be_focused()
        expect(columns).to_have_value("")
        expect(panel.get_by_role("alert")).to_contain_text("at least one public column")
        panel.get_by_role("button", name="Add column", exact=True).press("Enter")
        expect(panel.get_by_role("alert")).to_have_count(0)
        expect(columns).to_have_value("shelf")
        review.press("Enter")
        expect(panel.locator("pre")).to_contain_text('columns=["shelf"]')
        expect(panel).not_to_contain_text("_owner")
        self.assertEqual(list(self.root.iterdir()), [self.app])
        self.assertEqual(self.app.read_bytes(), source)

    def test_add_filter_without_activating_the_reader(self):
        p = self.start(SHELVES)
        p.locator('#tree [data-key="0.0"]').press("Enter")
        p.get_by_role("button", name="Table filters", exact=True).press("Enter")
        check = self.panel.get_by_role("checkbox", name="category")
        expect(check).to_be_focused()
        expect(check).not_to_be_checked()
        expect(self.panel).to_contain_text("fiction")
        expect(self.panel).to_contain_text("bookmarks")
        check.press("Space")
        self.panel.get_by_role("button", name="Review filters").press("Enter")
        expect(self.panel.locator("pre")).to_contain_text("filters=")
        self.assertEqual(self.app.read_bytes(), SHELVES)
        self.save()
        self.assertEqual(self.app.read_bytes().count(b"filters="), 2)
        expect(
            p.frame_locator("#preview").locator("form, script, select:enabled")
        ).to_have_count(0)

    def select(self, position="0.2"):
        self.page.locator(f'#tree [data-key="{position}"]').press("Enter")
        self.page.get_by_role("button", name="Table options", exact=True).press("Enter")
        expect(self.rows).to_be_focused()
        expect(self.review).to_be_disabled()

    def save(self):
        save = self.panel.get_by_role("button", name="Save page change")
        expect(save).to_be_disabled()
        self.panel.get_by_role("checkbox").press("Space")
        save.press("Enter")
        expect(self.panel).to_be_hidden()
        expect(self.page.locator("#status")).to_have_text("Saved")

    def test_reorder_and_resize_turn_off_polling_and_keep_the_event(self):
        page = self.start()
        self.select()
        panel = self.panel
        expect(self.rows).to_have_value("20")
        expect(self.seconds).to_have_value("30")
        expect(self.automatic).to_be_checked()
        expect(panel).to_contain_text("composer.success")
        for field, bad, valid in (
            (self.rows, "0", "20"),
            (self.rows, "101", "20"),
            (self.seconds, "1.5", "30"),
            (self.seconds, "0", "30"),
        ):
            field.fill(bad)
            expect(self.review).to_be_disabled()
            expect(panel.get_by_role("status")).not_to_be_empty()
            field.fill(valid)
        move = panel.get_by_role("button", name="Move text up", exact=True)
        move.press("Enter")
        expect(move).to_be_disabled()
        expect(
            panel.get_by_role("button", name="Move text down", exact=True)
        ).to_be_focused()
        self.rows.fill("10")
        self.automatic.press("Space")
        expect(self.seconds).to_be_disabled()
        self.review.press("Enter")
        diff = panel.locator("pre")
        expect(diff).to_contain_text("page_size=10")
        expect(diff).to_contain_text("refresh_every=30")
        expect(diff).not_to_contain_text("_email")
        self.assertEqual(self.app.read_bytes(), BOARD)
        panel.get_by_role("button", name="Back to table options").press("Enter")
        expect(move).to_be_disabled()
        expect(self.rows).to_have_value("10")
        expect(self.automatic).not_to_be_checked()
        self.review.press("Enter")
        self.save()
        edited = self.app.read_bytes()
        self.assertNotIn(b"refresh_every", edited)
        self.assertIn(b"refresh_on=composer.success", edited)
        page.reload()
        self.select()
        expect(move).to_be_disabled()
        expect(self.rows).to_have_value("10")
        expect(self.automatic).not_to_be_checked()
        self.automatic.press("Space")
        expect(self.seconds).to_be_focused()
        expect(self.review).to_be_disabled()
        self.seconds.fill("15")
        self.review.press("Enter")
        self.save()
        self.assertIn(b"refresh_every=15", self.app.read_bytes())
        self.assertEqual(list(self.root.iterdir()), [self.app])

    def test_guarded_nested_table_keeps_account_and_other_controls(self):
        self.start(GUARDED, True)
        self.select("0.1.1")
        expect(self.panel).to_contain_text("identify")
        expect(self.panel).to_contain_text("editor.success")
        self.panel.get_by_role("button", name="Move length up").press("Enter")
        self.seconds.fill("15")
        self.rows.fill("2")
        self.review.press("Enter")
        expect(self.panel).not_to_contain_text("private-canary")
        self.save()
        self.assertEqual(
            {f.name: f.read_bytes() for f in self.root.iterdir()},
            {"app.py": CHANGED, "auth.py": AUTH, "tasks.py": NOTES},
        )

    def test_no_guess_for_implicit_columns(self):
        page = self.start(
            BOARD.replace(b'            columns=["created", "text"],\n', b"")
        )
        page.locator('#tree [data-key="0.2"]').press("Enter")
        expect(page.get_by_role("button", name="Table options")).to_have_count(0)

    def test_narrow_keyboard_cancel_and_accessibility(self):
        page = self.start()
        self.select()
        axe = os.environ.get("HUG_AXE_JS")
        if axe:
            page.evaluate(Path(axe).read_text(encoding="utf-8"))
        for width in (1280, 320):
            page.set_viewport_size({"width": width, "height": 800})
            self.assertTrue(self.panel.evaluate("e=> e.scrollWidth <= e.clientWidth"))
            if axe:
                problems = page.evaluate(
                    "async()=> (await axe.run()).violations.map(v=>[v.id,v.nodes.map(n=>n.target)])"
                )
                self.assertEqual(problems, [])
        self.rows.fill("12")
        page.keyboard.press("Escape")
        expect(self.panel).to_be_hidden()
        self.assertEqual(self.app.read_bytes(), BOARD)
        self.select()
        expect(self.rows).to_have_value("20")


if __name__ == "__main__":
    unittest.main()
