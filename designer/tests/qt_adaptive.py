"""Exercise the installed, import-free native project overview."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton

from hug_studio.desktop import Studio
from hug_studio.session import Session

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop
from test_runtime import HUG, SUFFIX, protocol_args, source_argument

SHIPPING = (
    qt_desktop.MARKER
    + b'''
def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    Path(__file__).with_name("called").touch()
    return weight * (4.50 if international else 1.25)
'''
)
DELIVERY = b'''
def estimate_delivery(weight: float, overnight: bool = False):
    """Estimate delivery time in days."""
    Path(__file__).with_name("called").touch()
    return 1 if overnight else 4
'''
KEY = Qt.Key


class Adaptive(unittest.TestCase):
    wait = qt_desktop.Desktop.wait
    type_text = qt_desktop.Desktop.type_text
    review = qt_desktop.Desktop.review

    @classmethod
    def setUpClass(cls):
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.root / "app.py"
        self.source.write_bytes(SHIPPING + DELIVERY)

    def tearDown(self):
        for name in ("imported", "called"):
            self.assertFalse((self.root / name).exists())

    def launch(self, *scope, picker=False):
        args = list(scope) or ["--project", str(self.root)]
        session = self.enterContext(
            Session(
                HUG.with_name("hug-studio" + SUFFIX),
                [*args, "--hug", str(HUG), *protocol_args()],
                native=True,
            )
        )
        w = self.window = Studio(session)
        self.addCleanup(qt_desktop.Desktop.retire, w)
        # A modal chooser at startup must fail the assertion rather than hang the test.
        with patch.object(w, "choose") as choose:
            w.show()
            self.wait(lambda: w.ready and not w.pending)
            if picker:
                choose.assert_called_once_with()
            else:
                choose.assert_not_called()
        self.assertIsNone(self.app.activeModalWidget())
        return w

    def test_project_grid_keyboard_save_return_and_click_other_field(self):
        w = self.launch()
        overview = w.overview
        self.assertIs(w.stack.currentWidget(), overview)
        self.assertIsNone(w.draft)
        self.assertFalse(w.runner.action.isEnabled())
        first, second = overview.cards
        self.assertLess(first.geometry().right(), second.x())
        for card in (first, second):
            self.assertFalse(card.view.isEnabled())
            self.assertFalse(card.view.findChild(QPushButton, "submit").isEnabled())
            self.assertTrue(card.view.findChild(QLineEdit, "weight").isVisible())
        self.assertTrue(first.edit.hasFocus())
        QTest.keyClick(first.edit, KEY.Key_Tab)
        self.assertTrue(first.handles["weight"].hasFocus())
        QTest.keyClick(self.app.focusWidget(), KEY.Key_Return)
        self.wait(lambda: w.draft and not w.pending)
        self.assertEqual((w.target, w.selection), (first.target, "weight"))
        self.wait(lambda: self.app.focusWidget() is not None)
        self.assertEqual(self.app.focusWidget().objectName(), "prop-label")
        self.type_text("label", "Parcel mass")
        self.assertFalse(w.overview_action.isEnabled())
        QTest.keyClick(w, KEY.Key_Home, Qt.AltModifier)
        self.assertIs(w.stack.currentWidget(), w.workspace)
        self.assertTrue(w.draft.dirty)
        self.review("Parcel mass", accept=False)
        self.assertEqual(list(self.root.iterdir()), [self.source])
        self.review("Parcel mass")
        self.assertEqual(self.source.read_bytes(), SHIPPING + DELIVERY)
        self.assertIn("Parcel mass", self.source.with_suffix(".hug.toml").read_text())
        w.activateWindow()  # Offscreen Qt may leave no active window after review.
        self.wait(lambda: w.isActiveWindow() and w.overview_action.isEnabled())
        QTest.keyClick(w, KEY.Key_Home, Qt.AltModifier)
        self.wait(lambda: not w.pending and w.overview is not overview)
        first, second = w.overview.cards
        self.assertTrue(first.handles["weight"].hasFocus())
        self.assertIn("Parcel mass", first.handles["weight"].accessibleName())
        self.assertIn("Weight", second.handles["weight"].accessibleName())
        handle = second.handles["overnight"]
        self.assertIs(second.childAt(handle.geometry().center()), handle)
        QTest.mouseClick(handle, Qt.LeftButton)
        self.wait(lambda: w.draft and not w.pending)
        self.assertEqual((w.target, w.selection), (second.target, "overnight"))
        self.wait(lambda: self.app.focusWidget() is not None)
        self.assertEqual(self.app.focusWidget().objectName(), "prop-label")

    def test_file_grid_reflows_and_opens_the_second_form_at_narrow_width(self):
        w = self.launch("--source", source_argument(self.source))
        first, second = w.overview.cards
        second.edit.setFocus()
        for width in (510, 1180, 510):
            w.resize(width, 650)
            self.wait(
                lambda width=width: w.overview.columns == (1 if width == 510 else 2)
            )
            self.assertEqual(w.overview.horizontalScrollBar().maximum(), 0)
            self.assertEqual(second.y() > first.y(), width == 510)
            self.assertTrue(second.edit.hasFocus())
        QTest.keyClick(second.edit, KEY.Key_Space)
        self.wait(lambda: w.draft and not w.pending)
        self.assertEqual(
            (w.draft.opened["name"], w.selection), ("estimate_delivery", "@form")
        )
        self.wait(lambda: self.app.focusWidget() is not None)
        self.assertTrue(self.app.focusWidget().isVisible())
        self.assertEqual(self.app.focusWidget().objectName(), "prop-title")
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_long_form_stack_and_excluded_placeholder(self):
        self.source.write_bytes(
            SHIPPING
            + DELIVERY.replace(
                b"weight: float", b"weight: float, length: int, width: int, height: int"
            )
            + b"\ndef unfinished(a: int):\n    raise NotImplementedError\n"
        )
        w = self.launch()
        first, second = w.overview.cards
        self.assertGreater(second.y(), first.y())
        self.assertEqual(len(w.targets), 3)
        self.assertTrue(w.choose_action.isEnabled())
        self.assertTrue(
            any(
                "Other project items (1)" in label.text()
                for label in w.overview.findChildren(QLabel)
            )
        )

    def test_named_open_does_not_change_scope(self):
        w = self.launch(
            "--source", source_argument(self.source), "--function", "calculate_shipping"
        )
        self.assertIsNone(w.overview)
        self.assertFalse(w.overview_action.isVisible())
        self.assertEqual(w.draft.opened["name"], "calculate_shipping")

    def test_authored_page_keeps_the_picker(self):
        with self.source.open("ab") as f:
            f.write(
                b'\nimport hug\n@hug.page("/")\ndef home():\n    return hug.heading("Shipping")\n'
            )
        w = self.launch(picker=True)
        self.assertIsNone(w.overview)


if __name__ == "__main__":
    unittest.main()
