"""Place a shared inventory read without importing the library or fetching rows."""

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_actor_runtime import AUTH
from test_runtime import HUG, RUNTIME, SUFFIX, Project, request, server

APP = b"""import hug
from accounts import identify
from library import search_catalog

def directions():
    return hug.column(hug.text("Ask at the front desk."))

def inventory(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.table(search_catalog, key="stock", columns=["isbn", "shelf"],
                  filters=["category"], page_size=10),
    )

@hug.page("/")
def visitors():
    return hug.column(hug.heading("Library"))

@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.column(hug.heading("Loan desk"), key="loans")  # keep

@hug.page("/returns", provide={"_actor": identify})
def returns(*, _actor):
    return hug.column(hug.heading("Drop box"), inventory(title="Latest returns"))
"""
LIBRARY = b"""from pathlib import Path
from typing import Literal

def search_catalog(*, _actor: str, category: Literal["Reference", "All"] = "All"):
    Path("called").touch()
    shelf = {"Ada": "A-13", "Lin": "B-27"}[_actor]
    return [{"isbn": "9780000000002", "shelf": shelf, "notes": "private-row-marker"}]
"""
TITLE = "Available & <b>on loan</b>"
CALL = f'inventory(title="{TITLE}")'
PLACED = APP.replace(b'key="loans"', CALL.encode() + b', key="loans"')


class TableSection(Project):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = getattr(
            driver, os.environ.get("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def start(self, target="desk", reader=LIBRARY):
        self.source.write_bytes(APP)
        self.provider = self.project / "accounts.py"
        self.provider.write_bytes(AUTH)
        self.reader = reader
        (self.project / "library.py").write_bytes(reader)
        url = self.enterContext(
            server(self.project, HUG, "design", ".", "--no-open", python=sys.executable)
        )
        self.page = p = self.enterContext(self.browser.new_page())
        p.set_default_timeout(6000)
        errors = []
        p.on("pageerror", lambda err: errors.append(str(err)))
        self.addCleanup(self.assertEqual, errors, [])
        p.goto(url.geturl())
        self.dialog = p.get_by_role("dialog")
        self.use = p.frame_locator("#preview").locator("[data-hug-section=inventory]")
        with p.expect_response(
            lambda r: (
                r.url.endswith("/api") and r.request.post_data_json.get("op") == "open"
            )
        ) as opened:
            self.dialog.get_by_role("button", name=re.compile(rf"^{target}\b")).press(
                "Enter"
            )
        expect(p.locator("#function")).to_have_text(target)
        return opened.value.json()

    def files(self, source, provider=AUTH):
        actual = {f.name: f.read_bytes() for f in self.project.iterdir()}
        self.assertEqual(
            actual,
            {"file.py": source, "accounts.py": provider, "library.py": self.reader},
        )
        return actual

    def choose(self):
        self.page.get_by_role("button", name="Manage page").press("Enter")
        self.dialog.get_by_role("button", name="Insert component").press("Enter")
        self.dialog.get_by_role("combobox", name="Component", exact=True).select_option(
            "section"
        )
        return self.dialog.get_by_label("Section function")

    def reader_details(self, panel):
        for fact in (
            "search_catalog · library.py:4",
            "isbn, shelf",
            "stock",
            "category",
            "receives the current account as _actor"
            if self.reader == LIBRARY
            else "receives no account",
        ):
            expect(panel).to_contain_text(fact)
        expect(panel).not_to_contain_text("private-")

    def review_insert(self, access="passes _actor"):
        self.choose().select_option("inventory")
        panel = self.dialog
        self.reader_details(panel)
        review = panel.get_by_role("button", name="Review insertion")
        field = panel.get_by_label("title · Heading")
        field.fill(" ")
        expect(review).to_be_disabled()
        field.fill(TITLE)
        review.press("Enter")
        self.review_read(TITLE, access)
        self.files(APP)

    def review_read(self, title, access="passes _actor"):
        panel = self.dialog
        expect(panel.locator("pre")).to_contain_text(f'inventory(title="{title}")')
        effects = panel.locator(".review-block")
        for fact in (
            "search_catalog",
            "library.py",
            "loans.stock",
            '["isbn","shelf"]',
            'category = "All"',
            "identify",
            "accounts.py",
            access,
        ):
            expect(effects).to_contain_text(fact)
        expect(panel).not_to_contain_text("private-")
        preview = panel.frame_locator("iframe").locator("[data-hug-section=inventory]")
        self.inert(preview, title)

    def inert(self, use, title):
        expect(use.get_by_role("heading", name=title, exact=True)).to_be_visible()
        expect(use).to_contain_text("No live rows.")
        expect(use.get_by_label("Filters")).to_contain_text("All")
        for marker in ("Reference", "private-", "_actor"):
            expect(use).not_to_contain_text(marker)
        expect(
            use.locator("form, script, a, b, [data-hug-table], select")
        ).to_have_count(0)

    def save(self):
        submit = self.dialog.get_by_role("button", name="Save page change")
        expect(submit).to_be_disabled()
        self.dialog.get_by_role("checkbox").press("Space")
        submit.press("Enter")

    def test_restricted_reader_is_absent_from_public_page_and_picker(self):
        opened = self.start("visitors")
        for marker in ("inventory", "search_catalog", "Latest returns", "private-"):
            self.assertNotIn(marker, str(opened["sections"]))
        select = self.choose()
        expect(select.locator('option[value="directions"]')).to_have_count(1)
        expect(select.locator('option[value="inventory"]')).to_have_count(0)
        self.page.keyboard.press("Escape")
        self.files(APP)

    def test_guarded_page_can_call_a_reader_without_passing_the_actor(self):
        reader = LIBRARY.replace(b"_actor: str, ", b"").replace(
            b'{"Ada": "A-13", "Lin": "B-27"}[_actor]', b'"Lobby"'
        )
        self.start(reader=reader)
        self.review_insert(access="reader receives no account")
        expect(self.dialog.locator(".review-block")).not_to_contain_text(
            "passes _actor"
        )
        self.page.keyboard.press("Escape")
        self.files(APP)

    def test_stale_account_invalidates_insertion_review(self):
        self.start()
        self.review_insert()
        updated = AUTH + b"# Manual policy edit\n"
        self.provider.write_bytes(updated)
        self.save()
        expect(self.dialog.get_by_role("alert")).to_contain_text("changed")
        self.files(APP, updated)

    def test_review_place_and_retitle_only_one_guarded_read(self):
        self.start()
        self.review_insert()
        self.save()
        expect(self.dialog).to_be_hidden()
        self.files(PLACED)
        self.inert(self.use, TITLE)
        self.use.get_by_text("No live rows.").click()
        info = self.page.locator("#properties")
        self.reader_details(info)
        expect(info.get_by_role("button", name="Edit shared text")).to_have_count(0)

        self.page.locator("#try").click()
        state = self.page.get_by_role("combobox", name="Preview state")
        expect(state.locator('option[value="busy"]')).to_have_count(0)
        state.select_option("rows")
        expect(self.use.locator("tbody tr")).to_have_count(5)
        expect(self.use.locator("table th")).to_have_text(["Isbn", "Shelf"])
        expect(self.use).not_to_contain_text("private-")
        self.page.locator("#design").click()
        self.inert(self.use, TITLE)

        # Follow the report from another layer, even though the table lives in a helper.
        self.page.locator('#tree [data-key="0.0"]').click()
        self.page.get_by_role("button", name="Accessibility and behavior").click()
        expect(self.dialog).to_contain_text("Columns · isbn, shelf")
        expect(self.dialog).to_contain_text("Receives the current account as _actor")
        expect(self.dialog).to_contain_text("Page size 10")
        expect(self.dialog).not_to_contain_text("private-")
        self.dialog.get_by_role("button", name="Read · search_catalog · stock").click()
        expect(self.page.locator('#tree [data-key="0.1"]')).to_be_focused()
        info.get_by_role("button", name="Edit this use").press("Enter")
        wording = self.dialog.get_by_label("Text for this use")
        expect(wording).to_have_value(TITLE)
        wording.fill("On the shelves")
        self.dialog.get_by_role("button", name="Review this use").press("Enter")
        self.review_read("On the shelves")
        self.files(PLACED)
        self.save()
        expect(self.dialog).to_be_hidden()
        self.inert(self.use, "On the shelves")
        files = self.files(PLACED.replace(TITLE.encode(), b"On the shelves"))
        self.check_running_copy(files)

    def check_running_copy(self, files):
        # Run only after exact comparison, apart from the editor and its watch loop.
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for filename, source in files.items():
            (root / filename).write_bytes(source)
        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        with server(root, worker, "dev", "file.py", python=RUNTIME) as url:
            request(url, "/desk", status=403)
            request(url, "/desk?_actor=Ada", status=400)
            self.assertFalse((root / "called").exists())
            ada = {"Authorization": "test moderator"}
            desk, _ = request(url, "/desk", headers=ada)
            self.assertIn("On the shelves", desk)
            self.assertIn("A-13", desk)
            self.assertIn("filter.loans.stock.category", desk)
            returns, _ = request(
                url, "/returns", headers={"Authorization": "test writer"}
            )
            self.assertIn("Latest returns", returns)
            self.assertIn("B-27", returns)
            self.assertNotIn("B-27", desk)
            self.assertNotIn("A-13", returns)
            self.assertNotIn("private-row-marker", desk + returns)
            (root / "revoked-Ada").touch()
            request(url, "/desk", headers=ada, status=403)


if __name__ == "__main__":
    unittest.main()
