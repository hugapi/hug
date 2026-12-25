"""Visit typed page links in a native window, keeping each draft with its book."""

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._async import AsyncBridge
from hug._registry import bindings

BOOKS = """
import hug

opened = []
saved = []

def history(title: str):
    saved.append((7, title))

def gardens(title: str):
    saved.append((8, title))

@hug.page("/")
def home():
    return hug.column(
        hug.heading("Library"),
        hug.link("History", book, book_id=7),
        hug.link("Gardens", book, book_id=8),
        hug.link("Other", book, book_id=9),
        hug.link("Help", help_page),
    )

@hug.page("/books/{book_id}")
def book(book_id: int):
    opened.append((type(book_id), book_id))
    return hug.column(
        hug.heading(f"Book {book_id}"),
        hug.form({7: history, 8: gardens}[book_id], key="rename", button="Save"),
        hug.link("Library", home),
    )

@hug.page("/help")
def help_page():
    return hug.heading("Help")
"""


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class DesktopDestinations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from PySide6.QtCore import Qt, QThreadPool
        from PySide6.QtTest import QTest

        from hug import _desktop_navigation

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.qt = QtWidgets
        cls.pool = QThreadPool.globalInstance()
        cls.key = Qt.Key
        cls.keys = QTest
        cls.navigation = _desktop_navigation

    def show(self, source):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "library.py"
        path.write_text(source, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("library", path)
        module = importlib.util.module_from_spec(spec)
        self.enterContext(patch.dict(sys.modules, {spec.name: module}))
        spec.loader.exec_module(module)
        self.window = self.navigation.build_site(
            bindings(module), None, self.enterContext(AsyncBridge())
        )
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.close)
        self.addCleanup(self.pool.waitForDone, 5000)
        self.window.show()
        self.app.processEvents()
        return module

    def click(self, label):
        (button,) = [
            b
            for b in self.window.findChildren(self.qt.QPushButton)
            if b.isVisible() and b.text() == label
        ]
        self.assertTrue(button.isEnabled())
        button.setFocus()
        self.keys.keyClick(button, self.key.Key_Space)
        if not self.window.isEnabled():
            self.assertTrue(self.pool.waitForDone(5000))
            self.app.processEvents()
            self.assertTrue(self.window.isEnabled())
        return button

    def title(self):
        (entry,) = [
            e
            for e in self.window.findChildren(self.qt.QLineEdit, "title")
            if e.isVisible()
        ]
        return entry

    def test_two_drafts_and_a_write_stay_with_their_typed_resource(self):
        module = self.show(BOOKS)
        self.assertEqual(module.opened, [])
        self.assertEqual(self.click("History").objectName(), "link.page")
        self.assertEqual(self.window.windowTitle(), "Book 7")
        self.keys.keyClicks(self.title(), "First draft")
        self.click("Library")
        self.click("Gardens")
        self.assertEqual(self.title().text(), "")
        self.keys.keyClicks(self.title(), "Second draft")
        self.click("Back")
        self.click("History")
        self.assertEqual(self.title().text(), "First draft")
        save = self.click("Save")
        self.assertTrue(self.pool.waitForDone(5000))
        self.app.processEvents()
        self.assertTrue(save.isEnabled())
        self.assertEqual(module.saved, [(7, "First draft")])
        self.click("Library")
        self.click("Gardens")
        self.assertEqual(self.title().text(), "Second draft")
        self.assertEqual(module.opened, [(int, 7), (int, 8)])

    def test_strings_reach_the_page_unchanged_and_reordered_arguments_share_a_page(
        self,
    ):
        module = self.show("""
import hug
opened = []

@hug.page("/")
def home():
    return hug.column(
        hug.link("First", shelf, label="café + tea", path="Desk 3"),
        hug.link("Same", shelf, path="Desk 3", label="café + tea"),
        hug.link("Different", shelf, label="café   tea", path="Desk 3"),
    )

@hug.page("/shelves/{label}/{path}")
def shelf(label: str, *, path: str):
    opened.append((label, path))
    return hug.heading("Shelf")
""")
        for label in ("First", "Same", "Different"):
            self.assertEqual(self.click(label).objectName(), "link.page")
            self.assertEqual(self.window.windowTitle(), "Shelf")
            self.click("Back")
        self.assertEqual(
            module.opened, [("café + tea", "Desk 3"), ("café   tea", "Desk 3")]
        )

    def test_limit_refuses_new_resource_without_evicting_drafts_or_fixed_links(self):
        self.enterContext(patch.object(self.navigation, "_MAX_DYNAMIC_PAGES", 2))
        module = self.show(BOOKS)
        for page in ("History", "Gardens"):
            self.click(page)
            self.title().setText(page)
            self.click("Back")
        self.click("Other")
        status = self.window.findChild(self.qt.QLabel, "navigationStatus")
        self.assertTrue(status.isVisible())
        self.assertIn("Page limit", status.text())
        self.assertEqual(self.window.windowTitle(), "Library")
        self.click("Help")
        self.assertFalse(status.isVisible())
        self.click("Back")
        for page in ("History", "Gardens"):
            self.click(page)
            self.assertEqual(self.title().text(), page)
            self.click("Back")
        self.assertEqual(module.opened, [(int, 7), (int, 8)])

    def test_guarded_destination_unavailable_without_calling_provider(self):
        module = self.show("""
import hug
calls = []
def identify(request):
    calls.append("provider")
    return "Ada"

@hug.page("/private/{number}", provide={"_actor": identify})
def private(number: int, *, _actor):
    calls.append("factory")
    return hug.heading("Restricted")

@hug.page("/")
def home():
    return hug.link("Members", private, number=123456)
""")
        button = self.window.findChild(self.qt.QPushButton, "link.unavailable")
        self.assertFalse(button.isEnabled())
        self.assertNotIn("123456", button.accessibleName())
        button.click()
        self.assertEqual(module.calls, [])

    def test_unregistered_ambiguous_and_template_pages_never_open(self):
        for registration in (
            "",
            '@hug.page("/a")\n@hug.page("/b")',
            '@hug.page("/help", template="help.html")',
        ):
            with (
                self.subTest(registration=registration),
                self.assertRaisesRegex(ValueError, "hug.link"),
            ):
                self.show(f"""
import hug
{registration}
def destination():
    raise AssertionError("must never run")

@hug.page("/")
def home():
    return hug.link("Open", destination)
""")
