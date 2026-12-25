"""Only final submission of a repeated field may run the page action."""

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests


APP = """
from pathlib import Path
import hug

def collect(tag: list[str], note: str):
    with Path("calls").open("a") as log:
        log.write("!")
    return note + " | " + repr(tag)

def search(phrase:str): return phrase

@hug.page("/")
def home():
    return hug.column(hug.form(collect),hug.form(search))
"""


class ListEdits(DevServerTests):
    def check_editor(self, scripts):
        self.start_dev(APP)
        page = self.browser.new_page(
            java_script_enabled=scripts, viewport={"width": 320, "height": 640}
        )
        page.set_default_timeout(4000)
        page.goto(self.url)
        tags = page.get_by_role("group", name="Tag")
        first = tags.get_by_label("Tag 1", exact=True)
        second = tags.get_by_label("Tag 2", exact=True)
        add = tags.get_by_role("button", name="Add Tag")
        remove = tags.get_by_role("button", name="Remove Tag 1")
        note = page.get_by_role("textbox", name="Note", exact=True)
        sibling = page.get_by_label("Phrase")
        sibling.fill("keep me")
        note.fill("draft")
        first.fill("alpha")
        add.press("Enter")
        expect(second).to_be_focused()
        expect(first).to_have_value("alpha")
        second.fill("beta")
        remove.click()
        expect(first).to_have_value("beta")
        expect(first).to_be_focused()
        remove.press("Enter")
        expect(add).to_be_focused()
        expect(tags.get_by_role("textbox")).to_have_count(0)
        add.click()
        expect(first).to_be_focused()
        first.fill("red,green")
        add.click()
        expect(second).to_be_focused()
        expect(note).to_have_value("draft")
        self.assertTrue(
            page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        calls = self.root / "calls"
        self.assertFalse(calls.exists())
        if scripts:
            expect(sibling).to_have_value("keep me")
        # Implicit submission must select the main action, never Remove.
        second.press("Enter")
        expect(
            page.get_by_text("draft | ['red,green', '']", exact=True)
        ).to_be_visible()
        self.assertEqual(calls.read_text(), "!")

    def test_without_javascript(self):
        self.check_editor(False)

    def test_with_javascript(self):
        self.check_editor(True)
