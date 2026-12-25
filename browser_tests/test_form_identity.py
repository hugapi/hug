"""A protected standalone form must stay bound to the browser's account."""

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests


APP = """
from pathlib import Path
import hug

def account(request):
    if Path("revoked").exists():
        raise PermissionError
    actor = {"test a": "Ada", "test b": "Lin"}.get(request.authorization)
    if not actor:
        raise PermissionError
    return actor

@hug.ui("/quote", provide={"_actor": account}, button="Get quote")
def quote(units: int, note: str, *, _actor):
    with Path("writes").open("a") as log:
        print(_actor, units, note, file=log)
    return units * 4
"""


class ProtectedForm(DevServerTests):
    def setUp(self):
        self.start_dev(APP)
        self.context = self.browser.new_context(
            java_script_enabled=False, viewport={"width": 320, "height": 600}
        )
        self.url += "quote"
        self.writes = self.root / "writes"
        self.context.set_extra_http_headers({"Authorization": "test a"})

    def open_form(self):
        page = self.context.new_page()
        self.assertEqual(page.goto(self.url).status, 200)
        expect(page.get_by_label("Units")).to_be_visible()
        self.assertNotIn("_actor", page.content())
        return page

    def submit(self, page, status):
        with page.expect_response(lambda r: r.request.method == "POST") as result:
            page.get_by_role("button", name="Get quote").press("Enter")
        self.assertEqual(result.value.status, status)

    def recovery(self, page):
        expect(page.get_by_role("heading", name="Access required")).to_be_visible()
        expect(page.get_by_text("ask the site owner", exact=False)).to_be_visible()
        expect(page.locator("form")).to_have_count(0)
        link = page.get_by_role("link", name="Open a fresh form")
        page.keyboard.press("Tab")
        expect(link).to_be_focused()
        expect(link).to_be_in_viewport()
        return link

    def test_account_switch_and_stale_tab_recovery(self):
        first = self.open_form()
        stale = self.open_form()
        for page in (first, stale):
            page.get_by_label("Units").fill("2")
            page.get_by_label("Note").fill("previous draft")

        # A switch before the new account opens a form must fail too.
        self.context.set_extra_http_headers({"Authorization": "test b"})
        self.submit(first, 403)
        recover = self.recovery(first)
        self.assertNotIn("previous draft", first.content())
        self.assertFalse(self.writes.exists())

        recover.press("Enter")  # Rotate the session token in the same browser.
        expect(first.get_by_label("Note")).to_have_value("")
        self.submit(stale, 403)
        fresh = stale.get_by_role("link", name="Open a fresh form")
        expect(fresh).to_be_visible()
        self.assertNotIn("previous draft", stale.content())
        self.assertFalse(self.writes.exists())
        fresh.press("Enter")
        expect(stale.get_by_label("Note")).to_have_value("")
        stale.get_by_label("Units").fill("3")
        stale.get_by_label("Note").fill("new draft")
        self.submit(stale, 200)
        expect(stale.locator("#hug-result")).to_have_text("12")
        self.assertEqual(self.writes.read_text(), "Lin 3 new draft\n")

    def test_denial_precedes_validation_and_recovery_rechecks_access(self):
        page = self.open_form()
        page.get_by_label("Note").fill("private draft")
        (self.root / "revoked").touch()
        self.submit(page, 403)
        recover = self.recovery(page)
        self.assertNotIn("private draft", page.content())
        self.assertNotIn("Units is required", page.content())
        self.assertFalse(self.writes.exists())

        # Following the recovery link is a new GET. Access remains revoked.
        with page.expect_response(lambda r: r.request.method == "GET") as denied:
            recover.press("Enter")
        self.assertEqual(denied.value.status, 403)
        recover = self.recovery(page)
        (self.root / "revoked").unlink()
        recover.press("Enter")
        expect(page.get_by_label("Note")).to_have_value("")
        page.get_by_label("Note").fill("new quote")
        self.submit(page, 400)
        expect(page.get_by_role("region", name="Check your submission")).to_be_focused()
        expect(page.get_by_label("Note")).to_have_value("new quote")
        self.assertFalse(self.writes.exists())
        page.get_by_label("Units").fill("4")
        self.submit(page, 200)
        expect(page.locator("#hug-result")).to_have_text("16")
        self.assertEqual(self.writes.read_text(), "Ada 4 new quote\n")
