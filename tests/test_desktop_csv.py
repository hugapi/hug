"""Drive the unchanged CSV example through an isolated native CLI process."""

import importlib.util
import inspect
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/csv_tool"


def _schedule():
    """Run only inside the disposable project's initializer."""
    import traceback
    from pathlib import Path
    from time import monotonic

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QTextCursor
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QPlainTextEdit,
        QPushButton,
    )

    app = QApplication.instance() or QApplication([])
    if app.platformName() != "offscreen":
        raise RuntimeError("Clipboard checks require the isolated offscreen platform.")
    clipboard = app.clipboard()
    ctrl = Qt.KeyboardModifier.ControlModifier

    def exercise():
        from .file import convert_csv

        (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
        text = window.findChild(QPlainTextEdit, "text")
        source = window.findChild(QComboBox, "source")
        target = window.findChild(QComboBox, "target")
        trim = window.findChild(QCheckBox, "trim")
        submit = window.findChild(QPushButton, "submit")
        result = window.findChild(QPlainTextEdit, "result")
        assert window.windowTitle() == "CSV converter"
        assert submit.text() == "Convert CSV"
        assert result.isReadOnly() and not result.isVisible()
        assert result.accessibleName() == "Converted rows"
        assert result.lineWrapMode() == QPlainTextEdit.LineWrapMode.NoWrap
        assert source.currentText() == "comma" and target.currentText() == "tab"
        assert not trim.isChecked()
        assert "delimiter" in text.accessibleDescription()

        def submit_rows(data):
            text.setFocus()
            QTest.keyClick(text, Qt.Key.Key_A, ctrl)
            clipboard.setText(data)
            QTest.keyClick(text, Qt.Key.Key_V, ctrl)
            assert text.document().toRawText().replace("\u2029", "\n") == data
            submit.setFocus()
            QTest.keyClick(submit, Qt.Key.Key_Space)
            deadline = monotonic() + 5
            while not submit.isEnabled() and monotonic() < deadline:
                QTest.qWait(5)
            assert submit.isEnabled()

        def convert(data):
            submit_rows(data)
            assert result.isVisible() and result.hasFocus()
            expected = convert_csv(
                data,
                source=source.currentText(),
                target=target.currentText(),
                trim=trim.isChecked(),
            )
            displayed = result.document().toRawText().replace("\u2029", "\n")
            assert displayed == expected.replace("\r\n", "\n")
            clipboard.clear()
            QTest.keyClick(result, Qt.Key.Key_A, ctrl)
            QTest.keyClick(result, Qt.Key.Key_C, ctrl)
            assert clipboard.text() == expected, (clipboard.text(), expected)
            return expected

        rows = '001,"Café, Inc.","line 1\nline 2"\n002,"雪 ""tea""","a\tb"'
        assert (
            convert(rows)
            == '001\tCafé, Inc.\t"line 1\nline 2"\r\n002\t"雪 ""tea"""\t"a\tb"'
        )
        source.setCurrentText("tab")
        target.setCurrentText("comma")
        label = "🛶\u00a0B"
        assert convert(f"007\t{label}\tOak, Inc.\t") == f'007,{label},"Oak, Inc.",'
        # Selecting a cell must not copy the whole record. Qt cursor positions
        # count UTF-16 units, so the first character is deliberately non-BMP.
        cursor = result.textCursor()
        cursor.setPosition(4)
        cursor.movePosition(
            QTextCursor.MoveOperation.NextCharacter,
            QTextCursor.MoveMode.KeepAnchor,
            len(label),
        )
        result.setTextCursor(cursor)
        QTest.keyClick(result, Qt.Key.Key_C, ctrl)
        assert clipboard.text() == label
        assert not clipboard.mimeData().hasHtml()
        trim.click()
        target.setCurrentText("semicolon")
        long_cell = "strøget" * 100
        assert convert(f" 008 \t {long_cell} ") == f"008;{long_cell}"
        assert result.horizontalScrollBar().maximum() > 0

        submit_rows('009\t"unfinished')
        assert not result.isVisible() and result.document().isEmpty()
        assert not result.createMimeDataFromSelection().text()
        # A programmatic change to a read-only widget also retires its cached
        # result. Select All must not return the earlier text.
        result.setPlainText("old\r\nrows")
        result.document().setPlainText("current")
        result.selectAll()
        assert result.createMimeDataFromSelection().text() == "current"
        window.close()

    def drive():
        try:
            QTest.qWait(10)
            exercise()
        except Exception:  # noqa: BLE001 - propagate Qt callback failures to the test
            traceback.print_exc()
            app.exit(1)
        else:
            Path("finished").touch()
            app.quit()
        finally:
            clipboard.clear()

    QTimer.singleShot(0, drive)
    return app


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "Requires hug[native]")
class DesktopCSV(unittest.TestCase):
    def test_example_selection_submission_and_copy(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        package = root / "converter"
        package.mkdir()
        for name in ("file.py", "file.hug.toml"):
            shutil.copyfile(EXAMPLE / name, package / name)
        (package / "__init__.py").write_text(
            inspect.getsource(_schedule) + "\n_app = _schedule()\n", encoding="utf-8"
        )
        env = dict(os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen")
        for name in ("DISPLAY", "WAYLAND_DISPLAY", "PYTHONOPTIMIZE"):
            env.pop(name, None)
        child = subprocess.run(
            [HUG, "ui", "--native", "convert_csv"],
            cwd=root,
            env=env,
            timeout=20,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(child.returncode, 0, child.stderr)
        self.assertTrue((root / "finished").is_file(), child.stderr)
