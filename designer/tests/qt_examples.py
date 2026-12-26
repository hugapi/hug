"""Review real companion edits in an installed offscreen studio, with no app imports."""

import json
import sys
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit

from hug_studio.example_edit import ExampleEdit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_options

KEY = Qt.Key
SHIPPING = b"""import hug
from pathlib import Path
Path(__file__).with_name("imported").touch()

@hug.example(weight=10, international=True).named("International").returns(45)
def home(weight: float, international: bool = False):
    Path(__file__).with_name("called").touch()
    return weight * (4.50 if international else 1.25)
"""
ZERO = {
    "id": "zero",
    "name": "Empty parcel",
    "inputs": {"weight": 0, "international": False},
    "expectation": {"kind": "returns", "value": 0},
}


class Examples(qt_options.StudioCase):
    def open(self, source=SHIPPING):
        w = self.examples(source)
        self.path = self.root / "app.home.examples.json"
        self.panel = w.examples
        return w

    def press(self, button):
        self.assertTrue(button.isVisible() and button.isEnabled(), button.text())
        button.setFocus()
        QTest.keyClick(button, KEY.Key_Space)
        self.wait(lambda: not self.window.pending)

    def dialog(self, button):
        self.press(button)
        dialog = QApplication.activeModalWidget()
        self.assertIsInstance(dialog, ExampleEdit)
        return dialog

    def zero(self):
        d = self.dialog(self.panel.new)
        d.identifier.setText("zero")
        d.name.setText("Empty parcel")
        d.inputs["weight"].text.setText("0")
        d.inputs["international"].kind.setCurrentText("False")
        d.expected.kind.setCurrentText("Return number")
        d.expected.text.setText("0")
        return d

    def approve(self, d):
        self.assertTrue(d.diff.isReadOnly())
        self.assertIn(self.path.name, d.diff.toPlainText(), d.problem.text())
        self.assertFalse(d.approve.isChecked() or d.save.isEnabled())
        self.press(d.approve)
        QTest.keyClick(d.approve, KEY.Key_Tab)
        self.assertTrue(d.save.hasFocus())
        QTest.keyClick(d.save, KEY.Key_Backtab)
        self.assertTrue(d.approve.hasFocus())
        QTest.keyClick(d.approve, KEY.Key_Tab)
        QTest.keyClick(d.save, KEY.Key_Space)
        self.wait(lambda: not self.window.pending)

    def saved(self, d, *cases):
        self.approve(d)
        self.assertIsNone(QApplication.activeModalWidget())
        if cases:
            content = self.path.read_bytes()
            self.assertEqual(json.loads(content), {"version": 1, "cases": list(cases)})
            self.files[self.path.name] = content
            return content
        self.assertFalse(self.path.exists())
        self.files.pop(self.path.name, None)

    def test_create_edit_remove_reverse_and_reapply_keep_unrelated_work(self):
        w = self.open()
        self.assertFalse(self.panel.edit.isVisible() or self.panel.remove.isVisible())
        w.select("@result")
        sample = w.inspector.findChild(QPlainTextEdit, "sample-output")
        sample.setPlainText("Local mock")
        w.inspector.findChild(QLineEdit, "prop-result_label").setText("Price")
        self.wait(lambda: w.generation == w.preview_generation)
        d = self.zero()
        self.press(d.review)
        self.assertFalse(self.path.exists())
        self.assertIn('"value": 0', d.diff.toPlainText())
        self.press(d.back)
        self.assertEqual(d.expected.text.text(), "0")
        self.press(d.review)
        added = "".join(
            s[1:]
            for s in d.diff.toPlainText().splitlines(True)
            if s.startswith("+") and not s.startswith("+++")
        )
        first = self.saved(d, ZERO)
        self.assertEqual(first, added.encode())
        self.assertIs(json.loads(first)["cases"][0]["inputs"]["international"], False)
        self.assertEqual(self.panel.choice.currentText(), "Empty parcel")
        self.assertIsNone(self.panel.inputs)
        self.press(self.panel.load)
        self.assertEqual(
            w.canvas.findChild(QPlainTextEdit, "result").toPlainText(), "Local mock"
        )
        d = self.dialog(self.panel.edit)
        self.assertTrue(d.identifier.isReadOnly())
        self.assertEqual(d.identifier.text(), "zero")
        self.assertEqual(d.expected.text.text(), "0")
        d.name.setText("No parcel")
        d.inputs["weight"].text.setText("-1")
        d.inputs["international"].kind.setCurrentText("Omit input")
        d.expected.kind.setCurrentText("Raise exception")
        d.expected.text.setText("ValueError")
        self.press(d.review)
        self.assertEqual(self.path.read_bytes(), first)
        changed = {
            "id": "zero",
            "name": "No parcel",
            "inputs": {"weight": -1},
            "expectation": {"kind": "raises", "value": "ValueError"},
        }
        second = self.saved(d, changed)
        self.assertIsNone(self.panel.inputs)
        d = self.dialog(self.panel.remove)
        self.assertIn("Delete file", d.notice.text())
        QTest.keyClick(d, KEY.Key_Escape)
        self.assertEqual(self.path.read_bytes(), second)
        self.saved(self.dialog(self.panel.remove))
        self.assertIn("Undo", self.panel.reverse.text())
        self.assertEqual(self.saved(self.dialog(self.panel.reverse), changed), second)
        self.assertIn("Redo", self.panel.reverse.text())
        self.saved(self.dialog(self.panel.reverse))
        self.assertEqual(w.draft.overrides, {"result_label": "Price"})
        self.assertTrue(w.draft.can_undo)
        self.assertEqual(w.selection, "@result")
        self.assertEqual(sample.toPlainText(), "Local mock")
        self.unchanged()

    def test_typed_values_survive_a_real_reopen(self):
        self.open(b"""from typing import Literal
from pathlib import Path
Path(__file__).with_name("imported").touch()

def home(count: int, label: str, fee: float | None, lane: Literal["", "road"], active: bool = True):
    raise AssertionError
""")
        d = self.dialog(self.panel.new)
        d.identifier.setText("special")
        d.inputs["count"].text.setText("0.1")
        d.inputs["fee"].kind.setCurrentText("Null")
        d.inputs["lane"].kind.setCurrentText('""')
        self.press(d.review)
        self.assertIn("count", d.problem.text())
        d.inputs["count"].text.setText("0")
        self.press(d.review)
        self.assertIn("Expectation", d.problem.text())
        d.expected.kind.setCurrentText("Return false")
        self.press(d.review)
        case = {
            "id": "special",
            "inputs": {"count": 0, "label": "", "fee": None, "lane": ""},
            "expectation": {"kind": "returns", "value": False},
        }
        first = self.saved(d, case)
        self.assertIs(json.loads(first)["cases"][0]["expectation"]["value"], False)
        self.window.load(self.window.target)
        self.wait(lambda: not self.window.pending)
        d = self.dialog(self.panel.edit)
        self.assertEqual(
            d.draft(),
            {
                "name": None,
                "inputs": case["inputs"],
                "expectation": case["expectation"],
            },
        )
        d.expected.kind.setCurrentText("Inputs only")
        self.press(d.review)
        self.saved(d, case | {"expectation": {"kind": "input"}})

    def test_duplicate_name_unsafe_values_and_external_file_preserve_the_draft(self):
        self.open()
        d = self.zero()
        d.name.setText("International")
        self.press(d.review)
        self.assertIn("distinct", d.problem.text())
        d.name.setText("Bearer SENSITIVE")
        self.press(d.review)
        self.assertTrue(d.problem.text())
        self.assertNotIn("SENSITIVE", d.problem.text() + d.diff.toPlainText())
        self.assertFalse(self.path.exists())
        d.name.setText("Empty parcel")
        self.press(d.review)
        external = json.dumps(
            {"version": 1, "cases": [ZERO | {"name": "External"}]}
        ).encode()
        self.path.write_bytes(external)
        self.files[self.path.name] = external
        self.approve(d)
        self.assertIn("changed", d.problem.text())
        self.assertFalse(d.save.isVisible())
        self.press(d.back)
        self.assertEqual(d.name.text(), "Empty parcel")
        self.press(d.cancel)
        self.assertFalse(self.panel.reverse.isVisible())
        self.unchanged()

    def test_removing_one_case_preserves_the_other_and_undo_restores_both(self):
        self.open()
        d = self.zero()
        self.press(d.review)
        self.saved(d, ZERO)
        d = self.dialog(self.panel.new)
        d.identifier.setText("local")
        d.inputs["weight"].text.setText("1.5")
        d.expected.kind.setCurrentText("Return null")
        self.press(d.review)
        self.press(d.approve)
        self.press(d.back)
        d.expected.kind.setCurrentText("Return text")
        d.expected.text.setText("<em>local</em>")
        self.press(d.review)
        other = {
            "id": "local",
            "inputs": {"weight": 1.5},
            "expectation": {"kind": "returns", "value": "<em>local</em>"},
        }
        both = self.saved(d, ZERO, other)
        self.panel.choice.setCurrentText("Empty parcel")
        d = self.dialog(self.panel.remove)
        self.assertIn("Write file", d.notice.text())
        self.saved(d, other)
        self.assertEqual(self.saved(self.dialog(self.panel.reverse), ZERO, other), both)

    def test_external_source_edit_denies_reversal_after_review(self):
        self.open()
        d = self.zero()
        self.press(d.review)
        self.saved(d, ZERO)
        d = self.dialog(self.panel.reverse)
        self.files["app.py"] += b"\n# written elsewhere\n"
        (self.root / "app.py").write_bytes(self.files["app.py"])
        self.approve(d)
        self.assertTrue(d.problem.text())
        self.assertFalse(d.save.isVisible())
        self.press(d.cancel)
        self.unchanged()


if __name__ == "__main__":
    unittest.main()
