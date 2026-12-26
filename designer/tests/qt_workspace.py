"""Real installed shell, disposable source, no desktop or application launch."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from hug_studio.desktop import Studio
from hug_studio.session import Session

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop as desktop
from test_runtime import EXAMPLES, HUG, SUFFIX, protocol_args, source_argument

KEY = Qt.Key


class Panes(unittest.TestCase):
    wait = desktop.Desktop.wait
    review = desktop.Desktop.review
    drop = desktop.Desktop.drop

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Set QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Use a separate Qt offscreen process.")

    def open(self, source=None, function="calculate_shipping", width=800):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = root / "example.py"
        if source is None:
            source = (EXAMPLES / "shipping/file.py").read_bytes()
        self.original = desktop.MARKER + source
        self.path.write_bytes(self.original)
        self.addCleanup(self.source_check)
        args = [
            "--source",
            source_argument(self.path),
            "--function",
            function,
            "--hug",
            str(HUG),
            *protocol_args(),
        ]
        session = self.enterContext(
            Session(HUG.with_name("hug-studio" + SUFFIX), args, native=True)
        )
        w = self.window = Studio(session)
        self.addCleanup(desktop.Desktop.retire, w)
        w.resize(width, 650)
        w.show()
        self.wait(lambda: w.draft and not w.pending)
        self.panes = w.workspace
        self.tabs = w.workspace.tabs
        return w

    def source_check(self):
        self.assertFalse((self.path.parent / "imported").exists())
        self.assertEqual(self.path.read_bytes(), self.original)

    def alt(self, number):
        focused = self.app.focusWidget()
        self.assertIsNotNone(focused)
        QTest.keyClick(
            focused, getattr(KEY, f"Key_{number}"), Qt.KeyboardModifier.AltModifier
        )
        self.app.processEvents()

    def visible(self, index):
        self.app.processEvents()  # Apply the splitter layout queued by a pane change.
        self.assertTrue(self.panes.narrow)
        self.assertTrue(self.tabs.isVisible())
        self.assertEqual(self.tabs.currentIndex(), index)
        self.assertEqual(
            [p.isVisible() for p in self.panes.panes], [i == index for i in range(3)]
        )
        self.assertEqual(self.panes.splitter.sizes()[index], self.panes.width())

    def test_initial_canvas_accessible_tabs_arrows_and_click(self):
        w = self.open()
        self.visible(1)
        self.assertEqual(w.canvas.horizontalScrollBar().maximum(), 0)
        iface = QAccessible.queryAccessibleInterface(self.tabs)
        self.assertEqual(iface.role(), QAccessible.Role.PageTabList)
        for i, name in enumerate(("Layers", "Canvas", "Properties")):
            tab = iface.child(i)
            self.assertEqual(tab.role(), QAccessible.Role.PageTab)
            self.assertIn(name, tab.text(QAccessible.Text.Name))
            self.assertEqual(bool(tab.state().selected), i == 1)
            self.assertTrue(self.tabs.rect().contains(self.tabs.tabRect(i)))
        self.tabs.setFocus()
        QTest.keyClick(self.tabs, KEY.Key_Right)
        self.app.processEvents()
        self.visible(2)
        self.assertTrue(self.tabs.hasFocus())
        QTest.keyClick(self.tabs, KEY.Key_Left)
        QTest.mouseClick(
            self.tabs, Qt.MouseButton.LeftButton, pos=self.tabs.tabRect(0).center()
        )
        self.app.processEvents()
        self.visible(0)
        w.resize(420, 570)
        self.app.processEvents()
        self.assertEqual(self.tabs.tabText(2), "Properties")
        self.assertIn("Properties", self.tabs.tabToolTip(2))
        self.alt(2)
        self.visible(1)
        self.assertEqual(w.canvas.horizontalScrollBar().maximum(), 0)

    def test_switching_preserves_selection_draft_caret_and_review_focus(self):
        w = self.open()
        self.alt(3)
        self.visible(2)
        label = w.inspector.findChild(QLineEdit, "prop-label")
        self.assertTrue(label.hasFocus())
        label.selectAll()
        QTest.keyClicks(label, "Parcel mass")
        self.wait(lambda: not w.pending and not w.preview_timer.isActive())
        label.setCursorPosition(3)
        self.alt(2)
        self.visible(1)
        self.assertTrue(w.canvas._handles["weight"][1].hasFocus())
        self.assertEqual(w.selection, "weight")
        self.alt(3)
        self.assertTrue(label.hasFocus())
        self.assertEqual(label.cursorPosition(), 3)
        self.assertFalse(label.hasSelectedText())
        self.review("Parcel mass", accept=False)
        self.wait(lambda: w.focusWidget() is label)
        self.visible(2)
        self.assertTrue(w.draft.dirty)
        self.assertFalse(self.path.with_suffix(".hug.toml").exists())
        self.review("Parcel mass")
        self.wait(lambda: w.focusWidget() is w.tree)
        self.visible(0)
        self.assertFalse(w.draft.dirty)
        self.assertIn(
            "Parcel mass",
            self.path.with_suffix(".hug.toml").read_text(encoding="utf-8"),
        )

    def test_layer_search_and_rebuilt_inspector(self):
        w = self.open()
        self.alt(1)
        self.assertTrue(w.search.hasFocus())
        QTest.keyClicks(w.search, "international")
        w.tree.setCurrentItem(w.rows["international"])
        self.alt(3)
        self.assertEqual(self.app.focusWidget().text(), "International")
        self.alt(1)
        self.assertEqual(w.search.text(), "international")
        w.search.clear()
        w.tree.setFocus()
        QTest.keyClick(w.tree, KEY.Key_Up)
        self.assertEqual(w.selection, "weight")
        self.alt(3)
        self.assertEqual(self.app.focusWidget().text(), "Weight")
        self.alt(1)
        self.assertTrue(w.tree.hasFocus())
        self.assertFalse(w.draft.dirty)

    def test_expanding_preserves_splitter_widths_and_wide_drag(self):
        w = self.open(width=1180)
        self.assertFalse(self.tabs.isVisible())
        self.assertEqual(self.panes.splitter.sizes()[::2], [245, 300])
        self.panes.splitter.setSizes([290, 550, 330])
        self.app.processEvents()
        previous = self.panes.splitter.sizes()
        self.alt(3)
        label = self.app.focusWidget()
        self.assertEqual(label.objectName(), "prop-label")
        w.resize(790, 630)
        self.app.processEvents()
        self.visible(2)
        self.assertTrue(label.hasFocus())
        w.resize(1180, 650)
        self.app.processEvents()
        self.assertFalse(self.panes.narrow)
        self.assertFalse(self.tabs.isVisible())
        self.assertEqual(previous, self.panes.splitter.sizes())
        self.assertTrue(label.hasFocus())
        self.drop(w, "weight", "international", True)
        self.wait(lambda: w.draft.dirty and not w.pending)
        self.assertEqual(w.draft.overrides["order"], ["international", "weight"])

    def test_table_selection_keeps_canvas_width_and_options(self):
        w = self.open((EXAMPLES / "board/board.py").read_bytes(), "home")
        self.alt(1)
        w.tree.setCurrentItem(w.rows["0.2"])
        self.assertTrue(w.layer_actions["options"].isVisible())
        self.alt(2)
        self.assertEqual(w.canvas.horizontalScrollBar().maximum(), 0)
        self.assertTrue(w.canvas._handles["0.2"][1].hasFocus())
        self.alt(3)
        self.visible(2)
        self.assertEqual(w.selection, "0.2")

    def test_source_only_disables_canvas_without_hiding_the_reason(self):
        w = self.open(
            b'import hug\n@hug.page("/books/{number}")\ndef book(number:int): return hug.heading("Book")\n',
            "book",
        )
        self.assertIn("source_only", w.draft.opened)
        self.visible(2)
        self.assertFalse(self.tabs.isTabEnabled(1))
        self.assertTrue(w.inspector.isVisible())
        self.tabs.setFocus()
        self.alt(2)
        self.visible(2)
        w.resize(1100, 650)
        self.app.processEvents()
        self.assertFalse(w.canvas.isVisible())
        self.assertTrue(w.tree.isVisible())
        self.assertTrue(w.inspector.isVisible())


if __name__ == "__main__":
    unittest.main()
