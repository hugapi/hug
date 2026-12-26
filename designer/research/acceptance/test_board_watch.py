"""Watch a visually authored 20-row board at the real 30-second interval."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote_plus, urlencode

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_creation import BOARD_PAGE, POSTS, form
from test_runtime import HUG, SUFFIX, request, server

ENTRY = (
    BOARD_PAGE.replace(b"composer", b"create_post_form")
    .replace(b'"Share"', b'"Share a post"')
    .replace(b'"Post board"', b'"Neighborhood board"')
    .replace(b"page_size=2,", b"page_size=20,")
)
# The observer prepares this failure fixture separately. Remove one marker to
# fail just the first table read after a write, leaving the application intact.
RETRY = POSTS.replace(
    b"    return posts.recent",
    b"""    from pathlib import Path
    flag = Path("fail-once")
    if flag.exists():
        flag.unlink()
        raise RuntimeError("observer-only failure")
    return posts.recent""",
)
EMAIL = "writer@example.org"
DRAFT = "A note still in progress"


def author_board(root, browser, hug, python):
    """Build the tutorial page from a disposable copy of posts.py."""
    with (
        server(root, hug, "design", ".", "--no-open", python=python) as local,
        browser.new_page() as page,
    ):
        page.set_default_timeout(5000)
        page.goto(local.geturl())
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("button", name="New page").press("Enter")
        dialog.get_by_label("Page heading").fill("Neighborhood board")
        create = dialog.get_by_role("button", name="Create draft")
        expect(create).to_be_enabled()
        create.press("Enter")
        page.get_by_role("button", name="Add form · create_post in posts.py").press(
            "Enter"
        )
        page.get_by_label("Button caption").fill("Share a post")
        page.get_by_role("checkbox", name="text", exact=True).check()
        page.get_by_label("Focus on success").select_option("text")
        page.get_by_role("button", name="Add table · recent_posts in posts.py").press(
            "Enter"
        )
        dialog.get_by_label("Public columns").fill("created, text")
        dialog.get_by_role("button", name="Add table", exact=True).press("Enter")
        page.get_by_label("Refresh after").select_option("create_post_form")
        page.locator("#prop-refresh_every").fill("30")
        page.keyboard.press("Control+s")
        expect(dialog.locator("pre")).to_contain_text("refresh_every=30")
        expect(dialog.locator("pre")).not_to_contain_text("_email")
        expect(dialog).to_contain_text("No access provider")
        if (root / "app.py").exists():
            raise AssertionError("The page was written before review.")
        dialog.get_by_role("checkbox").check()
        dialog.get_by_role("button", name="Save changes").press("Enter")
        expect(page.locator("#function")).to_have_text("home")


class BoardWatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]
        cls.hug = Path(cls.worker).with_name("hug" + SUFFIX)
        if cls.hug.read_bytes() != HUG.read_bytes():
            raise RuntimeError("Install matching Hug wheels.")
        subprocess.run(
            [
                cls.worker,
                "-IB",
                "-c",
                "import hug, importlib.util; assert importlib.util.find_spec('hug_studio') is None",
            ],
            check=True,
            timeout=10,
        )
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch()
        cls.addClassCleanup(cls.browser.close)
        cls.reader = getattr(
            driver, os.environ.get("GUIBUILDER_BOARD_READER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.reader.close)

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Board watch "))
        )
        self.source = self.root / "posts.py"
        self.source.write_bytes(POSTS)
        self.entry = self.root / "app.py"
        self.database = self.root / "board.sqlite3"

    def author(self):
        if native := os.environ.get("HUG_STUDIO_BOARD_QT_PYTHON"):
            generated = subprocess.run(
                [
                    native,
                    "-IB",
                    Path(__file__).with_name("native_board.py"),
                    "--compose-tutorial",
                ],
                check=False,
                capture_output=True,
                timeout=30,
                env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
            )
            self.assertEqual(generated.returncode, 0, generated.stderr)
            self.assertEqual(generated.stdout, ENTRY)
            self.entry.write_bytes(generated.stdout)
        else:
            author_board(self.root, self.browser, HUG, sys.executable)
        self.assertEqual(self.entry.read_bytes(), ENTRY)
        self.assertEqual(self.source.read_bytes(), POSTS)
        self.assertFalse(self.database.exists())

    def run_board(self, expected=POSTS):
        self.assertEqual(self.entry.read_bytes(), ENTRY)
        self.assertEqual(self.source.read_bytes(), expected)
        return server(self.root, self.hug, "dev", "app.py", python=self.worker)

    def open_page(self, browser, url, scripts=True, width=960):
        page = self.enterContext(
            browser.new_page(
                java_script_enabled=scripts, viewport={"width": width, "height": 840}
            )
        )
        page.set_default_timeout(6000)
        self.assertEqual(page.goto(url.geturl()).status, 200)
        return page

    def post(self, page, text, status=303):
        page.get_by_label("Text").fill(text)
        with page.expect_response(lambda r: r.request.method == "POST") as sent:
            page.get_by_role("button", name="Share a post").press("Enter")
        self.assertEqual(sent.value.status, status)

    def validate(self, page, scripts):
        email = page.get_by_label("Email")
        text = page.get_by_label("Text")
        expect(page.locator(".issue")).to_have_count(0)
        email.fill("not-email")
        text.fill("   ")
        if scripts:
            for field in (email, text):
                expect(field).to_have_attribute("aria-invalid", "true")
        self.post(page, "   ", 400)
        errors = page.get_by_role("region", name="Check your submission")
        expect(errors).to_be_focused()
        expect(errors.get_by_role("link")).to_have_count(2)
        expect(email).to_have_value("not-email")
        expect(text).to_have_value("   ")
        self.assertFalse(self.database.exists())

    def reader_output(self, *args):
        raw = subprocess.run(
            [self.hug, "run", "recent_posts", *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=self.worker),
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
        self.assertNotIn(EMAIL, raw)
        result = json.loads(raw)
        for item in result["items"]:
            self.assertEqual(set(item), {"created", "text"})
            self.assertIn("+00:00", item["created"])
        return result

    def test_busy_before_write_keeps_draft_until_deliberate_submission(self):
        # The developer adds a capacity decision to the existing writer.
        limited = POSTS.replace(
            b"    posts.add(",
            b'    from pathlib import Path\n    if Path("paused").exists():\n'
            b"        raise hug.Busy()\n    posts.add(",
        )
        self.source.write_bytes(limited)
        paused = self.root / "paused"
        paused.touch()
        author_board(self.root, self.browser, HUG, sys.executable)
        self.assertFalse(self.database.exists())
        with self.run_board(limited) as url:
            writer = self.open_page(self.reader, url, width=320)
            posts = []
            writer.on(
                "request", lambda r: posts.append(r.url) if r.method == "POST" else None
            )
            writer.get_by_label("Email").fill(EMAIL)
            self.post(writer, DRAFT, 503)
            notice = writer.get_by_role("region", name="Temporarily unavailable")
            expect(notice).to_be_focused()
            expect(writer.get_by_label("Email")).to_have_value(EMAIL)
            expect(writer.get_by_label("Text")).to_have_value(DRAFT)
            expect(writer.locator('[aria-invalid="true"]')).to_have_count(0)
            self.assertEqual(self.reader_output()["items"], [])
            self.assertEqual(len(posts), 1)
            paused.unlink()
            writer.get_by_role("button", name="Share a post").press("Enter")
            expect(writer.locator("tbody tr")).to_have_count(1)
            expect(writer.locator("tbody")).to_contain_text(DRAFT)
            expect(writer.get_by_label("Text")).to_have_value("")
            expect(writer.get_by_label("Text")).to_be_focused()
            expect(writer.get_by_label("Email")).to_have_value(EMAIL)
            self.assertEqual(len(posts), 2)
            self.assertEqual(
                [r["text"] for r in self.reader_output()["items"]], [DRAFT]
            )

    def test_real_poll_preserves_newest_and_older_drafts(self):
        self.author()
        with self.run_board() as url:
            writer = self.open_page(self.browser, url)
            self.validate(writer, True)
            self.validate(self.open_page(self.reader, url, False, 320), False)
            writer.get_by_label("Email").fill(EMAIL)
            self.post(writer, "First note")
            expect(writer.locator("tbody")).to_contain_text("First note")
            expect(writer.get_by_label("Email")).to_have_value(EMAIL)
            self.assertNotIn(EMAIL, writer.locator("tbody").inner_html())
            text = writer.get_by_label("Text")
            expect(text).to_have_value("")
            expect(text).to_be_focused()
            expect(
                writer.locator('.issue,[aria-invalid="true"],.errors')
            ).to_have_count(0)
            writer.reload()
            expect(writer.locator("tbody tr")).to_have_count(1)
        with self.run_board() as url:
            initial, fields, headers = form(url, "/")
            self.assertIn("First note", initial)
            self.assertNotIn(EMAIL, initial)
            for number in range(1, 21):
                content = urlencode(fields | {"email": EMAIL, "text": f"Note {number}"})
                request(url, "/", content, headers, 303)
            first = self.reader_output()
            last = self.reader_output("--cursor", first["next_cursor"])
            names = [f"Note {i}" for i in range(20, 0, -1)]
            self.assertEqual([x["text"] for x in first["items"]], names)
            self.assertEqual([x["text"] for x in last["items"]], ["First note"])
            self.watch(url, names)

    def watch(self, url, names):
        writer = self.open_page(self.browser, url)
        writer.get_by_label("Email").fill(EMAIL)
        newest = self.open_page(self.reader, url, width=320)
        older = self.open_page(self.browser, url, width=320)
        plain = self.open_page(self.reader, url, False, 320)
        expect(newest.locator("[data-hug-table]")).to_have_attribute(
            "data-seconds", "30"
        )
        expect(newest.locator("tbody td:last-child")).to_have_text(names)
        older.get_by_role("link", name="Older").press("Enter")
        expect(older.locator("tbody td:last-child")).to_have_text(["First note"])
        position = older.url
        self.assertIn("cursor.recent_posts", position)
        reads = []
        for page in (newest, older, plain):
            page.context.on(
                "request", lambda r: reads.append((r.method, r.url, r.post_data))
            )
            page.get_by_label("Email").fill("draft@example.org")
            page.get_by_label("Text").fill(DRAFT)
        editors = [p.get_by_label("Text").element_handle() for p in (newest, older)]
        previous = older.locator("[data-hug-table]").element_handle()

        def poll(response):
            return response.request.headers.get("x-hug-table") == "recent_posts"

        with (
            newest.expect_response(poll, timeout=45000) as incoming,
            older.expect_response(poll, timeout=45000) as history,
        ):
            self.post(writer, "Incoming note")
            expect(writer.locator("tbody")).to_contain_text("Incoming note")
            with plain.context.expect_page() as other:
                plain.get_by_role("link", name="Check updates in a new tab").press(
                    "Enter"
                )
            expect(other.value.locator("tbody")).to_contain_text("Incoming note")
            expect(other.value.get_by_label("Text")).to_have_value("")
            expect(other.value.get_by_label("Email")).to_have_value("")
            self.assertNotIn(EMAIL, other.value.content())
            other.value.close()
        for response in (incoming.value, history.value):
            self.assertEqual(response.status, 200)
            self.assertNotIn(EMAIL, response.text())
            self.assertNotIn("<form", response.text())
        expect(newest.locator("tbody td:last-child")).to_have_text(
            ["Incoming note", *names[:-1]]
        )
        previous.wait_for_element_state("hidden")
        expect(older.locator("tbody td:last-child")).to_have_text(["First note"])
        self.assertEqual(older.url, position)
        for editor in editors:
            self.assertTrue(editor.evaluate("field => field.isConnected"))
        for page in (newest, older, plain):
            self.assertNotIn(EMAIL, page.content())
            expect(page.get_by_label("Email")).to_have_value("draft@example.org")
            expect(page.get_by_label("Text")).to_have_value(DRAFT)
            if page != plain:
                expect(page.get_by_label("Text")).to_be_focused()
        for method, link, body in reads:
            self.assertEqual(method, "GET")
            self.assertIsNone(body)
            self.assertNotIn("draft", link)
            self.assertNotIn(DRAFT, unquote_plus(link))
        older.get_by_role("link", name="Newest").press("Enter")
        expect(older.locator("tbody")).to_contain_text("Incoming note")
        expect(older.get_by_label("Text")).to_have_value(DRAFT)

    def test_success_then_one_read_failure_never_replays_write(self):
        self.entry.write_bytes(ENTRY)
        self.source.write_bytes(RETRY)
        with self.run_board(RETRY) as url:
            author = self.open_page(self.browser, url, width=320)
            author.get_by_label("Email").fill(EMAIL)
            failure = self.root / "fail-once"
            failure.touch()
            writes = []
            author.on(
                "request",
                lambda r: writes.append(r.method) if r.method == "POST" else None,
            )
            self.post(author, "Saved once")
            expect(author.locator("[data-success]")).to_have_text("Saved.")
            retry = author.get_by_role("link", name="Retry")
            expect(retry).to_be_visible()
            self.assertFalse(failure.exists())
            self.assertNotIn("observer-only failure", author.content())
            author.get_by_label("Text").fill(DRAFT)
            retry.press("Enter")
            expect(author.locator("tbody td:last-child")).to_have_text(["Saved once"])
            expect(author.get_by_label("Text")).to_have_value(DRAFT)
            self.assertEqual(writes, ["POST"])
            self.assertEqual(
                [item["text"] for item in self.reader_output()["items"]], ["Saved once"]
            )

    def test_two_editors_watch_conflicting_headings_and_sibling_changes(self):
        self.entry.write_bytes(ENTRY)
        with server(
            self.root, HUG, "design", "app.py:home", "--no-open", python=sys.executable
        ) as editor:
            first = self.open_page(self.browser, editor)
            second = self.open_page(self.reader, editor)
            for page, title in ((first, "Dispatches"), (second, "Field updates")):
                page.locator('#tree [data-key="0.0"]').press("Enter")
                page.get_by_role("button", name="Edit layout").press("Enter")
                page.locator("#prop-text").fill(title)
                expect(page.frame_locator("#preview").locator("h1")).to_have_text(title)
            first.keyboard.press("Control+s")
            first.get_by_role("button", name="Save changes").press("Enter")
            expected = ENTRY.replace(b"Neighborhood board", b"Dispatches")
            expect(second.locator("#compare")).to_be_visible(timeout=8000)
            self.assertEqual(self.entry.read_bytes(), expected)
            second.locator("#compare").press("Enter")
            dialog = second.get_by_role("dialog")
            for title in ("Dispatches", "Field updates"):
                expect(dialog).to_contain_text(title)
            dialog.get_by_role("button", name="Keep draft").press("Enter")
            expect(second.locator("#prop-text")).to_have_value("Field updates")
            second.locator("#compare").press("Enter")
            dialog.get_by_role("button", name="Discard draft and reopen").press("Enter")
            expect(second.frame_locator("#preview").locator("h1")).to_have_text(
                "Dispatches"
            )
            self.assertEqual(self.entry.read_bytes(), expected)
            # Only the imported post module changes. Both editors have clean layouts.
            stamp = self.source.stat()
            changed = POSTS.replace(b"Share a message.", b"Write a message.")
            self.assertNotEqual(changed, POSTS)
            self.source.write_bytes(changed)
            os.utime(self.source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            for page in (first, second):
                expect(page.locator("#status")).to_have_text(
                    "Reloaded from disk", timeout=8000
                )
                expect(page.frame_locator("#preview").locator("h1")).to_have_text(
                    "Dispatches"
                )
        self.assertEqual(self.entry.read_bytes(), expected)
        self.assertEqual(self.source.read_bytes(), changed)
        self.assertFalse(self.database.exists())


if __name__ == "__main__":
    unittest.main()
