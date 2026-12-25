"""Run the installed sign-in flow with synthetic accounts and Qt's offscreen backend."""

import importlib.util
import inspect
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

APP = """
from dataclasses import dataclass
from pathlib import Path

import hug


def identify(request):
    Path("checked").touch()
    if request.authorization != "Demo synthetic-value":
        raise PermissionError(request.authorization)
    return Path("account").read_text()


@dataclass
class Note:
    text: str


def save(text: str, *, _actor: str):
    with open("saved", "a") as log:
        print(_actor, text, file=log)


def notes(*, _actor: str):
    with open("reads", "a") as log:
        print(_actor, file=log)
    return [Note(Path("saved").read_text().strip() if Path("saved").exists() else _actor)]


@hug.page("/", provide={"_actor": identify})
def home(*, _actor: str):
    Path("opened").touch()
    form = hug.form(save, clear_on_success=["text"])
    return hug.column(
        hug.heading("Inbox for " + _actor),
        form,
        hug.table(notes, columns=["text"], refresh_on=form.success),
    )
"""


OTHER_ROOT = """
def other(request):
    Path("wrong_provider").touch()
    return "Ada"


@hug.page("/", provide={"_actor": other})
def unrelated(*, _actor):
    Path("wrong_page").touch()
    return hug.heading("Other")
"""


def _schedule(case, page):
    """Install the event driver via the fixture's package initializer."""
    import traceback
    from pathlib import Path
    from time import monotonic

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication,
        QLabel,
        QLineEdit,
        QPushButton,
        QTableWidget,
        QWidget,
    )

    app = QApplication.instance() or QApplication([])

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
            entry = window.findChild(QLineEdit, "text")
            table = window.findChild(QTableWidget)
            submit = window.findChild(QPushButton, "submit")
            denial = window.findChild(QLabel, "accessStatus")
            assert entry and table and submit and denial
            assert not denial.isVisible()
            assert window.windowTitle() == "Protected page"
            wait(lambda: table.item(0, 0) and table.item(0, 0).text() == "Ada")
            QTest.keyClicks(entry, "example")
            QTest.keyClick(submit, Qt.Key.Key_Space)
            wait(lambda: table.item(0, 0) and table.item(0, 0).text() == "Ada example")
            assert not entry.text()
            Path("account").write_text("Lin")
            QTest.keyClicks(entry, "second")
            QTest.keyClick(submit, Qt.Key.Key_Space)
            wait(denial.isVisible)
            assert denial.text().startswith("Access required.")
            assert not any(w.isVisible() for w in (entry, table, submit))
            assert window.windowTitle() == "Access required"
            wait(
                lambda: (
                    not any(
                        w.property("hugPending") for w in window.findChildren(QWidget)
                    )
                )
            )
            assert window.close()
            Path("expired").touch()
        except Exception:  # noqa: BLE001 - report Qt callback failures to the parent
            traceback.print_exc()
        finally:
            app.exit(0)

    def prompt():
        dialog = app.activeModalWidget()
        try:
            if page:
                assert page in dialog.windowTitle()
            assert not Path("checked").exists()
            entry = dialog.findChild(QLineEdit, "authorization")
            assert entry.echoMode() == QLineEdit.EchoMode.Password
            assert not entry.text()
            value = "incorrect-value" if case == "invalid" else "synthetic-value"
            QTest.keyClicks(entry, "Demo " + value)
            QTest.keyClick(
                entry, Qt.Key.Key_Escape if case == "cancel" else Qt.Key.Key_Return
            )
            assert not dialog.isVisible()
            Path("prompted").touch()
            if case == "changed":
                QTimer.singleShot(0, exercise)
        except Exception:  # noqa: BLE001 - do not strand a modal on an assertion
            traceback.print_exc()
            if dialog:
                dialog.reject()

    QTimer.singleShot(0, prompt)
    return app


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class DesktopSignIn(unittest.TestCase):
    def run_app(self, case, page=None, *, other_root=False):
        root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="hug session "))
        )
        package = root / "inbox"
        package.mkdir()
        (root / "account").write_text("Ada")
        (package / "__init__.py").write_text(
            inspect.getsource(_schedule) + f"\n_app = _schedule({case!r}, {page!r})\n"
        )
        source = APP
        options = []
        if page:
            options = ["--page", page]
            source = source.replace('@hug.page("/",', f'@hug.page("{page}",')
        if other_root:
            source += OTHER_ROOT
        (package / "app.py").write_text(source)
        env = dict(
            os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen", PATH=""
        )
        env.pop("DISPLAY", None)
        env.pop("WAYLAND_DISPLAY", None)
        child = subprocess.run(
            [HUG, "ui", "--native", *options, "--sign-in", "inbox/app.py"],
            cwd=root,
            env=env,
            timeout=15,
            capture_output=True,
            check=False,
            text=True,
        )
        output = child.stdout + child.stderr
        for private in ("synthetic-value", "incorrect-value", "Ada", "Traceback"):
            self.assertNotIn(private, output)
        self.assertEqual(child.returncode, 2 if case == "invalid" else 0, output)
        self.assertTrue((root / "prompted").exists(), output)
        self.assertFalse((root / "wrong_provider").exists())
        self.assertFalse((root / "wrong_page").exists())
        self.assertEqual((root / "checked").exists(), case != "cancel")
        if case == "invalid":
            self.assertIn("Access required.", child.stderr)
        return root

    def test_cancel_and_invalid_do_not_open_page(self):
        for page in (None, "/review"):
            for case in ("cancel", "invalid"):
                with self.subTest(case=case, page=page):
                    root = self.run_app(case, page, other_root=bool(page))
                    for name in ("opened", "saved", "reads"):
                        self.assertFalse((root / name).exists())

    def test_account_change_retires_the_window_before_another_write(self):
        for page, other_root in ((None, False), ("/review", False), ("/review", True)):
            with self.subTest(page=page, other_root=other_root):
                root = self.run_app("changed", page, other_root=other_root)
                self.assertTrue((root / "expired").exists())
                self.assertEqual((root / "saved").read_text(), "Ada example\n")
                self.assertEqual((root / "reads").read_text(), "Ada\nAda\n")
