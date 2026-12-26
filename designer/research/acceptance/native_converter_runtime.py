"""Drive only the trusted, temporary hug ui --native process."""

import json
import time
import traceback
from pathlib import Path
from unittest.mock import patch

BAD_ROWS = '001;"Oak'
ROWS = '001;"Oak, Inc.";  paid \n002;"Birds\nand Bees";   =1+2'
FILE = "Orchard-private-canary.png"
BAD_PNG = b"private-image-bytes"
OVERSIZED = b"x" * 24001


def schedule(kind):
    from hug._desktop_file import FilePicker
    from PySide6 import QtWidgets as qt
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QAccessible
    from PySide6.QtTest import QTest

    app = qt.QApplication.instance() or qt.QApplication([])
    if app.platformName() != "offscreen" or not __debug__:
        raise RuntimeError("Use offscreen Qt with assertions enabled.")
    ctrl = Qt.KeyboardModifier.ControlModifier

    def activate(button):
        button.setFocus()
        QTest.keyClick(button, Qt.Key.Key_Space)

    def submit(invalid=None, message=""):
        button = window.findChild(qt.QPushButton, "submit")
        activate(button)
        deadline = time.monotonic() + 5
        while not button.isEnabled() and time.monotonic() < deadline:
            QTest.qWait(10)
        assert button.isEnabled()
        status = window.findChild(qt.QLabel, "status").text()
        if invalid is not None:
            assert status == "Check your submission.", status
            assert invalid.hasFocus() or (
                invalid.focusProxy() and invalid.focusProxy().hasFocus()
            )
            # The file picker delegates focus to its Choose button. Check
            # the focused accessible object as well as the group.
            assert message in invalid.accessibleDescription()
            focus = QAccessible.queryAccessibleInterface(app.focusWidget())
            assert message in focus.text(QAccessible.Text.Description), focus.text(
                QAccessible.Text.Name
            )
            assert not result.isVisible() and result.document().isEmpty()
            return
        assert status == "Done." and result.isVisible() and result.hasFocus()
        result.selectAll()
        QTest.keyClick(result, Qt.Key.Key_C, ctrl)
        copied = app.clipboard().text()
        assert result.toPlainText() == copied.replace("\r\n", "\n")
        return copied

    def csv():
        data = window.findChild(qt.QPlainTextEdit, "text")
        source = window.findChild(qt.QComboBox, "source")
        target = window.findChild(qt.QComboBox, "target")
        trim = window.findChild(qt.QCheckBox, "trim")
        assert data.accessibleName() == "Catalog rows"
        assert trim.accessibleName() == "Trim outer spaces"
        assert result.accessibleName() == "Converted catalog"
        assert source.currentText() == "tab" and target.currentText() == "comma"

        def paste(value):
            data.setFocus()
            data.selectAll()
            app.clipboard().setText(value)
            QTest.keyClick(data, Qt.Key.Key_V, ctrl)

        source.setCurrentText("semicolon")
        target.setCurrentText("tab")
        activate(trim)
        paste(BAD_ROWS)
        submit(data, "quotation marks")
        assert data.toPlainText() == BAD_ROWS and trim.isChecked()
        assert source.currentText() == "semicolon" and target.currentText() == "tab"
        paste(ROWS)
        tab = submit()
        target.setCurrentText("comma")
        return [tab, submit()]

    def png():
        picker = window.findChild(FilePicker, "png")
        size = window.findChild(qt.QLineEdit, "size")
        invert = window.findChild(qt.QCheckBox, "invert")
        choose, clear = picker.findChildren(qt.QPushButton)
        assert choose.accessibleName() == "Choose file for Local icon"
        original_hint = choose.accessibleDescription()
        assert "one megapixel" in original_hint
        assert size.accessibleName() == "Maximum side"
        assert result.accessibleName() == "Printable icon"
        path = Path(FILE)
        icon = path.read_bytes()

        def check(message):
            labels = " ".join(
                w.text() for w in window.findChildren(qt.QLabel) if w.isVisible()
            )
            assert FILE not in labels and BAD_PNG.decode() not in labels
            assert message in labels, message

        def pick(data):
            path.write_bytes(data)
            with patch.object(
                qt.QFileDialog, "getOpenFileName", return_value=(FILE, "")
            ):
                activate(choose)
            if len(data) <= 24000:
                check(f"Selected {len(data)} bytes for one submission.")
                assert clear.isEnabled()

        pick(icon)
        pick(OVERSIZED)
        check("at most 24000 bytes")
        assert not clear.isEnabled()
        submit(picker, "Choose a file.")
        pick(BAD_PNG)
        submit(picker, "Choose a still PNG")
        check("No file selected.")
        pick(icon)
        size.setText("81")
        activate(invert)
        submit(size, "1 to 80")
        check("No file selected.")
        assert size.text() == "81" and invert.isChecked()
        size.setText("5")
        activate(invert)
        submit(picker, "Choose a file.")
        pick(icon)
        path.write_bytes(BAD_PNG)  # Submission must use the chosen snapshot.
        rendered = submit()
        check("No file selected.")
        submit(picker, "Choose a file.")
        pick(icon)
        activate(invert)
        inverted = submit()
        assert choose.accessibleDescription() == original_hint
        return [rendered, inverted]

    window = result = None

    def drive():
        nonlocal window, result
        try:
            QTest.qWait(10)
            (window,) = (w for w in app.topLevelWidgets() if w.isVisible())
            result = window.findChild(qt.QPlainTextEdit, "result")
            assert result.isReadOnly() and not result.isVisible()
            assert result.lineWrapMode() == qt.QPlainTextEdit.LineWrapMode.NoWrap
            values = csv() if kind == "csv" else png()
            Path("native.json").write_text(json.dumps(values), encoding="utf-8")
        except Exception:  # noqa: BLE001 - relay callback failures to the parent test
            traceback.print_exc()
            app.exit(1)
        else:
            app.quit()
        finally:
            app.clipboard().clear()

    QTimer.singleShot(0, drive)
    return app
