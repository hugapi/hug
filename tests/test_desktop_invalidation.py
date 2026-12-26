"""Check explicit, read-only recovery for native invalidate_on connections."""

import importlib.util
import os
import unittest
from typing import Annotated, Literal
from unittest.mock import patch

import hug

_writes = []


def save(note: Annotated[str, hug.NonEmpty()]):
    _writes.append(note)


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires PySide6")
class DesktopInvalidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from hug import _desktop_page

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.widgets = QtWidgets
        cls.desktop = _desktop_page
        cls.test = QTest
        cls.qt = Qt

    def setUp(self):
        _writes.clear()
        self.addCleanup(_writes.clear)
        self.writes = _writes
        self.reads = []
        self.denied = False
        self.delay = False
        self.replies = []

        def history(*, area: Literal["all", "desk"] = "all"):
            self.reads.append(area)
            if self.denied:
                raise PermissionError
            return [{"note": f"{area} {i} v{len(self.writes)}"} for i in range(3)]

        def count():
            return [{"total": len(self.writes)}]

        def page():
            entry = hug.form(save, clear_on_success=["note"], focus_on_success="note")
            return hug.column(
                entry,
                hug.table(
                    history,
                    columns=["note"],
                    filters=["area"],
                    page_size=1,
                    refresh_every=30,
                    invalidate_on=entry.success,
                ),
                hug.table(count, columns=["total"], refresh_on=entry.success),
            )

        def dispatch(parent, work, done):
            # Hold only history responses, after the reader has run. Deliver
            # writes and independent reads synchronously in a predictable order.
            result = work()
            if self.delay and parent is self.table:
                self.replies.append(lambda: done(result))
            else:
                done(result)

        self.enterContext(patch.object(self.desktop._desktop, "run_task", dispatch))
        window = self.desktop.build_page(page, lambda value: value)
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        self.table = window.findChild(
            self.widgets.QTableWidget, "history"
        ).parentWidget()
        self.count = window.findChild(self.widgets.QTableWidget, "count")
        self.submit = window.findChild(self.widgets.QPushButton, "submit")
        self.note = window.findChild(self.widgets.QLineEdit, "note")
        self.choice = window.findChild(self.widgets.QComboBox, "filter.history.area")
        self.apply = window.findChild(self.widgets.QPushButton, "history.apply")
        window.show()
        window.activateWindow()
        self.app.processEvents()
        self.assertEqual(self.reads, ["all"])

    def save(self, note="changed"):
        self.note.setText(note)
        self.submit.click()
        self.app.processEvents()

    def test_failed_poll_backs_off_until_success_or_denial(self):
        table = self.table
        with patch.object(
            self.desktop._desktop, "run_task", lambda _, work, done: done(None)
        ):
            for seconds in (60, 120, 240, 480, 960, 960):
                table.timer.timeout.emit()
                self.assertTrue(table.timer.isActive())
                self.assertEqual(table.timer.interval(), seconds * 1000)
                self.assertFalse(self.count.parentWidget().timer.isActive())
        table.reload.click()
        self.assertEqual(table.timer.interval(), 30000)
        self.denied = True
        table.timer.timeout.emit()
        self.assertFalse(table.timer.isActive())
        self.assertEqual(self.reads, ["all"] * 3)

    def test_long_poll_waits_for_the_last_timer_chunk(self):
        def notes():
            return [{"note": "x"}]

        def page():
            return hug.table(notes, columns=["note"], refresh_every=2147484)

        table = self.desktop.build_page(page, lambda value: value)
        self.addCleanup(table.deleteLater)
        self.addCleanup(table.close)
        table.show()
        self.app.processEvents()
        self.assertEqual(table.timer.interval(), 2**31 - 1)
        with patch.object(table, "poll") as poll:
            table.timer.timeout.emit()
            poll.assert_not_called()
            self.assertEqual(table.timer.interval(), 353)
            table.timer.timeout.emit()
            poll.assert_called_once_with()

    def test_save_marks_existing_page_until_explicit_refresh(self):
        self.table.older.click()
        self.choice.setCurrentText("desk")
        self.save("")
        self.assertFalse(self.writes)
        self.assertEqual(self.table.status.text(), "")
        self.assertTrue(self.table.timer.isActive())

        self.save()
        self.assertTrue(self.note.hasFocus())
        self.assertEqual(self.count.item(0, 0).text(), "1")
        self.assertEqual(self.table.rows.item(0, 0).text(), "all 1 v0")
        self.assertEqual(
            self.table.status.text(), "New data available. Refresh to update."
        )
        self.assertEqual(
            self.table.rows.accessibleDescription(), self.table.status.text()
        )
        self.assertFalse(self.table.timer.isActive())
        self.table.poll()
        self.assertEqual(self.reads, ["all", "all"])
        self.assertEqual(self.choice.currentText(), "desk")

        self.table.reload.setFocus()
        self.test.keyClick(self.table.reload, self.qt.Key.Key_Space)
        self.assertEqual(self.table.rows.item(0, 0).text(), "all 1 v1")
        self.assertEqual(self.table.status.text(), "")
        self.assertEqual(self.table.rows.accessibleDescription(), "")
        self.assertTrue(self.table.timer.isActive())
        self.assertTrue(self.apply.isEnabled())
        self.assertEqual(self.reads, ["all"] * 3)
        self.assertEqual(self.writes, ["changed"])

    def test_late_page_cannot_replace_rows_or_change_refresh_cursor(self):
        self.delay = True
        self.table.older.click()
        self.save()
        self.replies.pop()()
        self.assertEqual(self.table.rows.item(0, 0).text(), "all 0 v0")
        self.assertIn("Refresh", self.table.status.text())
        self.assertFalse(self.replies)
        self.delay = False
        self.table.reload.click()
        self.assertEqual(self.table.rows.item(0, 0).text(), "all 0 v1")

    def test_new_save_supersedes_queued_read_and_apply_starts_once(self):
        self.delay = True
        self.table.poll()
        self.save("one")
        self.table.reload.click()
        self.save("two")
        self.replies.pop()()
        self.assertFalse(self.replies)
        self.assertFalse(self.table.timer.isActive())
        self.choice.setCurrentText("desk")
        self.apply.click()
        self.replies.pop()()
        self.assertEqual(self.reads, ["all", "all", "desk"])
        self.assertEqual(self.table.rows.item(0, 0).text(), "desk 0 v2")
        self.assertTrue(self.table.timer.isActive())
        self.assertEqual(self.writes, ["one", "two"])

    def test_late_denial_retires_rows_even_with_manual_refresh_pending(self):
        self.denied = self.delay = True
        self.table.poll()
        self.save()
        self.table.reload.click()
        self.replies.pop()()
        self.assertEqual(self.table.rows.rowCount(), 0)
        self.assertIn("Access denied", self.table.status.text())
        self.assertFalse(self.table.timer.isActive())
        self.save("again")
        self.assertIn("Access denied", self.table.status.text())
        self.assertFalse(self.replies)
        self.assertEqual(self.reads, ["all", "all"])

    def test_denial_overrides_stale_notice_and_recovery_is_explicit(self):
        self.denied = self.delay = True
        self.table.poll()
        self.save()
        self.assertEqual(self.table.rows.rowCount(), 1)
        self.replies.pop()()
        self.assertEqual(self.table.rows.rowCount(), 0)
        self.assertIn("Access denied", self.table.status.text())
        self.assertEqual(self.table.rows.accessibleDescription(), "")
        self.denied = self.delay = False
        self.table.poll()
        self.assertEqual(self.reads, ["all", "all"])
        self.table.reload.click()
        self.assertEqual(self.table.rows.item(0, 0).text(), "all 0 v1")
        self.assertTrue(self.table.timer.isActive())
        self.assertEqual(self.writes, ["changed"])

    def test_linked_save_defers_hidden_table_until_redisplay(self):
        count = self.count.parentWidget()
        count.hide()
        with patch.object(count, "read", wraps=count.read) as read:
            self.save()
            self.assertEqual(self.writes, ["changed"])
            read.assert_not_called()
            self.assertEqual(self.count.rowCount(), 0)
            count.show()
            self.app.processEvents()
            read.assert_called_once()
        self.assertEqual(self.count.item(0, 0).text(), "1")
        self.assertFalse(count.timer.isActive())

    def test_minimized_window_discards_late_poll_until_restored(self):
        self.delay = True
        self.table.poll()
        window = self.table.window()
        window.showMinimized()
        self.app.processEvents()
        self.assertTrue(window.isMinimized())
        self.replies.pop()()
        self.table.poll()
        self.assertEqual(self.reads, ["all", "all"])
        self.assertEqual(self.table.rows.rowCount(), 0)
        self.assertFalse(self.table.timer.isActive())

        window.showNormal()
        self.app.processEvents()
        self.assertEqual(self.reads, ["all"] * 3)
        self.assertEqual(self.table.rows.rowCount(), 0)
        self.replies.pop()()
        self.assertEqual(self.table.rows.item(0, 0).text(), "all 0 v0")
        self.assertTrue(self.table.timer.isActive())
        self.assertFalse(self.replies)

    def test_redisplay_coalesces_pending_and_initial_read(self):
        self.delay = True
        self.table.poll()
        self.table.hide()
        self.table.show()
        self.delay = False
        self.replies.pop()()
        self.app.processEvents()
        self.assertEqual(self.reads, ["all"] * 3)
        self.assertTrue(self.table.timer.isActive())

    def test_hiding_while_stale_never_restarts_poll_or_shows_late_rows(self):
        self.delay = True
        self.table.poll()
        self.save()
        self.table.hide()
        self.table.show()
        self.replies.pop()()
        self.app.processEvents()
        self.assertEqual(self.table.rows.rowCount(), 0)
        self.assertFalse(self.table.timer.isActive())
        self.assertFalse(self.replies)
        self.assertEqual(self.reads, ["all", "all"])
