"""A protected table must stop displaying its old rows after access is lost."""

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests


APP = """
from pathlib import Path

import hug


def identify(request):
    if Path("revoked").exists():
        raise PermissionError
    return "ada"


def leave():
    with Path("writes").open("a") as log:
        log.write("left\\n")
    Path("revoked").touch()


@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    def entries():
        with Path("reads").open("a") as log:
            log.write("read\\n")
        return [{"title": f"{_actor}'s restricted note"}]

"""


class RevocationTests(DevServerTests):
    def test_long_interval_does_not_poll_at_the_browser_timer_limit(self):
        self.start_dev(
            APP
            + '    return hug.table(entries, columns=["title"], refresh_every=2148000)\n'
        )
        page = self.browser.new_page()
        page.clock.install()
        page.goto(self.url)
        expect(page.get_by_role("table")).to_contain_text("restricted note")
        # Count fetch calls synchronously, before the network can race the check.
        page.evaluate("""() => {
            const send = window.fetch;
            window.polls = 0;
            window.fetch = (...args) => { window.polls++; return send(...args); };
        }""")
        page.clock.fast_forward(2_147_483_647)
        self.assertEqual(page.evaluate("window.polls"), 0)
        page.clock.fast_forward(500_000)
        self.assertEqual(page.evaluate("window.polls"), 0)
        with page.expect_response(
            lambda r: r.request.headers.get("x-hug-table") == "entries", timeout=5000
        ):
            page.clock.fast_forward(16_353)
        self.assertEqual(page.evaluate("window.polls"), 1)
        self.assertEqual((self.root / "reads").read_text().splitlines(), ["read"] * 2)

    def test_poll_revokes_the_table_without_another_read(self):
        self.start_dev(
            APP + '    return hug.table(entries, columns=["title"], refresh_every=30)\n'
        )
        page = self.browser.new_page(viewport={"width": 320, "height": 640})
        page.clock.install()
        polls = []

        def is_table_read(request):
            return request.headers.get("x-hug-table") == "entries"

        def track(request):
            if is_table_read(request):
                polls.append(request.url)

        page.on("request", track)
        page.goto(self.url)
        table = page.get_by_role("table")
        expect(table).to_contain_text("ada's restricted note")
        expect(page.get_by_role("link", name="Refresh")).to_be_visible()

        (self.root / "revoked").touch()
        with page.expect_response(
            lambda response: is_table_read(response.request), timeout=5000
        ) as denied:
            page.clock.fast_forward(30_000)
        self.assertEqual(denied.value.status, 403)
        expect(page.get_by_text("This table is no longer available.")).to_be_visible()
        expect(page.locator(".announce")).to_have_text("Cannot display Entries.")
        expect(table).to_have_count(0)
        expect(page.get_by_role("link", name="Refresh")).to_have_count(0)
        self.assertNotIn("restricted note", page.content())

        # An access denial ends polling. A transient read error instead backs off.
        page.clock.fast_forward(300_000)
        self.assertEqual(polls, [self.url])
        # Check the partial route directly too. The browser need not retain an
        # empty HTTP 403 response body for its network inspector.
        direct = page.request.get(self.url, headers={"X-Hug-Table": "entries"})
        self.assertEqual(direct.status, 403)
        self.assertNotIn(b"restricted note", direct.body())
        self.assertEqual((self.root / "reads").read_text().splitlines(), ["read"])


class RevocationAfterWrite(DevServerTests):
    def test_denied_redirect_removes_stale_rows_and_stops_polls(self):
        app = (
            APP
            + """
    action = hug.form(leave)
    return hug.column(
        action,
        hug.table(entries, key="main", columns=["title"], refresh_on=action.success),
        hug.table(entries, key="other", columns=["title"], refresh_every=30),
    )
"""
        )
        self.start_dev(app)
        page = self.browser.new_page()
        page.clock.install()
        requests = []
        page.on("request", lambda request: requests.append(request.method))
        page.goto(self.url)
        expect(page.get_by_role("table")).to_have_count(2)
        page.get_by_role("button", name="Leave").click()
        expect(page.get_by_text("Check the outcome", exact=False)).to_be_visible()
        expect(page.locator(".announce")).to_be_empty()
        expect(page.get_by_role("table")).to_have_count(0)
        self.assertNotIn("restricted note", page.content())
        page.clock.fast_forward(60_000)
        self.assertEqual(requests, ["GET", "POST", "GET"])
        self.assertEqual((self.root / "writes").read_text().splitlines(), ["left"])
        self.assertEqual((self.root / "reads").read_text().splitlines(), ["read"] * 2)
