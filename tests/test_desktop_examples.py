"""Load explicit examples by keyboard. Selection and loading are never submission."""

import importlib.util
import inspect
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_runtime import HUG


def _schedule():
    import traceback
    from pathlib import Path
    from time import monotonic

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QLineEdit,
        QPlainTextEdit,
        QPushButton,
    )

    app = QApplication.instance()

    def exercise():
        (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
        choose = window.findChild(QComboBox, "@examples")
        load = window.findChild(QPushButton, "@loadExample")
        weight = window.findChild(QLineEdit, "weight")
        international = window.findChild(QCheckBox, "international")
        speed = window.findChild(QComboBox, "speed")
        submit = window.findChild(QPushButton, "submit")
        result = window.findChild(QPlainTextEdit, "result")
        assert choose.accessibleName() == "Example"
        assert choose.currentText() == "Local"
        choose.setFocus()
        deadline = monotonic() + 5
        while not choose.hasFocus() and monotonic() < deadline:
            QTest.qWait(5)
        assert choose.hasFocus()
        QTest.keyClick(choose, Qt.Key.Key_Down)
        assert choose.currentText() == "Express"
        assert weight.text() == "" and speed.currentData() == "standard"
        QTest.keyClick(choose, Qt.Key.Key_Tab)
        assert load.hasFocus()
        QTest.keyClick(load, Qt.Key.Key_Space)
        assert weight.hasFocus() and weight.text() == "10"
        assert international.isChecked() and speed.currentData() == "express"
        assert not result.isVisible() and not result.toPlainText()
        assert not Path("calls").exists()
        submit.setFocus()
        QTest.keyClick(submit, Qt.Key.Key_Space)
        stop = monotonic() + 5
        while not submit.isEnabled() and monotonic() < stop:
            QTest.qWait(5)
        assert result.toPlainText() == "53.0"
        assert Path("calls").read_text() == "x"
        Path("done").touch()
        window.close()

    def drive():
        try:
            exercise()
        except Exception:  # noqa: BLE001 - surface any Qt callback failure in the test process
            traceback.print_exc()
            app.exit(1)

    QTimer.singleShot(0, drive)


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "Requires hug[native]")
class DesktopExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from hug import _desktop

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.qt = QtWidgets
        cls.key = Qt.Key
        cls.test = QTest
        cls.desktop = _desktop

    def test_installed_cli_explicit_load_and_submit(self):
        self.exercise_cli("parcel/file.py:shipping")

    def test_one_eligible_tool_still_has_the_standalone_picker(self):
        self.exercise_cli(
            "parcel/file.py", sibling="def draft(x: int): raise NotImplementedError"
        )

    def exercise_cli(self, target, *, sibling=""):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        pkg = root / "parcel"
        pkg.mkdir()
        (pkg / "__init__.py").write_text(
            inspect.getsource(_schedule) + "\n_schedule()\n"
        )
        (pkg / "file.py").write_text(
            sibling
            + """
from pathlib import Path
from typing import Literal
import hug

@hug.example(weight=5).named("Local")
@hug.example(weight=10, international=True, speed="express").named("Express").returns(999)
def shipping(weight: float, international: bool = False, *, speed: Literal["standard", "express"] = "standard"):
    with Path("calls").open("a") as stream:
        stream.write("x")
    return weight * (4.5 if international else 1.25) + (8 if speed == "express" else 0)
"""
        )
        result = subprocess.run(
            [HUG, "ui", target],
            cwd=root,
            env=dict(
                os.environ,
                QT_QPA_PLATFORM="offscreen",
                HUG_PYTHON=sys.executable,
                PATH="",
            ),
            timeout=12,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((root / "done").exists())

    def show(self, fields, cases):
        description = self.desktop._describe("quote", "", fields, {})
        self.calls = []

        def submit(values):
            self.calls.append(values)
            return {"status": "ok", "value": "prior result"}

        form = self.desktop.form_widget(
            description, examples=cases, submit=submit, validate=submit
        )
        self.addCleanup(form.deleteLater)
        self.addCleanup(form.close)
        form.show()
        form.activateWindow()
        self.app.processEvents()
        return form

    def test_confirmation_defaults_to_cancel_and_replacement_resets_omissions(self):
        form = self.show(
            [
                ("weight", "float", [], None, False, False, True),
                (
                    "speed",
                    "str",
                    ["standard", "express"],
                    "standard",
                    False,
                    False,
                    False,
                ),
                ("message", "nonempty_textarea", ["3"], None, False, True, False),
                ("confirmed", "bool", [], None, False, False, True),
            ],
            [
                {"inputs": {"weight": 5, "message": "A\nB", "confirmed": False}},
                {"inputs": {"weight": 3, "message": None, "confirmed": True}},
            ],
        )
        load = form.findChild(self.qt.QPushButton, "@loadExample")
        weight = form.findChild(self.qt.QLineEdit, "weight")
        speed = form.findChild(self.qt.QComboBox, "speed")
        message = form.findChild(self.qt.QPlainTextEdit, "message")
        confirmed = form.findChild(self.qt.QComboBox, "confirmed")
        result = form.findChild(self.qt.QPlainTextEdit, "result")
        weight.setText("3.5")
        speed.setCurrentIndex(1)
        submit = form.findChild(self.qt.QPushButton, "submit")
        submit.click()
        self.qt.QApplication.processEvents()
        for _ in range(100):
            if submit.isEnabled():
                break
            self.test.qWait(10)
        self.assertEqual(result.toPlainText(), "prior result")
        box = self.qt.QMessageBox
        for accept in (False, True):
            load.click()
            self.app.processEvents()
            dialog = self.app.activeModalWidget()
            self.assertIsInstance(dialog, box)
            self.assertIs(
                dialog.defaultButton(), dialog.button(box.StandardButton.Cancel)
            )
            if not accept:
                self.test.keyClick(dialog, self.key.Key_Return)
                self.app.processEvents()
                self.assertEqual(weight.text(), "3.5")
                self.assertEqual(speed.currentData(), "express")
                self.assertEqual(result.toPlainText(), "prior result")
            else:
                button = next(
                    b
                    for b in dialog.buttons()
                    if dialog.buttonRole(b) == box.ButtonRole.DestructiveRole
                )
                self.test.keyClick(button, self.key.Key_Space)
                self.app.processEvents()
        self.assertEqual(weight.text(), "5")
        self.assertEqual(speed.currentData(), "standard")
        self.assertEqual(confirmed.currentData(), "false")
        self.assertTrue(message.isEnabled())
        self.assertEqual(message.toPlainText(), "A\nB")
        self.assertFalse(result.isVisible())
        self.assertEqual(result.toPlainText(), "")
        # A different sample can replace an unchanged example without a prompt.
        form.findChild(self.qt.QComboBox, "@examples").setCurrentIndex(1)
        load.click()
        self.assertEqual(weight.text(), "3")
        self.assertEqual(confirmed.currentData(), "true")
        self.assertFalse(message.isEnabled())
        self.assertEqual(message.toPlainText(), "")
        self.assertEqual(len(self.calls), 1)

    def test_no_partial_load_and_no_picker_in_preview(self):
        fields = [("weight", "float", [], None, False, False, True)]
        form = self.show(
            fields,
            [
                {"inputs": i}
                for i in ({}, {"weight": True}, {"weight": 4, "unbound": False})
            ],
        )
        self.assertIsNone(form.findChild(self.qt.QComboBox, "@examples"))
        preview = self.desktop.form_widget(
            self.desktop._describe("quote", "", fields, {}),
            examples=[{"inputs": {"weight": 5}}],
        )
        self.addCleanup(preview.deleteLater)
        self.assertIsNone(preview.findChild(self.qt.QComboBox, "@examples"))
        self.assertFalse(self.calls)
