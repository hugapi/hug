"""Launch the shared guarded library page through the installed native CLI."""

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

APP = Path(__file__).resolve().parents[1] / "research" / "guarded-library.py"


def _schedule(valid):
    import traceback
    from pathlib import Path
    from time import monotonic

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication,
        QLabel,
        QLineEdit,
        QPlainTextEdit,
        QPushButton,
        QWidget,
    )

    app = QApplication.instance()

    def wait(check):
        end = monotonic() + 5
        while not check():
            assert monotonic() < end, "Expected window state did not arrive"
            QTest.qWait(10)

    def exercise():
        if not any(
            w.isVisible() and w.inherits("QScrollArea") for w in app.topLevelWidgets()
        ):
            QTimer.singleShot(10, exercise)
            return
        try:
            (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
            year = window.findChild(QLineEdit, "year")
            button = window.findChild(QPushButton, "submit")
            result = window.findChild(QPlainTextEdit, "result")
            denial = window.findChild(QLabel, "accessStatus")
            assert year.accessibleName() == "Year"
            assert button.text() == "Check leap year"
            assert not result.isVisible()
            if not year.hasFocus():
                QTest.keyClick(window, Qt.Key.Key_Tab)
            for value, expected in (
                ("1900", "false"),
                ("2000", "true"),
                ("2004", None),
            ):
                wait(year.hasFocus)
                assert not year.text()
                QTest.keyClicks(app.focusWidget(), value)
                assert year.text() == value
                QTest.keyClick(app.focusWidget(), Qt.Key.Key_Tab)
                assert button.hasFocus()
                if expected is None:
                    Path("account").write_text("Lin")
                QTest.keyClick(app.focusWidget(), Qt.Key.Key_Space)
                if expected:
                    wait(
                        lambda expected=expected: (
                            result.isVisible() and result.toPlainText() == expected
                        )
                    )
                else:
                    wait(denial.isVisible)
                    assert denial.text().startswith("Access required.")
                    assert not any(w.isVisible() for w in (year, button, result))
            wait(
                lambda: (
                    not any(
                        w.property("hugPending") for w in window.findChildren(QWidget)
                    )
                )
            )
            assert window.close()
            Path("verified").touch()
        except Exception:  # noqa: BLE001 - report Qt callback failures
            traceback.print_exc()
        finally:
            app.exit(0)

    def prompt():
        dialog = app.activeModalWidget()
        try:
            assert not Path("opened").exists()
            entry = dialog.findChild(QLineEdit, "authorization")
            assert entry.echoMode() == QLineEdit.EchoMode.Password
            QTest.keyClicks(entry, "Demo synthetic-value" if valid else "Demo invalid")
            QTest.keyClick(entry, Qt.Key.Key_Return)
            Path("prompted").touch()
            if valid:
                QTimer.singleShot(0, exercise)
        except Exception:  # noqa: BLE001 - never strand a modal on test failure
            traceback.print_exc()
            if dialog:
                dialog.reject()

    QTimer.singleShot(0, prompt)


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class DesktopGuardedLibrary(unittest.TestCase):
    def test_denial_results_and_expired_session(self):
        for valid in (False, True):
            with self.subTest(valid=valid), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                package = root / "leap_app"
                package.mkdir()
                shutil.copyfile(APP, package / "app.py")
                (root / "account").write_text("Ada")
                (package / "__init__.py").write_text(
                    inspect.getsource(_schedule) + f"\n_schedule({valid})\n"
                )
                env = dict(
                    os.environ,
                    HUG_PYTHON=sys.executable,
                    QT_QPA_PLATFORM="offscreen",
                    PATH="",
                )
                env.pop("DISPLAY", None)
                env.pop("WAYLAND_DISPLAY", None)
                child = subprocess.run(
                    [HUG, "ui", "--sign-in", "leap_app/app.py"],
                    cwd=root,
                    env=env,
                    check=False,
                    text=True,
                    timeout=20,
                    capture_output=True,
                )
                output = child.stdout + child.stderr
                for private in ("synthetic-value", "Demo invalid", "Traceback"):
                    self.assertNotIn(private, output)
                self.assertEqual(child.returncode, 0 if valid else 2, output)
                self.assertTrue((root / "prompted").exists())
                self.assertEqual((root / "opened").exists(), valid)
                self.assertEqual((root / "verified").exists(), valid)
                if not valid:
                    self.assertIn("Access required.", child.stderr)
