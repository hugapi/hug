"""Start an installed native app at one explicitly selected component route."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

APP = """
from pathlib import Path

import hug
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLineEdit

app = QApplication.instance() or QApplication([])


def check_window():
    modal = app.activeModalWidget()
    if modal:
        if modal.findChild(QLineEdit, "authorization"):
            Path("prompt").touch()
            modal.reject()
            return
        QTimer.singleShot(10, check_window)
        return
    for window in app.topLevelWidgets():
        if window.isVisible():
            Path("shown").write_text(window.windowTitle())
            app.exit(0)
            return
    QTimer.singleShot(10, check_window)


QTimer.singleShot(0, check_window)


def record(name):
    with Path("calls").open("a") as out:
        print(name, file=out)


@hug.page("/review/more")
def more():
    record("more")
    return hug.heading("More")


@hug.page("/review")
def queue():
    record("review")
    return hug.heading("Review queue")


def identify(request):
    record("provider")
    return "actor"


@hug.page("/private", provide={"_actor": identify})
def inbox(*, _actor):
    record("private")
    return hug.heading("Inbox")


@hug.page("/item/{item_id}")
def item(item_id: int):
    record("item")
    return hug.heading(str(item_id))


@hug.get("/api")
def api():
    record("api")
    return {}


@hug.page("/template", template="report.html")
def report():
    record("template")
    return {}
"""

ROOT = """
@hug.page("/")
def home():
    record("root")
    return hug.heading("Home")
"""


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class DesktopStartPage(unittest.TestCase):
    def launch(self, page, *, sign_in=False, home=True):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "app.py").write_text(APP + (ROOT if home else ""))
        (root / "report.html").write_text("<p>Report</p>")
        options = ["--sign-in"] if sign_in else []
        child = subprocess.run(
            [HUG, "ui", "--page", page, *options, "app.py"],
            cwd=root,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen"
            ),
            capture_output=True,
            text=True,
            check=False,
            timeout=12,
        )
        self.assertNotIn("Traceback", child.stdout + child.stderr)
        self.assertNotIn("http://", child.stdout)
        self.assertFalse((root / "prompt").exists())
        return root, child

    def test_exact_public_page_with_or_without_a_root(self):
        for home in (False, True):
            with self.subTest(home=home):
                root, child = self.launch("/review", home=home)
                self.assertEqual(child.returncode, 0, child.stderr)
                self.assertEqual((root / "calls").read_text(), "review\n")
                self.assertEqual((root / "shown").read_text(), "Review queue")

    def test_invalid_destination_or_authorization_never_falls_back(self):
        for page, sign_in, guidance in (
            ("/unknown", False, "fixed component page"),
            ("/api", False, "fixed component page"),
            ("/item/7", False, "fixed component page"),
            ("/item/{item_id}", False, "fixed local route"),
            ("/template", False, "fixed component page"),
            ("/private", False, "--sign-in"),
            ("/review", True, "explicit _actor provider"),
        ):
            with self.subTest(page=page, sign_in=sign_in):
                root, child = self.launch(page, sign_in=sign_in)
                self.assertEqual(child.returncode, 2, child)
                self.assertIn(guidance, child.stderr)
                self.assertFalse((root / "calls").exists())
                self.assertFalse((root / "shown").exists())
