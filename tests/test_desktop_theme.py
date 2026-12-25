"""Site tokens should affect only the selected native application."""

import importlib.util
import os
import unittest
from unittest.mock import patch

from hug import _native

TREE = {
    "kind": "column",
    "children": [
        {"kind": "heading", "text": "The counter", "level": 1},
        {"kind": "text", "text": "Ready for pickup."},
    ],
}


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class DesktopTheme(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QApplication.instance() or QApplication([])

    def test_preview_font_spacing_and_accent_are_local(self):
        from PySide6.QtGui import QFont, QPalette
        from PySide6.QtWidgets import QLabel

        from hug import _desktop, _desktop_theme

        palette = self.app.palette()
        role = QPalette.ColorRole.Accent
        site = ((), "#245c90", "serif-headings", "compact")
        _native.prepare_site(["/"], *site)
        with patch.object(_desktop_theme, "_platform_contrast", return_value=False):
            page = _desktop.page_widget(TREE, site=site)
        self.addCleanup(page.deleteLater)
        title, body = page.findChildren(QLabel)
        self.assertEqual(title.font().styleHint(), QFont.StyleHint.Serif)
        self.assertGreater(title.font().pointSizeF(), body.font().pointSizeF())
        self.assertEqual(body.font().family(), self.app.font().family())
        self.assertEqual(
            page.palette().color(QPalette.ColorGroup.Active, role).name(), "#245c90"
        )
        self.assertEqual(self.app.palette(), palette)
        with patch.object(_desktop_theme, "_platform_contrast", return_value=True):
            second = _desktop.page_widget(
                TREE, site=((), "#245c90", "mono", "spacious")
            )
        self.addCleanup(second.deleteLater)
        self.assertGreater(second.layout().spacing(), page.layout().spacing())
        self.assertEqual(second.font().styleHint(), QFont.StyleHint.Monospace)
        self.assertEqual(second.palette().color(role), palette.color(role))

    def test_invalid_accent_is_rejected_before_rendering(self):
        with self.assertRaisesRegex(ValueError, "darker accent"):
            _native.prepare_site(["/"], [], "#ffffff", None, None)

    def test_wrapped_form_and_filter_previews_reflow_without_changing_values(self):
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox, QStyleOptionComboBox

        from hug import _desktop

        value = "<b>Box</b> & " + "x🙂" * 17
        field = {"name": "box", "choices": [value], "default": value}
        form = {"title": "Send", "fields": [dict(field, control="select")]}
        for tree in (
            {"kind": "form", "form": form},
            {"kind": "table", "columns": ["Code"], "filters": [field]},
        ):
            page = _desktop.page_widget(tree)
            self.addCleanup(page.deleteLater)
            self.addCleanup(page.close)
            page.resize(320, 440)
            page.show()
            choice = page.findChild(QComboBox)
            self.assertFalse(choice.isEnabled())

            def caption(choice=choice):
                QTest.qWait(20)
                option = QStyleOptionComboBox()
                choice.initStyleOption(option)
                return option.currentText

            narrow = caption()
            self.assertEqual(page.width(), 320)
            self.assertIn("\n", narrow)
            self.assertEqual(narrow.replace("\n", ""), value)
            tall = choice.height()
            page.resize(1000, 440)
            self.assertEqual(caption(), value)
            self.assertLess(choice.height(), tall)
            page.resize(320, 440)
            self.assertEqual(caption(), narrow)
            larger = choice.font()
            larger.setPointSize(17)
            choice.setFont(larger)
            self.assertIn("\n", caption())
            self.assertGreater(choice.height(), tall)
            choice.addItem("W" * 500)
            choice.setCurrentIndex(1)
            self.assertEqual(len(caption().splitlines()), 4)
            self.assertEqual(choice.currentText(), "W" * 500)
            choice.addItem("W" * 2000)
            choice.setCurrentIndex(2)
            self.assertEqual(caption(), "W" * 2000)
            self.assertEqual(choice.minimumHeight(), 0)
            page.close()

    def test_page_preview_only_renders_selected_filters_and_no_live_rows(self):
        from PySide6.QtWidgets import QComboBox, QPushButton, QTableWidget

        from hug import _desktop

        table = {"kind": "table", "columns": ["Book"]}
        node = {
            **table,
            "title": "Shelf",
            "filters": [
                {"name": "category", "choices": ["All", "Books"], "default": "Books"}
            ],
        }
        page = _desktop.page_widget({"kind": "row", "children": [node, table]})
        self.addCleanup(page.deleteLater)
        (choice,) = page.findChildren(QComboBox)
        self.assertEqual(choice.currentText(), "Books")
        self.assertEqual(choice.accessibleName(), "Category · Shelf")
        self.assertFalse(choice.isEnabled())
        (apply,) = page.findChildren(QPushButton)
        self.assertEqual(apply.text(), "Apply")
        self.assertFalse(apply.isEnabled())
        left, right = page.findChildren(QTableWidget)
        self.assertEqual(left.parent().property("hugKey"), "0.0")
        self.assertIsNone(left.property("hugKey"))
        self.assertEqual(right.property("hugKey"), "0.1")
        for grid in (left, right):
            self.assertFalse(grid.isEnabled())
            self.assertEqual(grid.rowCount(), 0)
