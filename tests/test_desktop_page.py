"""Exercise trusted public pages on Qt's offscreen platform, without a server."""

import importlib
import importlib.util
import os
import shutil
import sys
import tempfile
import time
import unittest
from contextlib import chdir
from functools import partial
from pathlib import Path
from typing import Literal
from unittest.mock import patch

import hug
import test_generated_app
from hug._async import AsyncBridge

BOARD = Path(__file__).resolve().parents[1] / "examples/board/board.py"


def scoped(*, _book_id):
    raise AssertionError("Do not invoke a bound reader")


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires PySide6")
class DesktopPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtCore import QThreadPool

        from hug import _desktop_page

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.qt = QtWidgets
        cls.desktop = _desktop_page
        cls.pool = QThreadPool.globalInstance()

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(chdir(self.root))
        self.enterContext(patch.object(sys, "path", [str(self.root), *sys.path]))
        self.bridge = self.enterContext(AsyncBridge())
        self.addCleanup(self.pool.waitForDone, 5000)

    def load(self, name):
        previous = sys.modules.pop(name, None)
        if previous is not None:
            self.addCleanup(sys.modules.__setitem__, name, previous)
        self.addCleanup(sys.modules.pop, name, None)
        return importlib.import_module(name)

    def until(self, check):
        deadline = time.monotonic() + 5
        while not check():
            if time.monotonic() >= deadline:
                self.fail("Qt did not reach the expected state")
            self.app.processEvents()
            time.sleep(0.01)

    def show(self, factory):
        widget = self.desktop.build_page(factory, self.bridge)
        self.addCleanup(widget.deleteLater)
        self.addCleanup(widget.close)
        widget.show()
        return widget

    def test_existing_page_adapter_uses_declared_columns_and_continuation(self):
        from test_table_adapters import library

        (self.root / "shelves.py").write_text(library(), encoding="utf-8")
        window = self.show(self.load("shelves").library)
        table = window.findChild(self.qt.QTableWidget, "books")
        older = window.findChild(self.qt.QPushButton, "books.older")
        self.until(lambda: table.rowCount() == 1 and older.isEnabled())
        self.assertEqual(table.columnCount(), 1)
        self.assertEqual(table.item(0, 0).text(), "The Odyssey")
        older.click()
        self.until(
            lambda: table.item(0, 0) and table.item(0, 0).text() == "The Histories"
        )
        self.assertFalse(older.isEnabled())

    def test_workshop_both_writers_refresh_and_stale_quantity_focuses_revision(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        source = (
            Path(__file__).resolve().parents[1] / "examples/workshop/journal/file.py"
        )
        shutil.copy(source, self.root / "journal.py")
        journal = self.load("journal")
        window = self.show(journal.workshop)
        window.activateWindow()
        table = window.findChild(self.qt.QTableWidget, "recent")
        task = window.findChild(self.qt.QComboBox, "task")
        quantity = window.findChild(self.qt.QLineEdit, "quantity")
        note = window.findChild(self.qt.QLineEdit, "note")
        entry = window.findChild(self.qt.QLineEdit, "entry")
        revision = window.findChild(self.qt.QLineEdit, "revision")
        replacement = window.findChild(self.qt.QLineEdit, "new_quantity")
        buttons = {
            button.text(): button
            for button in window.findChildren(self.qt.QPushButton, "submit")
        }
        record = buttons["Record activity"]
        correct = buttons["Correct quantity"]

        def press(button):
            button.setFocus()
            QTest.keyClick(button, Qt.Key.Key_Space)

        def row():
            return [table.item(0, i).text() for i in range(table.columnCount())]

        self.until(lambda: window.isActiveWindow() and not table.parentWidget().loading)
        self.assertEqual(table.rowCount(), 0)
        task.setCurrentText("Sand")
        quantity.setText("3")
        note.setText("Birch")
        ago = window.findChild(self.qt.QLineEdit, "minutes_ago")
        ago.setText("30")
        press(record)
        self.until(lambda: table.rowCount() == 1)
        before = row()
        self.assertEqual(before[:2], ["1", "1"])
        self.assertTrue(before[2])
        self.assertEqual(before[3:], ["Sand", "3", "Birch"])
        self.assertEqual(note.text(), "")
        self.assertEqual(ago.text(), "0")
        saved = journal.entries.get(1).record
        self.assertEqual((saved.recorded - saved.occurred).total_seconds(), 1800)
        self.assertEqual(
            before[2], saved.occurred.astimezone().strftime("%b %d · %H:%M %Z")
        )

        note.setText("Draft")
        entry.setText("1")
        revision.setText("1")
        replacement.setText("4")
        press(correct)
        self.until(lambda: table.item(0, 1) and table.item(0, 1).text() == "2")
        expected = before[:]
        expected[1], expected[4] = "2", "4"
        self.assertEqual(row(), expected)
        self.assertEqual(note.text(), "Draft")

        replacement.setText("5")
        press(correct)
        self.until(lambda: correct.isEnabled() and revision.hasFocus())
        self.assertIn("Refresh Recent", revision.accessibleDescription())
        self.assertEqual(replacement.text(), "5")
        self.assertEqual(note.text(), "Draft")
        self.assertEqual(row(), expected)
        self.assertEqual(journal.entries.get(1).revision, 2)
        revision.setText("2")
        press(correct)
        self.until(lambda: table.item(0, 1) and table.item(0, 1).text() == "3")
        expected[1], expected[4] = "3", "5"
        self.assertEqual(row(), expected)
        self.assertEqual(table.rowCount(), 1)
        revised = journal.entries.get(1).record
        self.assertEqual(
            (revised.occurred, revised.recorded), (saved.occurred, saved.recorded)
        )

    def exercise_board(self, *, generated):
        shutil.copy(BOARD, self.root)
        board = self.load("board")
        factory = board.home
        if generated:
            app = test_generated_app.GeneratedAppTests.propose(
                self, "board", BOARD.read_text(encoding="utf-8")
            )
            (self.root / "app.py").write_text(app["app.py"], encoding="utf-8")
            factory = self.load("app").home
        limit = 10 if generated else 20
        for i in range(limit):
            board.create_post("other@example.org", f"Earlier {i}")
        window = self.show(factory)
        self.assertEqual(
            window.windowTitle(), "Generated board" if generated else "Post board"
        )
        table = window.findChild(self.qt.QTableWidget, "recent_posts")
        email = window.findChild(self.qt.QLineEdit, "email")
        text = window.findChild(self.qt.QLineEdit, "text")
        submit = window.findChild(self.qt.QPushButton, "submit")
        if generated:
            self.assertEqual(submit.text(), "Publish message")
        self.until(lambda: table.rowCount() == limit)
        self.assertEqual(table.columnCount(), 2)
        self.assertEqual(
            [table.horizontalHeaderItem(i).text() for i in range(2)],
            ["Created", "Text"],
        )
        self.assertEqual(table.item(0, 1).text(), f"Earlier {limit - 1}")
        email.setText("invalid")
        text.setText("Keep this draft")
        submit.click()
        self.until(lambda: submit.isEnabled() and email.hasFocus())
        self.assertTrue(email.accessibleDescription())
        self.assertEqual(text.text(), "Keep this draft")
        self.assertEqual(len(board.recent_posts(limit=100).items), limit)
        email.setText("writer@example.org")
        submit.click()
        self.until(
            lambda: table.item(0, 1) and table.item(0, 1).text() == "Keep this draft"
        )
        self.assertEqual(email.text(), "writer@example.org")
        self.assertEqual(text.text(), "")
        self.assertTrue(text.hasFocus())
        self.assertEqual(email.accessibleDescription(), "Required.")
        self.assertEqual(len(board.recent_posts(limit=100).items), limit + 1)

        older = window.findChild(self.qt.QPushButton, "recent_posts.older")
        newest = window.findChild(self.qt.QPushButton, "recent_posts.newest")
        older.click()
        self.until(lambda: newest.isEnabled())
        self.assertEqual(table.rowCount(), 1)
        self.assertEqual(table.item(0, 1).text(), "Earlier 0")
        text.setText("Second")
        submit.click()
        self.until(lambda: text.text() == "" and newest.isEnabled())
        self.assertEqual(table.item(0, 1).text(), "Earlier 0")
        newest.click()
        self.until(lambda: older.isEnabled())
        self.assertEqual(table.item(0, 1).text(), "Second")

    def test_existing_board(self):
        self.exercise_board(generated=False)

    def test_board_reflows_multiline_messages_when_columns_shrink_and_grow(self):
        shutil.copy(BOARD, self.root)
        board = self.load("board")
        message = (
            "Please leave the parcel with the attendant at the front desk.\n"
            "I will pick up the shipment on Thursday morning."
        )
        board.create_post("reader@example.org", message)
        window = self.show(board.home)
        rows = window.findChild(self.qt.QTableWidget, "recent_posts")
        window.resize(960, 750)
        self.until(lambda: rows.rowCount() == 1)
        self.until(lambda: rows.rowHeight(0) == rows.sizeHintForRow(0))
        wide = rows.rowHeight(0)
        rows.setCurrentCell(0, 1)
        window.resize(340, 750)
        self.until(lambda: rows.sizeHintForRow(0) > wide)
        self.until(lambda: rows.rowHeight(0) == rows.sizeHintForRow(0))
        window.resize(960, 750)
        self.until(lambda: rows.rowHeight(0) == rows.sizeHintForRow(0) == wide)
        self.assertEqual(rows.currentItem().text(), message)
        self.assertTrue(rows.currentItem().isSelected())

    def test_board_poll_preserves_reading_position_only_for_unchanged_rows(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        shutil.copy(BOARD, self.root)
        board = self.load("board")
        for i in range(20):
            board.create_post("reader@example.org", f"Post {i}")
        window = self.show(board.home)
        window.activateWindow()
        rows = window.findChild(self.qt.QTableWidget, "recent_posts")
        rows.setFixedHeight(140)
        table = rows.parentWidget()
        self.until(lambda: rows.rowCount() == 20 and window.isActiveWindow())
        rows.setFocus()
        QTest.keyClick(rows, Qt.Key.Key_Right)
        for _ in range(12):
            QTest.keyClick(rows, Qt.Key.Key_Down)
        self.app.processEvents()
        index = rows.currentRow()
        self.assertEqual(rows.currentColumn(), 1)
        self.assertTrue(rows.currentItem().isSelected())
        text = rows.currentItem().text()
        offset = rows.verticalScrollBar().value()
        self.assertGreater(offset, 0)

        table.timer.timeout.emit()
        self.until(lambda: not table.loading)
        self.assertTrue(rows.hasFocus())
        self.assertEqual((rows.currentRow(), rows.currentColumn()), (index, 1))
        self.assertTrue(rows.currentItem().isSelected())
        self.assertEqual(rows.currentItem().text(), text)
        self.assertEqual(rows.verticalScrollBar().value(), offset)

        board.create_post("other@example.org", "New post")
        table.timer.timeout.emit()
        self.until(lambda: not table.loading)
        self.assertEqual(rows.item(0, 1).text(), "New post")
        self.assertNotEqual(rows.item(index, 1).text(), text)
        self.assertFalse(rows.selectedItems())
        self.assertIsNone(rows.currentItem())

    def test_board_poll_keeps_keyboard_paging_reachable(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        shutil.copy(BOARD, self.root)
        board = self.load("board")
        for i in range(41):
            board.create_post("reader@example.org", f"Post {i}")
        window = self.show(board.home)
        window.activateWindow()
        table = window.findChild(self.qt.QTableWidget, "recent_posts").parentWidget()
        self.until(lambda: table.older.isEnabled() and window.isActiveWindow())
        table.rows.setFocus()
        QTest.keyClick(table.rows, Qt.Key.Key_Tab)
        self.assertTrue(table.older.hasFocus())
        table.timer.timeout.emit()
        self.until(lambda: not table.loading)
        self.assertTrue(table.older.hasFocus())
        QTest.keyClick(self.app.focusWidget(), Qt.Key.Key_Space)
        self.until(lambda: not table.loading)
        self.assertEqual(table.rows.item(0, 1).text(), "Post 20")

        # While a poll is pending, choose Newest. Fast repeat presses must
        # neither start parallel reads nor apply the old page after the new one.
        jobs = []

        def delay(parent, work, done):
            jobs.append(lambda: done(work()))

        with patch.object(self.desktop._desktop, "run_task", delay):
            table.newest.setFocus()
            table.timer.timeout.emit()
            self.assertTrue(table.newest.hasFocus())
            for _ in range(3):
                QTest.keyClick(self.app.focusWidget(), Qt.Key.Key_Space)
            self.assertEqual(len(jobs), 1)
            self.assertFalse(table.newest.isEnabled())
            jobs.pop()()
            self.assertEqual(len(jobs), 1)
            jobs.pop()()
            self.assertFalse(jobs)
            self.assertEqual(table.rows.item(0, 1).text(), "Post 40")
            self.assertFalse(table.newest.isEnabled())
            self.assertTrue(table.older.isEnabled())

    def test_poll_retires_unavailable_paging_actions(self):
        data = [{"label": str(i)} for i in range(3)]

        def records():
            if not data:
                raise PermissionError
            return data

        table = self.show(lambda: hug.table(records, columns=["label"], page_size=1))
        self.until(table.older.isEnabled)
        table.older.click()
        self.until(table.newest.isEnabled)
        self.assertTrue(table.older.isEnabled())
        with patch.object(
            self.desktop._desktop, "run_task", lambda _, work, done: done(None)
        ):
            table.poll()
        self.assertFalse(table.older.isEnabled())
        table.reload.click()
        self.until(table.older.isEnabled)
        data.clear()
        table.poll()
        self.until(lambda: not table.loading)
        self.assertFalse(table.newest.isEnabled())
        self.assertFalse(table.older.isEnabled())
        self.assertEqual(table.rows.rowCount(), 0)

    def test_keyboard_live_corrections_on_board(self):
        self.check_live_corrections(multiline=False)

    def test_keyboard_live_corrections_after_multiline_edit(self):
        self.check_live_corrections(multiline=True)

    def check_live_corrections(self, *, multiline):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QAccessible
        from PySide6.QtTest import QTest

        source = BOARD.read_text(encoding="utf-8")
        if multiline:
            source = source.replace(
                "hug.NonEmpty()", "hug.NonEmpty(), hug.TextArea(rows=5)"
            ).replace("page_size=20", "page_size=10")
        (self.root / "board.py").write_text(source, encoding="utf-8")
        board = self.load("board")
        window = self.show(board.home)
        window.activateWindow()
        email = window.findChild(self.qt.QLineEdit, "email")
        text = window.findChild(
            self.qt.QPlainTextEdit if multiline else self.qt.QLineEdit, "text"
        )
        button = window.findChild(self.qt.QPushButton, "submit")
        table = window.findChild(self.qt.QTableWidget, "recent_posts")
        status = window.findChild(self.qt.QLabel, "status")
        self.until(email.hasFocus)

        def check(field, issue=None):
            interface = QAccessible.queryAccessibleInterface(field)
            description = interface.text(QAccessible.Text.Description)
            labels = field.parentWidget().findChildren(self.qt.QLabel)
            visible = [label.text() for label in labels if label.isVisible()]
            if issue:
                self.assertIn(issue, description)
                self.assertIn(description, visible)
            else:
                self.assertEqual(description, "Required.")
                self.assertEqual(len(visible), 1)  # Caption only.

        check(email)
        check(text)
        QTest.keyClicks(email, "reader")
        check(email, "email address")
        check(text)
        QTest.keyClick(email, Qt.Key.Key_Tab)
        QTest.keyClicks(text, "  ")
        check(text, "whitespace")
        self.assertTrue(text.hasFocus())
        QTest.keyClick(text, Qt.Key.Key_Tab)
        self.assertTrue(button.hasFocus())
        QTest.keyClick(button, Qt.Key.Key_Space)
        self.until(lambda: button.isEnabled() and email.hasFocus())
        QTest.keyClicks(email, "@example.org")
        check(email)
        check(text, "whitespace")
        QTest.keyClick(email, Qt.Key.Key_Tab)
        QTest.keyClick(text, Qt.Key.Key_Backspace)
        QTest.keyClick(text, Qt.Key.Key_Backspace)
        QTest.keyClicks(text, "Hello")
        check(text)
        self.assertEqual(status.text(), "")
        self.assertFalse(board.recent_posts().items)
        QTest.keyClick(text, Qt.Key.Key_Tab)
        QTest.keyClick(button, Qt.Key.Key_Space)
        self.until(lambda: table.item(0, 1) is not None)
        self.assertEqual(table.item(0, 1).text(), "Hello")
        self.assertTrue(text.hasFocus())
        self.assertEqual(email.text(), "reader@example.org")
        self.assertEqual(text.toPlainText() if multiline else text.text(), "")
        check(text)
        QTest.keyClicks(text, " ")
        check(text, "whitespace")
        self.assertEqual(len(board.recent_posts().items), 1)

    @unittest.skipUnless(
        test_generated_app.GENERATOR, "set HUG_AUTHOR_FIXTURE to author_fixture"
    )
    def test_generated_library_form(self):
        test_generated_app.library_app(self)
        for module in ("parcel_rates", "parcel_rates.cost"):
            old = sys.modules.pop(module, None)
            if old is not None:
                self.addCleanup(sys.modules.__setitem__, module, old)
            self.addCleanup(sys.modules.pop, module, None)
        with patch.object(sys, "dont_write_bytecode", True):
            window = self.show(self.load("app").home)
        self.assertTrue((self.root / "imported").exists())
        calls = self.root / "calls"
        weight = window.findChild(self.qt.QLineEdit, "weight")
        submit = window.findChild(self.qt.QPushButton, "submit")
        result = window.findChild(self.qt.QPlainTextEdit, "result")
        self.assertEqual(submit.text(), "Estimate postage")
        self.assertFalse(calls.exists())
        weight.setText("abc")
        submit.click()
        self.until(lambda: submit.isEnabled() and weight.hasFocus())
        self.assertTrue(weight.accessibleDescription())
        self.assertFalse(calls.exists())
        weight.setText("10")
        submit.click()
        self.until(lambda: result.toPlainText() == "1250")
        self.assertEqual(calls.read_text().splitlines(), ["10"])

    @unittest.skipUnless(
        test_generated_app.GENERATOR, "set HUG_AUTHOR_FIXTURE to author_fixture"
    )
    def test_generated_board(self):
        self.exercise_board(generated=True)

    def test_compiled_sqrt_calls_only_on_submit_and_recovers_from_domain_error(self):
        from test_library_bind import SQRT_APP

        (self.root / "app.py").write_text(SQRT_APP)
        app = self.load("app")
        # Observe the adapter's dispatch without replacing the compiled function.
        adapter = type(app.root)
        calls = self.enterContext(
            patch.object(
                adapter, "__call__", autospec=True, side_effect=adapter.__call__
            )
        )
        window = self.show(app.home)
        x = window.findChild(self.qt.QLineEdit, "x")
        submit = window.findChild(self.qt.QPushButton, "submit")
        result = window.findChild(self.qt.QPlainTextEdit, "result")
        status = window.findChild(self.qt.QLabel, "status")
        x.setText("-1")
        self.app.processEvents()
        calls.assert_not_called()
        submit.click()
        self.until(lambda: submit.isEnabled() and status.text() != "")
        self.assertEqual(status.text(), "Check the outcome before submitting again.")
        self.assertEqual(x.text(), "-1")
        self.assertFalse(result.isVisible())
        self.assertEqual(calls.call_count, 1)
        x.setText("81")
        submit.click()
        self.until(lambda: result.toPlainText() == "9.0")
        self.assertEqual(status.text(), "Done.")
        self.assertEqual(calls.call_count, 2)

    def test_destructive_keyboard_validation_cancellation_and_one_commit(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        (self.root / "drafts.py").write_text(
            """
import hug
from typing import Annotated
removed = []
reads = []

def remove(draft: Annotated[str, hug.NonEmpty()]):
    removed.append(draft)

def history():
    reads.append(1)
    return [{"draft": value} for value in removed]

def home():
    delete = hug.form(remove, button="Remove <draft> & notes", destructive=True,
                      clear_on_success=["draft"], focus_on_success="draft")
    return hug.column(delete, hug.table(history, columns=["draft"], refresh_on=delete.success))
""",
            encoding="utf-8",
        )
        drafts = self.load("drafts")
        widget = self.show(drafts.home)
        entry = widget.findChild(self.qt.QLineEdit, "draft")
        submit = widget.findChild(self.qt.QPushButton, "submit")
        rows = widget.findChild(self.qt.QTableWidget, "history")
        self.until(
            lambda: (
                widget.findChild(self.qt.QLabel, "history.status").text()
                == "No entries yet."
            )
        )
        self.assertIn("Destructive action", submit.accessibleDescription())
        self.assertTrue(
            any(
                label.isVisible() and "Destructive action" in label.text()
                for label in widget.findChildren(self.qt.QLabel)
            )
        )

        entry.setText("   ")
        QTest.keyClick(entry, Qt.Key.Key_Return)
        self.until(lambda: submit.isEnabled() and entry.accessibleDescription())
        self.assertIsNone(self.app.activeModalWidget())
        self.assertFalse(drafts.removed)

        def confirm():
            QTest.keyClick(entry, Qt.Key.Key_Return)
            submit.click()
            self.until(lambda: self.app.activeModalWidget() is not None)
            dialog = self.app.activeModalWidget()
            self.assertIsInstance(dialog, self.qt.QMessageBox)
            self.assertEqual(dialog.textFormat(), Qt.TextFormat.PlainText)
            self.assertIn("Remove <draft> & notes", dialog.text())
            self.assertNotIn("private note", dialog.text())
            cancel = dialog.button(self.qt.QMessageBox.StandardButton.Cancel)
            self.assertIs(dialog.defaultButton(), cancel)
            self.assertIs(dialog.escapeButton(), cancel)
            self.assertFalse(submit.isEnabled())
            return dialog

        entry.setText("private note")
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Escape, None):
            dialog = confirm()
            if key is None:
                dialog.close()
            else:
                QTest.keyClick(dialog, key)
            self.until(
                lambda: self.app.activeModalWidget() is None and submit.isEnabled()
            )
            self.assertIs(widget.focusWidget(), submit)
            self.assertEqual(entry.text(), "private note")
            self.assertFalse(drafts.removed)
            self.assertEqual(len(drafts.reads), 1)

        dialog = confirm()
        action = next(
            button
            for button in dialog.buttons()
            if dialog.buttonRole(button)
            == self.qt.QMessageBox.ButtonRole.DestructiveRole
        )
        self.until(lambda: dialog.defaultButton().hasFocus())
        QTest.keyClick(dialog.defaultButton(), Qt.Key.Key_Tab)
        self.assertTrue(action.hasFocus())
        QTest.keyClick(action, Qt.Key.Key_Space)
        self.until(lambda: rows.rowCount() == 1)
        self.assertEqual(drafts.removed, ["private note"])
        self.assertEqual(len(drafts.reads), 2)
        self.assertEqual(entry.text(), "")
        # Offscreen Qt can leave no OS window active after a modal closes.
        # Check the actual focus target retained by the owning window.
        self.assertIs(widget.focusWidget(), entry)

    def test_only_linked_table_refreshes_and_poll_does_not_move_focus(self):
        source = """
import hug

notes = []
reads = []

def add(note: str):
    notes.append(note)

def current():
    reads.append("current")
    return [{"note": n, "internal": "omitted"} for n in notes]

async def count():
    reads.append("count")
    return [{"count": len(notes)}]

def home():
    entry = hug.form(add, clear_on_success=["note"], focus_on_success="note")
    return hug.column(
        entry,
        hug.row(
            hug.table(current, columns=["note"], refresh_on=entry.success),
            hug.table(count, columns=["count"], refresh_every=30),
        ),
    )
"""
        (self.root / "desk.py").write_text(source, encoding="utf-8")
        desk = self.load("desk")
        window = self.show(desk.home)
        note = window.findChild(self.qt.QLineEdit, "note")
        current = window.findChild(self.qt.QTableWidget, "current")
        count = window.findChild(self.qt.QTableWidget, "count")
        self.until(
            lambda: (
                count.item(0, 0)
                and window.findChild(self.qt.QLabel, "current.status").text()
                == "No entries yet."
            )
        )
        note.setText("One")
        window.findChild(self.qt.QPushButton, "submit").click()
        self.until(lambda: current.item(0, 0))
        self.assertEqual(current.columnCount(), 1)
        self.assertEqual(current.item(0, 0).text(), "One")
        self.assertEqual(count.item(0, 0).text(), "0")
        self.assertEqual(desk.reads.count("count"), 1)
        self.assertEqual(desk.reads.count("current"), 2)
        note.setText("Unfinished")
        timer = count.parentWidget().timer
        self.assertEqual(timer.interval(), 30000)
        timer.setInterval(100)
        self.until(lambda: count.item(0, 0).text() == "1")
        self.assertEqual(desk.reads.count("current"), 2)
        self.assertTrue(note.hasFocus())
        self.assertEqual(note.text(), "Unfinished")
        window.hide()
        self.assertFalse(timer.isActive())

    def test_failures_retire_rows_and_require_deliberate_recovery_after_denial(self):
        state = "original"

        def read():
            if state == "denied":
                raise PermissionError("private reason")
            if state == "error":
                raise RuntimeError("private reason")
            return [{"value": state}]

        widget = self.show(lambda: hug.table(read, columns=["value"], refresh_every=30))
        self.until(lambda: widget.rows.rowCount())
        state = "error"
        widget.reload.click()
        self.until(lambda: not widget.loading)
        self.assertEqual(widget.rows.rowCount(), 0)
        self.assertIn("Refresh", widget.status.text())
        self.assertNotIn("private", widget.status.text())
        state = "denied"
        widget.reload.click()
        self.until(lambda: not widget.loading)
        self.assertIn("denied", widget.status.text())
        self.assertFalse(widget.timer.isActive())
        state = "restored"
        widget.reload.click()
        self.until(lambda: widget.rows.rowCount())
        self.assertEqual(widget.rows.item(0, 0).text(), "restored")
        self.assertTrue(widget.timer.isActive())

    def test_long_filter_wraps_in_place_until_keyboard_apply(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QAccessible, QColor, QPalette
        from PySide6.QtTest import QTest

        calls = []
        west = "Express delivery to the regional distribution center, loading dock West"
        east = west.replace("West", "East")

        def routes(*, area: Literal["All", west, east] = "All"):
            calls.append(area)
            return [{"dock": area}]

        table = self.show(lambda: hug.table(routes, columns=["dock"], filters=["area"]))
        table.resize(320, 420)
        self.until(lambda: table.rows.rowCount() == 1)
        choice = table.choices["area"]
        self.assertEqual(table.width(), 320)
        # A side-by-side label takes space from the last line at large fonts.
        self.assertEqual(choice.width(), table.rows.width())
        short = choice.height()
        palette = choice.palette()
        palette.setColor(QPalette.ColorRole.ButtonText, QColor("yellow"))
        palette.setColor(QPalette.ColorRole.Button, QColor("black"))
        choice.setPalette(palette)
        choice.setFocus()
        for key, value in ((Qt.Key.Key_Down, west), (Qt.Key.Key_End, east)):
            QTest.keyClick(choice, key)
            self.until(lambda: choice.height() > short)
            option = self.qt.QStyleOptionComboBox()
            choice.initStyleOption(option)
            self.assertEqual(option.currentText.replace("\n", ""), value)
            self.assertEqual(option.currentText.split(), value.split())
            self.assertEqual(option.palette.buttonText().color(), QColor("yellow"))
            self.assertTrue(option.state & self.qt.QStyle.StateFlag.State_HasFocus)
            interface = QAccessible.queryAccessibleInterface(choice)
            self.assertEqual(interface.text(QAccessible.Text.Value), value)
            self.assertEqual(calls, ["All"])
        QTest.keyClick(choice, Qt.Key.Key_Home)
        self.until(lambda: choice.height() == short)
        QTest.keyClick(choice, Qt.Key.Key_End)
        QTest.keyClick(choice, Qt.Key.Key_Tab)
        apply = table.findChild(self.qt.QPushButton, "routes.apply")
        self.assertTrue(apply.hasFocus())
        QTest.keyClick(apply, Qt.Key.Key_Space)
        self.until(lambda: not table.loading)
        self.assertEqual(calls, ["All", east])
        self.assertEqual(table.rows.item(0, 0).text(), east)

    def test_only_apply_commits_choices_and_resets_one_cursor(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        calls = []

        def books(
            *,
            category: Literal["tools", "all"] = "all",
            kind: Literal["loan", "return"] = "loan",
        ):
            calls.append((category, kind))
            return [{"item": f"{category} {kind} {i}"} for i in range(2)]

        def shelf(key):
            return hug.table(
                books,
                key=key,
                columns=["item"],
                page_size=1,
                filters=["category", "kind"],
            )

        window = self.show(lambda: hug.column(shelf("desk"), shelf("archive")))
        desk = window.findChild(self.qt.QTableWidget, "desk").parentWidget()
        archive = window.findChild(self.qt.QTableWidget, "archive").parentWidget()
        self.until(lambda: desk.older.isEnabled() and archive.older.isEnabled())
        desk.older.click()
        archive.older.click()
        self.until(lambda: desk.newest.isEnabled() and archive.newest.isEnabled())
        category = window.findChild(self.qt.QComboBox, "filter.desk.category")
        kind = window.findChild(self.qt.QComboBox, "filter.desk.kind")
        apply = window.findChild(self.qt.QPushButton, "desk.apply")
        self.assertEqual(category.currentText(), "all")
        self.assertIn("Desk", category.accessibleName())
        self.assertFalse(apply.isEnabled())
        category.setFocus()
        QTest.keyClick(category, Qt.Key.Key_Up)
        QTest.keyClick(category, Qt.Key.Key_Tab)
        self.assertTrue(kind.hasFocus())
        QTest.keyClick(kind, Qt.Key.Key_Down)
        QTest.keyClick(kind, Qt.Key.Key_Tab)
        self.assertTrue(apply.hasFocus())
        self.assertEqual(len(calls), 4)
        desk.poll()
        self.until(lambda: not desk.loading)
        self.assertEqual(calls, [("all", "loan")] * 5)
        self.assertEqual(desk.rows.item(0, 0).text(), "all loan 1")
        self.assertEqual(category.currentText(), "tools")
        self.assertTrue(apply.hasFocus())
        QTest.keyClick(apply, Qt.Key.Key_Space)
        self.until(lambda: not desk.loading)
        self.assertEqual(calls[5:], [("tools", "return")])
        self.assertFalse(apply.isEnabled())
        self.assertFalse(desk.newest.isEnabled())
        self.assertEqual(desk.rows.item(0, 0).text(), "tools return 0")
        self.assertEqual(archive.rows.item(0, 0).text(), "all loan 1")
        self.assertTrue(archive.newest.isEnabled())
        desk.older.click()
        self.until(lambda: desk.newest.isEnabled())
        self.assertEqual(desk.rows.item(0, 0).text(), "tools return 1")

    def test_filter_supersedes_pending_data_but_never_a_denial(self):
        calls = []
        jobs = []

        def records(*, category: Literal["first", "second", "third"] = "first"):
            calls.append(category)
            if category == "third":
                raise PermissionError
            return [{"label": category}]

        def delay(parent, work, done):
            jobs.append(lambda: done(work()))

        with patch.object(self.desktop._desktop, "run_task", delay):
            table = self.show(
                lambda: hug.table(
                    records, columns=["label"], filters=["category"], refresh_every=30
                )
            )
            self.until(lambda: jobs)
            choice = table.findChild(self.qt.QComboBox, "filter.records.category")
            apply = table.findChild(self.qt.QPushButton, "records.apply")
            choice.setCurrentText("second")
            apply.click()
            self.assertEqual(len(jobs), 1)
            jobs.pop()()
            self.assertEqual(calls, ["first"])
            self.assertEqual(table.rows.rowCount(), 0)
            self.assertEqual(len(jobs), 1)
            jobs.pop()()
            self.assertEqual(table.rows.item(0, 0).text(), "second")
            choice.setCurrentText("third")
            apply.click()
            choice.setCurrentText("first")
            apply.click()
            jobs.pop()()
            self.assertEqual(calls, ["first", "second", "third"])
            self.assertFalse(jobs)
            self.assertFalse(table.timer.isActive())
            self.assertIn("denied", table.status.text())
            self.assertEqual(table.rows.rowCount(), 0)
            table.reload.click()
            jobs.pop()()
            self.assertEqual(table.rows.item(0, 0).text(), "first")

    def test_pending_save_refresh_replaces_an_older_read_once(self):
        data = "before"
        replies = []

        def read():
            return [{"value": data}]

        def delayed(parent, work, done):
            replies.append((done, work()))

        with patch.object(self.desktop._desktop, "run_task", delayed):
            widget = self.show(lambda: hug.table(read, columns=["value"]))
            self.until(lambda: replies)
            data = "after"
            widget.refresh()
            widget.refresh()
            widget.poll()
            self.assertEqual(len(replies), 1)
            done, stale = replies.pop()
            done(stale)
            self.assertEqual(widget.rows.rowCount(), 0)
            self.assertEqual(len(replies), 1)
            done, current = replies.pop()
            done(current)
            self.assertEqual(widget.rows.item(0, 0).text(), "after")
            self.assertFalse(replies)

    def test_no_read_on_unsupported_page(self):
        called = []

        def guarded(*, _actor):
            called.append("guarded")

        def rows():
            called.append("read")
            return []

        for factory in (
            guarded,
            partial(guarded, _actor="someone"),
            lambda: hug.table(partial(scoped, _book_id=1), columns=["value"]),
            lambda: hug.column(
                hug.table(rows, columns=["name"]), hug.html("<b>markup</b>")
            ),
            lambda: hug.table(rows),
            lambda: hug.link("Other", "/elsewhere"),
        ):
            with self.assertRaisesRegex(ValueError, "[Dd]esktop"):
                self.desktop.build_page(factory, self.bridge)
        self.app.processEvents()
        self.assertEqual(called, [])
