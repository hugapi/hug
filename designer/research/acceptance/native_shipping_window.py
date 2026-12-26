"""Temporary parcel package initializer for a trusted offscreen Hug UI launch."""

import json
import os
from pathlib import Path
from time import monotonic

if os.getenv("QT_QPA_PLATFORM") != "offscreen" or __name__ != "parcel":
    raise RuntimeError("Run native_shipping.py in an isolated offscreen process.")

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAccessible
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

qt = QApplication.instance() or QApplication([])
key = Qt.Key


def press(k):
    QTest.keyClick(qt.focusWidget(), k)
    qt.processEvents()


def tab_to(widget):
    for _ in range(10):
        if widget.hasFocus():
            return
        press(key.Key_Tab)
    raise AssertionError("Cannot tab to " + widget.objectName())


def exercise():
    QTest.qWait(10)
    (window,) = [w for w in qt.topLevelWidgets() if w.isVisible()]
    weight = window.findChild(QLineEdit, "weight")
    international = window.findChild(QCheckBox, "international")
    speed = window.findChild(QComboBox, "speed")
    button = window.findChild(QPushButton, "submit")
    result = window.findChild(QPlainTextEdit, "result")
    status = window.findChild(QLabel, "status")
    assert weight.hasFocus() and weight.accessibleName() == "Weight (kg)"
    assert weight.accessibleDescription() == "Required. Include packaging."
    assert not international.isChecked()
    assert button.text() == "Get quote" and window.windowTitle() == "Parcel costs"
    assert result.accessibleName() == "Quote <USD>" and result.isReadOnly()
    assert not result.isVisible()
    reports = []

    def submit(expected=None):
        tab_to(button)
        press(key.Key_Space)
        deadline = monotonic() + 4
        while not button.isEnabled():
            assert monotonic() < deadline, "No completion"
            QTest.qWait(10)
        if expected is None:
            assert not result.isVisible() and not result.toPlainText()
            assert weight.hasFocus() and status.text() == "Check your submission."
        else:
            assert result.isVisible() and result.hasFocus()
            assert result.toPlainText() == expected and status.text() == "Done."
        return result.toPlainText()

    QTest.keyClicks(weight, "bad")
    submit()
    assert weight.text() == "bad" and "finite number" in weight.accessibleDescription()
    QTest.keyClick(weight, key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClicks(weight, "10")
    submit("12.5")
    assert weight.accessibleDescription() == "Required. Include packaging."
    tab_to(international)
    press(key.Key_Space)
    assert international.isChecked()
    submit("45.0")

    if speed:
        assert speed.currentText() == "standard"
        combo = QAccessible.queryAccessibleInterface(speed)
        activations = []
        speed.activated.connect(activations.append)
        for how in (
            "escape",
            "toggle-escape",
            "select-escape",
            "toggle",
            "select",
            "keyboard",
        ):
            tab_to(speed)
            if speed.currentText() != "standard":
                press(key.Key_Home)
            activations.clear()
            press(key.Key_Space)
            view = speed.view()
            assert view.isVisible() and view.hasFocus()
            press(key.Key_Home)
            assert view.currentIndex().data() == "standard" and not activations
            popup = QAccessible.queryAccessibleInterface(view)
            item = popup.child(1)
            assert item.text(QAccessible.Text.Name) == "express"
            if how.startswith("toggle"):
                if (
                    not item.actionInterface()
                    or "Toggle" not in item.actionInterface().actionNames()
                ):
                    press(key.Key_Escape)
                    continue
                item.actionInterface().doAction("Toggle")
            elif how.startswith("select"):
                if not popup.selectionInterface():
                    press(key.Key_Escape)
                    continue
                assert popup.selectionInterface().select(item)
            else:
                press(key.Key_Down)
            qt.processEvents()
            assert item.state().selected
            current = view.currentIndex().data()
            before = combo.text(QAccessible.Text.Value)
            if how in ("keyboard", "escape"):
                assert current == "express" and before == "standard"
                assert not activations
            press(key.Key_Escape if how.endswith("escape") else key.Key_Return)
            assert speed.hasFocus() and not view.isVisible()
            value = speed.currentText()
            assert value == combo.text(QAccessible.Text.Value)
            assert international.isChecked()
            if how == "keyboard":
                assert activations == [1] and value == "express"
            if how.endswith("escape"):
                assert not activations and value == "standard"
            answer = submit({"standard": "45.0", "express": "53.0"}[value])
            reports.append([how, current, before, list(activations), value, answer])
    tab_to(weight)
    QTest.keyClick(weight, key.Key_A, Qt.KeyboardModifier.ControlModifier)
    press(key.Key_Backspace)
    submit()
    assert "required" in weight.accessibleDescription()
    assert window.close()
    return reports


def drive():
    try:
        checks = exercise()
        Path("observed.json").write_text(json.dumps(checks), encoding="utf-8")
    except Exception:  # noqa: BLE001 - propagate callback failures to the parent
        import traceback

        traceback.print_exc()
        qt.exit(1)
    else:
        qt.exit(0)


QTimer.singleShot(0, drive)
