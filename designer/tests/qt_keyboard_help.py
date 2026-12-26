"""Run the keyboard guide against installed studio modules and disposable sources."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLabel, QLineEdit

from hug_studio.keyboard_help import KeyboardHelp

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop

KEY = Qt.Key


class Guide(unittest.TestCase):
    wait = qt_desktop.Desktop.wait

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Set QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Use a separate Qt offscreen process.")

    def form(self):
        w = qt_desktop.Desktop.open(self, "shipping/file.py", "calculate_shipping")
        w.watch.stop()
        self.wait(lambda: not w.pending)
        return w

    def guide(self):
        self.wait(lambda: isinstance(self.app.activeModalWidget(), KeyboardHelp))
        guide = self.app.activeModalWidget()
        self.assertTrue(guide.isModal())
        self.addCleanup(self.dismiss)
        self.wait(guide.tabs.tabBar().hasFocus)
        return guide

    def dismiss(self):
        if isinstance(guide := self.app.activeModalWidget(), KeyboardHelp):
            guide.reject()

    def test_help_is_available_before_creating_or_opening_anything(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        w = qt_desktop.Desktop.project(self, root)
        self.wait(lambda: w.ready and not w.pending)
        menu = next(
            item.menu()
            for item in w.menuBar().actions()
            if item.text().replace("&", "") == "Help"
        )
        self.assertIn(w.help_action, menu.actions())
        self.assertEqual(w.help_action.text(), "Keyboard shortcuts and guide")
        self.assertEqual(w.help_action.shortcut(), QKeySequence("F1"))
        with patch.object(self.session, "request", wraps=self.session.request) as pipe:
            w.help_action.trigger()
            guide = self.guide()
            first = guide.tabs.currentWidget()
            words = " ".join(x.text() for x in first.findChildren(QLabel))
            self.assertIn("never runs your Python", words)
            self.assertIn("placeholder", words)
            controls = guide.findChild(QDialogButtonBox)
            controls.button(QDialogButtonBox.StandardButton.Close).click()
            self.wait(lambda: self.app.activeModalWidget() is None)
            pipe.assert_not_called()
        self.assertEqual(list(root.iterdir()), [])

    def test_f1_and_escape_preserve_caret_draft_and_undo_without_any_request(self):
        w = self.form()
        qt_desktop.Desktop.type_text(self, "label", "Unpublished note")
        box = w.inspector.widget().findChild(QLineEdit, "prop-label")
        box.setFocus()
        self.wait(box.hasFocus)
        box.setCursorPosition(4)
        before = w.draft.overrides
        with patch.object(self.session, "request", wraps=self.session.request) as pipe:
            QTest.keyClick(box, KEY.Key_F1)
            guide = self.guide()
            bar = guide.tabs.tabBar()
            for action in (w.review_action, w.source_action, w.runner.action):
                QTest.keySequence(bar, action.shortcut())
                self.assertIs(self.app.activeModalWidget(), guide)
            QTest.keyClick(bar, KEY.Key_Escape)
            self.wait(lambda: self.app.activeModalWidget() is None)
            self.wait(lambda: w.focusWidget() is box)
            self.assertEqual(box.cursorPosition(), 4)
            self.assertFalse(box.hasSelectedText())
            self.assertEqual(w.draft.overrides, before)
            self.assertTrue(w.draft.dirty and w.draft.can_undo)
            self.assertTrue(w.review_action.isEnabled())
            self.assertEqual(w.selection, "weight")
            self.assertEqual(list(self.path.parent.iterdir()), [self.path])
            self.assertEqual(self.path.read_bytes(), self.original)
            pipe.assert_not_called()

    def test_narrow_guide_tabs_scroll_and_use_current_native_bindings(self):
        w = self.form()
        w.resize(360, 380)
        w.review_action.setShortcut("Ctrl+Shift+K")
        w.help_action.trigger()
        guide = self.guide()
        tabs = guide.tabs
        bar = tabs.tabBar()
        iface = QAccessible.queryAccessibleInterface(bar)
        self.assertEqual(iface.role(), QAccessible.Role.PageTabList)
        topics = ("Start", "Navigate", "Pages", "Save and run")
        self.assertEqual(tabs.count(), len(topics))
        for index, name in enumerate(topics):
            if index:
                QTest.keyClick(bar, KEY.Key_Right)
            self.app.processEvents()
            self.assertEqual(tabs.currentIndex(), index)
            page = iface.child(index)
            self.assertEqual(page.role(), QAccessible.Role.PageTab)
            self.assertTrue(page.state().selected)
            self.assertEqual(page.text(QAccessible.Text.Name), name)
            self.assertEqual(tabs.currentWidget().horizontalScrollBar().maximum(), 0)
        save = tabs.currentWidget()
        displayed = [label.text() for label in save.findChildren(QLabel, "key")]
        expected = [w.review_action, w.compare_action, w.reload_action, w.runner.action]
        self.assertEqual(
            displayed,
            [a.shortcut().toString(QKeySequence.NativeText) for a in expected],
        )
        text = " ".join(item.text() for item in save.findChildren(QLabel))
        for phrase in (
            "stay in memory",
            "asks for trust",
            "saved Python",
            "interrupt writes",
        ):
            self.assertIn(phrase, text)
        QTest.keyClick(bar, KEY.Key_Left)
        self.assertEqual(tabs.currentIndex(), 2)
        pages = tabs.currentWidget()
        QTest.keyClick(bar, KEY.Key_Tab)
        self.wait(pages.hasFocus)
        QTest.keyClick(pages, KEY.Key_PageDown)
        self.wait(lambda: pages.verticalScrollBar().value() > 0)
        QTest.keyClick(pages, KEY.Key_Escape)
        self.wait(lambda: self.app.activeModalWidget() is None)

    def test_page_placement_survives_browsing_help(self):
        w = qt_desktop.Desktop.open(self, "board/board.py", "home")
        w.watch.stop()
        self.wait(lambda: not w.pending)
        w.select("0.0")
        w.tree.setFocus()
        w.clip.cut.trigger()
        self.assertTrue(w.clip.moving)
        before = w.clip.source
        self.assertIsNotNone(before)
        with patch.object(self.session, "request", wraps=self.session.request) as pipe:
            QTest.keyClick(w.tree, KEY.Key_F1)
            guide = self.guide()
            guide.tabs.setCurrentIndex(2)
            QTest.keyClick(guide.tabs.tabBar(), KEY.Key_Escape)
            self.wait(lambda: self.app.activeModalWidget() is None)
            self.assertEqual(w.clip.source, before)
            self.assertTrue(w.clip.moving)
            self.assertEqual(self.path.read_bytes(), self.original)
            self.assertFalse((self.path.parent / "imported").exists())
            pipe.assert_not_called()


if __name__ == "__main__":
    unittest.main()
