"""Filters survive both enhanced and full-document navigation."""

from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests

APP = """
import hug

def send(note: str):
    return note

def history(cursor, limit):
    return hug.Page([{"value": cursor or "recent"}], next_cursor=None if cursor else "old")

@hug.page("/")
def home(tag: list[str]):
    return hug.column(hug.heading(", ".join(tag)), hug.form(send), hug.table(history))
"""


class FilteredPage(DevServerTests):
    def test_filtered_navigation_and_post(self):
        self.start_dev(APP)
        for scripts in (True, False):
            with self.subTest(scripts=scripts):
                page = self.browser.new_page(java_script_enabled=scripts)
                page.goto(self.url.rstrip("/") + "/?tag=a%2Bb&tag=light+blue")
                heading = page.get_by_role("heading", name="a+b, light blue")
                expect(heading).to_be_visible()
                page.get_by_role("link", name="Older").click()
                expect(page.get_by_role("table")).to_contain_text("old")
                filters = {"tag": ["a+b", "light blue"]}
                self.assertEqual(
                    parse_qs(urlsplit(page.url).query),
                    filters | {"cursor.history": ["old"]},
                )
                self.send(page)
                expect(heading).to_be_visible()
                page.get_by_role("link", name="Newest").click()
                expect(page.get_by_role("table")).to_contain_text("recent")
                self.assertEqual(parse_qs(urlsplit(page.url).query), filters)
                page.close()

    def send(self, page):
        note = page.get_by_label("Note")
        note.fill("hello")
        expect(note).to_have_value("hello")
        # A failed click, refused write and missing redirect receipt can
        # all leave the same draft on screen. Trace only this exchange.
        submitted = page.url
        posts = []
        responses = []

        def record(request):
            if request.method == "POST":
                posts.append(request.url)

        def observe(response):
            request = response.request
            if request.method == "POST" or request.redirected_from:
                responses.append((request.method, response.status, response.url))

        page.on("request", record)
        page.on("response", observe)
        page.get_by_role("button", name="Send").click()
        try:
            expect(page.locator("[data-success]")).to_contain_text("hello")
        except AssertionError as error:
            error.add_note(f"POSTs: {posts}, responses: {responses}")
            raise
        self.assertEqual(posts, [submitted])
        self.assertEqual(responses, [("POST", 303, submitted), ("GET", 200, submitted)])
