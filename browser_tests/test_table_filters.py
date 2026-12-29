"""Apply named reader choices without submitting or replacing another form."""

from urllib.parse import parse_qs, urlencode, urlsplit

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests

APP = """
from pathlib import Path
from typing import Literal
import hug


def save(note: str):
    with Path("writes").open("a") as log:
        print(note, file=log)


def books(
    *,
    category: Literal["café & <tea>", "all"] = "all",
    format: Literal["book", "map"] = "book",
):
    return [{"item": f"{category} {format} {i}"} for i in range(3)]


@hug.page("/")
def library(tag: list[str], matches: str):
    editor = hug.form(save, clear_on_success=["note"])
    return hug.column(
        hug.heading(", ".join(tag)),
        editor,
        hug.table(books, key="desk", columns=["item"], page_size=1,
                  filters=["category", "format"], refresh_on=editor.success),
        hug.table(books, key="shelf", columns=["item"], page_size=1,
                  filters=["category"]),
    )
"""

TEA = "café & <tea>"
# A legitimate page query named "matches" shadows HTMLFormElement.matches.
QUERY = {
    "tag": ["light blue", "a+b"],
    "matches": ["any"],
    "filter.shelf.category": [TEA],
    "cursor.shelf": ["1"],
}


def query(url):
    return parse_qs(urlsplit(url).query)


class TableFilters(DevServerTests):
    def open_library(self, *, scripts=True, poll=False):
        self.start_dev(
            APP.replace('key="desk"', 'key="desk", refresh_every=30') if poll else APP
        )
        page = self.browser.new_page(
            java_script_enabled=scripts, viewport={"width": 320, "height": 720}
        )
        if poll:
            page.clock.install()
        self.initial = QUERY | {"cursor.desk": ["1"]}
        page.goto(self.url + "?" + urlencode(self.initial, doseq=True))
        self.desk = page.get_by_role("region", name="Desk", exact=True)
        self.shelf = page.get_by_role("region", name="Shelf", exact=True)
        self.category = self.desk.get_by_role("combobox", name="Category")
        self.format = self.desk.get_by_role("combobox", name="Format")
        self.apply = self.desk.get_by_role("button", name="Apply")
        self.note = page.get_by_label("Note")
        expect(self.desk.get_by_role("cell")).to_have_text("all book 1")
        expect(self.shelf.get_by_role("cell")).to_have_text(f"{TEA} book 1")
        return page

    def test_native_get(self):
        self.exercise(scripts=False)

    def test_enhanced_get(self):
        self.exercise(scripts=True)

    def exercise(self, scripts):
        page = self.open_library(scripts=scripts)
        requests = []
        page.on("request", lambda event: requests.append(event))
        self.note.fill("draft")
        page.keyboard.press("Tab")
        expect(page.get_by_role("button", name="Save")).to_be_focused()
        page.keyboard.press("Tab")
        expect(self.category).to_be_focused()
        expect(self.category).to_have_value("all")
        page.keyboard.press("ArrowUp")
        expect(self.category).to_have_value(TEA)
        page.keyboard.press("Tab")
        expect(self.format).to_be_focused()
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Tab")
        expect(self.apply).to_be_focused()
        self.assertEqual(requests, [])
        page.keyboard.press("Enter")

        selected = QUERY | {
            "filter.desk.category": [TEA],
            "filter.desk.format": ["map"],
        }
        expect(self.desk.get_by_role("cell")).to_have_text(f"{TEA} map 0")
        expect(self.shelf.get_by_role("cell")).to_have_text(f"{TEA} book 1")
        expect(self.category).to_have_value(TEA)
        expect(self.format).to_have_value("map")
        self.assertEqual(query(page.url), selected)
        self.assertEqual([request.method for request in requests], ["GET"])
        self.assertEqual(query(requests[0].url), selected)
        self.assertEqual(
            requests[0].headers.get("x-hug-table"), "desk" if scripts else None
        )
        self.assertFalse((self.root / "writes").exists())
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
        if scripts:
            expect(self.apply).to_be_focused()
            expect(self.note).to_have_value("draft")
            expect(page.locator(".announce")).to_have_text("Filters applied.")

        self.shelf.get_by_role("link", name="Newest").press("Enter")
        expect(self.shelf.get_by_role("cell")).to_have_text(f"{TEA} book 0")
        del selected["cursor.shelf"]
        self.assertEqual(query(page.url), selected)
        self.assertNotIn("draft", str([request.url for request in requests]))
        self.note.fill("confirmed")
        self.note.press("Enter")
        expect(page.locator("[data-success]")).to_have_text("Saved.")
        expect(self.desk.get_by_role("cell")).to_have_text(f"{TEA} map 0")
        self.assertEqual(query(page.url), selected)
        self.assertEqual(
            [query(req.url) for req in requests if req.method == "POST"], [selected]
        )
        self.assertEqual((self.root / "writes").read_text().splitlines(), ["confirmed"])

    def test_poll_keeps_an_unapplied_choice(self):
        page = self.open_library(poll=True)
        self.format.select_option("map")
        self.format.focus()
        previous = self.format.element_handle()
        with page.expect_response(
            lambda res: res.request.headers.get("x-hug-table") == "desk", timeout=5000
        ) as poll:
            page.clock.fast_forward(30_000)
        self.assertEqual(query(poll.value.url), self.initial)
        previous.wait_for_element_state("hidden", timeout=5000)
        expect(self.format).to_have_value("map")
        expect(self.format).to_be_focused()
        expect(self.desk.get_by_role("cell")).to_have_text("all book 1")
        expect(page.locator(".announce")).to_be_empty()

    def test_failed_apply_can_be_retried_without_submitting_a_draft(self):
        page = self.open_library()
        self.note.fill("keep this")
        self.format.select_option("map")
        page.route("**/*", lambda route: route.abort(), times=1)
        self.apply.press("Enter")
        expect(self.desk.get_by_role("status")).to_contain_text(
            "Could not apply filters"
        )
        expect(self.format).to_have_value("map")
        expect(self.apply).to_be_focused()
        self.assertEqual(query(page.url), self.initial)
        page.keyboard.press("Enter")
        expect(self.desk.get_by_role("cell")).to_have_text("all map 0")
        expect(self.note).to_have_value("keep this")
        self.assertFalse((self.root / "writes").exists())

    def test_sibling_apply_while_first_filter_is_in_flight(self):
        page = self.open_library()
        self.note.fill("keep this")
        self.format.select_option("map")
        held = []
        page.route("**/*", lambda event: held.append(event), times=1)
        with page.expect_request(lambda r: r.headers.get("x-hug-table") == "desk"):
            self.apply.press("Enter")
        self.shelf.get_by_role("combobox").select_option("all")
        other = self.shelf.get_by_role("button", name="Apply")
        other.press("Enter")
        expect(self.shelf.get_by_role("cell")).to_have_text("all book 0")
        held.pop().continue_()
        expect(self.desk.get_by_role("cell")).to_have_text("all map 0")
        expect(self.note).to_have_value("keep this")
        expect(other).to_be_focused()
        self.assertEqual(
            query(page.url),
            {
                "tag": QUERY["tag"],
                "matches": QUERY["matches"],
                "filter.shelf.category": ["all"],
                "filter.desk.category": ["all"],
                "filter.desk.format": ["map"],
            },
        )

    def test_pending_apply_survives_a_linked_save(self):
        page = self.open_library()
        self.format.select_option("map")
        held = []
        page.route("**/*", lambda event: held.append(event), times=1)
        with page.expect_request(lambda r: r.headers.get("x-hug-table") == "desk"):
            self.apply.press("Enter")
        self.note.fill("confirmed")
        self.note.press("Enter")
        expect(page.locator("[data-success]")).to_have_text("Saved.")
        expect(self.desk.get_by_role("cell")).to_have_text("all map 0")
        held.pop().abort()
        expect(self.format).to_have_value("map")
        self.assertEqual(query(page.url)["filter.desk.format"], ["map"])
        self.assertEqual((self.root / "writes").read_text().splitlines(), ["confirmed"])

    def test_a_late_save_cannot_restore_the_previous_filter(self):
        page = self.open_library()
        self.note.fill("confirmed")
        held = []
        page.route("**/*", lambda event: held.append(event), times=1)
        with page.expect_request(lambda r: r.method == "POST"):
            self.note.press("Enter")
        self.format.select_option("map")
        self.apply.press("Enter")
        expect(self.desk.get_by_role("cell")).to_have_text("all map 0")
        # A linked response contains the previous selection. The separate
        # GET must refresh the current selection without replaying the write.
        with page.expect_response(
            lambda r: r.request.headers.get("x-hug-table") == "desk", timeout=5000
        ) as refreshed:
            held.pop().continue_()
        expect(page.locator("[data-success]")).to_have_text("Saved.")
        expect(self.desk.get_by_role("cell")).to_have_text("all map 0")
        self.assertEqual(query(refreshed.value.url)["filter.desk.format"], ["map"])
        self.assertEqual((self.root / "writes").read_text().splitlines(), ["confirmed"])
