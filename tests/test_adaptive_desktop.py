"""Exercise independent native forms in one offscreen window."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from hug import _worker
from test_runtime import HUG

APP = '''def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    return weight * (4.50 if international else 1.25)


def sum(number1: int, number2: int) -> int:
    """Adds 2 numbers together"""
    return number1 + number2


from PySide6.QtCore import QTimer
from PySide6.QtGui import QAccessible
from PySide6.QtWidgets import QApplication, QLabel, QListWidget, QPushButton, QWidget


def _inspect_window():
    app = QApplication.instance()
    try:
        (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
        for name in ("calculate_shipping", "sum"):
            form = window.findChild(QWidget, name)
            button = form.findChild(QPushButton, "submit")
            print(name, form.windowTitle(), button.text(), form.isVisible())
        sidebar = window.findChild(QListWidget)
        print("sidebar", bool(sidebar))
        if sidebar:
            print("tools", [sidebar.item(i).text() for i in range(sidebar.count())])
        else:
            window.resize(1100, 680)
            app.processEvents()
            first = window.findChild(QWidget, "calculate_shipping")
            second = window.findChild(QWidget, "sum")
            print("across", first.x() < second.x(), "below", first.y() < second.y())
            for label in first.findChildren(QLabel):
                if label.text() == calculate_shipping.__doc__:
                    interface = QAccessible.queryAccessibleInterface(label)
                    print("summary", label.isVisible(), interface.text(QAccessible.Text.Name))
    finally:
        app.quit()


QTimer.singleShot(0, _inspect_window)
'''


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class AdaptiveDesktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from hug import _adaptive_desktop, _desktop

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.qt, cls.key, cls.test = QtWidgets, Qt.Key, QTest
        cls.adaptive, cls.desktop = _adaptive_desktop, _desktop

    def show(self, layout, *, second=None, grouped=False, groups=None):
        from hug._desktop_window import Window

        self.calls = []

        def calculate_shipping(weight: float, international: bool = False):
            """Calculate the cost of shipping a package."""
            self.calls.append("shipping")
            return weight * (4.50 if international else 1.25)

        def sum(number1: int, number2: int) -> int:
            """Adds 2 numbers together.

            Implementation details.
            >>> sum(3128, 1)
            3129
            """
            self.calls.append("sum")
            return number1 + number2

        def double(value: int):
            self.calls.append("double")
            return value * 2

        functions = [
            (calculate_shipping, {"button": "Get quote"}),
            (
                second or sum,
                {
                    "title": "Sum",
                    "button": "Add",
                    "fields": {"number1": {"label": "First addend"}},
                },
            ),
        ]
        if grouped:
            functions.append((double, {}))
            groups = {
                "calculate_shipping": "Rates",
                "sum": "Rates",
                "double": "Other tools",
            }
        forms = []
        for function, settings in functions:
            plan = _worker._handler(
                function,
                _worker.resolved_signature(function),
                "ui",
                None,
                lambda value: value,
            )
            forms.append((plan, json.dumps(settings)))

        self.window = Window()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.close)

        def show(build):
            # Use real sizing and scrolling. Drive Qt one event at a time.
            app = SimpleNamespace(exec=lambda: 0)
            return self.desktop._run_window(app, self.window, build)

        with patch.object(self.desktop, "_show", show):
            self.assertEqual(self.adaptive.launch(forms, layout, groups=groups), 0)
        self.test.qWait(20)
        body = self.window.widget()
        self.shipping = body.findChild(self.qt.QWidget, "calculate_shipping")
        self.sum = body.findChild(self.qt.QWidget, (second or sum).__name__)
        self.weight = self.shipping.findChild(self.qt.QLineEdit, "weight")
        self.first = self.sum.findChild(self.qt.QLineEdit, "number1")
        self.second = self.sum.findChild(self.qt.QLineEdit, "number2")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.sum.windowTitle(), "Sum")

    def resize(self, width):
        self.window.resize(width, 680)
        self.test.qWait(20)

    def submit(self, form):
        button = form.findChild(self.qt.QPushButton, "submit")
        button.setFocus()
        self.test.keyClick(button, self.key.Key_Space)
        end = time.monotonic() + 5
        while not button.isEnabled() and time.monotonic() < end:
            self.test.qWait(5)
        self.assertTrue(button.isEnabled())
        return form.findChild(self.qt.QPlainTextEdit, "result")

    def test_grid_keyboard_submission_and_reflow(self):
        self.show("grid")
        for form in (self.shipping, self.sum):
            button = form.findChild(self.qt.QPushButton, "submit")
            self.assertFalse(button.visibleRegion().isEmpty())
        self.resize(1000)
        self.assertLess(self.shipping.x(), self.sum.x())
        self.weight.setText("10")
        self.first.setText("12")
        self.second.setText("8")
        quote = self.submit(self.shipping)
        self.assertEqual(quote.toPlainText(), "12.5")
        self.assertEqual(self.calls, ["shipping"])
        self.first.setFocus()
        self.first.selectAll()
        self.resize(360)
        self.assertLess(self.shipping.y(), self.sum.y())
        self.assertEqual(self.window.horizontalScrollBar().maximum(), 0)
        self.assertTrue(self.first.hasFocus())
        self.assertFalse(self.first.visibleRegion().isEmpty())
        self.assertEqual(self.first.selectedText(), "12")
        self.test.keyClick(self.first, self.key.Key_Tab)
        self.assertTrue(self.second.hasFocus())
        total = self.submit(self.sum)
        self.resize(1000)
        self.assertLess(self.shipping.x(), self.sum.x())
        self.assertEqual((quote.toPlainText(), total.toPlainText()), ("12.5", "20"))
        self.assertEqual(self.calls, ["shipping", "sum"])
        self.window.resize(360, 340)
        self.test.qWait(20)
        self.assertTrue(total.hasFocus())
        self.assertFalse(total.visibleRegion().isEmpty())
        self.resize(1000)
        self.shipping.findChild(self.qt.QCheckBox, "international").click()
        self.submit(self.shipping)
        self.assertEqual((quote.toPlainText(), total.toPlainText()), ("45.0", "20"))
        self.assertEqual(
            (self.weight.text(), self.first.text(), self.second.text()),
            ("10", "12", "8"),
        )
        self.assertEqual(self.calls, ["shipping", "sum", "shipping"])

    def launch_project(self, root):
        result = subprocess.run(
            [HUG, "ui", "."],
            cwd=root,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen"
            ),
            timeout=20,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result)
        return result.stdout

    def test_installed_summary_affects_wide_layout_and_respects_override(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        short = "Calculate the cost of shipping a package."
        long = short + " Include packaging in the total weight." * 9
        for summary, override, grid in (
            (short, False, True),
            (long, False, False),
            (long, True, True),
        ):
            with self.subTest(length=len(summary), override=override):
                (root / "file.py").write_text(
                    APP.replace(short, summary), encoding="utf-8"
                )
                if override:
                    (root / "hug.layout.toml").write_text(
                        '[project]\nlayout = "grid"\n', encoding="utf-8"
                    )
                output = self.launch_project(root)
                self.assertIn(f"across {grid} below {not grid}", output)
                self.assertIn(f"summary True {summary}", output)

    def test_installed_cli_uses_layout_and_form_settings_together(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = root / "file.py"
        source.write_bytes(APP.encode())
        (root / "file.hug.toml").write_text(
            '[calculate_shipping]\ntitle = "Parcel costs"\nbutton = "Get quote"\n'
            '[sum]\ntitle = "Total"\nbutton = "Add"\n',
            encoding="utf-8",
        )
        for sidebar in (False, True):
            if sidebar:
                (root / "hug.layout.toml").write_text(
                    '[modules."file.py"]\nlayout = "sidebar"\n'
                    'groups = { "file.py:calculate_shipping" = "Quotes" }\n',
                    encoding="utf-8",
                )
            output = self.launch_project(root)
            self.assertIn("calculate_shipping Parcel costs Get quote True", output)
            self.assertIn(f"sum Total Add {not sidebar}", output)
            self.assertIn(f"sidebar {sidebar}", output)
            if sidebar:
                self.assertIn(
                    "tools ['Quotes', 'Parcel costs', 'Other tools', 'Total']",
                    output,
                )
            self.assertEqual(source.read_bytes(), APP.encode())

    def test_stack_keeps_one_column_and_validates_one_form(self):
        self.show("stack")
        self.resize(1100)
        self.assertLess(self.shipping.y(), self.sum.y())
        self.first.setText("17")
        self.weight.setText("bad")
        self.assertFalse(self.submit(self.shipping).isVisible())
        self.assertTrue(self.weight.hasFocus())
        self.assertEqual(self.first.text(), "17")
        self.assertEqual(self.calls, [])

    def test_group_headings_span_columns_and_survive_reflow(self):
        for layout in ("stack", "grid"):
            with self.subTest(layout=layout):
                self.show(layout, grouped=True)
                body = self.window.widget()
                double = body.findChild(self.qt.QWidget, "double")
                self.weight.setText("10")
                quote = self.submit(self.shipping)
                self.first.setText("22")
                for width in (1130, 360, 1130):
                    self.resize(width)
                    rates, other = [
                        x
                        for x in body.findChildren(self.qt.QLabel)
                        if x.text() in ("Rates", "Other tools")
                    ]
                    self.assertLess(rates.y(), self.shipping.y())
                    self.assertLess(self.sum.y(), other.y())
                    self.assertLess(other.y(), double.y())
                    self.assertGreaterEqual(
                        rates.geometry().right(), self.sum.geometry().right()
                    )
                    self.assertEqual(
                        self.sum.x() > self.shipping.x(),
                        layout == "grid" and width > 360,
                    )
                    self.assertEqual(self.first.text(), "22")
                    self.assertEqual(quote.toPlainText(), "12.5")
                    self.assertEqual(self.window.horizontalScrollBar().maximum(), 0)
                self.assertEqual(self.calls, ["shipping"])
                self.window.close()

    def test_grouped_shortcuts_always_choose_visible_tools(self):
        self.show(
            "sidebar", groups={"calculate_shipping": "Billing", "sum": "Other tools"}
        )
        body = self.window.widget()
        names = body.names
        search = body.findChild(self.qt.QLineEdit)

        def navigate(key, row):
            names.setFocus()
            self.test.keyClick(names, key)
            self.assertEqual(names.currentRow(), row)
            self.assertFalse(names.isRowHidden(row))
            self.assertTrue((self.shipping if row == 1 else self.sum).isVisible())

        self.weight.setText("10")
        quote = self.submit(self.shipping)
        navigate(self.key.Key_End, 3)
        self.first.setText("2")
        self.second.setText("3")
        total = self.submit(self.sum)
        navigate(self.key.Key_Home, 1)
        names.setFixedHeight(names.sizeHintForRow(1) + 2 * names.frameWidth())
        self.test.qWait(20)
        navigate(self.key.Key_PageDown, 3)
        navigate(self.key.Key_PageUp, 1)
        for term, row in (("other", 3), ("billing", 1)):
            search.setText(term)
            for key in (
                self.key.Key_Home,
                self.key.Key_End,
                self.key.Key_PageDown,
                self.key.Key_PageUp,
            ):
                navigate(key, row)
        self.assertEqual((quote.toPlainText(), total.toPlainText()), ("12.5", "5"))
        self.assertEqual(self.calls, ["shipping", "sum"])

    def test_tab_after_filtering_reaches_the_visible_tool(self):
        self.show("sidebar", grouped=True)
        body = self.window.widget()
        search = body.findChild(self.qt.QLineEdit)
        search.setFocus()
        self.test.keyClicks(search, "other")
        self.assertTrue(self.shipping.isVisible())
        self.test.keyClick(search, self.key.Key_Tab)
        self.assertTrue(body.names.hasFocus())
        self.assertEqual(body.names.currentItem().text(), "Double")
        self.test.keyClick(body.names, self.key.Key_Tab)
        self.assertEqual(self.app.focusWidget().objectName(), "value")
        search.setFocus()
        search.setText("no match")
        self.assertFalse(body.names.isEnabled())
        search.clear()
        self.assertTrue(body.names.isEnabled())
        self.assertEqual(self.calls, [])

    def test_pending_reply_does_not_interrupt_another_tool(self):
        self.show("grid")
        button = self.shipping.findChild(self.qt.QPushButton, "submit")
        result = self.shipping.findChild(self.qt.QPlainTextEdit, "result")
        for weight in ("10", "bad"):
            with self.subTest(weight=weight):
                self.weight.setText(weight)
                button.setFocus()
                with patch.object(self.desktop, "run_task") as queued:
                    self.test.keyClick(button, self.key.Key_Space)
                _, work, finish = queued.call_args.args
                self.test.keyClick(self.app.focusWidget(), self.key.Key_Tab)
                self.assertTrue(self.first.hasFocus())
                self.first.clear()
                self.test.keyClicks(self.first, "12")
                finish(work())
                self.test.qWait(20)
                self.assertTrue(self.first.hasFocus())
                self.test.keyClicks(self.first, "3")
                self.assertEqual(self.first.text(), "123")
                self.assertEqual(result.isVisible(), weight == "10")
        self.assertEqual(self.calls, ["shipping"])

    def test_only_latest_pending_tool_can_return_focus(self):
        self.show("grid")
        self.weight.setText("10")
        self.first.setText("2")
        self.second.setText("3")
        with patch.object(self.desktop, "run_task") as queued:
            for form in (self.shipping, self.sum):
                button = form.findChild(self.qt.QPushButton, "submit")
                button.setFocus()
                self.test.keyClick(button, self.key.Key_Space)
        first, latest = queued.call_args_list
        _, work, finish = first.args
        finish(work())
        self.assertTrue(self.window.hasFocus())
        _, work, finish = latest.args
        finish(work())
        self.assertTrue(self.sum.findChild(self.qt.QPlainTextEdit, "result").hasFocus())

    def test_grouped_sidebar_skips_headers_and_searches_groups(self):
        self.show("sidebar", grouped=True)
        body = self.window.widget()
        search = body.findChild(self.qt.QLineEdit)
        names = body.names
        self.assertEqual(names.count(), 5)
        self.assertEqual(names.item(0).text(), "Rates")
        self.assertEqual(names.item(3).text(), "Other tools")
        self.weight.setText("10")
        quote = self.submit(self.shipping)
        names.setFocus()
        self.test.keyClick(names, self.key.Key_Down)
        self.assertTrue(self.sum.isVisible())
        self.first.setText("22")
        self.test.keyClick(names, self.key.Key_Down)
        self.assertEqual(names.currentRow(), 4)
        self.assertTrue(body.findChild(self.qt.QWidget, "double").isVisible())
        search.setText("rates")
        self.assertFalse(names.isRowHidden(0))
        self.assertTrue(names.isRowHidden(3))
        self.test.keyClick(search, self.key.Key_Return)
        self.assertTrue(self.shipping.isVisible())
        search.setText("other tools")
        self.assertTrue(names.isRowHidden(0))
        self.assertFalse(names.isRowHidden(3))
        self.test.keyClick(search, self.key.Key_Return)
        self.assertEqual(names.currentRow(), 4)
        self.assertEqual(self.first.text(), "22")
        self.assertEqual(quote.toPlainText(), "12.5")
        self.assertEqual(self.calls, ["shipping"])

    def test_long_form_keeps_focused_answer_visible_after_shrinking(self):
        def total(
            number1: int,
            number2: int,
            a: int,
            b: int,
            c: int,
            d: int,
            e: int,
            f: int,
            g: int,
            h: int,
            i: int,
            j: int,
        ):
            return number1 + number2 + a + b + c + d + e + f + g + h + i + j

        for layout in ("grid", "sidebar", "stack"):
            with self.subTest(layout=layout):
                self.show(layout, second=total)
                if layout == "sidebar":
                    self.window.widget().names.setCurrentRow(1)
                self.window.resize(340, 300)
                self.test.qWait(20)
                self.submit(self.sum)
                # Validation re-enables Submit before Qt lays out the errors
                # and runs the queued scroll to the first invalid control.
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    if (
                        self.first.hasFocus()
                        and not self.first.visibleRegion().isEmpty()
                    ):
                        break
                    self.test.qWait(5)
                self.assertTrue(self.first.hasFocus())
                self.assertFalse(self.first.visibleRegion().isEmpty())
                for field in self.sum.findChildren(self.qt.QLineEdit):
                    field.setText("1")
                answer = self.submit(self.sum)
                self.assertEqual(answer.toPlainText(), "12")
                for size in ((1120, 560), (340, 300)):
                    self.window.resize(*size)
                    self.test.qWait(30)
                    self.assertTrue(answer.hasFocus())
                    self.assertFalse(answer.visibleRegion().isEmpty())
                    self.assertEqual(self.window.horizontalScrollBar().maximum(), 0)
                self.window.close()

    def test_sidebar_search_by_title_or_name_does_not_submit_or_reset(self):
        self.show("sidebar")
        search = self.window.findChild(self.qt.QLineEdit)
        self.assertEqual(search.accessibleName(), "Find a function")
        self.weight.setText("20")
        result = self.submit(self.shipping)
        search.setFocus()
        search.setText("no match")
        self.test.keyClick(search, self.key.Key_Return)
        self.assertTrue(self.shipping.isVisible())
        self.assertTrue(search.hasFocus())
        for query in ("Sum", "calculate_shipping", "sum"):
            search.setFocus()
            search.setText(query)
            self.test.keyClick(search, self.key.Key_Return)
            self.assertEqual(self.shipping.isVisible(), query == "calculate_shipping")
            self.assertNotEqual(self.shipping.isVisible(), self.sum.isVisible())
            self.resize(360 if self.sum.isVisible() else 1000)
            self.assertEqual(self.window.horizontalScrollBar().maximum(), 0)
        self.assertEqual(result.toPlainText(), "25.0")
        self.assertEqual(self.weight.text(), "20")
        self.assertEqual(self.calls, ["shipping"])

    def test_sidebar_indexes_public_metadata_only(self):
        self.show("sidebar")
        body = self.window.widget()
        search = self.window.findChild(self.qt.QLineEdit)
        self.weight.setText("40")
        result = self.submit(self.shipping)
        self.first.setText("9812")
        for query in ("First addend", "NUMBER1", "numbers together"):
            search.setText(query)
            self.assertTrue(body.names.isRowHidden(0))
            self.assertFalse(body.names.isRowHidden(1))
        self.test.keyClick(search, self.key.Key_Return)
        self.assertTrue(self.sum.isVisible())
        for hidden in ("False", "40", "50.0", "9812", "Implementation details", "3128"):
            search.setText(hidden)
            self.assertTrue(body.empty.isVisible(), hidden)
        self.assertEqual(result.toPlainText(), "50.0")
        self.assertEqual(self.first.text(), "9812")
        self.assertEqual(self.calls, ["shipping"])
