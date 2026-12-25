"""A temporary refusal leaves a keyboard path to deliberate resubmission."""

import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

if __package__:
    from .dev_server import DevServerTests
    from .test_shipping import ui_server
else:
    from dev_server import DevServerTests
    from test_shipping import ui_server

GUIDE = Path(__file__).resolve().parents[1] / "research/busy.md"
APP = GUIDE.read_text(encoding="utf-8").split("```python\n")[1].split("```")[0]
MESSAGE = "The application is busy. Wait a moment, then submit again."

COMPOSED = """
def save_note(note: str):
    raise AssertionError("Unrelated form submitted")

def recent():
    with Path("reads").open("a") as log:
        print("read", file=log)
    return [{"state": "Placed" if Path("orders").exists() else "No orders"}]

@hug.page("/")
def home():
    order = hug.form(reserve, clear_on_success=["title"], focus_on_success="title")
    return hug.column(order, hug.table(recent, columns=["state"], refresh_on=order.success), hug.form(save_note))
"""

UPLOAD = """
from typing import Annotated

def attach(title: str, document: Annotated[bytes, hug.File(max_bytes=32)]):
    return reserve(title)
"""


def visit(browser, url, scripts):
    page = browser.new_page(
        java_script_enabled=scripts, viewport={"width": 320, "height": 640}
    )
    page.set_default_timeout(5000)
    if scripts:
        page.clock.install()
    posts = []
    page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
    page.goto(url)
    return page, posts


def submit(page, button):
    with page.expect_response(lambda r: r.request.method == "POST") as response:
        button.press("Enter")
    return response.value.status


def check_refusal(page, title, *, scripts=False):
    summary = page.get_by_role("region", name="Temporarily unavailable")
    expect(summary).to_be_focused()
    expect(summary).to_contain_text(MESSAGE)
    expect(page.locator("[aria-invalid=true]")).to_have_count(0)
    expect(title).to_have_value("Atlas")
    if scripts:
        page.clock.fast_forward(60_000)
    page.keyboard.press("Tab")
    expect(title).to_be_focused()
    return summary


class BusyPage(DevServerTests):
    def test_explicit_retry_alone_clears_the_draft_and_updates_the_table(self):
        self.start_dev(APP + COMPOSED)
        paused, orders, reads = (
            self.root / name for name in ("paused", "orders", "reads")
        )
        for scripts in (False, True):
            with self.subTest(scripts=scripts):
                paused.touch()
                orders.unlink(missing_ok=True)
                reads.unlink(missing_ok=True)
                page, posts = visit(self.browser, self.url, scripts)
                table = page.get_by_role("table")
                expect(table).to_contain_text("No orders")
                note = page.get_by_role("textbox", name="Note")
                note.fill("Keep editing")
                title = page.get_by_label("Title")
                title.fill("Atlas")
                copies = page.get_by_label("Copies")
                copies.fill("3")
                reserve = page.get_by_role("button", name="Reserve")
                self.assertEqual(submit(page, reserve), 503)
                paused.unlink()
                check_refusal(page, title, scripts=scripts)
                expect(copies).to_have_value("3")
                expect(page.locator("[data-success]")).to_have_count(0)
                if scripts:
                    expect(note).to_have_value("Keep editing")
                    expect(table).to_contain_text("No orders")
                else:
                    expect(table).to_have_count(0)
                self.assertFalse(orders.exists())
                self.assertEqual(reads.read_text().splitlines(), ["read"])
                self.assertEqual(posts, [self.url])
                self.assertEqual(submit(page, reserve), 303)
                expect(table).to_contain_text("Placed")
                expect(page.locator("[data-success]")).to_contain_text("Reserved")
                expect(title).to_be_focused()
                expect(title).to_have_value("")
                self.assertEqual(orders.read_text().splitlines(), ["3 Atlas"])
                self.assertEqual(reads.read_text().splitlines(), ["read", "read"])
                self.assertEqual(posts, [self.url, self.url])
                page.close()


class BusyStandalone(unittest.TestCase):
    def test_upload_requires_a_fresh_selection_but_retains_other_fields(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "app.py").write_text(APP + UPLOAD, encoding="utf-8")
        paused = root / "paused"
        paused.touch()
        url = self.enterContext(ui_server(root, target="attach"))
        browser = launch_browser(self.enterContext(sync_playwright()))
        self.addCleanup(browser.close)
        page, posts = visit(browser, url, False)
        title = page.get_by_label("Title")
        title.fill("Atlas")
        picker = page.locator('input[type="file"]')
        file = {
            "name": "private-name.txt",
            "mimeType": "text/plain",
            "buffer": b"private-content",
        }
        picker.set_input_files(file)
        button = page.get_by_role("button", name="Attach")
        self.assertEqual(submit(page, button), 503)
        paused.unlink()
        summary = check_refusal(page, title)
        expect(summary).to_contain_text("Select the file again")
        expect(picker).to_have_value("")
        self.assertNotIn("private-name", page.content())
        self.assertNotIn("private-content", page.content())
        self.assertEqual(posts, [url])
        self.assertFalse((root / "orders").exists())
        page.keyboard.press("Tab")
        expect(picker).to_be_focused()
        picker.set_input_files(file)
        self.assertEqual(submit(page, button), 200)
        expect(page.locator("#hug-result")).to_have_text("Reserved")
        self.assertEqual(posts, [url, url])
        self.assertEqual((root / "orders").read_text().splitlines(), ["1 Atlas"])
