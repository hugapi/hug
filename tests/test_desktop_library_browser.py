"""Installed native library browsing, without importing until a reviewed launch."""

import importlib.util
import math
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from test_library_shutdown import BLOCKED, check_released
from test_runtime import HUG


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "Requires hug[native]")
class LibraryDesktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        from hug._desktop_window import Window
        from hug._library_desktop import Browser

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QApplication.instance() or QApplication([])
        cls.timer = QTest
        cls.key = Qt.Key
        cls.window_cls = Window
        cls.browser_cls = Browser

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="library test "))
        ).resolve()
        self.enterContext(
            patch.dict(
                os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen"
            )
        )
        self.source = self.root / "quotes.py"
        self.marker = self.root / "imported"
        self.script = '''
from pathlib import Path
base = Path(__file__).parent
(base / "imported").touch()

def estimate(weight):
    """Estimate shipping.

    :type weight: float
    """
    (base / "called").touch()
    return weight * 1.25
'''
        self.source.write_text(self.script, encoding="utf-8")

    def wait(self, condition):
        end = time.monotonic() + 10
        while not condition() and time.monotonic() < end:
            self.timer.qWait(10)
        self.assertTrue(condition(), self.browser.status.text())

    def browse(self, target="quotes.estimate", root=None):
        self.window = self.window_cls()
        self.browser = self.browser_cls(
            HUG, root or self.root, target, "stdlib" if root else "project"
        )
        self.window.setWidgetResizable(True)
        self.window.setWidget(self.browser)
        self.window.show()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.close)
        self.addCleanup(self.browser.end_session)
        self.wait(lambda: self.browser.mode is None)
        # The shared QApplication may still have a previous window active
        # when the catalog finishes. Establish keyboard focus before Tab.
        self.window.activateWindow()
        self.wait(self.window.isActiveWindow)
        self.assertEqual(self.browser.function, target, self.browser.status.text())
        return self.browser

    def authorize(self, browser):
        self.assertFalse(browser.trust.isEnabled())
        self.assertFalse(browser.open_form.isEnabled())
        field = browser.inputs["weight"]
        field.setFocus()
        field.setCurrentText("float")
        self.assertTrue(browser.trust.isEnabled())
        self.assertFalse(browser.trust.isChecked())
        self.assertTrue(field.hasFocus())
        self.timer.keyClick(field, self.key.Key_Tab)
        self.assertTrue(browser.trust.hasFocus())
        self.timer.keyClick(browser.trust, self.key.Key_Space)
        self.assertTrue(browser.open_form.isEnabled())
        self.assertFalse(self.marker.exists())

    def test_browsing_and_changed_selection_never_import(self):
        browser = self.browse()
        self.assertIn("Estimate shipping", browser.review.toPlainText())
        self.assertIn("suggestion for weight: float", browser.review.toPlainText())
        self.authorize(browser)
        browser.inputs["weight"].setCurrentText("int")
        self.assertFalse(browser.trust.isChecked())
        browser.trust.click()
        browser.search.setText("missing")
        self.assertFalse(browser.open_form.isEnabled())
        self.assertFalse(browser.trust.isChecked())
        browser.up.click()
        self.wait(lambda: browser.mode is None)
        self.assertEqual(browser.address.text(), "quotes")
        browser.up.click()
        self.wait(lambda: browser.mode is None)
        self.assertEqual(browser.address.text(), "")
        self.assertGreater(browser.items.count(), 0)
        self.assertFalse(self.marker.exists())

    def test_changed_source_needs_a_fresh_review(self):
        browser = self.browse()
        self.authorize(browser)
        self.source.write_text(self.script + "\n# changed after selection\n")
        browser.open_form.click()
        self.wait(lambda: browser.mode is None)
        self.assertIn("Library changed", browser.status.text())
        self.assertFalse(browser.trust.isChecked())
        self.assertFalse(browser.open_form.isEnabled())
        self.assertFalse(self.marker.exists())

    def test_failed_import_does_not_report_exception_text(self):
        self.source.write_text(self.script + '\nraise RuntimeError("PRIVATE")\n')
        browser = self.browse()
        self.authorize(browser)
        browser.open_form.click()
        self.wait(lambda: browser.mode is None)
        self.assertIn("Cannot open", browser.status.text())
        self.assertNotIn("PRIVATE", browser.status.text())
        self.assertFalse(browser.trust.isChecked())
        self.assertTrue(self.marker.exists())

    def test_cancel_timeout_and_close_while_importing(self):
        # A print from module initialization must not activate the form.
        self.source.write_text(
            self.script
            + """
import os
os.chdir(base)
print("R", flush=True)
assert os.read(0, 1) == b""
"""
            + BLOCKED
        )
        browser = self.browse()
        self.authorize(browser)
        for action in ("cancel", "timeout", "close"):
            with self.subTest(action=action):
                blocked = self.root / "blocked"
                blocked.unlink(missing_ok=True)
                if action != "cancel":
                    self.timer.keyClick(browser.trust, self.key.Key_Space)
                browser.open_form.click()
                self.wait(blocked.exists)
                _, worker, helper = map(int, blocked.read_text().split())
                self.assertEqual(browser.mode, "opening")
                self.assertTrue(browser.timeout.isActive())
                self.assertFalse(browser.property("hugPending"))
                self.assertTrue(browser.cancel.hasFocus())
                if action == "cancel":
                    self.timer.keyClick(browser.cancel, self.key.Key_Escape)
                elif action == "timeout":
                    browser.timeout.start(1)
                else:
                    self.assertTrue(self.window.close())
                    browser.end_session()
                self.wait(lambda: browser.mode is None)
                check_released(worker, helper)
                self.assertFalse((self.root / "called").exists())
                if action != "close":
                    self.assertFalse(browser.cancel.isVisible())
                    self.assertTrue(browser.trust.hasFocus())
                    self.assertFalse(browser.trust.isChecked())
                    self.assertFalse(browser.open_form.isEnabled())
                    self.assertIn(
                        "cancelled" if action == "cancel" else "timed out",
                        browser.status.text(),
                    )

    def test_keeps_form_alive_until_user_closes_it(self):
        self.source.write_text(
            self.script
            + """
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

def observe():
    app = QApplication.instance()
    if app and any(window.isVisible() for window in app.topLevelWidgets()):
        (base / "ready").touch()
        if (base / "close").exists():
            app.quit()
            return
    QTimer.singleShot(20, observe)

QTimer.singleShot(0, observe)
QTimer.singleShot(6000, QApplication.quit)
"""
        )
        browser = self.browse()
        self.authorize(browser)
        self.addCleanup((self.root / "close").touch)
        review = next(
            item["review"]
            for item in browser.catalog["callables"]
            if item["name"] == "estimate"
        )
        self.timer.keyClick(browser.open_form, self.key.Key_Space)
        self.wait((self.root / "ready").exists)
        args = browser.child.arguments()
        self.assertEqual(args[args.index("--library-review") + 1], review)
        self.assertEqual(args[args.index("--library-root") + 1], str(self.root))
        self.assertIn("--trust-library", args)
        self.assertTrue(browser.property("hugPending"))
        self.assertFalse(browser.timeout.isActive())
        self.assertFalse(browser.cancel.isVisible())
        browser.cancel_open()
        browser.expired()
        self.assertEqual(browser.mode, "form")
        self.assertFalse(self.window.close())
        self.assertTrue(self.window.isVisible())
        (self.root / "close").touch()
        self.wait(lambda: browser.mode is None)
        self.assertEqual(browser.status.text(), "Form closed.")
        self.assertFalse((self.root / "called").exists())
        self.assertTrue(self.window.close())

    @unittest.skipUnless(getattr(math, "__file__", None), "No math extension")
    def test_unverified_extension_needs_explicit_parameter_and_type(self):
        browser = self.browse("math.sqrt", Path(math.__file__).parent)
        self.assertIn("unverified", browser.review.toPlainText())
        editor = browser.inputs[None]
        for malformed in (
            "x",
            "x=object",
            "x=float,x=int",
            "_private=str",
            "x=float --help",
        ):
            editor.setText(malformed)
            self.assertFalse(browser.trust.isEnabled())
        editor.setText("x=float")
        self.assertTrue(browser.trust.isEnabled())
        self.assertFalse(browser.open_form.isEnabled())
