"""Run the unannotated greeting through the installed native form."""

import importlib.util
import inspect
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

GREETING = 'def greeting(name):\n    return f"Hello {name}"\n'


def _schedule():
    """Drive the real window from a test package without changing the function."""
    import traceback
    from pathlib import Path
    from time import monotonic

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit, QPushButton

    app = QApplication.instance() or QApplication([])

    def drive():
        try:
            assert app.platformName() == "offscreen"
            (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
            name = window.findChild(QLineEdit, "name")
            submit = window.findChild(QPushButton, "submit")
            result = window.findChild(QPlainTextEdit, "result")
            assert name and submit and result
            assert not result.isVisible() and result.isReadOnly()
            for value in ("Ada", "007", "  Ada  ", ""):
                name.setFocus()
                name.clear()
                QTest.keyClicks(name, value)
                QTest.keyClick(name, Qt.Key.Key_Return)
                deadline = monotonic() + 5
                while not submit.isEnabled() and monotonic() < deadline:
                    QTest.qWait(5)
                assert submit.isEnabled() and result.isVisible(), repr(value)
                assert result.toPlainText() == "Hello " + value, repr(
                    result.toPlainText()
                )
            window.close()
            Path("finished").touch()
            app.quit()
        except Exception:  # noqa: BLE001 - propagate Qt callback failures to the test
            traceback.print_exc()
            app.exit(1)

    QTimer.singleShot(0, drive)
    return app


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "Requires hug[native]")
class DesktopGreeting(unittest.TestCase):
    def test_named_function_receives_literal_text_including_empty_input(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        package = root / "example"
        package.mkdir()
        (package / "__init__.py").write_text(
            inspect.getsource(_schedule) + "\n_app = _schedule()\n", encoding="utf-8"
        )
        source = package / "file.py"
        source.write_text(GREETING, encoding="utf-8")
        child = subprocess.run(
            [HUG, "ui", "greeting"],
            cwd=root,
            env=dict(
                os.environ,
                HUG_PYTHON=sys.executable,
                QT_QPA_PLATFORM="offscreen",
                BROWSER="unavailable",
            ),
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(child.returncode, 0, child.stderr)
        self.assertTrue((root / "finished").exists(), child.stderr)
        self.assertIn("raw text", child.stderr)
        self.assertIn("unknown", child.stderr)
        self.assertNotIn("http://", child.stdout + child.stderr)
        self.assertEqual(source.read_text(encoding="utf-8"), GREETING)
