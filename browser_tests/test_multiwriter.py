"""Multiple placements of one writer share precisely the intended reader."""

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests

APP = """
from pathlib import Path
import hug

def save(note: str):
    if note == "reject":
        raise hug.InputError("note", "Choose another note.")
    Path("latest").write_text(note)

def recent():
    with Path("reads").open("a") as log:
        print("read", file=log)
    latest = Path("latest")
    note = latest.read_text() if latest.exists() else "Initial"
    return [{"entry": 1, "task": "Cut", "note": note}]

@hug.page("/")
def board():
    add = hug.form(save, key="post", button="Add", focus_on_success="note")
    edit = hug.form(save, key="edit", button="Edit", focus_on_success="note")
    extra = hug.form(save, key="pos", button="Other")
    return hug.column(
        hug.column(add, edit, extra, key="yard"),
        hug.table(recent, columns=["entry", "task", "note"],
                  refresh_on=(add.success, edit.success)),
    )
"""


class Multiwriter(DevServerTests):
    def setUp(self):
        self.start_dev(APP)

    def test_exact_placement_keyboard_and_phone_headers(self):
        page = self.browser.new_page(viewport={"width": 320, "height": 640})
        page.goto(self.url)
        table = page.get_by_role("table")
        add = page.get_by_role("form", name="Add").get_by_role("textbox")
        edit = page.get_by_role("form", name="Edit").get_by_role("textbox")
        other = page.get_by_role("form", name="Other").get_by_role("textbox")
        reads = self.root / "reads"

        def check_rows(note, count):
            expect(table.get_by_role("cell")).to_have_text(["1", "Cut", note])
            expect(table.get_by_role("columnheader")).to_have_text(
                ["Entry", "Task", "Note"]
            )
            self.assertEqual(reads.read_text().splitlines(), ["read"] * count)

        check_rows("Initial", 1)
        # yard.pos is a prefix of yard.post. Neither a substring nor a
        # shared handler should subscribe a third placement.
        other.fill("Private draft")
        other.press("Enter")
        expect(
            page.locator('[data-hug-form="yard.pos"] [data-success]')
        ).to_be_visible()
        check_rows("Initial", 1)

        edit.fill("reject")
        long_note = "Birch" * 30
        add.fill(long_note)
        add.press("Enter")
        check_rows(long_note, 2)
        expect(add).to_be_focused()
        expect(edit).to_have_value("reject")
        self.assertTrue(
            page.locator(".scroll").evaluate("e => e.scrollWidth <= e.clientWidth")
        )
        expect(table.get_by_role("cell").last).to_have_accessible_name(long_note)
        edit.press("Enter")
        expect(edit).to_have_attribute("aria-invalid", "true")
        expect(edit).to_have_accessible_description("Choose another note.")
        expect(edit).to_have_value("reject")
        check_rows(long_note, 2)
        edit.fill("Updated")
        edit.press("Enter")
        check_rows("Updated", 3)
        expect(edit).to_be_focused()
        expect(add).to_have_value(long_note)

    def test_keyboard_without_scripts(self):
        page = self.browser.new_page(
            java_script_enabled=False, viewport={"width": 320, "height": 640}
        )
        page.goto(self.url)
        for name in ("Add", "Edit"):
            field = page.get_by_role("form", name=name).get_by_role("textbox")
            field.fill(name)
            field.press("Enter")
            expect(page.get_by_role("cell").last).to_have_text(name)
            expect(field).to_be_focused()
            expect(page.get_by_role("columnheader")).to_have_count(3)
            region = page.get_by_role("region", name="Recent rows")
            expect(region).to_have_attribute("tabindex", "0")
