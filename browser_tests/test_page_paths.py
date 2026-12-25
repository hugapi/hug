"""Follow a protected page's concrete address through browser GETs and POSTs."""

from urllib.parse import urljoin

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests


APP = """
from pathlib import Path
import hug

def account(request):
    actor = {"test a": "Ada", "test b": "Lin"}.get(request.authorization)
    if not actor:
        raise PermissionError
    return actor

def save(note: str, *, _actor):
    with Path("writes").open("a") as log:
        print(_actor, note, file=log)
    return "Saved for " + _actor

def history(*, cursor, limit, _actor):
    rows = Path("writes")
    count = len(rows.read_text().splitlines()) if rows.exists() else 0
    return hug.Page(
        [{"text": f"{_actor} {cursor or 'latest'} count {count}"}],
        next_cursor=None if cursor else "old+1",
    )

@hug.page("/shelf/{section}", provide={"_actor": account})
def shelf(section: str, *, tag: str = "", _actor):
    composer = hug.form(save, clear_on_success=["note"], focus_on_success="note")
    return hug.column(
        hug.heading(f"{_actor} {section} {tag}"),
        composer,
        hug.table(history, columns=["text"], page_size=1, refresh_on=composer.success),
    )
"""

SHELF = "/shelf/Th%C3%A9+%3F%23%26?tag=a%2Bb"
OLDER = SHELF + "&cursor.history=old%2B1"


class PagePaths(DevServerTests):
    def setUp(self):
        self.start_dev(APP)
        self.origin = self.url.rstrip("/")
        self.writes = self.root / "writes"

    def open_shelf(self, scripts):
        context = self.browser.new_context(
            java_script_enabled=scripts, viewport={"width": 360, "height": 670}
        )
        self.addCleanup(context.close)
        page = context.new_page()
        self.assertEqual(page.goto(self.origin + SHELF).status, 403)
        expect(page.locator("form")).to_have_count(0)
        context.set_extra_http_headers({"Authorization": "test a"})
        self.assertEqual(page.goto(self.origin + SHELF).status, 200)
        expect(page.get_by_role("heading", name="Ada Thé+?#& a+b")).to_be_visible()
        expect(page.locator("form[data-hug-form]")).to_have_attribute("action", SHELF)
        expect(page.locator('[name="section"]')).to_have_count(0)
        self.posts = []
        context.on(
            "request",
            lambda r: self.posts.append(r.url) if r.method == "POST" else None,
        )
        return page

    def page_and_write(self, scripts):
        page = self.open_shelf(scripts)
        older = page.get_by_role("link", name="Older")
        self.assertEqual(
            urljoin(page.url, older.get_attribute("href")), self.origin + OLDER
        )
        with page.expect_response(self.origin + OLDER) as read:
            older.press("Enter")
        self.assertEqual(read.value.status, 200)
        self.assertEqual(read.value.request.is_navigation_request(), not scripts)
        table = page.get_by_role("table")
        expect(table).to_contain_text("Ada old+1 count 0")
        expect(page).to_have_url(self.origin + OLDER)
        form = page.locator("form[data-hug-form]")
        expect(form).to_have_attribute("action", OLDER)
        note = page.get_by_label("Note")
        note.focus()
        page.keyboard.type("one")
        with (
            page.expect_response(lambda r: r.request.method == "POST") as sent,
            page.expect_response(
                lambda r: r.request.method == "GET" and r.url == self.origin + OLDER
            ) as redirected,
        ):
            page.keyboard.press("Enter")
        self.assertEqual(redirected.value.status, 200)
        self.assertEqual(redirected.value.request.redirected_from.method, "POST")
        self.assertEqual(sent.value.status, 303)
        self.assertEqual(sent.value.headers["location"], OLDER)
        self.assertEqual(sent.value.request.is_navigation_request(), not scripts)
        expect(form).to_contain_text("Saved for Ada")
        expect(table).to_contain_text("Ada old+1 count 1")
        expect(page).to_have_url(self.origin + OLDER)
        expect(note).to_be_focused()
        expect(note).to_have_value("")
        page.keyboard.type("next")
        expect(note).to_have_value("next")
        self.assertEqual(self.posts, [self.origin + OLDER])
        self.assertEqual(self.writes.read_text(), "Ada one\n")

    def test_keyboard_page_and_write(self):
        self.page_and_write(False)

    def test_enhanced_page_and_write(self):
        self.page_and_write(True)

    def stale_tab(self, scripts):
        stale = self.open_shelf(scripts)
        stale.get_by_label("Note").fill("old draft")
        active = stale.context.new_page()
        self.assertEqual(active.goto(self.origin + "/shelf/Other").status, 200)
        expect(active.get_by_role("heading", name="Ada Other")).to_be_visible()
        stale.bring_to_front()
        with stale.expect_response(lambda r: r.request.method == "POST") as sent:
            stale.get_by_role("button", name="Save").press("Enter")
        self.assertEqual(sent.value.status, 403)
        if scripts:
            feedback = stale.get_by_text("Form unavailable.", exact=False)
            expect(feedback).to_be_focused()
            expect(stale.get_by_role("table")).to_have_count(0)
        else:
            fresh = stale.get_by_role("link", name="Open a fresh form")
            expect(fresh).to_have_attribute("href", SHELF)
            stale.keyboard.press("Tab")
            expect(fresh).to_be_focused()
        self.assertEqual(self.posts, [self.origin + SHELF])
        self.assertFalse(self.writes.exists())
        expect(active.get_by_role("table")).to_contain_text("Ada latest count 0")
        # The same concrete page also refuses a session switched to another actor.
        active.context.set_extra_http_headers({"Authorization": "test b"})
        active.bring_to_front()
        active.get_by_label("Note").fill("wrong actor")
        with active.expect_response(lambda r: r.request.method == "POST") as switched:
            active.get_by_role("button", name="Save").press("Enter")
        self.assertEqual(switched.value.status, 409)
        self.assertEqual(
            self.posts, [self.origin + SHELF, self.origin + "/shelf/Other"]
        )
        self.assertFalse(self.writes.exists())

    def test_other_shelf_invalidates_old_tab(self):
        self.stale_tab(False)

    def test_enhanced_other_shelf_invalidates_old_tab(self):
        self.stale_tab(True)
