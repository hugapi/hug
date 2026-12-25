"""Check the Qt controls shared between running forms and the studio canvas."""

import importlib.util
import os
import socket
import time
import unittest
from unittest.mock import Mock, patch


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "Requires hug[native]")
class DesktopControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtTest import QTest

        from hug import _desktop

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.widgets = QtWidgets
        cls.services = QDesktopServices
        cls.test = QTest
        cls.qt = Qt
        cls.desktop = _desktop

    def show(self, window):
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        window.show()
        self.app.processEvents()
        return window

    def submit(self, window):
        button = window.findChild(self.widgets.QPushButton, "submit")
        button.click()
        deadline = time.monotonic() + 3
        while not button.isEnabled() and time.monotonic() < deadline:
            self.test.qWait(5)
        self.assertTrue(button.isEnabled())

    def test_checked_null_owns_focus_on_correction_and_success(self):
        correction = "Enter a recipient."
        submit = Mock(
            side_effect=[
                {"status": "invalid", "errors": {"recipient": correction}},
                {"status": "ok", "value": None},
            ]
        )
        field = {"name": "recipient", "control": "text", "nullable": True}
        window = self.show(
            self.desktop.form_widget(
                {"title": "Send", "fields": [field]},
                submit=submit,
                focus_on_success="recipient",
            )
        )
        text = window.findChild(self.widgets.QLineEdit, "recipient")
        toggle = window.findChild(self.widgets.QCheckBox)
        self.assertTrue(toggle.isChecked())
        self.assertFalse(text.isEnabled())
        self.submit(window)
        submit.assert_called_once_with({"_hug_null.recipient": "true"})
        self.assertTrue(toggle.hasFocus())
        self.assertIn(correction, toggle.accessibleDescription())
        self.submit(window)
        self.assertTrue(toggle.hasFocus())
        self.assertNotIn(correction, toggle.accessibleDescription())
        self.test.keyClick(toggle, self.qt.Key.Key_Space)
        self.assertTrue(text.isEnabled())

    def test_tab_leaves_multiline_and_submission_preserves_nonbreaking_spaces(self):
        submit = Mock(return_value={"status": "ok", "value": None})
        fields = [
            {"name": "body", "control": "textarea"},
            {"name": "author", "control": "text"},
        ]
        window = self.show(
            self.desktop.form_widget({"title": "Post", "fields": fields}, submit=submit)
        )
        body = window.findChild(self.widgets.QPlainTextEdit, "body")
        author = window.findChild(self.widgets.QLineEdit, "author")
        content = "10\u00a0kg\n\u00a0\u00a0rice"
        body.setPlainText(content)
        body.setFocus()
        self.test.keyClick(body, self.qt.Key.Key_Tab)
        self.assertTrue(author.hasFocus())
        self.submit(window)
        submit.assert_called_once_with({"body": content, "author": ""})

    def test_independent_preview_has_the_same_disabled_group(self):
        field = {
            "name": "mass",
            "label": "Mass",
            "control": "number",
            "nullable": True,
            "hint": "In kg.",
        }
        group = self.show(self.desktop.field_widget(field))
        self.assertEqual(group.property("hugKey"), "mass")
        self.assertFalse(group.isEnabled())
        self.assertEqual(
            group.findChild(self.widgets.QLineEdit).accessibleDescription(), "In kg."
        )
        self.assertTrue(group.findChild(self.widgets.QCheckBox).isChecked())
        self.assertEqual(
            [
                label.text()
                for label in group.findChildren(self.widgets.QLabel)
                if label.isVisible()
            ],
            ["Mass", "In kg."],
        )
        self.assertIsNone(group.findChild(self.widgets.QPushButton))

    def test_inert_page_selects_components_without_running_them(self):
        address = "https://preview.invalid/sample"
        source = {
            "kind": "column",
            "children": [
                {"kind": "text", "text": f'<img src="{address}">'},
                {
                    "kind": "row",
                    "children": [
                        {
                            "kind": "form",
                            "form": {
                                "title": "Find",
                                "fields": [
                                    {
                                        "name": "url",
                                        "control": "text",
                                        "default": address,
                                    }
                                ],
                            },
                        },
                        {"kind": "table", "columns": ["name"]},
                    ],
                },
            ],
        }
        observations = [
            self.enterContext(patch.object(target, name))
            for target, name in (
                (socket.socket, "connect"),
                (socket, "getaddrinfo"),
                (self.services, "openUrl"),
                (self.desktop, "run_task"),
            )
        ]
        window = self.show(self.desktop.page_widget(source))
        all_widgets = [window, *window.findChildren(self.widgets.QWidget)]
        self.assertCountEqual(
            [w.property("hugKey") for w in all_widgets if w.property("hugKey")],
            ["0", "0.0", "0.1", "0.1.0", "0.1.1"],
        )
        caption = window.findChild(self.widgets.QLabel)
        self.assertEqual(caption.textFormat(), self.qt.TextFormat.PlainText)
        self.assertEqual(caption.text(), source["children"][0]["text"])
        url = window.findChild(self.widgets.QLineEdit, "url")
        self.assertEqual(url.text(), address)
        self.assertFalse(url.isEnabled())
        submit = window.findChild(self.widgets.QPushButton, "submit")
        self.assertFalse(submit.isEnabled())
        submit.click()
        self.assertEqual(window.findChild(self.widgets.QTableWidget).rowCount(), 0)
        self.app.processEvents()
        for observation in observations:
            observation.assert_not_called()
