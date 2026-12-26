"""Move a desk note from shared wording to a per-use input with a live loan."""

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
import test_manage_runtime
from test_runtime import HUG, SUFFIX, server

ORIGINAL = (HERE / "library.py").read_bytes().replace(b"\r\n", b"\n")
OLD = b"""def _desk_note(title, instructions):
    return hug.column(hug.heading(title, level=2), hug.text(instructions))
"""
NOTE = b'''def desk_note(*, title: str, instructions: str):
    """Public guidance for volunteers.

    Designer: Tell volunteers how to handle paper slips.
    Designer.instructions: Describe the next step without naming a borrower.
    """
    return hug.column(
        hug.heading(title, level=2),
        hug.text(instructions),
        hug.text("Ask the desk lead for help."),
    )
'''
# The only manual edits. Keep both original notices and their order.
ADAPTED = (
    ORIGINAL.replace(OLD, NOTE)
    .replace(b'_desk_note(\n                "', b'desk_note(\n                title="')
    .replace(
        b'\n                "Check the number',
        b'\n                instructions="Check the number',
    )
    .replace(
        b'\n                "Set the tool',
        b'\n                instructions="Set the tool',
    )
)
INSERTED = ADAPTED.replace(
    b"    )\n\n\ndef desk_note",
    b"""        desk_note(title="New loan", instructions="Use a fresh paper slip."),
    )


def desk_note""",
)
PER_USE = (
    INSERTED.replace(b"instructions: str):", b"instructions: str, reminder: str):")
    .replace(b'hug.text("Ask the desk lead for help.")', b"hug.text(reminder)")
    .replace(
        b'fresh paper slip.")',
        b'fresh paper slip.", reminder="Ask the desk lead for help.")',
    )
    .replace(
        b'",\n            ),\n',
        b'",\n                reminder="Ask the desk lead for help.",\n            ),\n',
    )
)
UPDATED = PER_USE.replace(
    b'''loan open.",
                reminder="Ask the desk lead for help."''',
    b'''loan open.",
                reminder="Attach a note and tell the desk lead."''',
)
MARKER = b'\nopen("imported", "w").close()\n'
GENERAL = "Ask the desk lead for help."
SPECIFIC = "Attach a note and tell the desk lead."


class Lending(unittest.TestCase):
    def setUp(self):
        self.worker = os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]
        self.hug = Path(self.worker).with_name("hug" + SUFFIX)
        if self.hug.read_bytes() != HUG.read_bytes() or self.hug.parent.samefile(
            HUG.parent
        ):
            raise RuntimeError("Install matching Hug wheels in separate environments.")
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Tool library "))
        )
        self.source = self.root / "library.py"
        self.db = self.root / "loans.sqlite3"
        driver = self.enterContext(sync_playwright())
        engine = getattr(driver, os.getenv("GUIBUILDER_BROWSER", "chromium"))
        self.browser = self.enterContext(engine.launch())

    def check(self, expected):
        self.assertEqual(self.source.read_bytes(), expected + MARKER)
        self.assertFalse((self.root / "imported").exists())
        self.assertEqual(self.db.read_bytes(), self.ledger)

    def design(self):
        self.source.write_bytes(ADAPTED + MARKER)
        with (
            server(
                self.root,
                HUG,
                "design",
                "library.py",
                "--no-open",
                python=sys.executable,
            ) as editor,
            self.browser.new_page() as page,
        ):
            page.set_default_timeout(6500)
            page.goto(editor.geturl())
            dialog = page.get_by_role("dialog")
            frame = page.frame_locator("#preview")

            def press(label):
                page.get_by_role("button", name=label, exact=True).press("Enter")

            def open_desk(name):
                dialog.get_by_role("button", name=name).press("Enter")
                expect(page.locator("#function")).to_have_text(name)
                expect(frame.locator("h1")).to_be_visible()
                expect(frame.locator("form,script")).to_have_count(0)

            def approve(before, after, label="Save page change"):
                save = dialog.get_by_role("button", name=label, exact=True)
                expect(save).to_be_disabled()
                patch = (
                    "\n".join(dialog.locator("pre > span").all_text_contents()) + "\n"
                )
                self.assertNotIn("72418", patch)
                self.assertEqual(
                    test_manage_runtime.ManageRuntime.replay(
                        self, before + MARKER, patch
                    ),
                    after + MARKER,
                )
                self.check(before)
                dialog.get_by_role("checkbox").press("Space")
                save.press("Enter")
                expect(dialog).to_be_hidden()
                expect(page.locator("#status")).to_have_text("Saved")
                self.check(after)

            open_desk("checkout")
            page.get_by_label("Search components").fill("borrower")
            expect(page.locator("#palette-list")).to_contain_text("paper slips")
            press("Add section · desk_note")
            dialog.get_by_label("Position").select_option("4")
            dialog.get_by_label("title · Heading").fill("New loan")
            details = dialog.get_by_label("instructions · Text")
            expect(details).to_have_accessible_description(
                "Describe the next step without naming a borrower."
            )
            details.fill("Use a fresh paper slip.")
            press("Review insertion")
            approve(ADAPTED, INSERTED)
            expect(frame.get_by_text(GENERAL, exact=True)).to_have_count(1)

            page.locator("#project").press("Enter")
            open_desk("returns")
            frame.get_by_text("Missing slip", exact=True).click()
            press("Edit shared text")
            expect(dialog.get_by_label("Shared text", exact=True)).to_have_value(
                GENERAL
            )
            dialog.get_by_role("checkbox", name="Give each use its own text").press(
                "Space"
            )
            parameter = dialog.get_by_label("New Python parameter")
            expect(parameter).to_be_focused()
            parameter.fill("reminder")
            press("Review shared change")
            affected = dialog.get_by_label("Preview affected page")
            preview = page.frame_locator("iframe[title='Proposed page layout']")
            expect(affected.locator("option")).to_have_count(2)
            for name, count in (("checkout", 1), ("returns", 2)):
                affected.select_option(label=name)
                expect(preview.get_by_text(GENERAL, exact=True)).to_have_count(count)
                expect(preview.locator("body")).not_to_contain_text("72418")
                expect(preview.locator("form, script")).to_have_count(0)
            approve(INSERTED, PER_USE)
            frame.get_by_text("Missing slip", exact=True).click()
            press("Edit this use")
            dialog.get_by_label("Input to change").select_option(index=2)
            text = dialog.get_by_label("Text for this use")
            expect(text).to_have_value(GENERAL)
            text.fill(SPECIFIC)
            press("Review this use")
            approve(PER_USE, UPDATED)
            expect(frame.get_by_text(SPECIFIC, exact=True)).to_have_count(1)
            expect(frame.get_by_text(GENERAL, exact=True)).to_have_count(1)
            page.locator("#reverse").press("Enter")
            approve(UPDATED, PER_USE, "Undo page change")
            page.locator("#reverse").press("Enter")
            approve(PER_USE, UPDATED, "Redo page change")
        self.check(UPDATED)
        self.source.write_bytes(UPDATED)

    def worker_for(self, source):
        self.assertEqual(self.source.read_bytes(), source)
        return server(self.root, self.hug, "dev", "library.py", python=self.worker)

    def desk(self, url, path, width=1200):
        page = self.enterContext(
            self.browser.new_page(viewport={"width": width, "height": 820})
        )
        page.set_default_timeout(5000)
        self.assertEqual(page.goto("http://" + url.netloc + path).status, 200)
        self.assertTrue(page.evaluate("document.body.scrollWidth <= innerWidth"))
        for hidden in ("Designer.instructions", "naming a borrower", "72418", "72419"):
            self.assertNotIn(hidden, page.content())
        return page

    def shelf(self, page, status):
        row = page.get_by_role("row").filter(has_text="Fruit picker")
        expect(row.get_by_role("cell")).to_have_text(["Fruit picker", status])
        for slip in ("72418", "72419"):
            expect(page.get_by_role("table")).not_to_contain_text(slip)

    def fill(self, page, slip):
        page.get_by_role("combobox", name="Tool").select_option("Fruit picker")
        page.get_by_role("textbox", name="Slip", exact=True).fill(str(slip))

    def submit(self, page, caption, status=303):
        with page.expect_response(lambda r: r.request.method == "POST") as result:
            page.get_by_role("button", name=caption, exact=True).press("Enter")
        self.assertEqual(result.value.status, status)
        if status == 303:
            slip = page.get_by_role("textbox", name="Slip", exact=True)
            expect(slip).to_have_value("")
            expect(slip).to_be_focused()
        else:
            feedback = page.get_by_role("status").filter(has_text="Check the outcome")
            expect(feedback).to_be_focused()
            expect(page.get_by_role("table")).to_have_count(0)

    def record(self):
        with closing(sqlite3.connect(self.db)) as ledger:
            return ledger.execute(
                "SELECT slip,tool,returned FROM loans ORDER BY slip"
            ).fetchall()

    def test_change_one_notice_without_changing_an_open_loan(self):
        subprocess.run(
            [
                self.worker,
                "-IBc",
                "from importlib.util import find_spec; assert find_spec('hug_studio') is None",
            ],
            check=True,
        )
        self.source.write_bytes(ORIGINAL)
        with self.worker_for(ORIGINAL) as url:
            desk = self.desk(url, "/")
            self.shelf(desk, "Available")
            self.fill(desk, 72418)
            self.submit(desk, "Lend tool")
            self.shelf(desk, "On loan")
        self.assertEqual(self.record(), [(72418, "Fruit picker", 0)])
        self.ledger = self.db.read_bytes()
        self.design()
        self.assertEqual(self.db.read_bytes(), self.ledger)

        with self.worker_for(UPDATED) as url:
            checkout = self.desk(url, "/")
            returns = self.desk(url, "/returns", 320)
            stale = self.desk(url, "/returns")
            for desk in (checkout, returns, stale):
                self.shelf(desk, "On loan")
                expect(desk.get_by_text(GENERAL, exact=True)).to_have_count(1)
            expect(checkout.get_by_text("New loan", exact=True)).to_be_visible()
            expect(checkout.get_by_text(SPECIFIC, exact=True)).to_have_count(0)
            expect(returns.get_by_text(SPECIFIC, exact=True)).to_be_visible()
            self.fill(stale, 72418)
            self.fill(returns, 72418)
            self.submit(returns, "Record return")
            self.shelf(returns, "Available")
            checkout.get_by_role("link", name="Refresh", exact=True).press("Enter")
            self.shelf(checkout, "Available")
            self.fill(checkout, 72419)
            self.submit(checkout, "Lend tool")
            self.shelf(checkout, "On loan")
            self.submit(stale, "Record return", 403)
            self.assertEqual(
                self.record(), [(72418, "Fruit picker", 1), (72419, "Fruit picker", 0)]
            )

        with self.worker_for(UPDATED) as url:
            reopened = self.desk(url, "/returns")
            self.shelf(reopened, "On loan")
            self.fill(reopened, 72419)
            self.submit(reopened, "Record return")
            self.shelf(reopened, "Available")
        self.assertEqual(
            self.record(), [(72418, "Fruit picker", 1), (72419, "Fruit picker", 1)]
        )


if __name__ == "__main__":
    unittest.main()
