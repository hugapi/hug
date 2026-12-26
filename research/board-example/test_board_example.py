"""A single reviewed board example on an installed native and web renderer."""

import importlib
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from hug._async import AsyncBridge
from hug._browser_fixture import launch_browser

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
with patch.object(sys, "path", [str(PROJECT / "tests"), *sys.path]):
    import test_web_command
    from test_runtime import HUG

CASE = json.loads((HERE / "post.json").read_text(encoding="utf-8"))


class BoardExample(unittest.TestCase):
    launch = test_web_command.WebCommand.launch

    def setUp(self):
        test_web_command.WebCommand.setUp(self)
        shutil.copyfile(PROJECT / "examples/board/board.py", self.root / "board.py")
        self.assertFalse((self.root / "board.sqlite3").exists())

    def check_store(self, expected):
        # A separate, read-only function invocation checks the committed state.
        data = subprocess.check_output(
            [HUG, "run", "board.py:recent_posts", "--limit", "2"],
            cwd=self.root,
            env=self.env,
            timeout=5,
            stderr=subprocess.PIPE,
        )
        rows = json.loads(data)["items"]
        for row in rows:
            self.assertEqual(set(row), {"created", "text"})
        self.assertEqual([row["text"] for row in rows], expected)

    def check_success(self, **observed):
        self.assertEqual(observed, CASE["after_submit"])
        self.check_store(CASE["after_submit"]["messages"])

    def test_web(self):
        self.web(scripts=True)

    def test_web_without_scripts(self):
        self.web(scripts=False)

    def web(self, scripts):
        from playwright.sync_api import expect, sync_playwright

        with (
            self.launch("web", "--no-open", "board.py") as host,
            sync_playwright() as playwright,
            launch_browser(playwright) as browser,
            browser.new_context(java_script_enabled=scripts) as context,
        ):
            page = context.new_page()
            posts = []
            page.on(
                "request", lambda r: posts.append(r.url) if r.method == "POST" else None
            )
            page.goto(f"http://{host}/")
            expect(page.get_by_role("heading", name="Post board")).to_be_visible()
            fields = {name: page.get_by_label(name.title()) for name in CASE["draft"]}
            for name, field in fields.items():
                field.fill(CASE["draft"][name])
            self.assertEqual(posts, [])
            self.check_store([])
            with page.expect_response(lambda r: r.request.method == "POST") as saved:
                page.get_by_role("button", name="Create Post").press("Enter")
            self.assertEqual(saved.value.status, 303)
            table = page.get_by_role("table")
            expect(table).to_be_visible()
            expect(fields["text"]).to_be_focused()
            expect(fields["text"]).not_to_have_attribute("aria-invalid", "true")
            self.assertNotIn(CASE["draft"]["email"], table.inner_text())
            self.assertEqual(len(posts), 1)
            self.check_success(
                email=fields["email"].input_value(),
                text=fields["text"].input_value(),
                focus=page.locator(":focus").get_attribute("name"),
                columns=table.get_by_role("columnheader").all_inner_texts(),
                messages=table.locator("tbody tr td:nth-child(2)").all_inner_texts(),
            )

    def test_native(self):
        from PySide6.QtCore import Qt, QThreadPool
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import (
            QApplication,
            QLabel,
            QLineEdit,
            QPushButton,
            QTableWidget,
        )

        from hug._desktop_page import build_page

        self.enterContext(patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"))
        app = QApplication.instance() or QApplication([])
        self.assertEqual(app.platformName(), "offscreen")
        self.enterContext(chdir(self.root))
        self.enterContext(patch.object(sys, "path", [str(self.root), *sys.path]))
        self.assertNotIn("board", sys.modules)
        board = importlib.import_module("board")
        self.addCleanup(sys.modules.pop, "board")
        bridge = self.enterContext(AsyncBridge())
        self.addCleanup(QThreadPool.globalInstance().waitForDone, 5000)
        window = build_page(board.home, bridge)
        self.addCleanup(window.close)

        def wait_for(check):
            deadline = time.monotonic() + 5
            while not check():
                if time.monotonic() >= deadline:
                    self.fail("The native board did not reach the expected state.")
                QTest.qWait(10)

        window.show()
        table = window.findChild(QTableWidget, "recent_posts")
        status = window.findChild(QLabel, "recent_posts.status")
        wait_for(lambda: status.text() == "No entries yet.")
        fields = {name: window.findChild(QLineEdit, name) for name in CASE["draft"]}
        description = fields["text"].accessibleDescription()
        for name, field in fields.items():
            field.setFocus()
            QTest.keyClicks(field, CASE["draft"][name])
        self.assertEqual(table.rowCount(), 0)
        self.check_store([])
        submit = window.findChild(QPushButton, "submit")
        submit.setFocus()
        QTest.keyClick(submit, Qt.Key.Key_Space)
        # This must arrive before the board's 30-second polling interval.
        wait_for(lambda: table.rowCount() and fields["text"].hasFocus())
        self.assertEqual(fields["text"].accessibleDescription(), description)
        self.check_success(
            email=fields["email"].text(),
            text=fields["text"].text(),
            focus=app.focusWidget().objectName(),
            columns=[
                table.horizontalHeaderItem(i).text() for i in range(table.columnCount())
            ],
            messages=[table.item(i, 1).text() for i in range(table.rowCount())],
        )
