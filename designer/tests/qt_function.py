"""Native typed function creation against the installed Rust editor, offscreen."""

import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
)

from hug_studio.new_function import NewFunction
from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_options

KEY = Qt.Key
BIN = Path(sysconfig.get_path("scripts"))
SUFFIX = ".exe" if os.name == "nt" else ""
CLI = BIN / ("hug" + SUFFIX)
SOURCE = """def calculate_shipping(
    *,
    weight: float,
    international: bool = False,
) -> float:
    raise NotImplementedError
"""
MARKER = b'from pathlib import Path\nPath(__file__).with_name("imported").touch()\n'


class TypedFunction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Use a separate offscreen Qt process.")
        cls.tag = subprocess.check_output(
            [CLI, "--protocol"], text=True, timeout=5
        ).strip()

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Qt signature "))
        )
        self.path = self.root / "actions.py"
        self.session = self.enterContext(
            Session(
                BIN / ("hug-studio" + SUFFIX),
                [
                    "--project",
                    str(self.root.resolve()),
                    "--hug",
                    str(CLI),
                    "--hug-protocol",
                    self.tag,
                ],
                native=True,
            )
        )
        self.requests = []

    def dispatch(self, op, payload, callback):
        self.requests.append(payload)
        try:
            result = self.session.request(op, **payload)
        except StudioError as exc:
            callback(None, str(exc))
        else:
            callback(result, None)

    def dialog(self, request=None):
        targets = self.session.request("rescan")["targets"]
        d = NewFunction(None, targets, request or self.dispatch)
        # Closing a review intentionally goes back to the form. Hide
        # the test dialog unconditionally before the next Qt case starts.
        self.addCleanup(d.deleteLater)
        self.addCleanup(d.hide)
        d.open()
        self.app.processEvents()
        return d

    def shipping_preview(self, dialog, *, paired=False):
        self.assertEqual(dialog.steps.currentIndex(), 1)
        self.assertFalse(dialog.primary.isEnabled())
        self.assertEqual(dialog.tabs.currentIndex(), 0)
        self.assertEqual(
            dialog.tabs.tabText(2), "Page layout" if paired else "Form preview"
        )
        bar = dialog.tabs.tabBar()
        bar.setFocus()
        QTest.keyClick(bar, KEY.Key_Right)
        QTest.keyClick(bar, KEY.Key_Right)
        self.app.processEvents()
        self.assertTrue(dialog.canvas.isVisible())
        sheet = dialog.canvas.widget()
        weight = sheet.findChild(QLineEdit, "weight")
        international = sheet.findChild(QCheckBox, "international")
        submit = sheet.findChild(QPushButton, "submit")
        self.assertEqual(weight.text(), "10.0")
        self.assertFalse(international.isChecked())
        for control in (weight, international, submit):
            self.assertTrue(control.isVisible())
            self.assertFalse(control.isEnabled())
        self.assertFalse(submit.isDefault() or submit.autoDefault())
        self.assertFalse(dialog.acknowledge.isChecked())
        self.assertFalse(dialog.primary.isEnabled())
        self.assertEqual(
            sheet.findChild(QPlainTextEdit, "result").toPlainText(),
            "No results loaded" if paired else "Example result",
        )

    def test_shipping_review_back_keyboard_save_and_reopen(self):
        d = self.dialog()
        for widget in (d.path, d.name, d.return_type):
            self.assertTrue(widget.hasFocus())
            QTest.keyClick(widget, KEY.Key_Tab)
        self.assertTrue(d.add.hasFocus())
        d.inputs.setFocus()
        QTest.keyClick(d.inputs, KEY.Key_Down)
        field = d.fields.currentWidget()
        self.assertEqual(field.name.text(), "international")
        for widget in (
            d.inputs,
            field.name,
            field.kind,
            field.nullable,
            field.mode,
            field.flag,
            d.pair,
        ):
            self.assertTrue(widget.hasFocus())
            QTest.keyClick(widget, KEY.Key_Tab)
        self.assertTrue(d.primary.hasFocus())
        QTest.keyClick(d.primary, KEY.Key_Return)
        self.assertTrue(d.back.hasFocus())
        self.assertFalse(d.primary.isEnabled())
        self.assertIn("NotImplementedError", d.warning.text())
        self.assertIn("+++ actions.py", d.tabs.widget(0).toPlainText())
        self.assertEqual(d.tabs.widget(1).toPlainText(), SOURCE)
        self.assertTrue(d.tabs.widget(1).isReadOnly())
        self.shipping_preview(d)
        self.assertEqual([r["mode"] for r in self.requests], ["review"])
        self.assertFalse(self.path.exists())
        QTest.keyClick(d.back, KEY.Key_Escape)
        self.assertTrue(d.name.hasFocus())
        self.assertEqual(d.steps.currentIndex(), 0)
        self.assertEqual(d.payload()["signature"], self.requests[0]["signature"])
        QTest.keyClick(d.name, KEY.Key_Return)
        self.assertEqual(d.steps.currentIndex(), 1)
        d.acknowledge.setFocus()
        QTest.keyClick(d.acknowledge, KEY.Key_Space)
        QTest.keyClick(d.acknowledge, KEY.Key_Tab)
        self.assertTrue(d.primary.hasFocus())
        QTest.keyClick(d.primary, KEY.Key_Return)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertEqual((d.target, d.body_line), (0, 6))
        self.assertEqual(d.saved["reverse"], d.reverse)
        self.assertEqual(self.path.read_bytes(), SOURCE.encode())
        self.assertEqual(
            self.session.request("open", target=d.target)["name"], "calculate_shipping"
        )
        self.assertEqual(self.requests[-1]["signature"], self.requests[-2]["signature"])
        self.assertTrue(self.requests[-1]["acknowledged"])
        undo = self.session.request("reverse", token=d.reverse)
        self.assertIn("-def calculate_shipping(", undo["diff"])

    def test_revised_choice_list_replaces_both_previews_before_save(self):
        d = self.dialog()
        for paired in (False, True):
            d.pair.setChecked(paired)
            field = d.fields.widget(0)
            field.name.setText("delivery")
            field.kind.setCurrentText("str")
            field.mode.setCurrentText("Use a value")
            field.choices.setPlainText("standard\nexpress")
            field.choice.setCurrentIndex(2)
            d.primary.click()
            self.assertEqual(d.steps.currentIndex(), 1)
            d.tabs.setCurrentIndex(2)
            self.app.processEvents()
            menu = d.canvas.widget().findChild(QComboBox, "delivery")
            self.assertEqual(menu.currentText(), "express")
            self.assertFalse(menu.isEnabled())
            self.assertIsNone(d.canvas.widget().findChild(QLineEdit, "weight"))
            d.back.click()
            field.choices.setPlainText("local\nregular")
            field.choice.setCurrentIndex(1)
            d.primary.click()
            self.assertEqual(d.tabs.currentIndex(), 0)
            d.tabs.setCurrentIndex(2)
            self.app.processEvents()
            revised = d.canvas.widget().findChild(QComboBox, "delivery")
            self.assertEqual(revised.currentText(), "local")
            self.assertEqual(revised.findText("express"), -1)
            self.assertFalse(d.primary.isEnabled())
            self.assertFalse(list(self.root.iterdir()))
            d.back.click()

    def test_empty_signature_and_incomplete_input_evidence(self):
        pending = []
        d = self.dialog(lambda op, data, cb: pending.append((op, data, cb)))
        for paired in (False, True):
            d.pair.setChecked(paired)
            d.primary.click()
            op, payload, reply = pending.pop()
            result = self.session.request(op, **payload)
            self.assertNotIn("html", result)
            if paired:
                result["page"]["root"]["children"][1].pop("preview_inputs")
            else:
                result["form"]["fields"].reverse()
            reply(result, None)
            self.assertEqual(d.steps.currentIndex(), 0)
            self.assertIn("verify the form preview", d.problem.text())
            self.assertFalse(d.acknowledge.isChecked())
            self.assertFalse(list(self.root.iterdir()))
        d.pair.setChecked(False)
        d.remove.click()
        d.remove.click()
        d.primary.click()
        self.dispatch(*pending.pop())
        self.assertEqual(d.steps.currentIndex(), 1)
        d.tabs.setCurrentIndex(2)
        self.app.processEvents()
        self.assertFalse(d.canvas.widget().findChildren(QLineEdit))
        self.assertFalse(d.canvas.widget().findChild(QPushButton, "submit").isEnabled())
        self.assertFalse(d.primary.isEnabled())
        self.assertFalse(list(self.root.iterdir()))

    def test_public_choices_order_and_distinct_defaults(self):
        d = self.dialog()
        d.return_type.setCurrentIndex(0)
        d.remove.click()
        d.remove.click()
        self.assertTrue(d.add.hasFocus())
        self.assertEqual(d.payload()["signature"]["fields"], [])
        d.add.click()
        text = d.fields.currentWidget()
        self.assertTrue(text.name.hasFocus())
        self.assertFalse(d.primary.isEnabled())
        QTest.keyClicks(text.name, "delivery")
        text.choices.setPlainText("standard\nstandard")
        self.assertIn("choice", d.problem.text())
        text.choices.setPlainText("standard\nexpress\n")
        text.mode.setCurrentText("Use a value")
        self.assertFalse(d.primary.isEnabled())
        text.choice.setCurrentIndex(2)
        self.assertTrue(d.primary.isEnabled())
        text.choices.setPlainText("standard\nrush")
        self.assertFalse(d.primary.isEnabled())
        text.choices.setPlainText("standard\nexpress")
        self.assertEqual(text.choice.currentData(), "express")

        d.add.click()
        count = d.fields.currentWidget()
        count.name.setText("delivery")
        self.assertIn("distinct", d.problem.text())
        count.name.setText("count")
        count.kind.setCurrentText("int")
        count.mode.setCurrentText("Use a value")
        count.value.setText("9007199254740993")
        d.up.click()
        self.assertIs(d.fields.currentWidget(), count)
        self.assertTrue(d.inputs.hasFocus())
        d.add.click()
        tags = d.fields.currentWidget()
        tags.name.setText("tags")
        tags.kind.setCurrentText("list[str]")
        tags.mode.setCurrentText("Use a value")
        self.assertFalse(d.primary.isEnabled())
        tags.mode.setCurrentText("None")
        self.assertIn("Allow None", d.problem.text())
        tags.nullable.setChecked(True)
        d.add.click()
        extra = d.fields.currentWidget()
        extra.name.setText("note")
        extra.mode.setCurrentText("Use a value")
        extra.value.setText("None")
        d.primary.click()
        code = d.tabs.widget(1).toPlainText()
        self.assertIn("from typing import Literal", code)
        self.assertIn(
            '    count: int = 9007199254740993,\n    delivery: Literal["standard", "express"] = "express",',
            code,
        )
        self.assertIn("tags: list[str] | None = None,", code)
        self.assertIn('note: str = "None",', code)
        self.assertNotIn(" -> ", code)
        d.back.click()
        extra.value.clear()
        d.primary.click()
        self.assertIn('note: str = "",', d.tabs.widget(1).toPlainText())
        d.acknowledge.click()
        d.primary.click()
        self.assertEqual(
            self.path.read_bytes(), d.tabs.widget(1).toPlainText().encode()
        )
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_name_and_default_refusals_keep_the_draft(self):
        self.path.write_bytes(MARKER + b"def helper(): pass\n")
        d = self.dialog()
        self.assertIn("exists", d.problem.text())
        for value in ("../actions.py", "_private.py", "hug.py", "class.py"):
            d.path.setText(value)
            self.assertFalse(d.primary.isEnabled())
        d.path.setText("rates.py")
        d.name.setText("_hidden")
        self.assertFalse(d.primary.isEnabled())
        d.name.setText("quote")
        field = d.fields.currentWidget()
        field.mode.setCurrentText("Use a value")
        field.value.setText("NaN")
        d.primary.click()
        self.assertIn("finite", d.problem.text())
        self.assertEqual(field.value.text(), "NaN")
        field.value.setText("2.5")
        field.name.setText("password")
        d.primary.click()
        self.assertIn("protected", d.problem.text())
        field.name.setText("weight")
        d.primary.click()
        self.assertIn("weight: float = 2.5", d.tabs.widget(1).toPlainText())
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_occupied_after_review_requires_a_new_review(self):
        d = self.dialog()
        d.name.setText("estimate")
        d.primary.click()
        self.path.write_bytes(MARKER)
        d.acknowledge.click()
        d.primary.click()
        self.assertIsNone(d.target)
        self.assertFalse(d.saving)
        self.assertTrue(d.isVisible())
        self.assertIn("unused", d.problem.text())
        self.assertEqual(d.name.text(), "estimate")
        self.assertEqual(self.path.read_bytes(), MARKER)
        self.assertEqual(list(self.root.iterdir()), [self.path])
        d.path.setText("fresh.py")
        d.primary.click()
        self.assertFalse(d.acknowledge.isChecked())
        self.assertFalse(d.primary.isEnabled())
        self.assertIn("+++ fresh.py", d.tabs.widget(0).toPlainText())
        d.acknowledge.click()
        d.primary.click()
        self.assertEqual(self.path.read_bytes(), MARKER)
        self.assertEqual(
            (self.root / "fresh.py").read_bytes(),
            SOURCE.replace("calculate_shipping", "estimate").encode(),
        )
        self.assertFalse((self.root / "imported").exists())

    def test_late_and_malformed_replies_cannot_confirm_creation(self):
        pending = []
        d = self.dialog(lambda op, data, cb: pending.append((op, data, cb)))
        d.primary.click()
        op, request, callback = pending.pop()
        good = self.session.request(op, **request)
        d.name.setText("updated")
        callback(good, None)
        self.assertIn("changed", d.problem.text())
        d.primary.click()
        stale = pending.pop()[2]
        stale({"digest": "only"}, None)
        self.assertIn("verify", d.problem.text())
        d.primary.click()
        self.dispatch(*pending.pop())
        stale(None, "late refusal")
        self.assertEqual(d.steps.currentIndex(), 1)
        d.acknowledge.click()
        d.primary.click()
        self.assertTrue(d.saving)
        d.accept()
        QTest.keyClick(d, KEY.Key_Escape)
        self.assertTrue(d.isVisible())
        self.assertEqual(len(pending), 1)
        pending.pop()[2]({"target": False}, None)
        self.assertIsNone(d.target)
        self.assertIn("Check the project files", d.problem.text())
        self.assertEqual(d.name.text(), "updated")
        d.primary.click()
        QTest.keyClick(d, KEY.Key_Escape)
        self.assertFalse(d.isVisible())
        self.dispatch(*pending.pop())
        self.assertIsNone(d.target)
        self.assertFalse(self.path.exists())

    def test_optional_page_uses_public_route_and_both_exact_diffs(self):
        other = self.root / "other.py"
        other.write_bytes(MARKER + b"def sibling(): pass\n")
        d = self.dialog()
        self.assertNotIn("page", d.payload())
        self.assertFalse(d.page_box.isVisible())
        d.pair.setFocus()
        QTest.keyClick(d.pair, KEY.Key_Space)
        self.assertTrue(d.page_box.isVisible())
        self.assertIn("without signing in", d.note.text())
        for control, text in (
            (d.page.heading, "Freight estimates"),
            (d.page.path, "shipping.py"),
            (d.page.name, "estimate"),
            (d.page.route, "/estimate"),
        ):
            QTest.keyClick(self.app.focusWidget(), KEY.Key_Tab)
            self.assertTrue(control.hasFocus())
            control.selectAll()
            QTest.keyClicks(control, text)
        QTest.keyClick(d.page.route, KEY.Key_Tab)
        self.assertTrue(d.primary.hasFocus())
        QTest.keyClick(d.primary, KEY.Key_Return)
        self.assertFalse(d.primary.isEnabled())
        self.assertTrue(d.back.hasFocus())
        self.assertIn("Public page at /estimate", d.warning.text())
        notes = d.access.toPlainText()
        for detail in (
            "GET and POST /estimate",
            "No access provider",
            "Review permissions",
            "import hug",
            "from actions import calculate_shipping",
            "weight, international",
        ):
            self.assertIn(detail, notes)
        diff = d.tabs.widget(0).toPlainText()
        self.assertIn("+++ actions.py", diff)
        self.assertIn("+++ shipping.py", diff)
        self.assertIn('+@hug.page("/estimate")', diff)
        self.shipping_preview(d, paired=True)
        self.assertEqual(list(self.root.iterdir()), [other])
        d.acknowledge.click()
        d.primary.click()
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertNotEqual(d.target, d.function_target)
        self.assertEqual(
            self.session.request("open", target=d.target)["page"]["route"], "/estimate"
        )
        self.assertEqual(
            self.session.request("open", target=d.function_target)["name"],
            "calculate_shipping",
        )
        page = self.root / "shipping.py"
        self.assertEqual(self.path.read_bytes(), SOURCE.encode())
        self.assertEqual(
            page.read_text(encoding="utf-8"),
            """import hug
from actions import calculate_shipping


@hug.page("/estimate")
def estimate():
    form = hug.form(calculate_shipping)
    return hug.column(
        hug.heading("Freight estimates"),
        form,
    )
""",
        )
        self.assertCountEqual(self.root.iterdir(), [self.path, page, other])
        undo = self.session.request("reverse", token=d.reverse)
        self.assertCountEqual(
            [f["path"] for f in undo["files"]], ["shipping.py", "actions.py"]
        )
        self.session.request(
            "reverse", token=d.reverse, digest=undo["digest"], acknowledged=True
        )
        self.assertEqual(list(self.root.iterdir()), [other])

    def test_pair_validates_both_paths_rechecks_and_keeps_page_details(self):
        d = self.dialog()
        d.pair.click()
        for control, bad in (
            (d.page.heading, " "),
            (d.page.path, "Actions.py"),
            (d.page.name, "calculate_shipping"),
            (d.page.route, "bad//route"),
        ):
            before = control.text()
            control.setText(bad)
            self.assertFalse(d.primary.isEnabled())
            control.setText(before)
            self.assertTrue(d.primary.isEnabled())
        d.page.route.setText("/delivery")
        draft = d.payload()
        d.pair.click()
        self.assertNotIn("page", d.payload())
        d.pair.click()
        self.assertEqual(d.payload(), draft)
        d.primary.click()
        page = self.root / "app.py"
        page.write_bytes(MARKER)
        d.acknowledge.click()
        d.primary.click()
        self.assertEqual(d.payload(), draft)
        self.assertIsNone(d.function_target)
        self.assertIsNone(d.target)
        self.assertFalse(d.acknowledge.isChecked())
        self.assertIn("unused", d.problem.text())
        self.assertEqual(list(self.root.iterdir()), [page])
        self.assertEqual(page.read_bytes(), MARKER)
        d.pair.click()
        d.primary.click()
        self.shipping_preview(d)
        self.assertFalse(d.access.isVisible())
        self.assertNotIn("/delivery", d.tabs.widget(0).toPlainText())
        self.assertEqual(list(self.root.iterdir()), [page])

    def test_stale_route_and_incomplete_pair_cannot_enable_save(self):
        pending = []
        d = self.dialog(lambda op, data, cb: pending.append((op, data, cb)))
        d.pair.click()
        d.primary.click()
        op, payload, reply = pending.pop()
        result = self.session.request(op, **payload)
        d.page.route.setText("/elsewhere")
        reply(result, None)
        self.assertIn("changed", d.problem.text())
        d.primary.click()
        op, payload, reply = pending.pop()
        result = self.session.request(op, **payload)
        result["files"].pop()
        reply(result, None)
        self.assertIn("verify", d.problem.text())
        self.assertEqual(d.steps.currentIndex(), 0)
        self.assertFalse(list(self.root.iterdir()))


class DraftExample(qt_options.StudioCase):
    """Load a saved case, then review a different signature without executing either."""

    def open(self, name="International"):
        w = self.examples(
            MARKER
            + b"""import hug
@hug.example(weight=7, international=True).named("International").returns(45)
@hug.example(weight=0).named("Domestic").returns(0)
def home(weight: float, international: bool = False):
    Path(__file__).with_name("called").touch()
"""
        )
        if name:
            w.examples.choice.setCurrentText(name)
            self.press(w.examples.load)
            self.assertIsNotNone(w.examples.inputs)
        self.calls = []
        request = w.request

        def checked(op, payload, callback):
            self.calls.append((op, payload))
            request(op, payload, callback)

        w.request = checked
        w.function_action.trigger()
        dialog = self.app.activeModalWidget()
        self.assertIsInstance(dialog, NewFunction)
        return dialog

    def press(self, button):
        self.assertTrue(button.isVisible() and button.isEnabled())
        button.setFocus()
        QTest.keyClick(button, KEY.Key_Space)
        self.wait(lambda: not self.window.pending)

    def test_explicit_draft_preview_never_changes_defaults_diff_or_save(self):
        d = self.open()
        draft = d.payload()
        self.press(d.primary)
        self.assertEqual(self.calls, [("stub", dict(draft, mode="review"))])
        self.assertIn(
            "app.py · home · decorator · International", d.example_note.toPlainText()
        )
        diff = d.tabs.widget(0).toPlainText()
        self.assertFalse(
            d.canvas.widget().findChild(QCheckBox, "international").isChecked()
        )
        self.assertTrue(d.back.hasFocus())
        QTest.keyClick(d.back, KEY.Key_Tab)
        self.assertTrue(d.use_example.hasFocus())
        self.press(d.use_example)
        self.assertTrue(d.use_example.hasFocus())
        self.assertTrue(d.canvas.isVisible())
        self.assertEqual(
            self.calls[-1],
            (
                "stubexample",
                {
                    "target": self.target,
                    "revision": self.doc["revision"],
                    "id": next(
                        c["id"]
                        for c in self.doc["examples"]
                        if c["name"] == "International"
                    ),
                    "signature": draft["signature"],
                },
            ),
        )
        sheet = d.canvas.widget()
        weight = sheet.findChild(QLineEdit, "weight")
        international = sheet.findChild(QCheckBox, "international")
        self.assertEqual(weight.text(), "7")
        self.assertTrue(international.isChecked())
        for control in (weight, international, sheet.findChild(QPushButton, "submit")):
            self.assertFalse(control.isEnabled())
        self.assertEqual(
            sheet.findChild(QPlainTextEdit, "result").toPlainText(),
            "Original example · Expected return · 45",
        )
        self.assertIn("Not run", d.example_note.toPlainText())
        self.assertEqual(d.tabs.widget(0).toPlainText(), diff)
        self.assertEqual(d.tabs.widget(1).toPlainText(), SOURCE)
        self.assertEqual(d.payload(), draft)
        self.assertFalse(d.primary.isEnabled())
        # Inspect the final request without writing a file.
        proposed = []
        d.request = lambda *args: proposed.append(args)
        self.press(d.acknowledge)
        self.press(d.primary)
        op, submitted, refuse = proposed.pop()
        self.assertEqual(op, "stub")
        self.assertEqual(
            submitted,
            dict(draft, mode="save", digest=d._review[1]["digest"], acknowledged=True),
        )
        refuse(None, "Cancelled for test")
        self.assertEqual(d.steps.currentIndex(), 0)
        self.assertFalse(d.example_note.toPlainText())
        self.assertFalse(
            d.canvas.widget().findChild(QCheckBox, "international").isChecked()
        )
        d.reject()

    def test_omissions_clear_back_and_late_reply(self):
        d = self.open("Domestic")
        self.press(d.primary)
        self.press(d.use_example)
        self.assertEqual(d.canvas.widget().findChild(QLineEdit, "weight").text(), "0")
        self.assertIn("Omitted · international", d.example_note.toPlainText())
        self.assertIn("Expected return · 0", d.example_note.toPlainText())
        self.press(d.use_example)
        self.assertEqual(
            d.canvas.widget().findChild(QLineEdit, "weight").text(), "10.0"
        )
        self.assertNotIn("Expected", d.example_note.toPlainText())
        self.press(d.use_example)
        self.press(d.back)
        self.assertFalse(d.example_note.toPlainText())
        self.press(d.primary)
        self.assertEqual(
            d.canvas.widget().findChild(QLineEdit, "weight").text(), "10.0"
        )
        pending = []
        d.request = lambda *args: pending.append(args)
        self.press(d.use_example)
        self.press(d.back)
        d.reject()
        self.app.processEvents()
        op, payload, reply = pending.pop()
        reply(self.session.request(op, **payload), None)
        self.assertFalse(self.app.activeModalWidget())

    def test_mismatch_leaves_review_open_and_pair_excludes_examples(self):
        d = self.open()
        d.fields.widget(0).name.setText("mass")
        self.press(d.primary)
        self.press(d.use_example)
        self.assertIn("does not fit", d.example_note.toPlainText())
        self.assertTrue(d.use_example.hasFocus())
        self.assertEqual(d.steps.currentIndex(), 1)
        self.assertFalse(d.acknowledge.isChecked())
        self.press(d.back)
        d.pair.setChecked(True)
        d.page.path.setText("book.py")
        d.page.name.setText("book")
        d.page.heading.setText("Shipping")
        self.press(d.primary)
        self.assertEqual(d.steps.currentIndex(), 1)
        self.assertFalse(d.use_example.isVisible() or d.example_note.isVisible())
        self.assertEqual([op for op, _ in self.calls], ["stub", "stubexample", "stub"])
        d.reject()
        d.reject()

    def test_selected_but_unloaded_example_is_ineligible(self):
        d = self.open(None)
        self.press(d.primary)
        self.assertFalse(d.use_example.isVisible())
        self.assertEqual([op for op, _ in self.calls], ["stub"])
        d.reject()
        d.reject()

    def test_changed_source_requires_a_fresh_selection(self):
        d = self.open()
        self.press(d.primary)
        self.files["app.py"] = self.files["app.py"].replace(b"weight=7", b"weight=8")
        (self.root / "app.py").write_bytes(self.files["app.py"])
        self.press(d.use_example)
        self.assertIn("changed", d.example_note.toPlainText())
        self.assertEqual(
            d.canvas.widget().findChild(QLineEdit, "weight").text(), "10.0"
        )
        self.assertNotIn("Expected", d.example_note.toPlainText())
        self.assertEqual([op for op, _ in self.calls], ["stub", "stubexample"])
        d.reject()
        d.reject()


if __name__ == "__main__":
    unittest.main()
