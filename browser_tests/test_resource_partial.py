"""One bound writer and linked reader serve two distinct books and accounts."""

import time
from concurrent.futures import ThreadPoolExecutor

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests


APP = """
from functools import partial
from pathlib import Path
import time
import hug

def identify(request):
    account = {"Demo Ada":"Ada", "Demo Lin":"Lin"}.get(request.authorization)
    if not account:
        raise PermissionError
    return "Lin" if Path("switched").exists() else account

def authorize(actor, book_id):
    if book_id not in {"Ada": (7, 8), "Lin": (7,)}[actor]:
        raise PermissionError

def rename(title: str, *, _book_id, _actor):
    authorize(_actor, _book_id)
    with Path("writes").open("a") as log:
        print(_actor, _book_id, title, file=log)
    if title == "Delayed":
        Path("committed").touch()
        while not Path("switched").exists():
            time.sleep(.01)
    return f"Private receipt {_actor} {_book_id}"

def history(*, _book_id, _actor):
    authorize(_actor, _book_id)
    key = f"{_actor} {_book_id}"
    with Path("reads").open("a") as log:
        print(key, file=log)
    rows = [f"{key} original"]
    if Path("writes").exists():
        rows.extend(line for line in Path("writes").read_text().splitlines() if line.startswith(key+" "))
    return [{"change": value} for value in rows]

def save_note(note: str):
    raise AssertionError("The draft should not be sent")

@hug.page("/books/{book_id}", provide={"_actor": identify})
def book(book_id: int, *, _actor):
    authorize(_actor, book_id)
    editor = hug.form(partial(rename, _book_id=book_id), button="Save title",
                      clear_on_success=["title"], focus_on_success="title")
    log = hug.table(partial(history, _book_id=book_id), columns=["change"],
                    refresh_on=editor.success)
    return hug.column(editor, log, hug.form(save_note))
"""


class BoundBooks(DevServerTests):
    def setUp(self):
        self.start_dev(APP)
        self.writes = self.root / "writes"
        self.reads = self.root / "reads"
        self.switched = self.root / "switched"
        self.committed = self.root / "committed"

    def session(self, scripts):
        for marker in (self.writes, self.reads, self.switched, self.committed):
            marker.unlink(missing_ok=True)
        return self.browser.new_context(
            java_script_enabled=scripts,
            extra_http_headers={"Authorization": "Demo Ada"},
        )

    def open_book(self, context, number):
        page = context.new_page()
        page.set_default_timeout(5000)
        page.goto(f"{self.url}books/{number}")
        expect(page.get_by_role("table")).to_contain_text(f"Ada {number} original")
        self.assertNotIn("_book_id", page.content())
        return page

    def submit(self, page, title, status):
        page.get_by_role("textbox", name="Title").fill(title)
        with page.expect_response(lambda r: r.request.method == "POST") as response:
            page.get_by_role("button", name="Save title").press("Enter")
        self.assertEqual(response.value.status, status)

    def test_refresh_uses_the_same_book_then_another_tab_changes_the_target(self):
        for scripts in (False, True):
            with self.subTest(scripts=scripts), self.session(scripts) as context:
                page = self.open_book(context, 7)
                draft = page.get_by_role("textbox", name="Note")
                draft.fill("Unsaved")
                self.submit(page, "Atlas", 303)
                expect(page.get_by_role("table")).to_contain_text("Ada 7 Atlas")
                expect(page.get_by_text("Private receipt Ada 7")).to_be_visible()
                expect(page.get_by_role("textbox", name="Title")).to_have_value("")
                if scripts:
                    expect(draft).to_have_value("Unsaved")
                self.assertEqual(
                    self.reads.read_text().splitlines(), ["Ada 7", "Ada 7"]
                )
                other = self.open_book(context, 8)
                expect(other.get_by_role("table")).not_to_contain_text("Atlas")
                self.submit(page, "Wrong tab", 403)
                expect(page.get_by_role("table")).to_have_count(0)
                self.submit(other, "Roses", 303)
                expect(other.get_by_role("table")).to_contain_text("Ada 8 Roses")
                self.assertEqual(
                    self.writes.read_text().splitlines(), ["Ada 7 Atlas", "Ada 8 Roses"]
                )

    def test_switched_account_cannot_submit_the_previous_form(self):
        for scripts in (False, True):
            for book, status in ((7, 409), (8, 403)):
                with (
                    self.subTest(scripts=scripts, book=book),
                    self.session(scripts) as context,
                ):
                    page = self.open_book(context, book)
                    context.set_extra_http_headers({"Authorization": "Demo Lin"})
                    self.submit(page, "Unwanted", status)
                    expect(page.get_by_role("table")).to_have_count(0)
                    self.assertFalse(self.writes.exists())

    def change_account_after_commit(self):
        deadline = time.monotonic() + 5
        while not self.committed.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.switched.touch()
        self.assertTrue(self.committed.exists())

    def test_delayed_receipt_cannot_cross_an_account_change(self):
        for scripts in (False, True):
            for book in (7, 8):
                with (
                    self.subTest(scripts=scripts, book=book),
                    self.session(scripts) as context,
                    ThreadPoolExecutor(max_workers=1) as pool,
                ):
                    page = self.open_book(context, book)
                    # Switch the account behind the same header after the write,
                    # before the browser follows the redirect.
                    switch = pool.submit(self.change_account_after_commit)
                    with page.expect_response(
                        lambda r: r.request.method == "GET"
                    ) as redirected:
                        self.submit(page, "Delayed", 303)
                    switch.result()
                    if book == 8:
                        self.assertEqual(redirected.value.status, 403)
                    if scripts:
                        feedback = page.locator("form[data-hug-form=rename] .feedback")
                        expect(feedback).to_contain_text("Check the outcome")
                        expect(page.get_by_role("table")).to_have_count(0)
                    elif book == 7:
                        expect(page.get_by_role("table")).to_contain_text(
                            "Lin 7 original"
                        )
                    expect(
                        page.get_by_text("Private receipt", exact=False)
                    ).to_have_count(0)
                    expect(page.get_by_text(f"Ada {book} original")).to_have_count(0)
                    self.assertEqual(
                        self.writes.read_text().splitlines(), [f"Ada {book} Delayed"]
                    )

    def hold_result(self, page, *, consumed=False):
        # Buffer the real redirected response before the form can process
        # it. Let an authorized refresh replace the table in the meantime.
        page.evaluate(
            """consumed => {
            const send = window.fetch;
            window.fetch = async (...args) => {
                const response = await send(...args);
                if (args[1].method === "POST") {
                    // A second GET for the same placement after its single-use
                    // confirmation has been consumed returns no receipt.
                    const body = consumed
                        ? await send(response.url, {headers: args[1].headers})
                        : response;
                    const content = await body.text();
                    response.text = () => new Promise(resolve => {
                        window.release = () => resolve(content);
                    });
                }
                return response;
            };
        }""",
            consumed,
        )

    def test_late_missing_receipt_does_not_retire_a_newer_refresh(self):
        with self.session(True) as context:
            page = self.open_book(context, 7)

            self.hold_result(page, consumed=True)
            self.submit(page, "Atlas", 303)
            page.wait_for_function("() => !!window.release", timeout=5000)
            refresh = page.get_by_role("link", name="Refresh")
            refresh.press("Enter")
            table = page.get_by_role("table")
            expect(table).to_contain_text("Ada 7 Atlas")
            page.evaluate("() => window.release()")
            expect(page.get_by_text("Check the outcome", exact=False)).to_be_visible()
            expect(table).to_contain_text("Ada 7 Atlas")
            expect(refresh).to_be_focused()
            self.assertNotIn("Private receipt", page.content())
            self.assertEqual(self.writes.read_text().splitlines(), ["Ada 7 Atlas"])

    def test_success_buffered_before_account_change_cannot_restore_old_rows(self):
        with self.session(True) as context:
            page = self.open_book(context, 7)
            self.hold_result(page)
            self.submit(page, "Atlas", 303)
            page.wait_for_function("() => !!window.release", timeout=5000)
            self.switched.touch()
            with page.expect_response(
                lambda r: r.request.headers.get("x-hug-table") == "history"
            ) as denied:
                page.get_by_role("link", name="Refresh").press("Enter")
            self.assertEqual(denied.value.status, 409)
            table = page.get_by_role("table")
            expect(table).to_have_count(0)
            page.evaluate("() => window.release()")
            expect(page.locator("[data-success]")).to_have_text("Saved.")
            expect(page.locator(".announce")).to_have_text("Saved.")
            expect(table).to_have_count(0)
            self.assertNotIn("Private receipt", page.content())
            self.assertEqual(self.reads.read_text().splitlines(), ["Ada 7", "Ada 7"])
            page.reload()
            expect(table).to_contain_text("Lin 7 original")
            expect(table).not_to_contain_text("Atlas")
            self.assertEqual(self.writes.read_text().splitlines(), ["Ada 7 Atlas"])

    def test_buffered_success_refreshes_newer_rows_without_replaying_the_write(self):
        with self.session(True) as context:
            page = self.open_book(context, 7)
            self.hold_result(page)
            self.submit(page, "Atlas", 303)
            page.wait_for_function("() => !!window.release", timeout=5000)
            # Simulate another authorized writer before the manual refresh.
            with self.writes.open("a") as log:
                print("Ada 7 Later", file=log)
            refresh = page.get_by_role("link", name="Refresh")
            refresh.press("Enter")
            table = page.get_by_role("table")
            expect(table).to_contain_text("Ada 7 Later")
            with page.expect_response(
                lambda r: r.request.headers.get("x-hug-table") == "history"
            ) as refreshed:
                page.evaluate("() => window.release()")
            self.assertEqual(refreshed.value.status, 200)
            expect(page.locator(".announce")).to_have_text("Table refreshed.")
            expect(table).to_contain_text("Ada 7 Later")
            expect(page.get_by_text("Private receipt Ada 7")).to_be_visible()
            expect(refresh).to_be_focused()
            self.assertEqual(
                self.writes.read_text().splitlines(), ["Ada 7 Atlas", "Ada 7 Later"]
            )
