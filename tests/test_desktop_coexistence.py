"""Two live processes, one local public board. Opt in with HUG_COEXISTENCE=1."""

import inspect
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path

from test_runtime import HUG, server, server_process

BOARD = Path(__file__).resolve().parents[1] / "examples/board/board.py"


def _watch_writes():
    """Fixture hook in the two child processes. Never record SQL or change timeouts."""
    import os
    import sqlite3
    from pathlib import Path

    signals = Path.cwd().parent
    if not (signals / "concurrent").exists():
        return
    role = "native" if "HUG_BOARD_DRIVER" in os.environ else "web"
    connect = sqlite3.connect

    def observe(statement):
        if statement == "BEGIN IMMEDIATE":
            with (signals / (role + "-attempt")).open("ab") as marker:
                marker.write(b".")

    def traced(database, *args, **kwargs):
        connection = connect(database, *args, **kwargs)
        if Path(database).name == "board.sqlite3":
            connection.set_trace_callback(observe)
        return connection

    sqlite3.connect = traced


def _drive(signals):
    """Run inside the native CLI only. Files signal turns and never carry row data."""
    import traceback
    from pathlib import Path
    from time import monotonic

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QTableWidget

    app = QApplication.instance() or QApplication([])
    if app.platformName() != "offscreen":
        raise RuntimeError("Requires Qt's offscreen platform")
    events = Path(signals)

    def until(condition, timeout=5):
        deadline = monotonic() + timeout
        while not condition():
            if monotonic() >= deadline:
                raise TimeoutError("Native board did not reach the expected state")
            QTest.qWait(10)

    def exercise():
        (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
        table = window.findChild(QTableWidget, "recent_posts")
        email = window.findChild(QLineEdit, "email")
        text = window.findChild(QLineEdit, "text")

        def press(name):
            button = window.findChild(QPushButton, name)
            until(button.isEnabled)
            button.setFocus()
            QTest.keyClick(button, Qt.Key.Key_Space)

        def row(value):
            until(lambda: table.item(0, 1) and table.item(0, 1).text() == value)
            assert table.rowCount() == 1 and table.columnCount() == 2
            assert [table.horizontalHeaderItem(i).text() for i in range(2)] == [
                "Created",
                "Text",
            ]

        concurrent = (events / "concurrent").exists()
        if concurrent:
            until(lambda: table.rowCount() == 2)
            draft = window.findChild(QLineEdit, "query")
            QTest.keyClicks(draft, "Native draft")
        else:
            row("Second seed")
        QTest.keyClicks(email, "native@example.org")
        QTest.keyClicks(text, "From desktop")
        if concurrent:
            (events / "native-ready").touch()
            until((events / "start").exists, timeout=15)
        press("submit")
        if concurrent:
            until(lambda: text.text() == "" and table.rowCount() == 4, timeout=12)
            assert text.hasFocus() and email.text() == "native@example.org"
            assert draft.text() == "Native draft"
            assert table.columnCount() == 2
            assert {table.item(i, 1).text() for i in range(2)} == {
                "From desktop",
                "From browser",
            }
            window.close()
            return
        row("From desktop")
        assert text.hasFocus() and text.text() == ""
        assert email.text() == "native@example.org"
        press("recent_posts.older")
        row("Second seed")
        text.setFocus()
        QTest.keyClicks(text, "Native draft")
        (events / "native-saved").touch()
        until((events / "web-saved").exists, timeout=25)
        assert text.hasFocus()
        press("recent_posts.refresh")
        # Waiting for Older to re-enable distinguishes the completed read
        # from the identical row still on screen while the read is pending.
        until(window.findChild(QPushButton, "recent_posts.older").isEnabled)
        row("Second seed")
        press("recent_posts.newest")
        row("From browser")
        assert text.text() == "Native draft"
        assert email.text() == "native@example.org"
        window.close()

    def drive():
        if not any(
            w.isVisible() and w.inherits("QScrollArea") for w in app.topLevelWidgets()
        ):
            QTimer.singleShot(10, drive)
            return
        try:
            QTest.qWait(10)
            exercise()
        except Exception:  # noqa: BLE001 - carry callback failures to the parent
            traceback.print_exc()
            app.exit(1)
        else:
            (events / "finished").touch()
            app.quit()

    QTimer.singleShot(0, drive)
    return app


@unittest.skipUnless(
    os.environ.get("HUG_COEXISTENCE") == "1", "Requires Qt and Playwright"
)
class DesktopCoexistence(unittest.TestCase):
    def open_board(self, source, *, concurrent=False):
        from playwright.sync_api import sync_playwright

        from hug._browser_fixture import launch_browser

        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = temp / "project"
        package = root / "demo"
        package.mkdir(parents=True)
        (package / "board.py").write_text(source, encoding="utf-8")
        (package / "__init__.py").write_text(
            "import os\n"
            + inspect.getsource(_watch_writes)
            + "\n_watch_writes()\n"
            + inspect.getsource(_drive)
            + '\nif "HUG_BOARD_DRIVER" in os.environ:\n    _app = _drive(os.environ["HUG_BOARD_DRIVER"])\n',
            encoding="utf-8",
        )

        def run(*args):
            return json.loads(
                subprocess.check_output(
                    [HUG, "run", *args],
                    cwd=root,
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    timeout=10,
                )
            )

        for body in ("First seed", "Second seed"):
            run("create_post", "seed@example.org", body)
        if concurrent:
            (temp / "concurrent").touch()
        host = self.enterContext(server(root, "demo/board.py", dev=True))
        playwright = self.enterContext(sync_playwright())
        browser = launch_browser(playwright)
        self.addCleanup(browser.close)
        page = browser.new_page()
        page.set_default_timeout(5000)
        posts = []
        page.on(
            "request",
            lambda req: posts.append(req.url) if req.method == "POST" else None,
        )
        page.goto("http://" + host)
        self.temp, self.root = temp, root
        self.page, self.posts, self.cli = page, posts, run
        return page

    def start_native(self):
        temp, root = self.temp, self.root
        env = dict(
            os.environ,
            QT_QPA_PLATFORM="offscreen",
            HUG_PYTHON=os.environ.get("HUG_QT_PYTHON", sys.executable),
            HUG_BOARD_DRIVER=str(temp),
        )
        for name in ("DISPLAY", "WAYLAND_DISPLAY", "PYTHONOPTIMIZE"):
            env.pop(name, None)
        errors = temp / "stderr"
        process = self.enterContext(
            server_process(
                [HUG, "ui", "--native", "demo/board.py"],
                cwd=root,
                env=env,
                output=temp / "stdout",
                errors=errors,
            )
        )
        self.process = process
        self.errors = errors

    def wait_for(self, *markers, timeout=15):
        deadline = time.monotonic() + timeout
        while not all((self.temp / name).exists() for name in markers):
            if self.process.poll() is not None or time.monotonic() > deadline:
                self.fail(
                    f"Waiting for {markers}: {self.errors.read_text(errors='replace')}"
                )
            self.page.wait_for_timeout(20)

    def finish(self):
        self.assertEqual(
            self.process.wait(timeout=12), 0, self.errors.read_text(errors="replace")
        )
        self.assertTrue((self.temp / "finished").exists())
        self.assertEqual(len(self.posts), 1)
        rows = self.cli("recent_posts", "--limit", "100")["items"]
        for row in rows:
            self.assertEqual(set(row), {"created", "text"})
        return [row["text"] for row in rows]

    def test_board(self):
        from playwright.sync_api import expect

        source = BOARD.read_text(encoding="utf-8")
        # No timer may mask a missing refresh_on connection.
        source = source.replace("page_size=20", "page_size=1").replace(
            "refresh_every=30,", ""
        )
        self.assertNotIn("refresh_every", source)
        page = self.open_board(source)
        table = page.get_by_role("table")
        email = page.get_by_label("Email")
        text = page.get_by_label("Text")
        expect(table).to_contain_text("Second seed")
        page.get_by_role("link", name="Older").press("Enter")
        expect(table).to_contain_text("First seed")
        older_url = page.url
        email.fill("web@example.org")
        text.fill("From browser")

        self.start_native()
        self.wait_for("native-saved")
        expect(text).to_be_focused()
        with page.expect_response(
            lambda r: "x-hug-table" in r.request.headers
        ) as refreshed:
            page.get_by_role("link", name="Refresh").press("Enter")
        self.assertEqual(refreshed.value.status, 200)
        expect(page.locator(".announce")).to_have_text("Table refreshed.")
        self.assertEqual(page.url, older_url)
        expect(table).to_contain_text("First seed")
        page.get_by_role("link", name="Newest").press("Enter")
        expect(table).to_contain_text("From desktop")
        expect(text).to_have_value("From browser")
        expect(email).to_have_value("web@example.org")
        page.get_by_role("button", name="Create Post").press("Enter")
        expect(table).to_contain_text("From browser")
        expect(text).to_have_value("")
        expect(text).to_be_focused()
        expect(email).to_have_value("web@example.org")
        expect(table.get_by_role("columnheader")).to_have_text(["Created", "Text"])
        self.assertNotIn("@example.org", table.inner_text())
        (self.temp / "web-saved").touch()
        self.assertEqual(
            self.finish(), ["From browser", "From desktop", "Second seed", "First seed"]
        )

    @unittest.skipUnless(os.name == "posix", "POSIX local SQLite trial")
    def test_overlapping_writers_and_polling(self):
        from playwright.sync_api import expect

        source = BOARD.read_text(encoding="utf-8")
        source = source.replace("refresh_every=30", "refresh_every=1").replace(
            "refresh_on=composer.success,", ""
        )
        self.assertNotIn("refresh_on", source)
        source = source.replace(
            "@hug.page", "def lookup(query: str):\n    return query\n\n\n@hug.page"
        )
        source = source.replace(
            "        composer,", "        composer,\n        hug.form(lookup),"
        )
        page = self.open_board(source, concurrent=True)
        table = page.get_by_role("table")
        expect(table).to_contain_text("Second seed")
        draft = page.get_by_label("Query")
        draft.fill("Browser draft")
        email = page.get_by_label("Email")
        email.fill("web@example.org")
        text = page.get_by_label("Text")
        text.fill("From browser")
        self.start_native()
        self.wait_for("native-ready")

        # Both clients reach SQLite while our independent connection holds
        # the writer reservation. SQLite still serializes the actual commits.
        with closing(sqlite3.connect(self.root / "board.sqlite3")) as lock:
            lock.execute("BEGIN IMMEDIATE")
            (self.temp / "start").touch()
            page.get_by_role("button", name="Create Post").press("Enter")
            self.wait_for("native-attempt", "web-attempt", timeout=3)
            self.assertEqual(
                lock.execute("SELECT count(*) FROM hug_records").fetchone(), (2,)
            )
            lock.rollback()

        expect(text).to_have_value("")
        expect(text).to_be_focused()
        with page.expect_response(
            lambda r: "x-hug-table" in r.request.headers
        ) as polled:
            pass
        self.assertEqual(polled.value.status, 200)
        expect(table).to_contain_text("From desktop")
        expect(table).to_contain_text("From browser")
        expect(email).to_have_value("web@example.org")
        expect(text).to_be_focused()
        expect(draft).to_have_value("Browser draft")
        self.assertNotIn("@example.org", table.inner_text())
        rows = self.finish()
        self.assertCountEqual(rows[:2], ["From desktop", "From browser"])
        self.assertEqual(rows[2:], ["Second seed", "First seed"])
        for role in ("native", "web"):
            self.assertEqual((self.temp / (role + "-attempt")).read_bytes(), b".")
