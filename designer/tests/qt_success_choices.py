"""Check the installed native selection widget without importing project code."""

import os
import unittest

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QVBoxLayout

from hug_studio.success_choices import SuccessChoices

KEY = Qt.Key
WRITER = {
    "file": "posts.py",
    "name": "create_post",
    "fields": ["email", "text", "unknown"],
    "success_inputs": ["email", "text"],
}


class Choices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dialog = QDialog()
        self.addCleanup(self.dialog.close)
        layout = QVBoxLayout(self.dialog)
        self.choices = SuccessChoices()
        layout.addWidget(self.choices)
        self.after = QPushButton("Review")
        layout.addWidget(self.after)
        self.changes = []
        self.choices.changed.connect(lambda: self.changes.append(self.values()))

    def values(self):
        return self.choices.clear_names(), self.choices.focus_name()

    def test_keyboard_choices_are_independent_and_opt_in(self):
        c = self.choices
        c.set_writer(WRITER)
        self.dialog.show()
        self.app.processEvents()
        self.assertTrue(c.clear.hasFocus())
        self.assertEqual(c.clear.accessibleName(), "Clear after success")
        self.assertIn("Space", c.clear.accessibleDescription())
        self.assertEqual(c.focus.accessibleName(), "Focus after success")
        self.assertFalse(c.focus.isEditable())
        self.assertEqual(c.clear.count(), 2)
        self.assertEqual(self.values(), ([], None))
        QTest.keyClick(c.clear, KEY.Key_Down)
        self.assertEqual(self.changes, [])
        QTest.keyClick(c.clear, KEY.Key_Space)
        QTest.keyClick(c.clear, KEY.Key_Tab)
        self.assertTrue(c.focus.hasFocus())
        QTest.keyClick(c.focus, KEY.Key_End)
        self.assertEqual(self.changes, [(["text"], None), (["text"], "text")])
        QTest.keyClick(c.focus, KEY.Key_Backtab)
        QTest.keyClick(c.clear, KEY.Key_Space)
        self.assertEqual(self.values(), ([], "text"))
        QTest.keyClick(c.clear, KEY.Key_Tab)
        QTest.keyClick(c.focus, KEY.Key_Home)
        self.assertEqual(self.values(), ([], None))
        QTest.keyClick(c.focus, KEY.Key_Tab)
        self.assertTrue(self.after.hasFocus())

    def test_restores_authored_order_and_only_exact_public_controls(self):
        c = self.choices
        names = ["parcel.weight", "parcel.name", "note"]
        c.set_writer(
            {
                "fields": ["parcel", "note", "unknown"],
                "success_inputs": [
                    *names,
                    "note",
                    "_actor",
                    "a._secret",
                    ".name",
                    "x,y",
                    "class",
                    None,
                ],
            },
            cleared=["note", "parcel.weight", "unknown"],
            focused="parcel.weight",
        )
        self.assertEqual(self.changes, [])
        self.assertEqual(
            [c.focus.itemData(i) for i in range(c.focus.count())], [None, *names]
        )
        self.assertEqual(self.values(), (["note", "parcel.weight"], "parcel.weight"))
        c.focus.setCurrentIndex(0)
        self.assertEqual(self.values(), (["note", "parcel.weight"], None))
        c.clear.item(1).setCheckState(Qt.CheckState.Checked)
        self.assertEqual(c.clear_names(), ["note", "parcel.weight", "parcel.name"])

    def test_never_transfers_choices_to_a_different_writer_or_signature(self):
        c = self.choices
        for change in (
            {"name": "edit_post"},
            {"file": "archive.py"},
            {"success_inputs": ["text"]},
        ):
            with self.subTest(change=change):
                c.set_writer(WRITER, cleared=["text"], focused="text")
                c.set_writer(WRITER | {"line": 50})
                self.assertEqual(self.values(), (["text"], "text"))
                c.set_writer(WRITER | change)
                self.assertEqual(self.values(), ([], None))
        self.assertEqual(self.changes, [])

    def test_no_writer_or_no_verified_inputs_hides_and_resets_both_controls(self):
        c = self.choices
        for target in (
            None,
            {"fields": ["text"]},
            {"success_inputs": []},
            {"success_inputs": "text"},
        ):
            c.set_writer(WRITER, cleared=["text"], focused="text")
            c.set_writer(target)
            self.assertTrue(c.isHidden())
            self.assertEqual(c.clear.count(), 0)
            self.assertEqual(c.focus.count(), 1)
            self.assertEqual(self.values(), ([], None))
        c.set_writer(WRITER, cleared=["unknown"], focused="unknown")
        self.assertEqual(self.values(), ([], None))

    def test_long_list_is_bounded_and_last_control_is_keyboard_reachable(self):
        c = self.choices
        names = ["a" * 512, *[f"field_{i}" for i in range(999)]]
        c.set_writer({"success_inputs": names})
        self.dialog.resize(300, 240)
        self.dialog.show()
        self.app.processEvents()
        self.assertLessEqual(self.dialog.width(), 300)
        self.assertGreater(c.clear.verticalScrollBar().maximum(), 0)
        self.assertLessEqual(c.clear.viewport().height(), c.clear.sizeHintForRow(0) * 4)
        QTest.keyClick(c.clear, KEY.Key_End)
        QTest.keyClick(c.clear, KEY.Key_Space)
        QTest.keyClick(c.clear, KEY.Key_Tab)
        QTest.keyClick(c.focus, KEY.Key_End)
        self.assertEqual(self.values(), ([names[-1]], names[-1]))


if __name__ == "__main__":
    unittest.main()
