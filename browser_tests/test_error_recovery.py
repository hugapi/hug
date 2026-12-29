"""Exercise error recovery from the keyboard in a composed page."""

from playwright.sync_api import expect

from hug._browser_fixture import browser_name

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests

APP = """
from typing import Annotated
import hug

def send(email: Annotated[str, hug.Email()], text: Annotated[str, hug.NonEmpty()]):
    return text

def search(phrase: str):
    return phrase

@hug.page("/")
def home():
    return hug.column(hug.heading("Mailbox"), hug.form(send), hug.form(search))
"""


class ErrorRecoveryTests(DevServerTests):
    def open_page(self, scripts=True):
        self.start_dev(APP)
        page = self.browser.new_page(
            java_script_enabled=scripts, viewport={"width": 320, "height": 540}
        )
        page.set_default_timeout(4000)
        page.goto(self.url)
        return page

    def check_links(self, scripts):
        page = self.open_page(scripts)
        action = page.get_by_role("button", name="Send")
        summary = page.get_by_role("region", name="Check your submission")
        for name in ("Email", "Text"):
            page.keyboard.press("Tab")
            expect(page.get_by_role("textbox", name=name, exact=True)).to_be_focused()
        page.keyboard.press("Tab")
        expect(action).to_be_focused()
        page.keyboard.press("Enter")
        for name, value in (("Email", "reader@example.org"), ("Text", "Hello")):
            expect(summary).to_be_focused()
            page.keyboard.press("Tab")
            link = summary.get_by_role("link").first
            expect(link).to_be_focused()
            field = page.get_by_role("textbox", name=name, exact=True)
            expect(link).to_have_attribute("href", "#" + field.get_attribute("id"))
            page.keyboard.press("Enter")
            expect(field).to_be_focused()
            if not scripts and browser_name() == "webkit":
                # Native fragment editing limitation tracked by WebKitFragmentTests.
                page.keyboard.press("ControlOrMeta+a")
            page.keyboard.type(value)
            expect(field).to_have_value(value)
            if name == "Email":
                page.keyboard.press("Tab")
            page.keyboard.press("Tab")
            expect(action).to_be_focused()
            page.keyboard.press("Enter")
        expect(page.get_by_text("Hello", exact=True)).to_be_visible()
        expect(summary).to_have_count(0)

    def test_enhanced_immediate_typing(self):
        self.check_links(True)

    def test_native_links(self):
        self.check_links(False)

    def test_failed_request_keeps_a_keyboard_path_and_draft(self):
        page = self.open_page()
        field = page.get_by_role("textbox", name="Text", exact=True)
        field.fill("My draft")
        submit = page.get_by_role("button", name="Send")
        page.route(self.url, lambda route: route.abort())
        submit.press("Enter")
        failure = page.get_by_role("status").filter(has_text="Could not confirm")
        expect(failure).to_be_focused()
        expect(failure).to_be_in_viewport()
        expect(field).to_have_value("My draft")
        page.keyboard.press("Shift+Tab")
        expect(field).to_be_focused()

    def test_delayed_validation_preserves_sibling_focus(self):
        page = self.open_page()
        pending = []
        page.route(self.url, lambda event: pending.append(event))
        with page.expect_request(lambda req: req.method == "POST"):
            page.get_by_role("button", name="Send").press("Enter")
        phrase = page.get_by_label("Phrase")
        phrase.fill("read")
        pending.pop().continue_()
        expect(page.get_by_role("region", name="Check your submission")).to_be_visible()
        expect(page.get_by_role("status").filter(has_text="Check")).to_have_text(
            "Check your submission in Send."
        )
        expect(phrase).to_be_focused()
        page.keyboard.type("ing")
        expect(phrase).to_have_value("reading")
