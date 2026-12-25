"""A managed native app should not need a forced kill to leave an idle event loop."""

import importlib.util
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from test_runtime import HUG

APP = """import hug
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton

app = QApplication.instance() or QApplication([])

@hug.lifespan
def resource():
    try:
        yield
    finally:
        Path("closed").touch()

def save(note: str):
    import time
    with open("writing","a") as output:
        output.write(note)
    time.sleep(0.4)
    Path("saved").touch()

def identify(request):
    raise AssertionError("No provider call while closing")

def ready():
    if not any(w.isVisible() and (w.inherits("QScrollArea") or w.findChild(QLineEdit, "authorization")) for w in app.topLevelWidgets()):
        QTimer.singleShot(10, ready)
        return
    if Path("submit").exists():
        window = next(w for w in app.topLevelWidgets() if w.isVisible())
        window.findChild(QLineEdit, "note").setText("once")
        window.findChild(QPushButton, "submit").click()
    Path("ready").touch()

QTimer.singleShot(50, ready)
"""


@unittest.skipUnless(
    os.name == "posix" and importlib.util.find_spec("PySide6"), "requires Unix Qt"
)
class DesktopStop(unittest.TestCase):
    def exercise(self, *, guarded=False, submit=False):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        code = """@hug.page("/")
def home(): return hug.form(save)
"""
        if guarded:
            code = """@hug.page("/",provide={"_actor": identify})
def home(*, _actor): return hug.text("signed in")
"""
        (root / "app.py").write_text(APP + code)
        if submit:
            (root / "submit").touch()
        with subprocess.Popen(
            [HUG, "ui", "--native", *(["--sign-in"] if guarded else []), "app.py"],
            cwd=root,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen"
            ),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as worker:
            try:
                end = time.monotonic() + 8
                while not (root / ("writing" if submit else "ready")).exists():
                    if worker.poll() is not None or time.monotonic() > end:
                        self.fail("No visible form or sign-in prompt")
                    time.sleep(0.01)
                worker.send_signal(signal.SIGINT)
                _, message = worker.communicate(timeout=3)
            finally:
                if worker.poll() is None:
                    worker.kill()
            self.assertEqual(worker.returncode, 0, message)
            self.assertTrue((root / "closed").exists())
            self.assertNotIn("Traceback", message)
            if submit:
                self.assertTrue((root / "saved").exists())
                self.assertEqual((root / "writing").read_text(), "once")

    def test_interrupt_idle_window(self):
        self.exercise()

    def test_interrupt_dismisses_sign_in(self):
        self.exercise(guarded=True)

    def test_interrupt_drains_one_submission(self):
        self.exercise(submit=True)
