"""Navigate protected pages using the installed CLI and synthetic Qt events."""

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
from pathlib import Path
from threading import Event

import hug

armed, entered, released = Event(), Event(), Event()
opened = []


def identify(request):
    if request.authorization != "Demo fixture-authorization" or Path("revoked").exists():
        raise PermissionError(request.authorization)
    return "Ada"


def other_provider(request):
    Path("forwarded").touch()
    return "Ada"


def rename_history(title: str, *, _actor):
    with Path("saved").open("a") as log:
        print(_actor, 7, title, file=log)


def rename_gardens(title: str, *, _actor):
    Path("unexpected").touch()


@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    return hug.column(
        hug.heading("Library for " + _actor),
        hug.link("History", book, number=7),
        hug.link("Gardens", book, number=8),
        hug.link("Restricted", book, number=9),
        hug.link("Different provider", other),
        hug.link("Public", "/public"),
    )


@hug.page("/books/{number}", provide={"_actor": identify}, title="Book editor")
def book(number: int, *, _actor):
    opened.append(number)
    if number == 7 and armed.is_set():
        entered.set()
        if not released.wait(3):
            Path("stalled").touch()
            raise TimeoutError
    if number == 9 or (number == 7 and Path("removed").exists()):
        Path("refused").touch()
        raise PermissionError("private-reason")
    assert _actor == "Ada" and type(number) is int
    updated = Path("updated").exists()
    return hug.column(
        hug.heading(f"Revised book {number}" if updated else f"Private book {number}"),
        hug.text("Due <Friday>" if updated else "Due Monday"),
        hug.form({7: rename_history, 8: rename_gardens}[number], key="rename", button="Save"),
        hug.link("Library", home),
    )


@hug.page("/other", provide={"_actor": other_provider})
def other(*, _actor):
    Path("unexpected").touch()
    return hug.heading("Other")


@hug.page("/public")
def public():
    Path("unexpected").touch()
    return hug.heading("Public")
"""


def _schedule(case):
    """Run in the temporary package initializer so the application stays Qt-free."""
    import traceback
    from pathlib import Path
    from time import monotonic

    from PySide6.QtCore import QEvent, QObject, Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton

    app = QApplication.instance() or QApplication([])

    def until(check):
        deadline = monotonic() + 5
        while not check():
            assert monotonic() < deadline, "Expected window state did not arrive"
            QTest.qWait(10)

    class Redisplay(QObject):
        shown = False

        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Show:
                self.shown = True
            return False

    def exercise():
        if not any(
            w.isVisible() and w.inherits("QScrollArea") for w in app.topLevelWidgets()
        ):
            QTimer.singleShot(10, exercise)
            return
        try:
            (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
            status = window.findChild(QLabel, "accessStatus")

            def visible(kind):
                return [w for w in window.findChildren(kind) if w.isVisible()]

            def click(text):
                (button,) = [b for b in visible(QPushButton) if b.text() == text]
                assert button.isEnabled()
                button.setFocus()
                QTest.keyClick(button, Qt.Key.Key_Space)
                return button

            def visit(text, heading="Library for Ada"):
                click(text)
                until(lambda: any(label.text() == heading for label in visible(QLabel)))

            def draft():
                (entry,) = visible(QLineEdit)
                assert window.windowTitle() == "Protected page"
                return entry

            assert not status.isVisible()
            assert window.windowTitle() == "Protected page"
            for label in ("Different provider", "Public"):
                (blocked,) = [
                    b for b in visible(QPushButton) if b.text().startswith(label)
                ]
                assert not blocked.isEnabled()
                blocked.click()
            assert not Path("refused").exists()
            if case == "delayed":
                from library import app as project

                # Block inside the factory on initial entry and cached revisit.
                # Only a responsive Qt event loop can release this barrier.
                for expected in ("", "unsaved"):
                    (other,) = [
                        b for b in visible(QPushButton) if b.text() == "Gardens"
                    ]
                    project.armed.set()
                    project.entered.clear()
                    project.released.clear()
                    timer = QTimer()

                    def unblock(timer=timer, other=other):
                        if project.entered.is_set():
                            timer.stop()
                            other.click()
                            project.released.set()

                    timer.timeout.connect(unblock)
                    timer.start(5)
                    try:
                        visit("History", "Private book 7")
                        assert project.released.is_set()
                        assert draft().text() == expected
                    finally:
                        timer.stop()
                        project.released.set()
                        project.armed.clear()
                    draft().setText("unsaved")
                    visit("Back")
                assert 8 not in project.opened
            elif case == "first":
                click("Restricted")
            else:
                visit("History", "Private book 7")
                QTest.keyClicks(draft(), "local draft")
                if case == "updated":
                    before = {label.text() for label in visible(QLabel)}
                    assert {"Private book 7", "Due Monday"} <= before
                    visit("Library")
                    Path("updated").touch()
                    visit("Back", "Revised book 7")
                    assert draft().text() == "local draft"
                    after = {label.text() for label in visible(QLabel)}
                    assert {"Revised book 7", "Due <Friday>"} <= after
                    assert not {"Private book 7", "Due Monday"} & after
                    assert not status.isVisible()
                elif case == "back":
                    cached = draft()
                    visit("Library")
                    assert not cached.isVisible()
                    observer = Redisplay()
                    cached.installEventFilter(observer)
                    Path("removed").touch()
                    click("Back")
                else:
                    visit("Back")
                    visit("Gardens", "Private book 8")
                    assert not draft().text()
                    QTest.keyClicks(draft(), "second draft")
                    visit("Back")
                    visit("History", "Private book 7")
                    assert draft().text() == "local draft"
                    if case == "drafts":
                        save = click("Save")
                        until(save.isEnabled)
                        visit("Back")
                        visit("Gardens", "Private book 8")
                        assert draft().text() == "second draft"
                    else:
                        Path("revoked").touch()
                        click("Back")

            if case not in ("drafts", "updated", "delayed"):
                until(status.isVisible)
                if case == "back":
                    assert not observer.shown
                assert status.text().startswith("Access required.")
                assert window.windowTitle() == "Access required"
                assert not visible(QLineEdit) and not visible(QPushButton)
                assert not any(
                    "Private book" in label.text() or "Ada" in label.text()
                    for label in visible(QLabel)
                )
                assert "private-reason" not in status.text()
                assert "fixture-authorization" not in status.text()
            assert window.close()
            Path("finished").touch()
        except Exception:  # noqa: BLE001 - propagate Qt callback failures to the test
            traceback.print_exc()
        finally:
            app.exit(0)

    def prompt():
        dialog = app.activeModalWidget()
        try:
            entry = dialog.findChild(QLineEdit, "authorization")
            assert entry.echoMode() == QLineEdit.EchoMode.Password
            QTest.keyClicks(entry, "Demo fixture-authorization")
            QTest.keyClick(entry, Qt.Key.Key_Return)
            QTimer.singleShot(0, exercise)
        except Exception:  # noqa: BLE001 - avoid stranding the modal dialog on failure
            traceback.print_exc()
            if dialog:
                dialog.reject()

    QTimer.singleShot(0, prompt)
    return app


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class DesktopProtectedNavigation(unittest.TestCase):
    def launch(self, case):
        root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="protected library "))
        )
        package = root / "library"
        package.mkdir()
        (package / "__init__.py").write_text(
            inspect.getsource(_schedule) + f"\n_app = _schedule({case!r})\n",
            encoding="utf-8",
        )
        (package / "app.py").write_text(APP, encoding="utf-8")
        env = dict(
            os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen", PATH=""
        )
        env.pop("DISPLAY", None)
        env.pop("WAYLAND_DISPLAY", None)
        child = subprocess.run(
            [HUG, "ui", "--native", "--sign-in", "library/app.py"],
            cwd=root,
            env=env,
            text=True,
            capture_output=True,
            check=False,
            timeout=15,
        )
        output = child.stdout + child.stderr
        for marker in (
            "fixture-authorization",
            "private-reason",
            "Ada",
            "local draft",
            "second draft",
            "Traceback",
        ):
            self.assertNotIn(marker, output)
        self.assertEqual(child.returncode, 0, output)
        self.assertTrue((root / "finished").exists(), output)
        self.assertFalse((root / "forwarded").exists())
        self.assertFalse((root / "unexpected").exists())
        return root

    def test_slow_new_and_cached_page_checks_keep_qt_responsive_without_racing(self):
        root = self.launch("delayed")
        self.assertFalse((root / "stalled").exists())
        self.assertFalse((root / "saved").exists())

    def test_same_provider_drafts_and_single_write(self):
        root = self.launch("drafts")
        self.assertEqual((root / "saved").read_text(), "Ada 7 local draft\n")
        self.assertFalse((root / "refused").exists())

    def test_cached_page_reads_current_heading_and_text_while_preserving_input(self):
        root = self.launch("updated")
        self.assertFalse((root / "saved").exists())
        self.assertFalse((root / "refused").exists())

    def test_first_denial_and_cached_page_revocation_expire_the_window(self):
        for case in ("first", "back", "revoked"):
            with self.subTest(case=case):
                root = self.launch(case)
                self.assertEqual((root / "refused").exists(), case != "revoked")
                self.assertFalse((root / "saved").exists())
