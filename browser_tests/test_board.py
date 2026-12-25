"""Drive the board over the installed dev server, including a second session."""

import os
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


class BoardTests(unittest.TestCase):
    def start_board(self, *, fail_read=False):
        temp = tempfile.TemporaryDirectory(prefix="hug board ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        board = Path(__file__).resolve().parents[1] / "examples/board/board.py"
        # Shorten polling and page size for the test. The failure variant
        # waits for a manual retry so it cannot recover from a background poll.
        source = board.read_text(encoding="utf-8")
        source = source.replace("refresh_every=30", "refresh_every=1").replace(
            "page_size=20", "page_size=1"
        )
        if fail_read:
            source = source.replace("refresh_every=1,", "").replace(
                "    page = posts.recent",
                "    from pathlib import Path\n"
                '    if Path("fail-read").exists():\n'
                '        raise RuntimeError("reader unavailable")\n'
                "    page = posts.recent",
            )
        (self.root / "board.py").write_text(source, encoding="utf-8")
        binary = shutil.which("hug")
        self.assertIsNotNone(
            binary, "Install the Hug wheel and activate its environment"
        )
        output = self.root / "url"
        self.log = self.root / "log"
        with output.open("wb") as out, self.log.open("wb") as err:
            self.process = subprocess.Popen(
                [binary, "dev", "board.py"],
                cwd=self.root,
                stdout=out,
                stderr=err,
                start_new_session=os.name != "nt",
            )
        self.addCleanup(self.stop)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and self.process.poll() is None:
            lines = output.read_text().splitlines()
            if lines and lines[0].startswith("http://127.0.0.1:"):
                self.url = lines[0]
                break
            time.sleep(0.05)
        else:
            self.fail(self.log.read_text())
        playwright = self.enterContext(sync_playwright())
        self.browser = playwright.chromium.launch()
        self.addCleanup(self.browser.close)

    def stop(self):
        if self.process.poll() is None:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(self.process.pid)], check=True
                )
            else:
                self.process.send_signal(signal.SIGINT)
                try:
                    self.assertEqual(
                        self.process.wait(timeout=8), 0, self.log.read_text()
                    )
                except subprocess.TimeoutExpired:
                    os.killpg(self.process.pid, signal.SIGKILL)
                    self.process.wait()
                    raise
            self.process.wait(timeout=5)
        if hasattr(self, "url"):
            with socket.socket() as probe:
                probe.settimeout(1)
                self.assertNotEqual(
                    probe.connect_ex(("127.0.0.1", urlsplit(self.url).port)), 0
                )

    def open_board(self, scripts, width):
        page = self.browser.new_page(
            java_script_enabled=scripts, viewport={"width": width, "height": 840}
        )
        page.goto(self.url)
        expect(page.get_by_role("heading", name="Post board")).to_be_visible()
        return page

    def test_without_scripts(self):
        self.start_board()
        self.exercise(self.open_board(False, 320), False)

    def test_retry_after_save_only_reads(self):
        self.start_board(fail_read=True)
        page = self.open_board(True, 320)
        page.get_by_label("Email").fill("reader@example.org")
        page.get_by_label("Text").fill("Saved once")
        failure = self.root / "fail-read"
        failure.touch()
        writes = []
        page.on(
            "request",
            lambda req: writes.append(req.url) if req.method == "POST" else None,
        )
        page.get_by_role("button", name="Create Post").click()
        expect(page.locator("[data-success]")).to_have_text("Saved.")
        retry = page.get_by_role("link", name="Retry")
        expect(retry).to_be_visible()
        failure.unlink()
        page.get_by_label("Text").fill("Another draft")
        retry.click()
        expect(page.get_by_role("table")).to_contain_text("Saved once")
        expect(page.get_by_label("Text")).to_have_value("Another draft")
        self.assertEqual(writes, [self.url])

    def test_two_sessions(self):
        self.start_board()
        author = self.open_board(True, 960)
        reader = self.open_board(True, 320)
        draft = reader.get_by_label("Text")
        draft.fill("Still editing")
        self.exercise(author, True)
        expect(reader.get_by_role("table")).to_contain_text("First post")
        expect(draft).to_have_value("Still editing")
        expect(draft).to_be_focused()
        expect(reader.get_by_label("Email")).to_have_value("")
        author.get_by_label("Email").fill("reader@example.org")
        author.get_by_label("Text").fill("Second post")
        author.get_by_role("button", name="Create Post").click()
        expect(reader.get_by_role("table")).to_contain_text("Second post")
        reader.get_by_role("link", name="Older").click()
        table = reader.get_by_role("table")
        expect(table).to_contain_text("First post")
        with reader.expect_response(
            lambda response: "x-hug-table" in response.request.headers
        ):
            pass
        expect(table).to_contain_text("First post")
        expect(draft).to_have_value("Still editing")
        reader.get_by_role("link", name="Newest").click()
        expect(table).to_contain_text("Second post")
        expect(draft).to_have_value("Still editing")

    def exercise(self, page, scripts):
        email = page.get_by_label("Email")
        text = page.get_by_label("Text")
        action = page.get_by_role("button", name="Create Post")
        email.fill("invalid")
        text.fill("   ")
        if scripts:
            expect(email).to_have_attribute("aria-invalid", "true")
            expect(text).to_have_attribute("aria-invalid", "true")
        with page.expect_response(
            lambda response: response.request.method == "POST"
        ) as invalid:
            action.click()
        self.assertEqual(invalid.value.status, 400)
        summary = page.get_by_role("region", name="Check your submission")
        expect(summary).to_be_focused()
        expect(summary.get_by_role("link")).to_have_count(2)
        expect(page.get_by_role("table")).to_have_count(0)
        email.fill("reader@example.org")
        text.fill("First post")
        with page.expect_response(
            lambda response: response.request.method == "POST"
        ) as saved:
            action.click()
        self.assertEqual(saved.value.status, 303)
        expect(page.get_by_role("table")).to_contain_text("First post")
        expect(email).to_have_value("reader@example.org")
        expect(text).to_have_value("")
        expect(text).to_be_focused()
        expect(text).not_to_have_attribute("aria-invalid", "true")
        expect(summary).to_have_count(0)
        self.assertNotIn("reader@example.org", page.get_by_role("table").inner_text())
        self.assertLessEqual(
            page.evaluate("document.documentElement.scrollWidth"),
            page.viewport_size["width"],
        )
        if path := os.environ.get("HUG_SCREENSHOTS"):
            page.screenshot(
                path=Path(path) / f"board-{page.viewport_size['width']}.png",
                full_page=True,
            )
        page.reload()
        expect(page.get_by_role("table")).to_contain_text("First post")
        expect(page.get_by_role("link", name="Older")).to_have_count(0)
