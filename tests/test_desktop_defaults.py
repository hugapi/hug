"""Exercise real Qt controls against the same compiled inputs as the HTML form."""

import importlib.util
import os
import re
import time
import unittest
from datetime import date, datetime
from datetime import time as clock
from enum import Enum
from typing import Annotated, Literal
from unittest.mock import patch
from urllib.parse import urlencode

import hug
from hug import _native, _worker


def choose(separator: Literal["(empty)", "", "(empty) 2", "Choose an option"] = ""):
    return f"[{separator}]"


class Delivery(Enum):
    WALK = "on foot"
    VAN = "van & driver"


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "Requires hug[native]")
class DesktopDefaults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtTest import QTest

        from hug import _desktop

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.qt = QtWidgets
        cls.test = QTest
        cls.desktop = _desktop

    def render(self, function, **settings):
        handler = _worker._handler(
            function,
            _worker.resolved_signature(function),
            "ui",
            None,
            lambda value: value,
        )
        self.web = _native.fixture_ui(handler)
        status, html = self.web(None)
        self.assertEqual(status, 200)
        self.token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
        self.window = self.desktop.form_widget(
            self.desktop._describe(*handler[1:], settings),
            submit=_native.desktop_form(handler).submit,
        )
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.close)
        self.window.show()
        self.app.processEvents()
        return html.split('name="_hug_csrf"', 1)[1].split(">", 1)[1]

    def submit_both(self, fields, *, valid=True):
        # Unchecked boxes are absent on the wire. The desktop sends explicit false.
        status, _ = self.web(urlencode({"_hug_csrf": self.token, **fields}))
        self.assertEqual(status, 200 if valid else 400)
        button = self.window.findChild(self.qt.QPushButton, "submit")
        button.click()
        deadline = time.monotonic() + 4
        while not button.isEnabled() and time.monotonic() < deadline:
            self.test.qWait(5)
        self.assertTrue(button.isEnabled())
        self.assertEqual(
            self.window.findChild(self.qt.QLabel, "status").text(),
            "Done." if valid else "Check your submission.",
        )

    def test_required_boolean_needs_a_decision_and_checkbox_can_clear_true(self):
        calls = []

        def ship(confirm: bool, receipt: bool = True, insure: bool = False):
            calls.append((confirm, receipt, insure))

        html = self.render(ship)
        self.assertIn('name="receipt" value="true" checked', html)
        self.assertIn('name="insure" value="true">', html)
        confirm = self.window.findChild(self.qt.QComboBox, "confirm")
        receipt = self.window.findChild(self.qt.QCheckBox, "receipt")
        insure = self.window.findChild(self.qt.QCheckBox, "insure")
        self.assertEqual(confirm.currentIndex(), -1)
        self.assertEqual([confirm.itemText(i) for i in range(2)], ["Yes", "No"])
        self.assertTrue(receipt.isChecked())
        self.assertFalse(insure.isChecked())
        self.submit_both({"receipt": "true"}, valid=False)
        self.assertEqual(calls, [])
        confirm.setCurrentIndex(1)
        receipt.click()
        insure.click()
        self.submit_both({"confirm": "false", "insure": "true"})
        self.assertEqual(calls, [(False, False, True)] * 2)

    def test_literal_and_enum_use_exact_values_and_convert_after_selection(self):
        calls = []

        def deliver(
            zone: Literal["East", "east"] = "east", method: Delivery = Delivery.VAN
        ):
            calls.append((zone, method))

        html = self.render(deliver)
        self.assertIn('value="east" selected', html)
        self.assertIn('value="van &amp; driver" selected', html)
        zone = self.window.findChild(self.qt.QComboBox, "zone")
        method = self.window.findChild(self.qt.QComboBox, "method")
        self.assertEqual(zone.currentIndex(), 1)
        self.assertEqual(method.currentText(), Delivery.VAN.value)
        self.submit_both({"zone": "east", "method": Delivery.VAN.value})
        zone.setCurrentIndex(0)
        method.setCurrentIndex(0)
        self.submit_both({"zone": "East", "method": Delivery.WALK.value})
        self.assertEqual(
            calls, [("east", Delivery.VAN)] * 2 + [("East", Delivery.WALK)] * 2
        )

    def test_explicit_null_is_distinct_from_empty_zero_and_false(self):
        calls = []

        def save(
            note: str | None = None,
            count: int | None = 0,
            paid: bool | None = None,
            size: Literal["S", "M"] | None = None,
        ):
            calls.append((note, count, paid, size))

        html = self.render(save)
        boxes = {
            item.accessibleName(): item
            for item in self.window.findChildren(self.qt.QCheckBox)
            if item.text() == "Use null"
        }
        markers = {}
        for key in ("note", "paid", "size"):
            marker = "_hug_null." + key
            self.assertIn(f'name="{marker}" value="true" checked', html)
            markers[marker] = "true"
            self.assertTrue(boxes["Use null for " + key.title()].isChecked())
            self.assertFalse(self.window.findChild(self.qt.QWidget, key).isEnabled())
        self.submit_both({**markers, "count": "0"})
        for box in boxes.values():
            box.click()
        self.window.findChild(self.qt.QComboBox, "size").setCurrentIndex(1)
        self.submit_both({"note": "", "_hug_null.count": "true", "size": "M"})
        self.assertEqual(
            calls, [(None, 0, None, None)] * 2 + [("", None, False, "M")] * 2
        )

    def test_local_dates_preserve_milliseconds_and_reject_invalid_days(self):
        calls = []
        expected = (date(2028, 2, 29), clock(7, 4, 0, 3000), datetime(2028, 3, 1, 8, 5))

        def reserve(
            day: date = expected[0],
            start: clock = expected[1],
            end: datetime = expected[2],
        ):
            calls.append((day, start, end))

        html = self.render(reserve)
        fields = {
            "day": "2028-02-29",
            "start": "07:04:00.003",
            "end": "2028-03-01T08:05:00",
        }
        for key, value in fields.items():
            self.assertIn(f'name="{key}" value="{value}"', html)
            self.assertEqual(
                self.window.findChild(self.qt.QLineEdit, key).text(), value
            )
        day = self.window.findChild(self.qt.QLineEdit, "day")
        day.setText("2027-02-29")
        self.submit_both({**fields, "day": day.text()}, valid=False)
        self.assertEqual(calls, [])
        day.setText(fields["day"])
        self.submit_both(fields)
        self.assertEqual(calls, [expected] * 2)

    def test_multiline_default_and_presentation_hint_survive_correction(self):
        calls = []
        hint = "One entry per line"

        def record(
            name: Annotated[str, hug.NonEmpty()],
            note: Annotated[str, hug.TextArea(rows=5)] = "001\n002",
        ):
            calls.append((name, note))

        html = self.render(record, fields={"note": {"hint": hint}})
        self.assertIn('<textarea rows="5"', html)
        note = self.window.findChild(self.qt.QPlainTextEdit, "note")
        self.assertEqual(note.toPlainText(), "001\n002")
        self.assertEqual(note.accessibleDescription(), hint)
        self.submit_both({"name": "", "note": "001\n002"}, valid=False)
        self.assertEqual(calls, [])
        self.assertEqual(note.accessibleDescription(), hint)
        self.window.findChild(self.qt.QLineEdit, "name").setText("Team")
        self.submit_both({"name": "Team", "note": "001\n002"})
        self.assertEqual(calls, [("Team", "001\n002")] * 2)

    def test_blank_choice_is_a_value_when_it_is_declared(self):
        calls = []

        def split(separator: Literal["", "-"], suffix: Literal["", "!"] | None = ""):
            calls.append((separator, suffix))

        html = self.render(split)
        self.assertIn('<option value="" selected>(empty)</option>', html)
        separator = self.window.findChild(self.qt.QComboBox, "separator")
        suffix = self.window.findChild(self.qt.QComboBox, "suffix")
        self.assertEqual(separator.currentIndex(), -1)
        self.assertEqual(suffix.currentIndex(), 0)
        self.submit_both({"suffix": ""}, valid=False)
        self.assertEqual(calls, [])
        from PySide6.QtCore import Qt

        self.test.keyClick(separator, Qt.Key.Key_Home)
        self.assertEqual(separator.currentText(), "(empty)")
        self.assertEqual(separator.currentData(), "")
        self.submit_both({"separator": "", "suffix": ""})
        self.assertEqual(calls, [("", "")] * 2)

    def test_generated_labels_are_distinct_from_literal_options(self):
        from PySide6.QtCore import Qt

        from hug import _desktop_page

        html = self.render(choose, fields={"separator": {"label": "Join with"}})
        self.assertIn('<option value="" selected>(empty) 3</option>', html)
        box = self.window.findChild(self.qt.QComboBox, "separator")
        self.assertEqual(box.accessibleName(), "Join with")
        self.assertEqual(box.placeholderText(), "Choose an option 2")
        self.assertEqual(box.currentText(), "(empty) 3")
        self.assertEqual(box.currentData(), "")

        page = _desktop_page.prepare_page(
            lambda: hug.form(choose), lambda result: result
        )
        live = _desktop_page.render_page(page)
        self.addCleanup(live.deleteLater)
        self.addCleanup(live.close)
        live.show()
        box = live.findChild(self.qt.QComboBox, "separator")
        self.assertEqual(box.currentIndex(), 1)
        self.assertEqual(box.currentText(), "(empty) 3")
        button = live.findChild(self.qt.QPushButton, "submit")
        result = live.findChild(self.qt.QPlainTextEdit, "result")
        for key, text in [(Qt.Key.Key_Home, "[(empty)]"), (Qt.Key.Key_Down, "[]")]:
            self.test.keyClick(box, key)
            button.click()
            deadline = time.monotonic() + 4
            while not button.isEnabled() and time.monotonic() < deadline:
                self.test.qWait(5)
            self.assertTrue(button.isEnabled())
            self.assertEqual(result.toPlainText(), text)

    def test_separator_captions_preserve_keyboard_choices_and_optional_default(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QAccessible

        calls = []

        def split(
            separator: Literal[" ", "  ", "\t", "\u00a0", " \t", "(space)", r"(\t)"]
            | None = "  ",
        ):
            calls.append(separator)

        html = self.render(split)
        self.assertIn('<option value="  " selected>(2 spaces)</option>', html)
        box = self.window.findChild(self.qt.QComboBox, "separator")
        self.assertEqual(box.currentText(), "(2 spaces)")
        box.setFocus()
        self.test.keyClick(box, Qt.Key.Key_Home)
        for value, caption in [
            (" ", "(space) 2"),
            ("  ", "(2 spaces)"),
            ("\t", r"(\t) 2"),
            ("\u00a0", r"(\u00a0)"),
            (" \t", r"(\u0020\t)"),
            ("(space)", "(space)"),
            (r"(\t)", r"(\t)"),
        ]:
            with self.subTest(value=value):
                self.assertEqual(box.currentText(), caption)
                self.assertEqual(box.currentData(), value)
                interface = QAccessible.queryAccessibleInterface(box)
                self.assertEqual(interface.text(QAccessible.Text.Value), caption)
                self.submit_both({"separator": value})
                self.assertEqual(calls[-2:], [value, value])
                self.test.keyClick(box, Qt.Key.Key_Down)

    def test_inert_page_keeps_raw_choice_and_empty_default(self):
        choices = ["(empty)", ""]
        form = self.desktop._describe(
            "choose", "", [("separator", "str", choices, "", None, False, False)], {}
        )
        widget = self.desktop.page_widget({"kind": "form", "form": form})
        self.addCleanup(widget.deleteLater)
        box = widget.findChild(self.qt.QComboBox, "separator")
        self.assertFalse(box.isEnabled())
        self.assertEqual(box.currentText(), "(empty) 2")
        self.assertEqual(box.currentData(), "")
        self.assertEqual(form["fields"][0]["choices"], ["(empty)", ""])
