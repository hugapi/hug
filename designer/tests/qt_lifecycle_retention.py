"""Check repeated review, save, comparison and recovery in one offscreen session."""

import gc
import os
import sys
import tempfile
import unittest
import weakref
from collections import Counter
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QDialogButtonBox

from hug_studio.recovery import Recovery

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop as qt
from test_recovery_runtime import PRIVATE, STAGE

KEY = Qt.Key
BUTTON = QDialogButtonBox.StandardButton


class Lifecycle(unittest.TestCase):
    wait = qt.Desktop.wait
    compare = qt.Desktop.compare
    reapply = qt.Desktop.reapply
    type_text = qt.Desktop.type_text

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Use an isolated offscreen Qt process.")

    def setUp(self):
        self.retired = weakref.WeakSet()
        self.dialogs = weakref.WeakSet()
        qt.Desktop.open(self, "board/board.py", "home")
        self.addCleanup(self.dismiss)

    def dismiss(self):
        for dialog in self.window.findChildren(QDialog):
            if dialog.isVisible():
                dialog.reject()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def watch(self, dialog):
        self.dialogs.add(dialog)
        return dialog

    def modal(self, title):
        self.wait(lambda: not self.window.pending and self.app.activeModalWidget())
        d = self.watch(self.app.activeModalWidget())
        self.assertEqual(
            d.windowTitle(), title, self.window.statusBar().currentMessage()
        )
        return d

    def idle(self):
        w = self.window
        self.wait(
            lambda: (
                not w.pending
                and not w.saving
                and not w.loading
                and not self.app.activeModalWidget()
                and not w.preview_timer.isActive()
            )
        )

    def command(self, index):
        w = self.window
        for command in ("duplicate", "insert", "attach"):
            action = w.commands[command]
            self.assertTrue(action.isEnabled())
            action.trigger()
            self.wait(lambda: not w.pending and self.app.activeModalWidget())
            d = self.watch(self.app.activeModalWidget())
            QTest.keyClick(d, KEY.Key_Escape)
            self.idle()
        w.commands["route"].trigger()
        form = self.modal("Change route")
        form.route.setText(f"/loan{index}")
        QTest.keyClick(form.route, KEY.Key_Return)
        review = self.modal("Review file.py")
        QTest.keyClick(review, KEY.Key_Escape)
        self.wait(form.isVisible)
        self.assertEqual(form.route.text(), f"/loan{index}")
        QTest.keyClick(form, KEY.Key_Escape)
        self.idle()

    def edit(self, index):
        w = self.window
        self.retired.add(w.draft)
        w.select("0.0")
        w.clip.copy.trigger()
        self.assertIsNotNone(w.clip.source)
        value = f"Public board {index}"
        self.type_text("text", value)
        self.assertIsNone(w.clip.source)
        w.review_action.trigger()
        QTest.keyClick(self.modal("Review changes"), KEY.Key_Escape)
        self.idle()
        self.assertTrue(w.draft.dirty)
        # A comment moves all byte offsets without changing the public layout.
        self.path.write_bytes(f"# Edit {index}\n".encode() + self.source)
        d = self.watch(self.compare())
        QTest.keyClick(d, KEY.Key_Escape)
        self.idle()
        self.assertTrue(w.conflict)
        review = self.watch(self.reapply(self.watch(self.compare())))
        self.retired.add(w.draft)
        self.assertTrue(w.draft.dirty)
        self.assertFalse(w.conflict)
        revision = w.draft.opened["revision"]
        review.findChild(QDialogButtonBox).button(BUTTON.Save).click()
        self.idle()
        self.assertEqual(w.previous["revision"], revision)
        self.assertFalse(w.draft.dirty or w.draft.can_undo or w.draft.can_redo)
        self.source = self.original.replace(b"Post board", value.encode())
        self.assertEqual(
            self.path.read_bytes(), f"# Edit {index}\n".encode() + self.source
        )
        self.assertEqual(w.rows["0.0"].text(0), value)

    def recover(self, index):
        w = self.window
        marker = self.path.with_name(STAGE)
        marker.write_bytes(PRIVATE)
        w.recovery_action.trigger()
        # Two activations before the queued result must share one guide.
        w.recovery_action.trigger()
        d = self.modal("Review interrupted saves")
        self.assertEqual([g for g in w.findChildren(Recovery) if g.isVisible()], [d])
        self.assertNotIn("private-canary", d.steps.toPlainText())
        d.refresh.click()
        # Cancel before dispatching the asynchronous result.
        QTest.keyClick(d, KEY.Key_Escape)
        self.idle()
        w.recovery_action.trigger()
        d = self.modal("Review interrupted saves")
        marker.rename(self.backup / f"marker-{index}")
        d.refresh.click()
        self.idle()
        self.assertTrue(w.ready)
        self.assertFalse(w.conflict)

    def snapshot(self):
        w = self.window
        w.tree.setFocus()
        self.idle()
        self.wait(lambda: not w.canvas._place.isActive())
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        gc.collect()

        # Never hold a strong reference to the objects under test. Check Qt
        # ownership too, including windows that have been hidden but not deleted.
        self.assertFalse(self.dialogs)
        self.assertFalse(self.retired)
        self.assertFalse(w.findChildren(QDialog))
        tops = self.app.topLevelWidgets()
        self.assertEqual([item for item in tops if item.isVisible()], [w])
        timers = w.findChildren(QTimer)
        self.assertEqual([t for t in timers if t.isActive()], [w.watch])
        return (
            Counter(item.metaObject().className() for item in tops),
            Counter(item.metaObject().className() for item in self.app.allWidgets()),
            len(timers),
        )

    def test_repeated_review_save_compare_and_recovery(self):
        self.backup = Path(self.enterContext(tempfile.TemporaryDirectory()))
        w = self.window
        self.source = self.original
        # Warm up the heading inspector, whose combo owns a hidden popup.
        for i in range(5):
            self.command(i)
            self.edit(i)
            self.recover(i)
            observed = self.snapshot()
            if i == 0:
                baseline = observed
            else:
                self.assertEqual(observed, baseline, f"Cycle {i}")
        self.assertFalse(self.path.with_name("imported").exists())
        self.assertTrue(w.close())
        self.assertFalse(w.watch.isActive())

    def test_queued_recovery_result_respects_another_open_dialog(self):
        w = self.window
        self.path.with_name(STAGE).write_bytes(PRIVATE)
        w.recovery_action.trigger()
        w.commands["duplicate"].trigger()
        d = self.modal("Duplicate page")
        self.assertFalse(w.findChildren(Recovery))
        self.assertFalse(w.close())
        self.assertTrue(w.isVisible())
        QTest.keyClick(d, KEY.Key_Escape)
        self.idle()
        self.assertTrue(w.recovery_action.isEnabled())

    def test_queued_recovery_result_cannot_reopen_a_closed_window(self):
        w = self.window
        marker = self.path.with_name(STAGE)
        marker.write_bytes(PRIVATE)
        w.recovery_action.trigger()
        # Finish the scan without dispatching its queued reply until after close.
        self.assertTrue(w.pool.waitForDone(3000))
        self.assertTrue(w.close())
        self.wait(lambda: not w.pending)
        self.assertFalse(w.findChildren(Recovery))
        self.assertIsNone(self.app.activeModalWidget())
        self.assertEqual(marker.read_bytes(), PRIVATE)

    def select_connected_form(self):
        w = self.window
        w.select("0.1")
        self.assertTrue(w.canvas.connections)
        self.assertTrue(w.canvas._traced)
        w.clip.copy.trigger()
        self.assertIsNotNone(w.clip.source)

    def assert_cleared(self):
        w = self.window
        canvas = w.canvas
        self.assertFalse(w.nodes)
        self.assertFalse(w.rows)
        self.assertIsNone(w.selection)
        self.assertIsNone(w.clip.source)
        self.assertFalse(canvas._handles)
        self.assertFalse(canvas._groups)
        self.assertFalse(canvas.connections)
        self.assertFalse(canvas._traced)
        self.assertIsNone(canvas._group)
        self.assertFalse(canvas._place.isActive())
        # A late placement callback must not consult a deleted button group.
        canvas._position()

    def test_source_only_reload_clears_connections_then_returns_to_design(self):
        w = self.window
        self.select_connected_form()
        self.path.write_bytes(
            b'import hug\n@hug.page("/books/{number}")\ndef home(number: int): return hug.heading("Book")\n'
        )
        w.reload()
        self.idle()
        self.assertTrue(w.draft.opened["source_only"])
        self.assert_cleared()
        self.path.write_bytes(self.original)
        w.reload()
        self.idle()
        self.select_connected_form()

    def approve(self):
        dialog = self.modal("Review file.py")
        save = dialog.findChild(QDialogButtonBox).button(BUTTON.Save)
        self.assertFalse(save.isEnabled())
        dialog.findChild(QCheckBox).click()
        self.assertTrue(save.isEnabled())
        save.click()
        self.idle()

    def test_removed_page_releases_projection_and_connections(self):
        w = self.window
        w.commands["duplicate"].trigger()
        create = self.modal("Duplicate page")
        create.name.setText("branch")
        create.route.setText("/branch")
        create.accept()
        self.approve()
        self.assertEqual(w.draft.opened["name"], "branch")
        self.select_connected_form()
        w.search.setText("Post")
        w.commands["remove"].trigger()
        self.modal("Remove page").accept()
        self.approve()
        self.assertIsNone(w.draft)
        self.assertIsNone(w.previous)
        self.assertFalse(w.projected)
        self.assertFalse(w.search.text())
        self.assert_cleared()
        self.assertTrue(w.reverse_page.isEnabled())
        w.reverse_page.trigger()
        self.approve()
        self.assertEqual(w.draft.opened["name"], "branch")
        self.select_connected_form()


if __name__ == "__main__":
    unittest.main()
