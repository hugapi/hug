"""Exercise the shipping site and adversarial page transitions in an offscreen window."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._async import AsyncBridge
from hug._registry import bindings, prepare_site
from test_runtime import HUG

SHIPPING = Path(__file__).resolve().parents[1] / "examples/shipping"


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class DesktopNavigation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtCore import Qt, QThreadPool
        from PySide6.QtTest import QTest

        from hug import _desktop_navigation
        from hug._desktop_window import Window

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.qt = QtWidgets
        cls.Window = Window
        cls.key = Qt.Key
        cls.keys = QTest
        cls.pool = QThreadPool.globalInstance()
        cls.navigation = _desktop_navigation

    def show(self, source):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "app.py"
        path.write_text(source)
        spec = importlib.util.spec_from_file_location("local_navigation", path)
        app = importlib.util.module_from_spec(spec)
        self.enterContext(patch.dict(sys.modules, {spec.name: app}))
        spec.loader.exec_module(app)
        prepare_site(app)
        body = self.navigation.build_site(
            bindings(app),
            getattr(app, "__hug_site__", None),
            self.enterContext(AsyncBridge()),
        )
        self.window = self.Window()
        self.window.setWidget(body)
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.close)
        self.addCleanup(self.pool.waitForDone, 5000)
        self.window.show()
        self.app.processEvents()
        self.body = body
        return app

    def button(self, name):
        return self.body.findChild(self.qt.QPushButton, name)

    def click(self, name):
        widget = self.button(name)
        self.assertTrue(widget.isVisible() and widget.isEnabled())
        widget.setFocus()
        self.keys.keyClick(widget, self.key.Key_Space)
        self.until(self.body.isEnabled)

    def until(self, check):
        end = time.monotonic() + 5
        while not check():
            if time.monotonic() >= end:
                self.fail("Expected a change in the visible page")
            self.keys.qWait(10)

    def test_shipping_site_preserves_the_draft_and_returns_to_a_working_form(self):
        self.enterContext(patch.object(sys, "path", [str(SHIPPING), *sys.path]))
        with patch.dict(sys.modules):
            sys.modules.pop("file", None)
            self.show((SHIPPING / "app.py").read_text())
            weight = self.body.findChild(self.qt.QLineEdit, "weight")
            self.keys.keyClicks(weight, "10")
            self.assertFalse(self.button("back").isVisible())
            self.assertEqual(self.button("link./packing").text(), "Packing guide")
            self.click("link./packing")
            self.assertEqual(self.body.windowTitle(), "Packing guide")
            self.assertEqual(
                self.button("link./packing").accessibleDescription(), "Current page"
            )
            self.assertEqual(self.button("link./").accessibleDescription(), "")
            self.assertFalse(weight.isVisible())
            self.assertTrue(
                any(
                    item.isVisible() and "sturdy box" in item.text()
                    for item in self.body.findChildren(self.qt.QLabel)
                )
            )
            self.click("link./")
            self.assertEqual(self.body.windowTitle(), "Shipping calculator")
            self.assertTrue(weight.isVisible())
            self.assertEqual(weight.text(), "10")
            self.click("submit")
            result = self.body.findChild(self.qt.QPlainTextEdit, "result")
            self.until(lambda: result.toPlainText() == "12.5")
            self.assertEqual(
                self.body.findChild(self.qt.QLabel, "status").text(), "Done."
            )

    def test_installed_launcher_uses_validated_site_from_before_startup(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "app.py").write_text("""
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QPushButton
import hug

hug.site(navigation=[("Guide", "/guide")])

@hug.page("/")
def home():
    return hug.heading("Validated")

@hug.page("/guide")
def guide():
    return hug.heading("Guide")

@hug.lifespan
def startup():
    app = QApplication.instance() or QApplication([])
    # Replace both the registrations and the site after validation.
    globals()["__hug_bindings__"] = []
    globals().pop("__hug_site__")
    hug.site(navigation=[("Late", "/")])

    @hug.page("/")
    def late():
        return hug.heading("Late")

    def inspect():
        if not any(w.isVisible() and w.inherits("QScrollArea") for w in app.topLevelWidgets()):
            QTimer.singleShot(10, inspect)
            return
        (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
        Path("title").write_text(window.windowTitle())

        def changed(title):
            Path("destination").write_text(title)
            app.exit(0)

        window.windowTitleChanged.connect(changed)
        window.findChild(QPushButton, "link./guide").click()

    QTimer.singleShot(5000, lambda: app.exit(1))
    QTimer.singleShot(0, inspect)
    yield
    Path("closed").touch()
""")
        env = dict(os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen")
        result = subprocess.run(
            [HUG, "ui", "app.py"],
            env=env,
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((root / "closed").exists())
        self.assertEqual((root / "title").read_text(), "Validated")
        self.assertEqual((root / "destination").read_text(), "Guide")

    def test_only_registered_fixed_public_destinations_can_open(self):
        app = self.show("""
import hug
calls = []

def identify(request):
    calls.append("provider")

@hug.page("/private", provide={"_actor": identify})
def inbox(*, _actor):
    calls.append("private")

@hug.page("/book/{book_id}")
def book(book_id: int):
    calls.append("dynamic")

@hug.page("/help", title="Support")
def help_page():
    calls.append("help")
    return hug.heading("Questions")

@hug.page("/broken")
def broken():
    raise RuntimeError("application-canary")

@hug.page("//outside")
def invalid():
    calls.append("invalid")

@hug.get("/api")
def api():
    calls.append("api")

@hug.page("/")
def home():
    return hug.column(hug.link("Help & FAQ", "/help"),
                      hug.link("Private", "/private"),
                      hug.link("Book", "/book/5"),
                      hug.link("API", "/api"),
                      hug.link("External", "https://example.org"),
                      hug.link("Invalid", "//outside"),
                      hug.link("Broken", "/broken"))
""")
        unavailable = self.body.findChildren(self.qt.QPushButton, "link.unavailable")
        self.assertEqual(len(unavailable), 5)
        for button in unavailable:
            self.assertFalse(button.isEnabled())
            self.assertIn("unavailable", button.accessibleName())
            button.click()
        self.assertEqual(app.calls, [])
        self.click("link./broken")
        message = self.body.findChild(self.qt.QLabel, "navigationStatus").text()
        self.assertIn("Could not open this page", message)
        self.assertNotIn("application-canary", message)
        self.assertEqual(self.button("link./help").accessibleName(), "Help & FAQ")
        for _ in range(2):
            self.click("link./help")
            self.assertEqual(self.body.windowTitle(), "Support")
            self.click("back")
            self.assertTrue(self.button("link./help").isVisible())
        self.assertEqual(app.calls, ["help"])

    def open_delayed_page(self, *, fail=False):
        app = self.show("""
import hug
from threading import Event

entered, release = Event(), Event()
calls = []

def save(name: str):
    calls.append("write")

@hug.page("/")
def home():
    return hug.column(hug.form(save), hug.link("Next", "/next"),
                      hug.link("Other", "/other"))

@hug.page("/next")
def next_page():
    entered.set()
    if not release.wait(5):
        raise TimeoutError("Qt did not release the page factory")
    if fail:
        raise RuntimeError("failed-page-canary")
    calls.append("opened")
    return hug.heading("Next")

@hug.page("/other")
def other():
    calls.append("other")
    return hug.heading("Other")
""")
        self.addCleanup(app.release.set)
        draft = self.body.findChild(self.qt.QLineEdit, "name")
        draft.setText("Draft")
        app.fail = fail
        self.button("link./next").click()
        self.assertTrue(app.entered.wait(2))
        self.assertFalse(self.body.isEnabled())
        return app, draft

    def test_public_page_load_yields_to_qt_and_blocks_competing_actions(self):
        from PySide6.QtCore import QTimer

        app, draft = self.open_delayed_page()
        observations = []

        def pending():
            observations.append(self.body.isEnabled())
            self.button("link./other").click()
            self.button("submit").click()
            app.release.set()

        QTimer.singleShot(0, pending)
        self.until(self.body.isEnabled)
        self.assertEqual(observations, [False])
        self.assertEqual(self.body.windowTitle(), "Next")
        self.click("back")
        self.assertTrue(draft.isVisible())
        self.assertEqual(draft.text(), "Draft")
        self.click("link./next")
        self.assertEqual(app.calls, ["opened"])

    def test_failed_public_factory_preserves_draft_and_allows_retry(self):
        app, draft = self.open_delayed_page(fail=True)
        app.release.set()
        self.until(self.body.isEnabled)
        message = self.body.findChild(self.qt.QLabel, "navigationStatus")
        self.assertIn("Could not open this page", message.text())
        self.assertNotIn("failed-page-canary", message.text())
        self.assertTrue(draft.isVisible())
        self.assertEqual(draft.text(), "Draft")
        self.assertFalse(self.button("back").isVisible())
        app.fail = False
        self.click("link./next")
        self.assertFalse(message.isVisible())
        self.assertEqual(self.body.windowTitle(), "Next")

    def test_closed_window_discards_pending_page(self):
        app, _ = self.open_delayed_page()
        self.assertTrue(self.window.close())
        app.release.set()
        self.assertTrue(self.pool.waitForDone(5000))
        self.app.processEvents()
        self.assertEqual(app.calls, ["opened"])
        self.assertFalse(self.window.isVisible())
        stack = self.body.findChild(self.qt.QStackedWidget)
        self.assertEqual(stack.count(), 1)

    def test_pending_write_prevents_navigation_and_window_close(self):
        app = self.show("""
import hug
from threading import Event

release = Event()
saved = []

def save(name: str):
    if release.wait(5):
        saved.append(name)

@hug.page("/")
def home():
    return hug.column(hug.form(save), hug.link("Next", "/next"))

@hug.page("/next")
def next_page():
    return hug.heading("Next")
""")
        self.addCleanup(app.release.set)
        self.body.findChild(self.qt.QLineEdit, "name").setText("Example")
        self.click("submit")
        self.click("link./next")
        message = self.body.findChild(self.qt.QLabel, "navigationStatus")
        self.assertIn("Wait for the result", message.text())
        self.assertTrue(self.button("submit").isVisible())
        self.assertFalse(self.window.close())
        app.release.set()
        self.until(self.button("submit").isEnabled)
        self.assertEqual(app.saved, ["Example"])
        self.click("link./next")
        self.assertFalse(message.isVisible())
        self.assertEqual(self.body.windowTitle(), "Next")

    def test_hidden_table_stops_polling_and_discards_in_flight_data(self):
        app = self.show("""
import hug
from threading import Event

release = Event()
reads = []

def report():
    reads.append(len(reads) + 1)
    if len(reads) > 1:
        release.wait(5)
    return [{"count": len(reads)}]

@hug.page("/")
def home():
    return hug.column(hug.table(report, columns=["count"], refresh_every=30),
                      hug.link("Next", "/next"))

@hug.page("/next")
def next_page():
    return hug.heading("Next")
""")
        self.addCleanup(app.release.set)
        table = self.body.findChild(self.qt.QTableWidget, "report")
        group = table.parentWidget()
        self.until(lambda: table.rowCount() == 1)
        self.assertTrue(group.timer.isActive())
        self.click("report.refresh")
        self.until(lambda: len(app.reads) == 2)
        self.click("report.refresh")  # queued behind the current read
        self.click("link./next")
        self.assertFalse(group.timer.isActive())
        self.assertEqual(table.rowCount(), 0)
        app.release.set()
        self.until(lambda: not group.loading)
        self.assertFalse(group.timer.isActive())
        group.timer.timeout.emit()
        self.assertFalse(group.loading)
        self.assertEqual(app.reads, [1, 2])
        app.release.clear()
        self.click("back")
        self.until(lambda: len(app.reads) == 3)
        self.assertEqual(table.rowCount(), 0)
        app.release.set()
        self.until(lambda: table.rowCount() == 1)
        self.assertEqual(table.item(0, 0).text(), "3")
        self.assertTrue(group.timer.isActive())
