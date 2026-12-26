"""Offscreen keyboard navigation over a real installed, import-free preview."""

import os
import sys
import unittest
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAccessible, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QPlainTextEdit

from hug_studio.chooser import Chooser
from hug_studio.desktop import Studio
from hug_studio.native_checks import NativeChecks

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop
import qt_sections
from qt_create import BOARD, MARKER
from qt_sections import AUTH, form, table
from test_runtime import NAME, TRIPWIRE

KEY = Qt.Key
BOARD_H3 = MARKER + BOARD.read_bytes().replace(
    b'hug.heading("Post board"),',
    b'hug.heading("Post board"), hug.heading("Contribute", level=3),',
)


class Review(unittest.TestCase):
    wait = qt_desktop.Desktop.wait
    project = qt_sections.Sections.project
    unchanged = qt_sections.Sections.unchanged

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def open(self, source, name, *, full=False, **files):
        self.project(source, narrow=None if full else name, **files)
        w = self.window = Studio(self.session)
        self.addCleanup(qt_desktop.Desktop.retire, w)
        self.assertFalse(w.checks_action.isEnabled())
        if full:
            timer = QTimer(w)

            def choose():
                d = self.app.activeModalWidget()
                if isinstance(d, Chooser):
                    timer.stop()
                    d.search.setText(name)
                    if (
                        d.selected is not None
                        and self.targets[d.selected]["name"] == name
                    ):
                        d.accept()
                    else:
                        d.reject()

            timer.timeout.connect(choose)
            timer.start(10)
        w.resize(520, 680)
        w.show()
        self.wait(lambda: w.draft and not w.pending)
        self.assertEqual(w.draft.opened["name"], name)
        w.activateWindow()
        self.app.processEvents()
        return w

    def report(self):
        w = self.window
        self.wait(w.checks_action.isEnabled)
        QTest.keySequence(w, QKeySequence("Ctrl+Shift+A"))
        self.wait(lambda: isinstance(self.app.activeModalWidget(), NativeChecks))
        d = self.app.activeModalWidget()
        self.wait(d.listing.hasFocus)
        self.assertTrue(d.detail.isReadOnly())
        return d

    def jump(self, d, key):
        w = self.window
        QTest.keyClick(d.listing, KEY.Key_Return)
        self.wait(w.tree.hasFocus)
        self.assertEqual(w.selection, key)
        self.assertEqual(w.workspace.tabs.currentIndex(), 0)
        self.assertFalse(w.search.text())
        self.assertTrue(w.tree.visualItemRect(w.rows[key]).isValid())
        self.assertTrue(w.canvas._handles[key][1].isChecked())

    def test_repeat_label_ignores_private_inputs_and_local_samples(self):
        w = self.open(TRIPWIRE, NAME)
        field = w.inspector.widget().findChild(QLineEdit, "prop-label")
        field.setText("international")
        self.assertFalse(w.checks_action.isEnabled())
        self.wait(w.checks_action.isEnabled)
        w.select("@result")
        sample = w.inspector.widget().findChild(QPlainTextEdit, "sample-output")
        w.workspace.reveal(sample)
        sample.setFocus()
        sample.setPlainText("private-sample")
        self.wait(sample.hasFocus)
        d = self.report()
        self.assertIn("Repeated label · International", d.detail.toPlainText())
        self.assertIn("weight and international", d.detail.toPlainText())
        self.assertEqual(
            [r[0] for r in d.groups["Form order"]],
            ["weight", "international", "@button"],
        )
        for hidden in ("_actor", "canary", "private-sample"):
            self.assertNotIn(hidden, str(d.groups))
        iface = QAccessible.queryAccessibleInterface(d.listing)
        self.assertEqual(iface.role(), QAccessible.Role.List)
        self.assertEqual(iface.text(QAccessible.Text.Name), "Items to review")
        self.assertTrue(iface.child(0).state().selected)
        QTest.keyClick(d.listing, KEY.Key_Escape)
        self.wait(sample.hasFocus)
        self.assertEqual(sample.toPlainText(), "private-sample")
        self.jump(self.report(), "international")
        self.assertTrue(w.draft.dirty)

    def test_heading_jump_and_recheck_draft_then_follow_reader(self):
        w = self.open(BOARD_H3, "home")
        w.tree.collapseAll()
        w.search.setText("not in the tree")
        d = self.report()
        d.resize(320, 440)
        self.app.processEvents()
        self.assertEqual(d.listing.horizontalScrollBar().maximum(), 0)
        self.assertIn("H1 is followed by H3", d.detail.toPlainText())
        self.jump(d, "0.1")
        level = w.inspector.widget().findChild(QComboBox)
        level.setCurrentText("2")
        self.assertFalse(w.checks_action.isEnabled())
        d = self.report()
        self.assertFalse(d.groups["Items to review"])
        self.assertEqual(d.groups["Heading order"][1][1], "H2 · Contribute")
        self.assertNotIn("_email", str(d.groups))
        QTest.keyClick(d.listing, KEY.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        self.assertTrue(d.group.hasFocus())
        QTest.keyClick(d.group, KEY.Key_End)
        QTest.keyClick(d.group, KEY.Key_Tab)
        self.assertEqual(d.listing.accessibleName(), "Actions and updates")
        self.assertTrue(d.listing.hasFocus())
        self.assertIn("Clear text. Focus text.", d.detail.toPlainText())
        QTest.keyClick(d.listing, KEY.Key_Down)
        self.assertIn("Refresh after composer.success.", d.detail.toPlainText())
        self.assertIn("Poll every 30 seconds.", d.detail.toPlainText())
        self.jump(d, "0.3")
        self.assertTrue(w.draft.dirty)

    def test_zero_inputs_and_empty_listing_fallback(self):
        self.open(MARKER + b"def ping(): return 'ok'\n", "ping")
        d = self.report()
        self.assertIn("No issues found", d.summary.text())
        self.assertEqual(d.group.currentData(), "Form order")
        self.assertEqual(d.listing.count(), 1)
        self.assertIn("Submit button", d.detail.toPlainText())
        # Exercise the guard for a projection without any navigable entries.
        d.group.clear()
        self.assertFalse(d.jump.isEnabled())
        self.assertIn("No headings or controls", d.detail.toPlainText())
        self.assertTrue(d.close_button.hasFocus())
        QTest.keyClick(d.close_button, KEY.Key_Escape)

    def test_clean_board_defaults_to_actions_and_keypad_enter(self):
        self.open(MARKER + BOARD.read_bytes(), "home")
        d = self.report()
        self.assertEqual(d.group.currentData(), "Actions and updates")
        self.assertIn("No issues found", d.summary.text())
        QTest.keyClick(d.listing, KEY.Key_Enter)
        self.wait(self.window.tree.hasFocus)
        self.assertEqual(self.window.selection, "0.1")

    def test_invalidation_and_no_stale_jumps(self):
        w = self.open(BOARD_H3.replace(b"refresh_on=", b"invalidate_on="), "home")
        d = self.report()
        action = d.groups["Actions and updates"][-1][-1]
        self.assertIn("Mark stale after composer.success.", action)
        self.assertNotIn("Refresh after", action)
        # Simulate a projection replacement while the modal report is open.
        original = w.selection
        w.generation += 1
        QTest.keyClick(d.listing, KEY.Key_Return)
        self.assertEqual(w.selection, original)
        self.assertIn("Preview changed", w.statusBar().currentMessage())

    def test_failed_preview_and_disk_conflict_disable_review(self):
        w = self.open(TRIPWIRE, NAME)
        w.change("weight", "rows", -1)
        self.wait(lambda: not w.preview_timer.isActive() and not w.pending)
        self.assertIn("Preview out of date", w.statusBar().currentMessage())
        self.assertFalse(w.checks_action.isEnabled())
        w.undo_action.trigger()
        self.wait(w.checks_action.isEnabled)
        w.change("weight", "label", "Unit")
        self.wait(w.checks_action.isEnabled)
        self.before["app.py"] += b"\n# external edit\n"
        (self.root / "app.py").write_bytes(self.before["app.py"])
        w.poll()
        self.wait(lambda: w.conflict)
        self.assertFalse(w.checks_action.isEnabled())

    def test_shared_table_scoped_access_and_literal_commas(self):
        self.open(table.PLACED, "desk", full=True, auth=AUTH, stockroom=table.STOCK)
        d = self.report()
        self.assertEqual(
            d.groups["Heading order"], [("0.0.1", "H2 · Returns", "Shared section")]
        )
        self.assertIn("No visible H1", str(d.groups["Items to review"]))
        tables = d.groups["Forms and tables in reading order"]
        self.assertIn('["area, zone", "category"]', tables[0][2])
        self.assertIn("desk.stock", tables[0][1])
        self.assertIn("lobby.stock", tables[1][1])
        self.assertNotIn("private-row-marker", str(d.groups))
        d.group.setCurrentIndex(d.group.findData("Actions and updates"))
        self.assertIn("Visitor filters · category", d.detail.toPlainText())
        self.assertIn("Receives the current account as _actor", d.detail.toPlainText())
        self.jump(d, "0.0.1")

    def test_missing_shared_scope_and_private_writer_are_not_guessed(self):
        self.open(form.PLACED, "desk", auth=AUTH, notes=form.WRITER)
        d = self.report()
        self.assertIn("Open the full module", d.detail.toPlainText())
        self.assertNotIn("save_note", str(d.groups))
        self.assertNotIn("Tools & repairs", str(d.groups))
        self.jump(d, "0.1")

    def test_scoped_shared_form_uses_the_call_argument(self):
        self.open(form.PLACED, "desk", full=True, auth=AUTH, notes=form.WRITER)
        d = self.report()
        self.assertIn("H2 · Tools & repairs", str(d.groups["Heading order"]))
        self.assertNotIn("Return notes", str(d.groups))
        d.group.setCurrentIndex(d.group.findData("Actions and updates"))
        self.assertIn("Clear note. Focus note.", d.detail.toPlainText())
        self.assertIn("current account as _actor", d.detail.toPlainText())
        self.jump(d, "0.1")

    def test_opaque_layer_and_extra_title_are_separate_warnings(self):
        self.open(
            MARKER
            + b"""import hug

@hug.page("/")
def home():
    return hug.column(hug.heading("Site"), hug.heading("Other"), dynamic())
""",
            "home",
        )
        d = self.report()
        self.assertIn("Another top-level heading", d.detail.toPlainText())
        QTest.keyClick(d.listing, KEY.Key_Down)
        self.assertIn("Check this layer in Python", d.detail.toPlainText())
        self.jump(d, "0.2")


if __name__ == "__main__":
    unittest.main()
