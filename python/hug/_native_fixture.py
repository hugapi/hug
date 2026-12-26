"""Exercise one explicitly selected fixture through the live offscreen form."""

import json
import os
import time

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QAccessible, QKeyEvent, QKeySequence, QTextDocument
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

from . import _desktop, _worker
from ._fixtures import _equal, _public_path


def _named(control, name):
    if control is None or not control.isVisible() or not control.hasFocus():
        return False
    interface = QAccessible.queryAccessibleInterface(control)
    if not interface or not name:
        return False
    if isinstance(control, QComboBox):
        # Qt can report the selected text as the accessible name here.
        return (
            control.accessibleName() == name
            and interface.role() == QAccessible.Role.ComboBox
        )
    return interface.text(QAccessible.Text.Name) == name


def _enter(control, value, field):
    if isinstance(control, QCheckBox):
        if type(value) is not bool:
            return False
        if control.isChecked() != value:
            QTest.keyClick(control, Qt.Key.Key_Space)
    elif isinstance(control, QComboBox):
        if field.get("boolean"):
            if type(value) is not bool:
                return False
            value = str(value).lower()
        if value not in field["choices"]:
            return False
        QTest.keyClick(control, Qt.Key.Key_Home)
        for _ in range(field["choices"].index(value)):
            QTest.keyClick(control, Qt.Key.Key_Down)
    elif isinstance(control, (QLineEdit, QPlainTextEdit)):
        if not isinstance(value, str):
            return False
        if isinstance(control, QPlainTextEdit):
            # Qt represents each paragraph break as one LF on submission.
            value = value.replace("\r\n", "\n").replace("\r", "\n")
            text = value.replace("\n", "").replace("\t", "")
        else:
            text = value
        if any(ord(char) < 32 or 127 <= ord(char) <= 159 for char in text):
            return False
        QTest.keySequence(control, QKeySequence.StandardKey.SelectAll)
        QTest.keyClick(control, Qt.Key.Key_Backspace)
        for i, line in enumerate(value.split("\n")):
            if i:
                QTest.keyClick(control, Qt.Key.Key_Return)
            if line:
                # QTest.keyClicks accepts ASCII only. Deliver Unicode via Qt's
                # key event text, without the clipboard or system input.
                event = QKeyEvent(
                    QEvent.Type.KeyPress,
                    Qt.Key.Key_unknown,
                    Qt.KeyboardModifier.NoModifier,
                    line,
                )
                QApplication.sendEvent(control, event)
    else:
        return False
    return _desktop._value(control) == (
        str(value).lower() if type(value) is bool else value
    )


def _fill(fields, values):
    if not values.keys() <= {field["name"] for field in fields}:
        return False
    for field in fields:
        key, name = field["name"], field["label"]
        if not _public_path(key):
            return False
        focus = QApplication.focusWidget()
        if not focus:
            return False
        if field["nullable"] and focus.objectName() != key:
            if not _named(focus, "Use null for " + name) or not focus.isChecked():
                return False
            if key not in values:
                QTest.keyClick(focus, Qt.Key.Key_Tab)
                continue
            QTest.keyClick(focus, Qt.Key.Key_Space)
            QTest.keyClick(focus, Qt.Key.Key_Backtab)
            focus = QApplication.focusWidget()
        if not _named(focus, name) or focus.objectName() != key:
            return False
        if key in values and not _enter(focus, values[key], field):
            return False
        QTest.keyClick(focus, Qt.Key.Key_Tab)
        if field["nullable"]:
            toggle = QApplication.focusWidget()
            if not _named(toggle, "Use null for " + name) or toggle.isChecked():
                return False
            QTest.keyClick(toggle, Qt.Key.Key_Tab)
    return True


def _matches(form, reply, case, description):
    focus = QApplication.focusWidget()
    result = form.findChild(_desktop.Result, "result")
    if "error" in case:
        error = case["error"]
        key = error["field"]
        message = reply.get("errors", {}).get(key)
        visible = expected = message
        if message and error["code"] == "invalid_float":
            field = next(f for f in description["fields"] if f["name"] == key)
            hint = field.get("hint")
            guidance = hint or "Use a decimal point, for example 1.25."
            expected = f"{message} {guidance}"
            if not hint:
                visible = expected
        return bool(
            reply["status"] == "invalid"
            and reply.get("codes", {}).get(key) == error["code"]
            and message
            and focus
            and focus.objectName() == key
            and focus.accessibleDescription() == expected
            and any(
                label.isVisible() and label.text() == visible
                for label in focus.parentWidget().findChildren(QLabel)
            )
            and not result.isVisible()
        )
    expected = case["expect"]
    if reply["status"] != "ok" or not _equal(reply["value"], expected):
        return False
    if form.findChild(QLabel, "status").text() != "Done.":
        return False
    if expected is None:
        return not result.isVisible() and focus is form.findChild(QPushButton, "submit")
    if not _named(result, description.get("result_label") or "Result"):
        return False
    # Qt normalizes paragraph breaks and nonbreaking spaces for display.
    # Select All must still offer the exact original without using a clipboard.
    text = expected if isinstance(expected, str) else json.dumps(reply["value"])
    display = QTextDocument()
    display.setPlainText(text)
    result.selectAll()
    return (
        result.toPlainText() == display.toPlainText()
        and result.createMimeDataFromSelection().text() == text
    )


def offscreen_app():
    """Check the actual platform in both the probe and each fresh fixture child."""
    if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
        raise SystemExit(2)
    app = _desktop.initialize("Native fixtures require the Qt offscreen plugin.")
    if app.platformName() != "offscreen":
        raise SystemExit(2)
    return app


def run(app, function, case, source=None) -> bool:
    """The fixture runner starts a separate process for each native case."""

    def exercise(description, submit):
        replies = []

        def record(values):
            reply = submit(values)
            replies.append(reply)
            return reply

        if any(
            field["control"]
            in ("file", "strings", "repeatable_text", "nullable_repeatable_text")
            for field in description["fields"]
        ):
            return False
        form = _desktop.form_widget(description, submit=record)
        try:
            form.show()
            form.activateWindow()
            app.processEvents()
            if not _fill(description["fields"], case["native"]):
                return False
            button = form.findChild(QPushButton, "submit")
            if not _named(button, description["button"]):
                return False
            QTest.keyClick(button, Qt.Key.Key_Space)
            while form.property("hugPending"):
                # Yield the GIL to the submit thread and its asyncio loop.
                # The parent process bounds the entire fixture's run time.
                time.sleep(0.005)
                app.processEvents()
            app.processEvents()
            return len(replies) == 1 and _matches(form, replies[0], case, description)
        finally:
            form.close()

    return _worker.fixture_native(function, exercise, source)
