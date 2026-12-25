"""Check accessible popup selection, keyboard activation and the actual quote."""

import importlib.util
import os
import runpy
import time
import unittest
from pathlib import Path
from unittest.mock import patch

EXPRESS = Path(__file__).resolve().parents[1] / "examples/express/file.py"


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class DesktopCombo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QAccessible
        from PySide6.QtTest import QTest

        from hug import _desktop

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.widgets = QtWidgets
        cls.key = Qt.Key
        cls.access = QAccessible
        cls.keys = QTest
        cls.desktop = _desktop

    def setUp(self):
        self.addCleanup(self.access.setActive, self.access.isActive())
        self.access.setActive(True)

    def show(self, widget):
        self.addCleanup(widget.deleteLater)
        self.addCleanup(widget.close)
        widget.show()
        widget.activateWindow()
        self.app.processEvents()

    def exercise(self, action, confirm):
        from hug import _native, _worker

        shipping = runpy.run_path(str(EXPRESS))["calculate_shipping"]
        plan = _worker._handler(
            shipping,
            _worker.resolved_signature(shipping),
            "ui",
            None,
            lambda value: value,
        )
        form = self.desktop.form_widget(
            self.desktop._describe(*plan[1:], {}),
            submit=_native.desktop_form(plan).submit,
        )
        self.show(form)
        form.findChild(self.widgets.QLineEdit, "weight").setText("10")
        form.findChild(self.widgets.QCheckBox, "international").setChecked(True)
        speed = form.findChild(self.widgets.QComboBox, "speed")
        speed.setFocus()
        activated = []
        speed.activated.connect(activated.append)
        combo = self.access.queryAccessibleInterface(speed)
        actions = combo.actionInterface()
        actions.doAction(actions.showMenuAction())
        self.app.processEvents()
        view = speed.view()
        self.assertTrue(view.isVisible())
        menu = combo.child(0)
        express = menu.child(1)
        self.assertEqual(express.text(self.access.Text.Name), "express")
        if action == "select":
            self.assertTrue(menu.selectionInterface().select(express))
        elif action == "toggle":
            item = express.actionInterface()
            item.doAction(item.toggleAction())
        else:
            self.keys.keyClick(view, self.key.Key_Down)
        self.app.processEvents()
        self.assertEqual(view.currentIndex().row(), 1)
        self.assertEqual(speed.currentText(), "standard")
        self.assertEqual(activated, [])

        self.keys.keyClick(
            view, self.key.Key_Return if confirm else self.key.Key_Escape
        )
        self.app.processEvents()
        self.assertFalse(view.isVisible())
        self.assertEqual(activated, [1] if confirm else [])
        self.assertEqual(
            combo.text(self.access.Text.Value), "express" if confirm else "standard"
        )
        button = form.findChild(self.widgets.QPushButton, "submit")
        button.setFocus()
        self.keys.keyClick(button, self.key.Key_Space)
        end = time.monotonic() + 5
        while not button.isEnabled() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.005)
        result = form.findChild(self.widgets.QPlainTextEdit, "result")
        self.assertEqual(result.toPlainText(), "53.0" if confirm else "45.0")
        form.close()

    def test_only_confirmation_changes_shipping(self):
        for action in ("select", "toggle", "down"):
            for confirm in (True, False):
                with self.subTest(action=action, confirm=confirm):
                    self.exercise(action, confirm)

    def test_closed_selection_does_not_change_the_cursor_or_commit(self):
        box = self.desktop.Choice()
        box.addItems(["standard", "express"])
        self.show(box)
        menu = self.access.queryAccessibleInterface(box).child(0)
        self.assertTrue(menu.selectionInterface().select(menu.child(1)))
        self.assertEqual(box.view().currentIndex().row(), 0)
        self.assertEqual(box.currentIndex(), 0)

    def test_keyboard_sequences_match_the_platform_control(self):
        def replay(kind, index, keys):
            box = kind()
            box.setPlaceholderText("Choose an option")
            box.addItems(["standard", "express", "overnight"])
            box.setCurrentIndex(index)
            self.show(box)
            box.setFocus()
            activated = []
            box.activated.connect(activated.append)
            for key in keys:
                view = box.view()
                self.keys.keyClick(view if view.isVisible() else box, key)
                self.app.processEvents()
            state = box.currentIndex(), activated
            box.close()
            return state

        key = self.key
        for index in (-1, 0, 1):
            for keys in (
                (key.Key_Down,),
                (key.Key_E,),
                (key.Key_F4, key.Key_Down, key.Key_Escape),
                (key.Key_F4, key.Key_End, key.Key_Up, key.Key_Return),
            ):
                with self.subTest(index=index, keys=keys):
                    self.assertEqual(
                        replay(self.desktop.Choice, index, keys),
                        replay(self.widgets.QComboBox, index, keys),
                    )
