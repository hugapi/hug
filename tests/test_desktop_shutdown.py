"""A regular close during a write must leave the result and event loop available."""

import importlib.util
import inspect
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_runtime import HUG


def _schedule(fail):
    import traceback
    from pathlib import Path
    from time import monotonic

    from PySide6 import QtWidgets as qt
    from PySide6.QtCore import QThreadPool, QTimer

    app = qt.QApplication.instance() or qt.QApplication([])
    deadline = monotonic() + 8

    def drive():
        try:
            assert monotonic() < deadline, "No progress in the Qt event loop"
            window = next(
                (
                    w
                    for w in app.topLevelWidgets()
                    if w.isVisible() and isinstance(w, qt.QScrollArea)
                ),
                None,
            )
            if not window:
                QTimer.singleShot(10, drive)
                return
            button = window.findChild(qt.QPushButton, "submit")
            status = window.findChild(qt.QLabel, "status")
            if not Path("submitted").exists():
                window.findChild(qt.QLineEdit, "note").setText("one")
                Path("submitted").touch()
                button.click()
            elif not Path("writing").exists():
                pass
            elif not Path("closing").exists():
                assert not button.isEnabled()
                assert not window.close(), "The close hid a pending write"
                Path("closing").touch()
            elif not Path("release").exists():
                # This must happen on a later event loop turn, before the
                # handler can return. Waiting in closeEvent would deadlock.
                assert not Path("expired").exists()
                assert status.isVisible()
                assert status.text() == "Wait for the result before closing."
                assert not window.close()
                assert not button.isEnabled()
                button.click()
                Path("release").touch()
                # Work can finish before the queued UI callback runs. A close
                # in this gap must also leave the outcome available.
                assert QThreadPool.globalInstance().waitForDone(5000)
                assert not window.close()
            elif button.isEnabled():
                if fail:
                    assert status.text() == "Check the outcome before submitting again."
                else:
                    assert status.text() == "Done."
                    result = window.findChild(qt.QPlainTextEdit, "result")
                    assert result.isVisible() and result.toPlainText() == "Receipt"
                Path("observed").touch()
                assert window.close()
                return
            QTimer.singleShot(10, drive)
        except Exception:  # noqa: BLE001 - propagate failures from the Qt callback
            Path("release").touch()
            traceback.print_exc()
            app.exit(1)

    QTimer.singleShot(0, drive)
    return app


WRITE = """from pathlib import Path
from time import monotonic, sleep
import hug

def save(note: str):
    with Path("writes").open("a") as stream:
        print(note, file=stream)
    Path("writing").touch()
    deadline = monotonic() + 5
    while not Path("release").exists():
        if monotonic() >= deadline:
            Path("expired").touch()
            raise TimeoutError()
        sleep(0.01)
    if fail:
        raise RuntimeError("private-canary")
    return "Receipt"
"""

PAGE = """
@hug.page("/")
def home():
    return hug.form(save)
"""


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires PySide6")
class DesktopShutdown(unittest.TestCase):
    def exercise(self, fail):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = WRITE + (PAGE if fail else "") + inspect.getsource(_schedule)
        (root / "app.py").write_text(
            source + f"\nfail = {fail}\n_app = _schedule(fail)\n", encoding="utf-8"
        )
        target = "app.py" if fail else "app.py:save"
        child = subprocess.run(
            [HUG, "ui", "--native", target],
            cwd=root,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen"
            ),
            timeout=18,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(child.returncode, 0, child.stderr)
        self.assertNotIn("private-canary", child.stdout + child.stderr)
        self.assertTrue((root / "observed").exists(), child.stderr)
        self.assertFalse((root / "expired").exists())
        self.assertEqual((root / "writes").read_text(), "one\n")

    def test_see_receipt_before_closing_standalone_window(self):
        self.exercise(False)

    def test_page_failure_after_committing_reports_uncertainty_without_replay(self):
        self.exercise(True)

    def test_all_pending_forms_must_finish_before_closing(self):
        from PySide6 import QtWidgets as qt

        from hug._desktop_window import Window

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            app = qt.QApplication.instance() or qt.QApplication([])
        window = Window()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        body = qt.QWidget()
        stack = qt.QVBoxLayout(body)
        forms = []
        for _ in range(2):
            form = qt.QWidget()
            form.setProperty("hugPending", True)
            label = qt.QLabel("Working…")
            label.setObjectName("status")
            qt.QVBoxLayout(form).addWidget(label)
            stack.addSpacing(300)
            stack.addWidget(form)
            forms.append((form, label))
        window.setWidget(body)
        window.resize(360, 180)
        window.show()
        app.processEvents()
        for form, label in forms:
            self.assertFalse(window.close())
            self.assertGreater(window.verticalScrollBar().value(), 0)
            self.assertEqual(label.text(), "Wait for the result before closing.")
            form.setProperty("hugPending", False)
            label.setText("Saved.")
        self.assertTrue(window.close())
