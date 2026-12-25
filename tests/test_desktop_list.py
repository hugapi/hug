"""Exercise repeated strings on the installed Qt form and native binding plan."""

import importlib.util
import os
import time
import unittest
from unittest.mock import patch

from hug import _native, _worker
from hug._async import AsyncBridge


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires PySide6")
class DesktopList(unittest.TestCase):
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

    def show(self, widget):
        self.addCleanup(widget.deleteLater)
        self.addCleanup(widget.close)
        widget.show()
        widget.activateWindow()
        self.app.processEvents()
        return widget

    def child(self, widget, name):
        matches = [
            child
            for child in widget.findChildren(self.qt.QWidget)
            if child.isVisible() and child.accessibleName() == name
        ]
        self.assertEqual(len(matches), 1, name)
        return matches[0]

    def press(self, key):
        self.test.keyClick(self.app.focusWidget(), key)
        self.app.processEvents()

    def test_keyboard_insert_remove_and_clear_without_losing_order(self):
        control = self.show(self.desktop.StringList("Tags"))
        control.setAccessibleDescription("Check the tags.")
        control.setFocus()
        self.assertEqual(control.values(), [])
        add = self.child(control, "Add item to Tags")
        self.assertTrue(add.hasFocus())
        self.assertEqual(add.accessibleDescription(), "Check the tags.")
        self.press(self.key.Key_Space)
        self.assertEqual(control.values(), [""])
        first = self.child(control, "Tags 1")
        self.assertTrue(first.hasFocus())
        first.setPlainText("  one\n\nsecond\u00a0line\n")
        self.press(self.key.Key_Tab)
        self.assertTrue(self.child(control, "Insert before Tags 1").hasFocus())
        self.press(self.key.Key_Space)
        new = self.child(control, "Tags 1")
        self.assertTrue(new.hasFocus())
        self.assertEqual(new.accessibleDescription(), "Check the tags.")
        self.assertEqual(first.accessibleDescription(), "")
        control.setAccessibleDescription("Required.")
        self.assertEqual(new.accessibleDescription(), "Required.")
        self.test.keyClicks(new, "added")
        self.press(self.key.Key_Tab)
        self.press(self.key.Key_Tab)
        self.assertTrue(self.child(control, "Remove Tags 1").hasFocus())
        self.assertEqual(control.values(), ["added", "  one\n\nsecond\u00a0line\n"])
        self.press(self.key.Key_Space)
        self.assertTrue(first.hasFocus())
        self.assertEqual(first.accessibleName(), "Tags 1")
        for _ in range(3):
            self.press(self.key.Key_Tab)
        self.assertTrue(add.hasFocus())
        self.press(self.key.Key_Space)
        self.assertTrue(self.child(control, "Tags 2").hasFocus())
        self.assertEqual(control.values(), ["  one\n\nsecond\u00a0line\n", ""])
        self.child(control, "Remove Tags 2").click()
        self.assertTrue(first.hasFocus())
        self.child(control, "Remove Tags 1").click()
        self.assertEqual(control.values(), [])
        self.assertTrue(add.hasFocus())

    def test_limit_matches_native_plan_and_preview_is_inert(self):
        defaults = ["one\r\ntwo", "same", "", "same"]
        widget = self.show(
            self.desktop.control_widget(
                {
                    "name": "names",
                    "label": "Guests",
                    "control": "repeatable_text",
                    "default": defaults,
                }
            )
        )
        self.assertFalse(widget.isEnabled())
        self.child(widget, "Remove Guests 1").click()
        self.assertEqual(self.desktop._value(widget), defaults)
        maximum = _native.MAX_ITEMS
        with self.assertRaises(ValueError):
            self.desktop.StringList("Names", [""] * (maximum + 1))
        control = self.desktop.StringList("Names", [""] * maximum)
        self.addCleanup(control.deleteLater)
        add, insert, remove = control.findChildren(self.qt.QPushButton)[:3]
        self.assertFalse(add.isEnabled())
        self.assertFalse(insert.isEnabled())
        self.assertTrue(remove.isEnabled())
        remove.click()
        self.assertTrue(add.isEnabled())
        add.click()
        self.assertEqual(len(control.values()), maximum)
        self.assertFalse(add.isEnabled())

    def test_submit_nullable_list_then_clear_and_focus_without_an_extra_write(self):
        calls = []

        def save(tags: list[str] | None = None):
            calls.append(tags)

        handler = _worker._handler(
            save,
            _worker.resolved_signature(save),
            "ui",
            None,
            self.enterContext(AsyncBridge()),
        )
        plan = _native.desktop_form(handler)
        description = self.desktop._describe(*handler[1:], {})
        window = self.show(
            self.desktop.form_widget(
                description,
                submit=plan.submit,
                clear_on_success=["tags"],
                focus_on_success="tags",
            )
        )
        control = window.findChild(self.desktop.StringList, "tags")
        toggle = window.findChild(self.qt.QCheckBox)
        submit = window.findChild(self.qt.QPushButton, "submit")

        def send():
            submit.click()
            deadline = time.monotonic() + 5
            while not window.isEnabled() and time.monotonic() < deadline:
                self.test.qWait(5)
            self.assertTrue(window.isEnabled())

        self.assertTrue(toggle.isChecked())
        self.assertFalse(control.isEnabled())
        send()
        toggle.click()
        send()
        add = self.child(control, "Add item to Tags")
        self.assertTrue(add.hasFocus())
        for index, value in enumerate(["x\ny", "", "x\ny"], 1):
            add.click()
            self.app.processEvents()
            self.child(control, f"Tags {index}").setPlainText(value)
        toggle.click()
        toggle.click()
        self.assertEqual(calls, [None, []])
        send()
        self.assertEqual(calls, [None, [], ["x\ny", "", "x\ny"]])
        self.assertEqual(control.values(), [])
        self.assertTrue(add.hasFocus())
