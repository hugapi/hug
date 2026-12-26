"""Exercise example authoring and reviewed, one-at-a-time synthetic tests."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
)

from hug_studio.example_edit import ExampleEdit, SampleInputs
from hug_studio.sample_output import ExampleTest, InterfaceTest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop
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
ASSERTIONS = b"""from pathlib import Path
import hug
Path(__file__).with_name("imported").touch()

@hug.example(weight=10).named("Standard").returns(12.5)
@hug.example(weight=0).named("Price drift").returns(0)
@hug.example(weight=-1).named("Negative").raises(ValueError)
@hug.example(weight=2).named("Preview")
@hug.example(weight=3).named("Label").returns("Parcel <b>A</b>")
@hug.example(weight=4).named("Flag").returns(False)
@hug.example(weight=5).named("Nothing").returns(None)
@hug.example(weight=6).named("Count").returns(0)
def home(weight: float):
    with Path(__file__).with_name("called").open("ab") as output:
        output.write(b"x")
    print("PRIVATE_LOG")
    if weight < 0:
        raise ValueError("PRIVATE_EXCEPTION")
    if weight in (3,4,5,6):
        return {3:"Parcel <b>A</b>", 4:False, 5:None, 6:0}[weight]
    return weight * 1.25 if weight else "PRIVATE_RESULT"
"""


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

    def samples(self, capture=False):
        self.press(self.panel.capture if capture else self.panel.samples)
        d = QApplication.activeModalWidget()
        self.assertIsInstance(d, SampleInputs)
        return d

    def test_manual_preview_captures_only_checked_inputs_and_no_output(self):
        w = self.open()
        self.press(self.panel.load)
        self.assertFalse(
            self.panel.samples.isVisible() or self.panel.capture.isVisible()
        )
        self.press(self.panel.clear)
        w.select("@result")
        output = w.inspector.findChild(QPlainTextEdit, "sample-output")
        output.setPlainText("UNRELATED_DISPLAY_TEXT")
        d = self.samples()
        self.assertTrue(
            all(row.kind.currentData() == "omit" for row in d.rows.values())
        )
        self.press(d.next)
        self.assertIn("at least one", d.problem.text())
        d.rows["weight"].kind.setCurrentText("Number")
        d.rows["weight"].text.setText("0")
        d.rows["international"].kind.setCurrentText("False")
        self.press(d.next)
        self.assertEqual(w.canvas.findChild(QLineEdit, "weight").text(), "0")
        self.assertFalse(w.canvas.findChild(QCheckBox, "international").isChecked())
        self.assertFalse(w.canvas.findChild(QPushButton, "submit").isEnabled())
        self.assertIn(
            "Manual sample inputs", w.canvas.findChild(QLabel, "previewNote").text()
        )
        self.assertFalse(w.draft.dirty or w.draft.can_undo)
        d = self.samples(capture=True)
        self.assertTrue(all(not check.isChecked() for check in d.rows.values()))
        self.press(d.next)
        self.assertIn("at least one", d.problem.text())
        self.press(d.rows["weight"])
        self.press(d.next)
        proposal = QApplication.activeModalWidget()
        self.assertIsInstance(proposal, ExampleEdit)
        self.assertEqual(proposal.inputs["weight"].text.text(), "0")
        self.assertEqual(proposal.inputs["international"].kind.currentData(), "omit")
        self.assertEqual(proposal.expected.kind.currentIndex(), -1)
        self.assertEqual(proposal.expected.text.text(), "")
        proposal.identifier.setText("zero")
        self.press(proposal.review)
        self.assertIn("Expectation", proposal.problem.text())
        proposal.expected.kind.setCurrentText("Return number")
        proposal.expected.text.setText("0")
        self.press(proposal.review)
        self.assertNotIn("UNRELATED_DISPLAY_TEXT", proposal.diff.toPlainText())
        self.unchanged()
        self.saved(
            proposal,
            {
                "id": "zero",
                "inputs": {"weight": 0},
                "expectation": {"kind": "returns", "value": 0},
            },
        )
        self.assertIsNone(self.panel.inputs)
        self.assertFalse(self.panel.capture.isVisible())
        self.assertEqual(output.toPlainText(), "UNRELATED_DISPLAY_TEXT")

    def test_capture_omits_required_fields_until_explicit_and_cancel_keeps_samples(
        self,
    ):
        w = self.open(b"""from pathlib import Path
Path(__file__).with_name("imported").touch()

def home(tag: str, note: str="Unselected source text", fee: float | None=10.0, rush: bool=True):
    raise AssertionError
""")
        d = self.samples()
        d.rows["tag"].kind.setCurrentText("Text")
        d.rows["tag"].text.setText("EXCLUDED")
        d.rows["note"].kind.setCurrentText("Text")
        d.rows["fee"].kind.setCurrentText("Null")
        d.rows["rush"].kind.setCurrentText("False")
        self.press(d.next)
        self.assertTrue(w.canvas.findChild(QCheckBox, "").isChecked())
        d = self.samples(capture=True)
        for key in ("note", "fee", "rush"):
            self.press(d.rows[key])
        self.press(d.next)
        proposal = QApplication.activeModalWidget()
        self.assertEqual(proposal.inputs["tag"].kind.currentIndex(), -1)
        self.assertEqual(proposal.inputs["tag"].text.text(), "")
        proposal.identifier.setText("manual")
        proposal.expected.kind.setCurrentText("Return null")
        self.press(proposal.review)
        self.assertIn("tag", proposal.problem.text())
        proposal.inputs["tag"].kind.setCurrentText("Text")
        proposal.inputs["tag"].text.setText("approved")
        self.press(proposal.review)
        self.assertIn('"note": ""', proposal.diff.toPlainText())
        self.assertIn('"rush": false', proposal.diff.toPlainText())
        self.assertIn('"fee": null', proposal.diff.toPlainText())
        self.assertNotIn("EXCLUDED", proposal.diff.toPlainText())
        self.assertNotIn("Unselected source text", proposal.diff.toPlainText())
        self.press(proposal.cancel)
        d = self.samples()
        self.assertEqual(d.rows["tag"].text.text(), "EXCLUDED")
        QTest.keyClick(d, KEY.Key_Escape)
        self.press(self.panel.clear)
        self.assertIsNone(self.panel.inputs)
        self.assertFalse(self.panel.capture.isVisible())
        self.assertIs(w.focusWidget(), self.panel.samples)
        self.unchanged()

    def test_partial_sample_omits_placeholders_and_reloads_without_retaining_values(
        self,
    ):
        w = self.open()
        d = self.samples()
        d.rows["international"].kind.setCurrentText("True")
        self.press(d.next)
        weight = w.canvas.findChild(QLineEdit, "weight")
        self.assertEqual(weight.text(), "")
        self.assertIn("Omitted", weight.accessibleDescription())
        d = self.samples(capture=True)
        self.assertEqual(list(d.rows), ["international"])
        QTest.keyClick(d, KEY.Key_Escape)
        w.reload()
        self.wait(lambda: not w.pending)
        self.assertIsNone(self.panel.inputs)
        self.assertFalse(self.panel.capture.isVisible())
        d = self.samples()
        self.assertEqual(d.rows["international"].kind.currentData(), "omit")
        QTest.keyClick(d, KEY.Key_Escape)
        self.unchanged()

    def test_number_matches_capture_when_only_its_representation_changes(self):
        w = self.open(SHIPPING)
        for text in ("10", "0", "-0.0", "0.0", "0"):
            with self.subTest(text=text):
                d = self.samples()
                d.rows["weight"].kind.setCurrentText("Number")
                d.rows["weight"].text.setText(text)
                self.press(d.next)
                field = w.canvas.findChild(QLineEdit, "weight")
                self.assertFalse(field.isEnabled())
                self.assertEqual(field.text(), text)
                d = self.samples(capture=True)
                self.press(d.rows["weight"])
                self.press(d.next)
                proposal = QApplication.activeModalWidget()
                self.assertEqual(proposal.inputs["weight"].text.text(), text)
                proposal.identifier.setText("parcel")
                proposal.expected.kind.setCurrentText("Inputs only")
                self.press(proposal.review)
                self.assertIn(f'"weight": {text}\n', proposal.diff.toPlainText())
                self.press(proposal.cancel)

    def test_optional_choice_captures_empty_literal_null_and_omission(self):
        w = self.open(b"""from typing import Literal
from pathlib import Path
Path(__file__).with_name("imported").touch()

def home(agree: bool, status: Literal["", "(empty)", "paid"] | None = None):
    raise AssertionError
""")
        for name, extra in (
            ('""', {"status": ""}),
            ('"(empty)"', {"status": "(empty)"}),
            ("Null", {"status": None}),
            ("Omit input", {}),
        ):
            with self.subTest(choice=name):
                d = self.samples()
                d.rows["agree"].kind.setCurrentText("False")
                d.rows["status"].kind.setCurrentText(name)
                self.press(d.next)
                choice = w.canvas.findChild(QComboBox, "status")
                self.assertFalse(choice.isEnabled())
                self.assertEqual(choice.currentData(), extra.get("status"))
                self.assertEqual(
                    w.canvas.findChild(QCheckBox, "").isChecked(), name == "Null"
                )
                self.assertEqual("Omitted" in choice.accessibleDescription(), not extra)
                if name == '""':
                    self.assertIn("Empty string", choice.accessibleDescription())
                    self.assertNotEqual(choice.currentText(), "(empty)")
                elif name == '"(empty)"':
                    self.assertEqual(choice.currentText(), "(empty)")
                d = self.samples(capture=True)
                self.assertEqual(set(d.rows), {"agree", *extra})
                for check in d.rows.values():
                    self.press(check)
                self.press(d.next)
                proposal = QApplication.activeModalWidget()
                self.assertEqual(proposal.inputs["status"].kind.currentText(), name)
                self.assertIs(proposal.inputs["agree"].value(), False)
                proposal.expected.kind.setCurrentText("Inputs only")
                self.assertEqual(proposal.draft()["inputs"], {"agree": False, **extra})
                self.press(proposal.cancel)

    def review_case(self, name):
        self.panel.choice.setCurrentText(name)
        self.assertEqual(self.panel.choice.currentText(), name)
        self.press(self.panel.test)
        d = QApplication.activeModalWidget()
        self.assertIsInstance(d, ExampleTest)
        self.assertFalse(d.trust.isChecked() or d.run.isEnabled())
        self.assertFalse(d.show_result.isChecked())
        self.assertIn("private", d.show_result.accessibleDescription())
        text = d.summary.toPlainText()
        self.assertIn("app.py · home", text)
        self.assertIn("disposable", text)
        self.assertIn("account, files and network", text)
        self.assertIn('"weight"', text)
        return d

    def test_assertions_require_fresh_trust_and_only_reveal_the_verdict(self):
        self.open(ASSERTIONS)
        self.panel.choice.setCurrentText("Preview")
        self.assertFalse(self.panel.test.isEnabled())
        self.press(self.panel.load)
        d = self.review_case("Standard")
        self.assertIn("Expected return · 12.5", d.summary.toPlainText())
        self.press(d.trust)
        QTest.keyClick(d, KEY.Key_Escape)
        self.assertIsNone(QApplication.activeModalWidget())
        self.unchanged()
        for name, verdict in (
            ("Standard", "Test passed."),
            ("Price drift", "Test failed."),
            ("Negative", "Test passed."),
        ):
            d = self.review_case(name)
            if name == "Negative":
                self.assertIn(
                    "Expected exception · ValueError", d.summary.toPlainText()
                )
            self.unchanged()
            self.press(d.trust)
            QTest.keyClick(d.trust, KEY.Key_Tab)
            self.assertTrue(d.run.hasFocus())
            QTest.keyClick(d.run, KEY.Key_Space)
            self.assertFalse(d.run.isEnabled())
            self.wait(lambda: not self.window.pending)
            self.assertEqual(d.summary.toPlainText(), verdict)
            self.assertFalse(d.run.isVisible() or d.trust.isVisible())
            self.assertIsNone(d.approval)
            self.files["imported"] = b""
            self.files["called"] = self.files.get("called", b"") + b"x"
            self.press(d.cancel)
            self.unchanged()
            self.assertNotIn(verdict, self.panel.details.toPlainText())
            self.assertIsNone(self.panel.inputs)

    def test_observation_requires_one_run_opt_in_and_keeps_the_saved_expectation(self):
        w = self.open(SHIPPING.replace(b"4.50", b"4.75"))
        w.select("@result")
        output = w.inspector.findChild(QPlainTextEdit, "sample-output")
        output.setPlainText("Manual example")
        self.press(self.panel.load)
        self.assertEqual(w.sample.expected, "Expected return · 45")
        d = self.review_case("International")
        QTest.keyClick(d.summary, KEY.Key_Tab)
        self.assertTrue(d.show_result.hasFocus())
        self.press(d.show_result)
        self.assertFalse(d.run.isEnabled())
        QTest.keyClick(d.show_result, KEY.Key_Tab)
        self.assertTrue(d.trust.hasFocus())
        self.press(d.trust)
        self.press(d.run)
        self.files.update(imported=b"", called=b"")
        self.assertEqual(
            d.summary.toPlainText(),
            "Test failed.\n\nExpected return · 45\n\nObserved return · 47.5",
        )
        self.assertFalse(d.show_result.isChecked() or d.show_result.isVisible())
        self.assertTrue(d.summary.isReadOnly())
        self.assertFalse(d.summary.isUndoRedoEnabled())
        self.press(d.cancel)
        self.assertEqual(w.sample.expected, "Expected return · 45")
        self.assertEqual(output.toPlainText(), "Manual example")
        self.assertEqual(
            w.canvas.findChild(QPlainTextEdit, "result").toPlainText(), "Manual example"
        )
        self.assertNotIn("47.5", self.panel.details.toPlainText())
        self.assertFalse(w.draft.dirty or w.draft.can_undo)
        d = self.review_case("International")
        self.assertIn("Expected return · 45", d.summary.toPlainText())
        self.assertNotIn("47.5", d.summary.toPlainText())
        QTest.keyClick(d, KEY.Key_Escape)
        self.press(self.panel.clear)
        new = self.dialog(self.panel.new)
        self.assertEqual(new.expected.kind.currentIndex(), -1)
        self.assertEqual(new.expected.text.text(), "")
        self.press(new.cancel)
        self.unchanged()

    def test_opt_in_observes_released_scalars_and_exception_type_only(self):
        self.open(ASSERTIONS)
        for name, expected, observed in (
            ("Negative", "exception · ValueError", "exception · ValueError"),
            ("Price drift", "return · 0", "result · Withheld"),
            ("Label", 'return · "Parcel <b>A</b>"', 'return · "Parcel <b>A</b>"'),
            ("Flag", "return · false", "return · false"),
            ("Nothing", "return · null", "return · null"),
            ("Count", "return · 0", "return · 0"),
        ):
            with self.subTest(name=name):
                d = self.review_case(name)
                self.press(d.show_result)
                self.press(d.trust)
                self.press(d.run)
                self.files["imported"] = b""
                self.files["called"] = self.files.get("called", b"") + b"x"
                verdict = "failed" if name == "Price drift" else "passed"
                self.assertEqual(
                    d.summary.toPlainText(),
                    f"Test {verdict}.\n\nExpected {expected}\n\nObserved {observed}",
                )
                self.press(d.cancel)
                self.unchanged()

    def test_unsolicited_and_unrecognized_results_stay_hidden(self):
        w = self.open(ASSERTIONS)
        # Exercise response shapes independently of worker safety filters,
        # including an unsolicited value in a verdict-only response.
        for allow, observed, shown in (
            (False, {"kind": "returns", "value": "PRIVATE"}, None),
            (
                True,
                {"kind": "withheld", "value": "PRIVATE"},
                "Observed result · Withheld",
            ),
            (
                True,
                {"kind": "raises", "value": "ValueError: PRIVATE"},
                "Observed result · Withheld",
            ),
            (True, {"kind": "returns"}, "Observed result · Withheld"),
        ):
            with self.subTest(allow=allow, shown=shown):
                d = self.review_case("Price drift")
                if allow:
                    self.press(d.show_result)
                self.press(d.trust)
                with patch.object(w, "request") as request:
                    self.press(d.run)
                    request.assert_called_once()
                    op, payload, reply = request.call_args.args
                    self.assertEqual(op, "exampletest")
                    if allow:
                        self.assertIs(payload["show_result"], True)
                    else:
                        self.assertNotIn("show_result", payload)
                    reply({"passed": False, "observed": observed}, None)
                self.assertEqual(
                    d.summary.toPlainText(),
                    "Test failed."
                    + ("\n\nExpected return · 0\n\n" + shown if shown else ""),
                )
                self.press(d.cancel)
                self.unchanged()

    def test_external_edit_after_test_review_prevents_any_call(self):
        self.open(ASSERTIONS)
        d = self.review_case("Standard")
        self.files["app.py"] += b"\n# changed outside studio\n"
        (self.root / "app.py").write_bytes(self.files["app.py"])
        self.press(d.show_result)
        self.press(d.trust)
        self.press(d.run)
        self.assertIsNone(d.approval)
        self.assertFalse(d.run.isVisible())
        self.assertIn("review", d.summary.toPlainText().lower())
        self.press(d.cancel)
        self.unchanged()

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


class InterfaceChecks(qt_options.StudioCase):
    press = Examples.press

    def shipping(self, *, drift=False):
        w = qt_desktop.Desktop.open(self, "shipping/file.py", "calculate_shipping")
        w.watch.stop()
        self.root = self.path.parent
        self.fixture = self.path.with_suffix(".calculate_shipping.hug.json")
        quotes = qt_desktop.ROOT / "examples/quotes"
        # The worker uses a fresh directory. An absolute marker in our own
        # disposable project measures imports and calls across that boundary.
        marker = self.root / "events"
        probe = f"""from pathlib import Path
_events = Path({str(marker)!r})
with _events.open("ab") as stream: stream.write(b"I")
""".encode()
        source = (
            (quotes / "file.py")
            .read_bytes()
            .replace(b"quote_shipping", b"calculate_shipping")
        )
        source = source.replace(
            b"    if weight < 0:",
            b"""    with _events.open("ab") as stream: stream.write(b"C")
    if weight < 0:""",
        )
        if drift:
            source = source.replace(b"4.50", b"4.75")
        self.files = {
            self.path.name: probe + source,
            self.fixture.name: (quotes / "file.quote_shipping.hug.json").read_bytes(),
        }
        for name, data in self.files.items():
            (self.root / name).write_bytes(data)
        self.addCleanup(self.unchanged)
        w.reload()
        self.wait(lambda: not w.pending)
        self.unchanged()
        return w

    def plan(self):
        self.press(self.window.examples.interface)
        d = QApplication.activeModalWidget()
        self.assertIsInstance(d, InterfaceTest)
        text = d.summary.toPlainText()
        self.assertIn(self.fixture.name, text)
        self.assertIn("account, files or network", text)
        self.assertNotIn("heavy", text)
        self.assertNotIn("International", text)
        self.assertEqual(d.case.count(), 4)
        self.assertTrue(d.case.hasFocus())
        self.assertEqual(d.case.currentIndex(), -1)
        self.assertFalse(
            d.adapter.isEnabled() or d.trust.isEnabled() or d.run.isEnabled()
        )
        self.unchanged()
        return d

    def test_keyboard_authorizes_exactly_one_adapter_and_resets_on_change(self):
        w = self.shipping()
        with patch.object(w.session, "request", wraps=w.session.request) as service:
            d = self.plan()
            QTest.keyClick(d.case, KEY.Key_Down)
            self.assertIn("Example", d.case.currentText())
            self.assertEqual(d.adapter.currentIndex(), -1)
            self.assertFalse(d.trust.isEnabled())
            QTest.keyClick(d.case, KEY.Key_Tab)
            self.assertTrue(d.adapter.hasFocus())
            QTest.keyClick(d.adapter, KEY.Key_Down)
            self.assertEqual(d.adapter.currentData(), "python")
            self.press(d.trust)
            self.assertTrue(d.run.isEnabled())
            d.adapter.setCurrentIndex(d.adapter.findData("http"))
            self.assertFalse(d.trust.isChecked() or d.run.isEnabled())
            self.press(d.trust)
            d.case.setCurrentIndex(1)
            self.assertEqual(d.adapter.currentIndex(), -1)
            self.assertFalse(
                d.trust.isEnabled() or d.trust.isChecked() or d.run.isEnabled()
            )
            d.adapter.setCurrentIndex(d.adapter.findData("cli"))
            self.assertIn("case 2 through CLI", d.trust.text())
            self.press(d.trust)
            QTest.keyClick(d.trust, KEY.Key_Tab)
            self.assertTrue(d.run.hasFocus())
            self.assertEqual(service.call_count, 1)
            self.unchanged()
            QTest.keyClick(d.run, KEY.Key_Space)
            self.assertFalse(d.run.isEnabled())
            self.wait(lambda: not w.pending)
            self.files["events"] = b"IC"
            self.assertEqual(service.call_count, 2)
            review, execute = service.call_args_list
            self.assertEqual(review.args, ("interfacetest",))
            self.assertEqual(set(review.kwargs), {"target", "revision"})
            self.assertEqual(execute.args, review.args)
            self.assertEqual(
                execute.kwargs,
                review.kwargs
                | {
                    "case": 2,
                    "adapter": "cli",
                    "approval": execute.kwargs["approval"],
                    "trust": True,
                },
            )
            self.assertIn("Case 2 · CLI · Test passed.", d.summary.toPlainText())
            self.assertFalse(d.approval or d.run.isVisible() or d.trust.isVisible())
            self.press(d.cancel)
            self.unchanged()
        d = self.plan()
        self.press(d.cancel)
        self.unchanged()

    def test_drift_fails_one_check_and_invalid_http_passes_without_a_call(self):
        self.shipping(drift=True)
        for index, adapter, result, events in (
            (2, "python", "Case 2 · Python · Test failed.", b"IC"),
            (4, "http", "Case 4 · HTTP · Test passed.", b"ICI"),
        ):
            d = self.plan()
            d.case.setCurrentIndex(index - 1)
            if index == 4:
                self.assertIn("Explicit input", d.case.currentText())
                self.assertIn("Expected error", d.case.currentText())
                self.assertEqual(d.adapter.count(), 1)
                self.assertEqual(d.adapter.currentIndex(), -1)
            d.adapter.setCurrentIndex(d.adapter.findData(adapter))
            self.press(d.trust)
            self.press(d.run)
            self.files["events"] = events
            self.assertEqual(
                d.summary.toPlainText(), f"{self.fixture.name}\n\n{result}"
            )
            self.press(d.cancel)
            self.unchanged()

    def test_separate_native_check_uses_only_the_selected_adapter(self):
        self.shipping()
        fixture = json.loads(self.fixture.read_bytes())
        fixture["cases"][0]["adapters"] = ["native", "browser"]
        self.files[self.fixture.name] = json.dumps(fixture).encode()
        self.fixture.write_bytes(self.files[self.fixture.name])
        d = self.plan()
        d.case.setCurrentIndex(0)
        d.adapter.setCurrentIndex(d.adapter.findData("browser"))
        self.assertIn("headless", d.adapter.accessibleDescription())
        self.press(d.trust)
        d.adapter.setCurrentIndex(d.adapter.findData("native"))
        self.assertFalse(d.run.isEnabled())
        self.assertIn("offscreen", d.adapter.accessibleDescription())
        self.assertIn("external", d.trust.accessibleDescription().lower())
        self.unchanged()
        self.press(d.trust)
        self.press(d.run)
        self.files["events"] = b"IC"
        self.assertIn("Case 1 · Native · Test passed.", d.summary.toPlainText())
        self.press(d.cancel)
        self.unchanged()

    def test_page_has_no_standalone_fixture_action(self):
        w = qt_desktop.Desktop.open(self, "board/board.py", "home")
        self.assertFalse(w.examples.interface.isVisible())

    def test_changed_fixture_clears_review_and_missing_fixture_offers_no_execution(
        self,
    ):
        w = self.shipping()
        d = self.plan()
        d.case.setCurrentIndex(0)
        d.adapter.setCurrentIndex(0)
        self.press(d.trust)
        self.files[self.fixture.name] += b"\n"
        self.fixture.write_bytes(self.files[self.fixture.name])
        self.press(d.run)
        self.assertIn("Review the saved files", d.summary.toPlainText())
        self.assertFalse(d.approval or d.case.count() or d.adapter.count())
        self.assertFalse(d.run.isVisible() or d.trust.isChecked())
        self.press(d.cancel)
        self.unchanged()
        self.fixture.unlink()
        self.files.pop(self.fixture.name)
        self.press(w.examples.interface)
        d = QApplication.activeModalWidget()
        self.assertIn(self.fixture.name, d.summary.toPlainText())
        self.assertIn("Declare interface cases", d.summary.toPlainText())
        self.assertFalse(d.run.isVisible() or d.approval)
        self.press(d.cancel)
        self.unchanged()


if __name__ == "__main__":
    unittest.main()
