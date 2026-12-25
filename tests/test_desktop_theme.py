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
