"""Exercise explicit local file selection without opening the system dialog."""

import importlib.util
import inspect
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Annotated
from unittest.mock import patch

import hug
from hug import _native, _worker
from hug._async import AsyncBridge
from test_utilities import EXAMPLES, HAS_IMAGES, HUG


def _schedule():
    """Drive the real CLI event loop from the temporary helper package."""
    import traceback
    from pathlib import Path
    from time import monotonic
    from unittest.mock import patch

    from PySide6 import QtWidgets as qt
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QAccessible
    from PySide6.QtTest import QTest

    from hug._desktop_file import FilePicker

    app = qt.QApplication.instance() or qt.QApplication([])

    def drive():
        try:
            window = next(w for w in app.topLevelWidgets() if w.isVisible())
            picker = window.findChild(FilePicker, "png")
            submit = window.findChild(qt.QPushButton, "submit")
            assert submit.text() == "Send PNG and convert"
            result = window.findChild(qt.QPlainTextEdit, "result")
            choose = picker.findChild(qt.QPushButton)
            interface = QAccessible.queryAccessibleInterface(choose)
            hint = interface.text(QAccessible.Text.Description)
            assert hint and hint == picker.accessibleDescription()
            for name in ("broken.png", "private-canary.png", None):
                if name:
                    with patch.object(
                        qt.QFileDialog, "getOpenFileName", return_value=(name, "")
                    ):
                        picker.findChild(qt.QPushButton).click()
                submit.click()
                deadline = monotonic() + 5
                while not submit.isEnabled() and monotonic() < deadline:
                    QTest.qWait(5)
                assert submit.isEnabled()
                labels = " ".join(
                    w.text() for w in window.findChildren(qt.QLabel) if w.isVisible()
                )
                assert "private-canary" not in labels
                if name == "broken.png":
                    assert "Choose a still PNG" in labels and not result.isVisible()
                    assert app.focusWidget() == choose
                    assert "Choose a still PNG" in interface.text(
                        QAccessible.Text.Description
                    )
                elif name:
                    assert result.toPlainText() == "@@"
                    assert interface.text(QAccessible.Text.Description) == hint
                else:
                    assert "Choose a file." in labels and not result.isVisible()
            Path("done").touch()
            app.quit()
        except Exception:  # noqa: BLE001 - propagate Qt callback failures to unittest
            traceback.print_exc()
            app.exit(1)

    QTimer.singleShot(0, drive)
    return app


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires PySide6")
class DesktopFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from hug import _desktop, _desktop_file

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.qt = QtWidgets
        cls.key = Qt.Key
        cls.test = QTest
        cls.desktop = _desktop
        cls.files = _desktop_file

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "private-canary.png"
        self.path.write_bytes(b"\xff\0ab")
        self.choose = self.enterContext(
            patch.object(self.qt.QFileDialog, "getOpenFileName")
        )
        self.choose.return_value = (str(self.path), "image/png")

    def show(self, widget):
        self.addCleanup(widget.deleteLater)
        self.addCleanup(widget.close)
        widget.show()
        widget.activateWindow()
        self.app.processEvents()
        return widget

    def text(self, widget):
        labels = [label.text() for label in widget.findChildren(self.qt.QLabel)]
        self.assertNotIn("private-canary", str(labels))
        return " ".join(labels)

    @unittest.skipUnless(HAS_IMAGES, "requires Pillow and packaging")
    def test_cli_image_tool_request_correction_and_reselection(self):
        from base64 import b64decode

        from test_image_adapter import padded

        example = EXAMPLES / "image_tool"
        for name in ("app.py", "app.hug.toml"):
            shutil.copy(example / name, self.root)
        # Keep the application and converter unchanged. Wrap the converter's
        # import in a package that schedules our offscreen user actions.
        package = self.root / "file"
        package.mkdir()
        shutil.copy(example / "file.py", package)
        (package / "__init__.py").write_text(
            "from .file import InvalidPNG, InvalidSize, render_png\n"
            + inspect.getsource(_schedule)
            + "\n_app = _schedule()\n",
            encoding="utf-8",
        )
        (self.root / "broken.png").write_bytes(b"private-canary")
        self.path.write_bytes(b64decode(padded(24_000)))
        result = subprocess.run(
            [HUG, "ui", "--native", "app.py:upload_thumbnail"],
            cwd=self.root,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen"
            ),
            timeout=20,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / "done").is_file(), result.stderr)
        self.assertNotIn("private-canary", result.stdout + result.stderr)

    def test_preview_and_cancel_never_open_a_file(self):
        with patch.object(self.files, "_read") as read:
            preview = self.show(
                self.desktop.control_widget(
                    {
                        "name": "art",
                        "label": "Artwork",
                        "control": "file",
                        "max_bytes": 4,
                        "accept": "image/png",
                    }
                )
            )
            self.assertFalse(preview.isEnabled())
            self.assertIn("Up to 4 bytes.", self.text(preview))
            self.assertIn("image/png", self.text(preview))
            for button in preview.findChildren(self.qt.QPushButton):
                button.click()
            picker = self.show(self.files.FilePicker("Artwork", 4))
            self.choose.assert_not_called()
            self.choose.return_value = ("", "")
            picker.setFocus()
            self.test.keyClick(self.app.focusWidget(), self.key.Key_Space)
            self.choose.assert_called_once()
            read.assert_not_called()
            self.assertIsNone(picker.take())

    def test_invalid_replacement_discards_old_selection_and_closes_files(self):
        picker = self.show(self.files.FilePicker("Artwork", 4))
        choose, clear = picker.findChildren(self.qt.QPushButton)
        choose.click()
        self.assertTrue(clear.isEnabled())
        clear.click()
        self.assertIsNone(picker.take())
        for replacement in ("", str(self.root), str(self.root / "absent")):
            self.choose.return_value = (str(self.path), "")
            choose.click()
            self.choose.return_value = (replacement, "")
            choose.click()
            if replacement:
                self.assertIn("regular file", self.text(picker))
            self.assertFalse(clear.isEnabled())
            self.assertIsNone(picker.take())
        self.path.write_bytes(b"12345")
        self.choose.return_value = (str(self.path), "")
        choose.click()
        self.assertIn("at most 4 bytes", self.text(picker))
        self.assertIsNone(picker.take())
        self.path.write_bytes(b"")
        choose.click()
        self.path.unlink()
        self.assertEqual(picker.take(), b"")
        self.assertIsNone(picker.take())

    def test_file_reader_bounds_bytes_and_releases_even_a_non_file(self):
        self.path.write_bytes(b"x" * 1000)
        self.assertEqual(self.files._read(self.path, 4), b"x" * 5)
        fd = os.open(self.path, os.O_RDONLY)
        with (
            patch.object(self.files.os, "open", return_value=fd),
            patch.object(self.files.os, "fstat", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            self.files._read(self.path, 4)
        with self.assertRaises(OSError):
            os.fstat(fd)

    def test_task_releases_file_before_gui_delivery_even_when_closed(self):
        from PySide6.QtCore import QThreadPool

        received = []
        outcomes = [
            {"status": "ok", "value": 4},
            {"status": "invalid", "errors": {"data": "Choose another file."}},
            None,
        ]

        def submit(values):
            received.append((values, len(values["data"])))
            if outcome is None:
                raise RuntimeError("private-canary")
            return outcome

        description = {
            "title": "Count bytes",
            "fields": [{"name": "data", "control": "file", "max_bytes": 4}],
        }
        for outcome in outcomes:
            with self.subTest(outcome=outcome):
                form = self.show(self.desktop.form_widget(description, submit=submit))
                picker = form.findChild(self.files.FilePicker)
                picker.findChild(self.qt.QPushButton).click()
                form.findChild(self.qt.QPushButton, "submit").click()
                form.close()
                # Wait for background work without pumping the Qt event loop.
                self.assertTrue(QThreadPool.globalInstance().waitForDone(5000))
                self.assertIsNone(picker.take())
                self.assertEqual(received[-1], ({}, 4))
                for task in form.findChildren(self.desktop._Task):
                    self.assertIsNone(task.work)
                self.app.processEvents()
                self.text(form)
        self.assertEqual(len(received), 3)

    def test_snapshot_is_consumed_once_even_after_an_invalid_submission(self):
        calls = []

        def print_image(
            data: Annotated[bytes, hug.File(max_bytes=4, accept="image/png")],
            copies: int,
        ):
            calls.append((data, copies))
            return len(data) * copies

        handler = _worker._handler(
            print_image,
            _worker.resolved_signature(print_image),
            "ui",
            None,
            self.enterContext(AsyncBridge()),
        )
        form = _native.desktop_form(handler)
        window = self.show(
            self.desktop.form_widget(
                self.desktop._describe(*handler[1:], {}), submit=form.submit
            )
        )
        picker = window.findChild(self.files.FilePicker, "data")
        choose = picker.findChild(self.qt.QPushButton)
        copies = window.findChild(self.qt.QLineEdit, "copies")
        submit = window.findChild(self.qt.QPushButton, "submit")

        def send():
            submit.click()
            deadline = time.monotonic() + 5
            while not window.isEnabled() and time.monotonic() < deadline:
                self.test.qWait(5)
            self.assertTrue(window.isEnabled())

        self.choose.assert_not_called()
        choose.click()
        send()
        copies.setText("2")
        send()
        self.assertIn("Choose a file.", self.text(window))
        self.assertTrue(choose.hasFocus())
        self.assertEqual(choose.accessibleDescription(), "Choose a file.")
        self.assertEqual(calls, [])
        choose.click()
        self.path.write_bytes(b"new")
        send()
        self.assertEqual(calls, [(b"\xff\0ab", 2)])
        self.assertIn("No file selected.", self.text(picker))
        self.assertEqual(choose.accessibleDescription(), "Required.")
        send()
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.choose.call_count, 2)
