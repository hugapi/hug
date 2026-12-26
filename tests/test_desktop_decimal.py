"""Verify decimal guidance and recovery on native standalone and page forms."""

import importlib.util
import os
import time
import unittest
from unittest.mock import patch

import hug
from hug import _native, _worker

EXAMPLE = "Use a decimal point, for example 1.25."


def quote(weight: float):
    return weight * 2


def desk():
    return hug.column(hug.heading("Desk"), hug.form(quote))


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "Requires hug[native]")
class DesktopDecimal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtGui import QAccessible
        from PySide6.QtTest import QTest

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.qt = QtWidgets
        cls.access = QAccessible
        cls.test = QTest

    def exercise(self, window, hint=""):
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        window.show()
        self.app.processEvents()
        field = window.findChild(self.qt.QLineEdit, "weight")
        submit = window.findChild(self.qt.QPushButton, "submit")
        status = window.findChild(self.qt.QLabel, "status")
        interface = self.access.queryAccessibleInterface(field)

        def description():
            return interface.text(self.access.Text.Description)

        def labels():
            return [
                label.text()
                for label in field.parentWidget().findChildren(self.qt.QLabel)
                if label.isVisible()
            ]

        def send(value):
            field.selectAll()
            self.test.keyClicks(field, value)
            submit.click()
            deadline = time.monotonic() + 5
            while not submit.isEnabled() and time.monotonic() < deadline:
                self.test.qWait(5)
            self.assertTrue(submit.isEnabled())

        initial = "Required." + (" " + hint if hint else "")
        self.assertEqual(description(), initial)
        self.assertFalse(any(EXAMPLE in text for text in labels()))
        send("1,25")
        message = "weight must be a finite number."
        self.assertEqual(status.text(), "Check your submission.")
        self.assertIs(window.focusWidget(), field)
        self.assertEqual(field.text(), "1,25")
        self.assertEqual(description(), f"{message} {hint or EXAMPLE}")
        self.assertIn(message if hint else f"{message} {EXAMPLE}", labels())
        if hint:
            self.assertEqual(labels().count(hint), 1)
            self.assertFalse(any(EXAMPLE in text for text in labels()))
        send("1.25")
        self.assertEqual(status.text(), "Done.")
        self.assertEqual(description(), initial)
        self.assertNotIn(message, labels())
        self.assertFalse(any(EXAMPLE in text for text in labels()))
        if hint:
            self.assertIn(hint, labels())

    def test_standalone_uses_authored_hint_or_decimal_example(self):
        from hug import _desktop

        handler = _worker._handler(
            quote, _worker.resolved_signature(quote), "ui", None, lambda value: value
        )
        for hint in ("", "Enter package mass."):
            with self.subTest(hint=hint):
                settings = {"fields": {"weight": {"hint": hint}}} if hint else {}
                self.exercise(
                    _desktop.form_widget(
                        _desktop._describe(*handler[1:], settings),
                        submit=_native.desktop_form(handler).submit,
                    ),
                    hint,
                )

    def test_page_action_retires_decimal_example_after_correction(self):
        from hug import _desktop_page

        self.exercise(_desktop_page.build_page(desk, lambda value: value))
