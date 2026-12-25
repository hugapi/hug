"""Inspect Qt's native accessibility tree while navigating the installed examples."""

import importlib.util
import os
import shutil
import sys
import tempfile
import time
import unittest
from contextlib import chdir
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from unittest.mock import patch

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "Requires hug[native]")
class DesktopAccessibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QAccessible
        from PySide6.QtTest import QTest

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.qt = QtWidgets
        cls.key = Qt.Key
        cls.test = QTest
        cls.access = QAccessible

    def setUp(self):
        from hug._async import AsyncBridge

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(chdir(root))
        self.enterContext(patch.object(sys, "path", [str(root), *sys.path]))
        self.bridge = self.enterContext(AsyncBridge())
        self.messages = []
        # With the platform bridge inactive Qt can cache invalidated table cells.
        self.addCleanup(self.access.setActive, self.access.isActive())
        self.access.setActive(True)
        self.assertTrue(self.access.isActive())
        update = self.access.updateAccessibility

        def record(event):
            if event.type() == self.access.Event.Announcement:
                self.messages.append(event.message())
            update(event)

        self.enterContext(patch.object(self.access, "updateAccessibility", record))
        # Only replace the blocking exec. Keep the real window and scroll area.
        self.enterContext(patch.object(self.qt.QApplication, "exec", self.shown))

    def shown(self):
        self.app.processEvents()
        self.window = self.app.activeWindow()
        self.assertIsNotNone(self.window)
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.close)
        return 0

    def load(self, path):
        shutil.copyfile(EXAMPLES / path, "example_access.py")
        self.addCleanup(sys.modules.pop, "example_access", None)
        return importlib.import_module("example_access")

    def wait(self, check):
        deadline = time.monotonic() + 5
        while not check():
            if time.monotonic() > deadline:
                self.fail("Qt did not reach the expected state")
            self.app.processEvents()
            time.sleep(0.005)

    def interface(self, key):
        widget = self.window.findChild(self.qt.QWidget, key)
        self.assertIsNotNone(widget, key)
        return self.access.queryAccessibleInterface(widget)

    def focused(self, key, role, name):
        interface = self.interface(key)
        self.assertEqual(interface.role(), role)
        self.assertEqual(interface.text(self.access.Text.Name), name)
        self.assertTrue(interface.state().focused, key)
        self.assertEqual(self.app.focusWidget().objectName(), key)
        return interface

    def press(self, key):
        self.test.keyClick(self.app.focusWidget(), key)
        self.app.processEvents()

    def send(self):
        self.press(self.key.Key_Space)
        self.wait(lambda: not self.interface("submit").state().disabled)
        self.assertTrue(self.messages)
        self.assertEqual(
            self.messages[-1], self.interface("status").text(self.access.Text.Name)
        )

    def launch_shipping(self):
        from hug import _desktop, _worker

        shipping = self.load("shipping/file.py").calculate_shipping
        plan = _worker._handler(
            shipping, _worker.resolved_signature(shipping), "ui", None, self.bridge
        )
        _desktop.launch(plan, "{}")

    def test_nested_hint_and_long_choices_stay_reachable(self):
        from hug import _desktop, _worker

        @dataclass
        class Parcel:
            quantity: int
            address: str

        choices = tuple(
            f"Express delivery to the regional distribution center, loading dock {i}"
            for i in range(200)
        )
        delivered = []

        def send(parcel: Parcel, service: Literal[choices]):
            delivered.append((parcel, service))
            return service

        plan = _worker._handler(
            send, _worker.resolved_signature(send), "ui", None, self.bridge
        )
        _desktop.launch(plan, '{"fields":{"parcel.quantity":{"hint":"Count boxes."}}}')
        self.window.resize(320, 240)
        self.app.processEvents()
        self.assertEqual(self.window.horizontalScrollBar().maximum(), 0)
        role = self.access.Role
        text = self.access.Text
        quantity = self.focused(
            "parcel.quantity", role.EditableText, "Parcel / Quantity"
        )
        self.assertEqual(quantity.text(text.Description), "Required. Count boxes.")
        self.test.keyClicks(self.app.focusWidget(), "bad")
        self.press(self.key.Key_Tab)
        self.focused("parcel.address", role.EditableText, "Parcel / Address")
        self.test.keyClicks(self.app.focusWidget(), "Main St")
        self.press(self.key.Key_Tab)
        service = self.focused("service", role.ComboBox, "Service")
        self.press(self.key.Key_End)
        self.assertEqual(service.text(text.Value), choices[-1])
        self.assert_focus_in_view("service")
        self.press(self.key.Key_Tab)
        self.send()
        self.assertFalse(delivered)
        self.assert_focus_in_view("parcel.quantity")
        self.app.focusWidget().selectAll()
        self.test.keyClicks(self.app.focusWidget(), "3")
        self.press(self.key.Key_Return)
        self.wait(lambda: not self.interface("result").state().invisible)
        self.assertEqual(delivered, [(Parcel(3, "Main St"), choices[-1])])
        self.assertEqual(quantity.text(text.Description), "Required. Count boxes.")
        self.assert_focus_in_view("result")

    def test_replacing_a_scrolled_result_with_a_short_answer(self):
        from hug import _desktop, _worker

        def report(rows: int):
            return "data\n" * rows + "End"

        plan = _worker._handler(
            report, _worker.resolved_signature(report), "ui", None, self.bridge
        )
        _desktop.launch(plan, "{}")
        self.window.resize(320, 240)
        self.app.processEvents()
        result = self.window.findChild(self.qt.QPlainTextEdit, "result")
        for count in (2000, 0):
            self.assert_focus_in_view("rows")
            self.app.focusWidget().selectAll()
            self.test.keyClicks(self.app.focusWidget(), str(count))
            self.press(self.key.Key_Return)
            self.wait(result.hasFocus)
            self.assert_focus_in_view("result")
            self.assertEqual(result.toPlainText(), report(count))
            scroll = result.verticalScrollBar()
            self.assertEqual(scroll.value(), 0)
            if count:
                self.press(self.key.Key_End)
                self.assertGreater(scroll.value(), 0)
                self.assertEqual(scroll.value(), scroll.maximum())
            self.press(self.key.Key_Tab)
            self.assert_focus_in_view("rows")

    def test_shipping_result_stays_near_the_inputs_in_a_tall_window(self):
        self.launch_shipping()
        self.window.resize(580, 800)
        self.app.processEvents()
        weight = self.app.focusWidget()
        submit = self.window.findChild(self.qt.QPushButton, "submit")
        body = self.window.widget()

        def top(widget):
            return widget.mapTo(body, widget.rect().topLeft()).y()

        before = top(weight), top(submit)
        self.test.keyClicks(weight, "10")
        self.press(self.key.Key_Return)
        self.wait(lambda: not self.interface("result").state().invisible)
        self.app.processEvents()
        self.assertEqual((top(weight), top(submit)), before)
        result = self.window.findChild(self.qt.QPlainTextEdit, "result")
        self.assertEqual(result.toPlainText(), "12.5")
        # Leave room for status, heading and native spacing without assuming
        # a particular font size or platform theme.
        self.assertLess(top(result) - top(submit), 10 * submit.fontMetrics().height())

    def assert_focus_in_view(self, key):
        self.app.processEvents()
        widget = self.app.focusWidget()
        self.assertEqual(widget.objectName(), key)
        view = self.window.viewport()
        # A text area may extend below the viewport. Check the actual
        # first answer or current edit position, not the bottom of its box.
        if isinstance(widget, self.qt.QPlainTextEdit):
            point = widget.viewport().mapTo(view, widget.cursorRect().center())
        else:
            point = widget.mapTo(view, widget.rect().center())
        self.assertTrue(view.rect().contains(point), (key, point, view.rect()))

    def test_first_answer_and_return_to_weight_scroll_into_view(self):
        self.launch_shipping()
        self.window.resize(320, 190)
        self.app.processEvents()
        self.test.keyClicks(self.app.focusWidget(), "10")
        self.press(self.key.Key_Return)
        self.wait(lambda: not self.interface("result").state().invisible)

        self.assert_focus_in_view("result")
        self.press(self.key.Key_Tab)
        self.assert_focus_in_view("weight")

    def test_shipping_error_correction_then_read_only_quote(self):
        self.launch_shipping()
        self.window.resize(320, 190)
        self.app.processEvents()
        role = self.access.Role
        text = self.access.Text
        weight = self.focused("weight", role.EditableText, "Weight")
        self.assertEqual(weight.text(text.Description), "Required.")
        self.test.keyClicks(self.app.focusWidget(), "bad")
        self.press(self.key.Key_Tab)
        self.focused("international", role.CheckBox, "International")
        self.press(self.key.Key_Space)
        self.assertTrue(self.interface("international").state().checked)
        self.press(self.key.Key_Tab)
        self.focused("submit", role.Button, "Calculate Shipping")
        self.send()
        weight = self.focused("weight", role.EditableText, "Weight")
        self.assert_focus_in_view("weight")
        self.assertEqual(weight.text(text.Value), "bad")
        self.assertIn("number", weight.text(text.Description))
        self.app.focusWidget().selectAll()
        self.test.keyClicks(self.app.focusWidget(), "10")
        self.press(self.key.Key_Return)
        self.wait(lambda: not self.interface("result").state().invisible)
        result = self.focused("result", role.EditableText, "Result")
        self.assertTrue(result.state().readOnly)
        self.assertEqual(result.text(text.Value), "45.0")
        self.assertEqual(self.messages, ["Check your submission.", "Done."])
        self.press(self.key.Key_Tab)
        weight = self.focused("weight", role.EditableText, "Weight")
        self.assertEqual(weight.text(text.Description), "Required.")

    def test_board_submit_and_reach_paging_in_one_tab_from_table(self):
        from hug import _desktop
        from hug._registry import bindings

        board = self.load("board/board.py")
        private = "sender@example.org"
        for index in range(20):
            board.create_post(private, f"Earlier {index}")
        _desktop.launch_site(bindings(board), None, self.bridge)
        self.window.resize(320, 190)
        self.app.processEvents()
        role = self.access.Role
        text = self.access.Text
        self.focused("email", role.EditableText, "Email")
        self.test.keyClicks(self.app.focusWidget(), private)
        self.press(self.key.Key_Tab)
        self.focused("text", role.EditableText, "Text")
        self.test.keyClicks(self.app.focusWidget(), "New post")
        self.press(self.key.Key_Tab)
        self.focused("submit", role.Button, "Create Post")
        self.send()
        self.assertEqual(self.messages, ["Saved."])
        body = self.focused("text", role.EditableText, "Text")
        self.assert_focus_in_view("text")
        self.assertEqual(body.text(text.Value), "")
        self.assertEqual(self.interface("email").text(text.Value), private)
        self.wait(lambda: not self.interface("recent_posts.older").state().disabled)
        self.press(self.key.Key_Tab)
        self.press(self.key.Key_Tab)
        table = self.focused("recent_posts", role.Table, "Recent Posts")

        def names(kind):
            children = [table.child(i) for i in range(table.childCount())]
            return [c.text(text.Name) for c in children if c.role() == kind]

        self.assertEqual(names(role.ColumnHeader), ["Created", "Text"])
        cells = names(role.Cell)
        self.assertEqual(len(cells), 40)
        self.assertIn("New post", cells)
        self.assertNotIn(private, str(cells))
        self.press(self.key.Key_Down)
        self.press(self.key.Key_Tab)
        self.focused("recent_posts.older", role.Button, "Older · Recent Posts")
        self.press(self.key.Key_Space)
        self.wait(lambda: not self.interface("recent_posts.newest").state().disabled)
        self.assertIn("Earlier 0", names(role.Cell))
        self.assertNotIn("New post", names(role.Cell))
        self.focused("recent_posts.refresh", role.Button, "Refresh · Recent Posts")
