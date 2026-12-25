"""Drive the optional Qt prompt with fictional data, without a desktop session."""

import importlib.util
import io
import os
import tempfile
import unittest
from contextlib import chdir, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires PySide6")
class DesktopLogin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtCore import Qt, QTimer
        from PySide6.QtTest import QTest

        from hug import _desktop_login

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.widgets = QtWidgets
        cls.login = _desktop_login
        cls.timer = QTimer
        cls.key = Qt.Key
        cls.keys = QTest

    def prompt(self, exercise):
        failures = []
        cleared = []

        def drive():
            dialog = self.app.activeModalWidget()
            try:
                self.assertIsInstance(dialog, self.widgets.QDialog)
                entry = dialog.findChild(self.widgets.QLineEdit, "authorization")
                self.assertEqual(
                    entry.echoMode(), self.widgets.QLineEdit.EchoMode.Password
                )
                self.assertEqual(entry.text(), "")
                self.assertEqual(entry.accessibleName(), "Authorization")
                self.assertIn("provider", entry.accessibleDescription())
                self.assertIn("before each action", entry.accessibleDescription())
                self.assertIn("scheme", entry.accessibleDescription())
                entry.textChanged.connect(lambda text: cleared.append(not text))
                exercise(dialog, entry)
                self.assertFalse(dialog.isVisible())
            except Exception as exc:  # noqa: BLE001 - reraised after the dialog closes
                # An assertion must not strand the test inside the modal event loop.
                failures.append(exc)
                if dialog:
                    dialog.reject()

        self.timer.singleShot(0, drive)
        with (
            tempfile.TemporaryDirectory() as tmp,
            chdir(tmp),
            redirect_stdout(io.StringIO()) as out,
            redirect_stderr(io.StringIO()) as err,
        ):
            result = self.login.authorization()
            if failures:
                raise failures[0]
            self.assertEqual(list(Path(tmp).iterdir()), [])
            self.assertFalse(out.getvalue() or err.getvalue())
        self.assertTrue(cleared[-1])
        return result

    def test_masked_explicit_input_preserved(self):
        def submit(dialog, entry):
            self.keys.keyClicks(entry, "Demo  case-Sensitive")
            self.assertNotIn("Demo", entry.displayText())
            self.assertNotIn("case-Sensitive", dialog.windowTitle())
            self.keys.keyClick(entry, self.key.Key_Return)

        self.assertEqual(self.prompt(submit), "Demo  case-Sensitive")

    def test_cancel_escape_and_window_close(self):
        def dismiss(dialog, entry):
            self.keys.keyClicks(entry, "Demo unsent")
            if action == "cancel":
                dialog.findChild(self.widgets.QPushButton, "cancel").click()
            elif action == "escape":
                self.keys.keyClick(entry, self.key.Key_Escape)
            else:
                dialog.close()

        for action in ("cancel", "escape", "close"):
            with self.subTest(action=action):
                self.assertIsNone(self.prompt(dismiss))

    def test_invalid_values_stay_in_dialog_then_accept_exact_limit(self):
        def correct(dialog, entry):
            button = dialog.findChild(self.widgets.QPushButton, "continue")
            status = dialog.findChild(self.widgets.QLabel, "status")
            for value in (
                "",
                "   ",
                "Demo\tname",
                "Demo\r\nother",
                "Demo\x00test",
                "Demo\x7f",
                "Demo café",
                "Demo" + "a" * 20000,
            ):
                entry.setText(value)
                button.click()
                self.assertTrue(dialog.isVisible())
                self.assertTrue(status.text())
                self.assertEqual(entry.accessibleDescription(), status.text())
                self.assertNotIn("Demo", status.text())
            self.assertIn("8192", status.text())
            entry.setText("a" * 8192)
            button.click()

        self.assertEqual(self.prompt(correct), "a" * 8192)
