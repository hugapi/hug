"""Only the offscreen event loop can release a slow provider or root factory."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

APP = r"""
import signal
import traceback
from pathlib import Path
from threading import Event

import hug
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton

case = Path("case").read_text()
public = Path("public").exists()
app = QApplication.instance() or QApplication([])
entered = Event()
release = Event()


def record(event):
    with Path("events").open("a") as log:
        print(event, file=log)


def hold():
    entered.set()
    if not release.wait(5):
        record("stalled")
        raise TimeoutError
    record("drained")


@hug.lifespan
def resources():
    try:
        yield
    finally:
        record("cleanup")


def identify(request):
    record("provider")
    if case != "factory":
        hold()
    if case in ("invalid", "escape"):
        raise PermissionError(request.authorization)
    return "actor-canary"


@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    record("factory")
    if case == "factory":
        hold()
    return hug.heading("Private " + _actor)


@hug.page("/review")
def review():
    record("public")
    hold()
    if case == "invalid":
        raise ValueError("Check the review layout.")
    if case == "denied":
        raise PermissionError("permission-canary")
    return hug.heading("Review queue")


timer = QTimer()


def drive():
    try:
        modal = app.activeModalWidget()
        if modal:
            entry = modal.findChild(QLineEdit, "authorization")
            if entry:
                assert not Path("events").exists()
                record("submitted")
                QTest.keyClicks(entry, "Demo permission-canary")
                QTest.keyClick(entry, Qt.Key.Key_Return)
                return
            if not entered.is_set():
                return
            expected = "Opening page" if public else "Opening protected page"
            assert modal.windowTitle() == expected
            assert not any("canary" in w.text() for w in modal.findChildren(QLabel))
            (cancel,) = modal.findChildren(QPushButton)
            if not cancel.isEnabled():
                # Observe this on a later event tick, while Python is still blocked.
                assert modal.isVisible()
                assert any("Cancelling" in w.text() for w in modal.findChildren(QLabel))
                record("cancelled")
                timer.stop()
                release.set()
            elif not Path("handled").exists():
                Path("handled").touch()
                record("waiting")
                if case in ("allow", "invalid", "denied"):
                    release.set()
                elif case == "quit":
                    timer.stop()
                    app.exit(0)
                    release.set()
                elif case == "close":
                    modal.close()
                elif case == "interrupt":
                    signal.raise_signal(signal.SIGINT)
                elif case == "escape":
                    QTest.keyClick(cancel, Qt.Key.Key_Escape)
                else:
                    cancel.click()
            return
        for window in app.topLevelWidgets():
            if window.isVisible() and window.inherits("QScrollArea"):
                record("opened")
                assert window.windowTitle() == ("Review queue" if public else "Protected page")
                timer.stop()
                window.close()
    except Exception:
        traceback.print_exc()
        release.set()
        app.exit(1)


timer.timeout.connect(drive)
timer.start(10)
"""


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class DesktopOpen(unittest.TestCase):
    def exercise(self, case, *, public=False):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "app.py").write_text(APP, encoding="utf-8")
        (root / "case").write_text(case)
        options = ["--sign-in"]
        if public:
            (root / "public").touch()
            options = ["--page", "/review"]
        result = subprocess.run(
            [HUG, "ui", "--native", *options, "app.py"],
            cwd=root,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen"
            ),
            timeout=12,
            capture_output=True,
            check=False,
            text=True,
        )
        output = result.stdout + result.stderr
        self.assertNotIn("canary", output)
        self.assertNotIn("Traceback", output)
        self.assertEqual(
            result.returncode, 2 if case in ("invalid", "denied") else 0, output
        )
        if case in ("invalid", "denied"):
            message = (
                "Check the review layout."
                if public and case == "invalid"
                else "Access required."
            )
            self.assertIn(message, result.stderr)
        events = (root / "events").read_text().splitlines()
        prefix = ["public"] if public else ["submitted", "provider"]
        self.assertEqual(events[: len(prefix)], prefix)
        self.assertEqual(events[-1], "cleanup")
        return events[len(prefix) : -1]

    def test_public_start_drains_before_display_or_reporting_failure(self):
        self.assertEqual(
            self.exercise("allow", public=True), ["waiting", "drained", "opened"]
        )
        for case in ("invalid", "denied", "quit"):
            with self.subTest(case=case):
                self.assertEqual(
                    self.exercise(case, public=True), ["waiting", "drained"]
                )

    def test_cancel_or_close_discards_pending_public_page(self):
        for case in ("button", "close", "escape"):
            with self.subTest(case=case):
                self.assertEqual(
                    self.exercise(case, public=True),
                    ["waiting", "cancelled", "drained"],
                )

    def test_waiting_for_initial_access_runs_provider_and_page_once(self):
        self.assertEqual(
            self.exercise("allow"), ["waiting", "drained", "factory", "opened"]
        )
        self.assertEqual(self.exercise("invalid"), ["waiting", "drained"])

    def test_cancel_during_provider_skips_factory_and_discards_late_denial(self):
        for case in ("button", "escape", "close"):
            with self.subTest(case=case):
                self.assertEqual(
                    self.exercise(case), ["waiting", "cancelled", "drained"]
                )

    def test_cancel_during_factory_discards_the_late_page_before_cleanup(self):
        self.assertEqual(
            self.exercise("factory"), ["factory", "waiting", "cancelled", "drained"]
        )

    @unittest.skipUnless(os.name == "posix", "requires Unix SIGINT")
    def test_ctrl_c_cancels_and_drains(self):
        for public in (True, False):
            with self.subTest(public=public):
                self.assertEqual(
                    self.exercise("interrupt", public=public),
                    ["waiting", "cancelled", "drained"],
                )
