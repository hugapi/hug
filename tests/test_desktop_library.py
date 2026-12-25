"""Run each fictional editor through the installed library in its own Qt process."""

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


def _schedule(actor):
    """Inject only the event driver into a temporary copy of the application."""
    import traceback
    from time import monotonic

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QTableWidget

    app = QApplication.instance() or QApplication([])

    def wait(check):
        deadline = monotonic() + 5
        while not check():
            assert monotonic() < deadline, "Library did not update"
            QTest.qWait(10)

    def exercise():
        if not any(
            w.isVisible() and w.inherits("QScrollArea") for w in app.topLevelWidgets()
        ):
            QTimer.singleShot(10, exercise)
            return
        try:
            (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]

            def visible(kind):
                return [w for w in window.findChildren(kind) if w.isVisible()]

            def buttons():
                return {b.text(): b for b in visible(QPushButton) if b.isEnabled()}

            def rows():
                return [
                    (table.item(i, 0).text(), table.item(i, 1).text())
                    for table in visible(QTableWidget)
                    for i in range(table.rowCount())
                ]

            wait(lambda: "Book 7" in buttons())
            assert ("Book 8" in buttons()) == (actor == "Ada")
            if actor == "Ada":
                book, original, title = "Book 8", "Modern Gardens", "Greenhouses"
            else:
                book, original, title = "Book 7", "Local History", "Atlas"
            buttons()[book].click()
            wait(lambda: rows() == [(original, "Catalog")])
            (field,) = visible(QLineEdit)
            QTest.keyClicks(field, title)
            buttons()["Save title"].click()
            wait(lambda: rows() == [(title, actor), (original, "Catalog")])
            buttons()["Library"].click()
            wait(lambda: "Book 7" in buttons())
            if actor == "Ada":
                buttons()["Book 7"].click()
                wait(lambda: rows() == [("Local History", "Catalog")])
            assert window.close()
            print("Library checked", flush=True)
        except Exception:  # noqa: BLE001 - propagate callback failures to the test
            traceback.print_exc()
        finally:
            app.exit(0)

    def prompt():
        dialog = app.activeModalWidget()
        try:
            entry = dialog.findChild(QLineEdit, "authorization")
            QTest.keyClicks(entry, "Demo " + actor)
            QTest.keyClick(entry, Qt.Key.Key_Return)
            QTimer.singleShot(0, exercise)
        except Exception:  # noqa: BLE001 - dismiss the modal dialog on failure
            traceback.print_exc()
            if dialog:
                dialog.reject()

    QTimer.singleShot(0, prompt)
    return app


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class DesktopLibrary(unittest.TestCase):
    def test_editor_walkthrough(self):
        example = Path(__file__).resolve().parents[1] / "examples/library/books.py"
        for actor in ("Ada", "Lin"):
            with self.subTest(actor=actor), tempfile.TemporaryDirectory() as root:
                package = Path(root) / "library"
                package.mkdir()
                shutil.copy(example, package)
                (package / "__init__.py").write_text(
                    inspect.getsource(_schedule) + f"\n_app = _schedule({actor!r})\n",
                    encoding="utf-8",
                )
                run = subprocess.run(
                    [HUG, "ui", "--native", "--sign-in", "library/books.py"],
                    cwd=root,
                    env=dict(
                        os.environ,
                        HUG_PYTHON=sys.executable,
                        QT_QPA_PLATFORM="offscreen",
                    ),
                    capture_output=True,
                    text=True,
                    timeout=20,
                    check=False,
                )
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertIn("Library checked", run.stdout, run.stderr)
