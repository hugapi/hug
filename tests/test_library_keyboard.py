"""Navigate a live catalog with keys delivered only to the currently focused widget."""

import importlib.util
import math
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from test_library_shutdown import BLOCKED, check_released
from test_runtime import HUG

SOURCE = '''
from pathlib import Path
import time
base = Path(__file__).parent

def estimate(weight):
    """Calculate the shipping quote."""
    (base / "called").touch()
    return weight * 1.25

if not (base / "retry").exists():
    (base / "imported").touch()
    raise ImportError("private failure")
(base / "opening").touch()
time.sleep(20)
'''


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "Requires hug[native]")
class LibraryKeyboard(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen"
            )
        )
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        from hug._desktop_window import Window

        self.app = QApplication.instance() or QApplication([])
        self.timer = QTest
        self.key = Qt.Key
        self.window = Window()
        self.window.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.window.setWidgetResizable(True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.close)

    def browse(self, target, root, kind):
        from hug._library_desktop import Browser

        browser = Browser(HUG, root, target, kind)
        self.addCleanup(browser.end_session)
        self.window.setWidget(browser)
        self.window.show()
        self.wait(lambda: browser.mode is None)
        self.assertIs(self.app.focusWidget(), browser.items)
        return browser

    def wait(self, check):
        deadline = time.monotonic() + 6
        while not check() and time.monotonic() < deadline:
            self.timer.qWait(10)
        self.assertTrue(check())

    def press(self, key, destination=None):
        current = self.app.focusWidget()
        self.assertIsNotNone(current)
        self.timer.keyClick(current, key)
        if destination is not None:
            self.assertIs(self.app.focusWidget(), destination)

    def description(self):
        from PySide6.QtGui import QAccessible

        widget = QAccessible.queryAccessibleInterface(self.app.focusWidget())
        return widget.text(QAccessible.Text.Description)

    def replace(self, value):
        from PySide6.QtGui import QKeySequence

        self.timer.keySequence(
            self.app.focusWidget(), QKeySequence(QKeySequence.StandardKey.SelectAll)
        )
        self.timer.keyClicks(self.app.focusWidget(), value)

    def test_return_and_keypad_enter_review_an_entry_without_importing(self):
        from PySide6.QtCore import Qt

        source = self.root / "tools.py"
        source.write_text(SOURCE.replace("estimate(weight)", "estimate(weight: int)"))
        browser = self.browse("tools.estimate", self.root, "project")
        activated = []
        browser.items.itemActivated.connect(lambda row: activated.append(row.text()))
        self.press(self.key.Key_Return, browser.trust)
        self.assertEqual(len(activated), 1)
        self.press(self.key.Key_Backtab, browser.review)
        self.press(self.key.Key_Backtab, browser.items)
        self.timer.keyClick(
            self.app.focusWidget(),
            self.key.Key_Enter,
            Qt.KeyboardModifier.KeypadModifier,
        )
        self.assertIs(self.app.focusWidget(), browser.trust)
        self.assertEqual(len(activated), 2)
        self.assertFalse(browser.trust.isChecked())
        self.assertFalse(browser.open_form.isEnabled())
        self.assertFalse((self.root / "imported").exists())

    def test_correct_missing_target_then_review_changed_source(self):
        key = self.key
        source = self.root / "tools.py"
        source.write_text(SOURCE.replace("estimate(weight)", "estimate(weight: int)"))
        browser = self.browse("tools.estimate", self.root, "project")
        for destination in (browser.search, browser.browse, browser.address):
            self.press(key.Key_Backtab, destination)
        self.replace("tools.missing")
        self.press(key.Key_Return)
        self.wait(lambda: browser.mode is None)
        self.assertIs(self.app.focusWidget(), browser.address)
        self.assertIn("Cannot read", self.description())
        self.replace("tools.estimate")
        self.press(key.Key_Return)
        self.wait(lambda: browser.mode is None)
        self.assertIs(self.app.focusWidget(), browser.items)
        self.press(key.Key_Tab, browser.review)
        self.press(key.Key_Tab, browser.trust)
        self.press(key.Key_Space)
        self.press(key.Key_Tab, browser.open_form)
        source.write_text(SOURCE)
        self.press(key.Key_Space)
        self.wait(lambda: browser.mode is None)
        self.assertIs(self.app.focusWidget(), browser.items)
        self.assertIn("Library changed", self.description())
        self.assertFalse(browser.trust.isChecked())
        self.assertFalse((self.root / "imported").exists())

    def test_review_authorize_correct_and_cancel(self):
        (self.root / "tools.py").write_text(SOURCE)
        browser = self.browse("tools.estimate", self.root, "project")
        key = self.key
        choice = browser.inputs["weight"]
        self.press(key.Key_Tab, browser.review)
        self.assertIn("tools.estimate(weight)", browser.review.toPlainText())
        self.assertIn("Calculate the shipping quote", browser.review.toPlainText())
        self.press(key.Key_Tab, choice)
        self.press(key.Key_Down)
        self.press(key.Key_Down)
        self.assertEqual(choice.currentText(), "int")
        self.assertIn("Type for weight", self.description())
        self.assertIn("str passes one text value", self.description())
        self.press(key.Key_Tab, browser.trust)
        self.assertIn("tools.estimate", self.description())
        self.assertIn("top-level code", self.description())
        self.press(key.Key_Space)
        self.assertFalse((self.root / "imported").exists())
        self.press(key.Key_Tab, browser.open_form)
        self.press(key.Key_Space)
        self.wait(lambda: browser.mode is None)
        self.assertTrue((self.root / "imported").exists())
        self.assertIs(self.app.focusWidget(), choice)
        self.assertIn("Cannot open", self.description())
        self.assertNotIn("private failure", self.description())
        self.assertFalse(browser.trust.isChecked())

        (self.root / "retry").touch()
        self.press(key.Key_Tab, browser.trust)
        self.press(key.Key_Space)
        self.press(key.Key_Backtab, choice)
        self.press(key.Key_Down)
        self.assertEqual(choice.currentText(), "float")
        self.assertNotIn("Cannot open", self.description())
        self.assertFalse(browser.trust.isChecked())
        self.assertFalse(browser.open_form.isEnabled())
        self.press(key.Key_Tab, browser.trust)
        self.press(key.Key_Space)
        self.press(key.Key_Tab, browser.open_form)
        self.press(key.Key_Space)
        self.wait((self.root / "opening").exists)
        self.assertIn("weight=float", browser.child.arguments())
        self.assertIs(self.app.focusWidget(), browser.cancel)
        self.press(key.Key_Escape)
        self.wait(lambda: browser.mode is None)
        self.assertIs(self.app.focusWidget(), browser.trust)
        self.assertIn("cancelled", self.description())
        self.assertFalse(browser.trust.isChecked())
        self.assertFalse((self.root / "called").exists())

    @unittest.skipUnless(getattr(math, "__file__", None), "No math extension")
    def test_correct_unverified_pair_before_trust(self):
        browser = self.browse("math.sqrt", Path(math.__file__).parent, "stdlib")
        self.press(self.key.Key_Tab, browser.review)
        self.assertIn("unverified", browser.review.toPlainText())
        self.press(self.key.Key_Tab, browser.inspect_trust)
        self.press(self.key.Key_Tab, browser.inputs[None])
        self.timer.keyClicks(self.app.focusWidget(), "x=float,x=int")
        self.assertFalse(browser.trust.isEnabled())
        self.assertIn("each public name once", browser.status.text())
        self.assertIn("x=float", self.description())
        self.replace("x=float")
        self.press(self.key.Key_Tab, browser.trust)
        self.assertFalse(browser.trust.isChecked())
        self.assertIn("math.sqrt", self.description())

    def inspect(self, browser):
        key = self.key
        self.press(key.Key_Tab, browser.review)
        self.press(key.Key_Tab, browser.inspect_trust)
        self.assertIn("top-level code", self.description())
        self.assertFalse(browser.inspect_button.isEnabled())
        self.press(key.Key_Space)
        self.press(key.Key_Tab, browser.inspect_button)
        self.assertNotIn("--inspect", browser.child.arguments())
        self.press(key.Key_Space)
        self.wait(lambda: browser.mode is None)
        args = browser.child.arguments()
        self.assertIn("--inspect", args)
        self.assertIn("--trust-library", args)
        self.assertEqual(
            args[args.index("--library-review") + 1],
            browser.catalog["callables"][0]["review"],
        )
        self.assertFalse(browser.inspect_trust.isChecked())
        self.assertFalse(browser.trust.isChecked())
        self.assertFalse(browser.open_form.isEnabled())

    @unittest.skipUnless(getattr(math, "__file__", None), "No math extension")
    def test_inspection_discloses_parameter_and_requires_second_approval(self):
        browser = self.browse("math.sqrt", Path(math.__file__).parent, "stdlib")
        self.inspect(browser)
        self.assertIs(self.app.focusWidget(), browser.review)
        self.assertIn(
            "x · choose type · positional only · required", browser.review.toPlainText()
        )
        self.assertFalse(browser.inspect_trust.isVisible())
        self.assertFalse(browser.trust.isEnabled())
        key = self.key
        self.press(key.Key_Tab, browser.inputs["x"])
        self.assertIn("typed Python wrapper", self.description())
        for _ in range(3):
            self.press(key.Key_Down)
        self.assertEqual(browser.types(), {"x": "float"})
        self.press(key.Key_Tab, browser.trust)
        self.assertFalse(browser.trust.isChecked())
        self.assertFalse(browser.open_form.isEnabled())
        self.press(key.Key_Space)
        self.press(key.Key_Tab, browser.open_form)
        self.assertIn("--inspect", browser.child.arguments())

    @unittest.skipUnless(getattr(math, "__file__", None), "No math extension")
    def test_inspection_failure_keeps_manual_entry(self):
        browser = self.browse("math.nonexistent", Path(math.__file__).parent, "stdlib")
        self.inspect(browser)
        self.assertIs(self.app.focusWidget(), browser.inspect_trust)
        self.assertIn("Cannot inspect", self.description())
        self.press(self.key.Key_Tab, browser.inputs[None])

    @unittest.skipUnless(getattr(math, "__file__", None), "No math extension")
    def test_escape_stops_inspection_and_imported_helper(self):
        package = self.root / "estimates"
        package.mkdir()
        shutil.copy(math.__file__, package)
        (package / "__init__.py").write_text(
            "import os\nos.chdir(os.path.dirname(__file__))\n" + BLOCKED
        )
        browser = self.browse("estimates.math.sqrt", self.root, "project")
        key = self.key
        self.press(key.Key_Tab, browser.review)
        self.press(key.Key_Tab, browser.inspect_trust)
        self.press(key.Key_Space)
        self.press(key.Key_Tab, browser.inspect_button)
        self.press(key.Key_Space)
        blocked = package / "blocked"
        self.wait(blocked.exists)
        _, worker, helper = map(int, blocked.read_text().split())
        self.assertIs(self.app.focusWidget(), browser.cancel)
        self.assertEqual(browser.cancel.text(), "Cancel inspection")
        self.press(key.Key_Escape)
        self.wait(lambda: browser.mode is None)
        check_released(worker, helper)
        self.assertIs(self.app.focusWidget(), browser.inspect_trust)
        self.assertIn("Inspection cancelled", self.description())
        self.assertFalse(browser.inspect_trust.isChecked())
        self.assertFalse(browser.trust.isChecked())
        self.assertFalse(browser.open_form.isEnabled())

    @unittest.skipUnless(getattr(math, "__file__", None), "No math extension")
    def test_inspected_parameters_cannot_reopen_changed_package(self):
        package = self.root / "estimates"
        package.mkdir()
        shutil.copy(math.__file__, package)
        source = package / "__init__.py"
        source.write_text(
            'from pathlib import Path\nPath(__file__).with_name("seen").touch()\n'
        )
        browser = self.browse("estimates.math.sqrt", self.root, "project")
        self.assertFalse((package / "seen").exists())
        self.inspect(browser)
        self.assertTrue((package / "seen").exists())
        key = self.key
        self.press(key.Key_Tab, browser.inputs["x"])
        self.press(key.Key_Down)
        self.press(key.Key_Tab, browser.trust)
        self.press(key.Key_Space)
        self.press(key.Key_Tab, browser.open_form)
        source.write_text(source.read_text().replace("seen", "changed"))
        self.press(key.Key_Space)
        self.wait(lambda: browser.mode is None)
        self.assertIn("Library changed", self.description())
        self.assertFalse((package / "changed").exists())
        self.assertFalse(browser.trust.isChecked())
        self.assertEqual(list(browser.inputs), [None])
