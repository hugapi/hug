"""Exercise the native inspector and installed editor in a disposable project."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QPlainTextEdit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop

SAMPLE = "Local example 124 • €27.25\n<img src='sample.png'>  &  <b>plain</b>"


class Samples(unittest.TestCase):
    wait = qt_desktop.Desktop.wait
    review = qt_desktop.Desktop.review

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Set QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Use a separate Qt offscreen process.")

    def shipping(self):
        w = qt_desktop.Desktop.open(self, "shipping/file.py", "calculate_shipping")
        w.watch.stop()
        self.wait(lambda: not w.pending)
        w.select("@result")
        return w

    def editor(self):
        return self.window.inspector.widget().findChild(QPlainTextEdit, "sample-output")

    def result(self):
        matches = self.window.canvas.widget().findChildren(QPlainTextEdit, "result")
        (output,) = [control for control in matches if control.isReadOnly()]
        self.assertFalse(output.isEnabled())
        return output

    def settle(self):
        w = self.window
        self.wait(lambda: not w.preview_timer.isActive() and not w.pending)
        self.app.processEvents()

    def test_plain_text_keyboard_access_and_no_draft_or_requests(self):
        w = self.shipping()
        box = self.editor()
        iface = QAccessible.queryAccessibleInterface(box)
        self.assertEqual(iface.role(), QAccessible.Role.EditableText)
        self.assertEqual(iface.text(QAccessible.Text.Name), "Sample output")
        self.assertIn("never saved", iface.text(QAccessible.Text.Description))
        box.setFocus()
        self.wait(box.hasFocus)
        with patch.object(self.session, "request", wraps=self.session.request) as pipe:
            QTest.keyClicks(box, "Local estimate")
            self.assertEqual(self.result().toPlainText(), "Local estimate")
            QTest.keySequence(box, QKeySequence(QKeySequence.StandardKey.Undo))
            self.assertEqual(self.result().toPlainText(), "Example result")
            box.setPlainText(SAMPLE)
            self.assertEqual(self.result().toPlainText(), SAMPLE)
            QTest.keyClick(box, Qt.Key.Key_Tab)
            self.assertFalse(box.hasFocus())
            w.select("weight")
            w.select("@result")
            self.assertEqual(self.editor().toPlainText(), SAMPLE)
            self.editor().clear()
            self.assertEqual(self.result().toPlainText(), "Example result")
            self.settle()
            pipe.assert_not_called()
        self.assertFalse(w.draft.dirty or w.draft.can_undo)
        self.assertFalse(w.review_action.isEnabled())
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_wrapping_changes_the_real_result_while_edits_are_pending(self):
        w = self.shipping()
        long = "Ground delivery    Handling charge    Total estimate    " * 8
        box = self.editor()
        box.setPlainText(long)
        wrap = w.inspector.widget().findChild(QComboBox, "prop-wrap_result")
        modes = QPlainTextEdit.LineWrapMode

        def check(wrapped):
            self.settle()
            result = self.result()
            self.assertEqual(result.toPlainText(), long)
            self.assertEqual(
                result.lineWrapMode(), modes.WidgetWidth if wrapped else modes.NoWrap
            )
            self.assertEqual(result.horizontalScrollBar().maximum() > 0, not wrapped)
            lines = result.document().firstBlock().layout().lineCount()
            self.assertEqual(lines > 1, wrapped)

        check(True)
        wrap.setCurrentIndex(1)
        long += "Updated during preview"
        box.setPlainText(long)
        check(False)
        self.assertEqual(w.draft.overrides, {"wrap_result": False})
        w.undo_action.trigger()
        check(True)
        self.assertEqual(self.editor().toPlainText(), long)
        w.redo_action.trigger()
        check(False)
        wrap = w.inspector.widget().findChild(QComboBox, "prop-wrap_result")
        wrap.setCurrentIndex(2)
        check(True)
        self.assertEqual(w.draft.overrides, {"wrap_result": True})

    def test_save_preserves_local_text_but_reload_clears_it(self):
        w = self.shipping()
        with patch.object(self.session, "request", wraps=self.session.request) as pipe:
            self.editor().setPlainText(SAMPLE)
            qt_desktop.Desktop.type_text(self, "result_label", "Estimate")
            self.editor().setFocus()
            self.review("Estimate", accept=False)
            self.wait(lambda: w.focusWidget() is self.editor())
            self.assertEqual(self.result().toPlainText(), SAMPLE)
            self.review("Estimate")
            self.assertEqual(self.editor().toPlainText(), SAMPLE)
            self.assertEqual(self.result().toPlainText(), SAMPLE)
            self.assertFalse(w.draft.dirty)
            self.assertNotIn("Local example", repr(pipe.call_args_list))
        settings = self.path.with_suffix(".hug.toml").read_text()
        self.assertIn('result_label = "Estimate"', settings)
        self.assertNotIn("Local example", settings)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertFalse((self.path.parent / "imported").exists())
        # The canvas can reuse the identical form, including its result widget.
        w.reload()
        self.settle()
        w.select("@result")
        self.assertFalse(self.editor().toPlainText())
        self.assertEqual(self.result().toPlainText(), "Example result")

    def test_textarea_named_result_and_switching_same_shape_targets(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        source = qt_desktop.MARKER + b"def show(result: str):\n    return result\n"
        (root / "first.py").write_bytes(source)
        w = qt_desktop.Desktop.project(self, root)
        w.watch.stop()
        self.wait(lambda: w.draft and not w.pending)
        w.select("result")
        rows = w.inspector.widget().findChild(QComboBox, "prop-rows")
        rows.setCurrentIndex(rows.findData(4))
        self.settle()
        w.select("@result")
        self.editor().setPlainText(SAMPLE)
        self.assertEqual(self.result().toPlainText(), SAMPLE)
        boxes = w.canvas.widget().findChildren(QPlainTextEdit, "result")
        (field,) = [box for box in boxes if not box.isReadOnly()]
        self.assertEqual(field.toPlainText(), "Example")
        w.undo_action.trigger()
        self.settle()
        self.assertFalse(w.draft.dirty)
        self.assertEqual(self.result().toPlainText(), SAMPLE)
        (root / "next.py").write_bytes(source)
        w.targets = self.session.request("rescan")["targets"]
        target = next(i for i, t in enumerate(w.targets) if t["file"] == "next.py")
        w.load(target)
        self.settle()
        self.assertEqual(w.target, target)
        w.select("@result")
        self.assertFalse(self.editor().toPlainText())
        self.assertEqual(self.result().toPlainText(), "Example result")
        self.assertFalse((root / "imported").exists())

    def test_page_has_no_sample_editor_and_loads_no_results(self):
        w = qt_desktop.Desktop.open(self, "board/board.py", "home")
        key = next(k for k, node in w.nodes.items() if node["kind"] == "form")
        w.select(key)
        self.assertIsNone(self.editor())
        self.assertEqual(self.result().toPlainText(), "No results loaded")
        self.assertFalse((self.path.parent / "imported").exists())


if __name__ == "__main__":
    unittest.main()
