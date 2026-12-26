"""Keyboard-only browsing on the native editor pipe."""

import os
import sys
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from hug_studio.library import LibraryWindow
from hug_studio.session import Session

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_library_runtime import build, snapshot
from test_runtime import HUG, SCRIPTS, SUFFIX, Project, protocol_args, source_argument


class NativeLibrary(Project):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def ready(self, failed=False):
        for _ in range(500):
            if self.window.job is None:
                break
            QTest.qWait(10)
        self.assertIsNone(self.window.job)
        if failed:
            self.assertIsNone(self.window.data)
        else:
            self.assertIsNotNone(
                self.window.data, self.window.statusBar().currentMessage()
            )

    def open(self, f):
        self.addCleanup(self.check_source, f, snapshot(f.source))
        root = source_argument(f.source)
        session = self.enterContext(
            Session(
                SCRIPTS / ("hug-studio" + SUFFIX),
                [
                    "--project",
                    root,
                    "--library",
                    "parcel_ledger.calculate_shipping",
                    "--library-root",
                    root,
                    "--library-kind",
                    "project",
                    "--hug",
                    str(HUG),
                    *protocol_args(),
                ],
                native=True,
            )
        )
        self.window = w = LibraryWindow(session)
        self.addCleanup(w.close)
        w.show()
        self.ready()
        return w

    def check_source(self, f, before):
        self.assertEqual(snapshot(f.source), before)
        self.assertEqual(f.imports() + f.calls(), [])

    def test_search_reexport_and_browse(self):
        w = self.open(build(self.project))
        self.assertIn("parcel_ledger.rates.parcel.quote", w.details.toPlainText())
        self.assertIn("float", w.details.toPlainText())
        self.assertIn("Inferred type · bool", w.details.toPlainText())
        for term in ("rates", "letters", "sheets"):
            w.search.clear()
            QTest.keyClicks(w.search, term)
            QTest.keyClick(w.search, Qt.Key.Key_Return)
            self.ready()
        self.assertEqual(w.heading.text(), "parcel_ledger.rates.letters.quote")
        self.assertIn("sheets", w.details.toPlainText())
        QTest.keyClick(w.results, Qt.Key.Key_Up, Qt.AltModifier)
        self.ready()
        self.assertEqual(w.data["module"], "parcel_ledger.rates")
        self.assertEqual(w.search.text(), "letters")
        self.assertEqual(w.current()["name"], "parcel_ledger.rates.letters")

    def test_keyboard_results_empty_search_and_reading_details(self):
        w = self.open(build(self.project))
        QTest.keyClicks(w.search, "no_match_here")
        self.assertIn("No matches", w.search.accessibleDescription())
        self.assertIn("Escape", w.details.toPlainText())
        QTest.keyClick(w.search, Qt.Key_Escape)
        self.assertEqual(w.search.text(), "")
        QTest.keyClicks(w.search, "shipping")
        QTest.keyClick(w.search, Qt.Key_Down)
        self.assertTrue(w.results.hasFocus())
        self.assertEqual(w.current()["name"], "calculate_shipping")
        QTest.keyClick(w.results, Qt.Key_Up)
        self.assertTrue(w.search.hasFocus())
        self.assertEqual(w.search.selectedText(), "shipping")
        QTest.keyClick(w.search, Qt.Key_Down)
        QTest.keyClick(w.results, Qt.Key_Return)
        self.assertTrue(w.details.hasFocus())
        self.assertTrue(w.details.isReadOnly())
        self.assertEqual(
            w.details.accessibleDescription(), "parcel_ledger.calculate_shipping"
        )
        w.refresh.trigger()
        self.ready()
        self.assertTrue(w.details.hasFocus())
        self.assertEqual(w.current()["name"], "calculate_shipping")
        QTest.keyClick(w.details, Qt.Key_F, Qt.ControlModifier)
        self.assertTrue(w.search.hasFocus())

    def test_failed_child_can_retry_or_return_to_parent_without_stale_details(self):
        f = build(self.project)
        w = self.open(f)
        child = f.package / "dispatch.py"
        original = child.read_bytes()
        w.search.setText("dispatch")
        try:
            child.unlink()
            QTest.keyClick(w.search, Qt.Key_Return)
            self.ready(failed=True)
            self.assertEqual(w.results.count(), 0)
            self.assertFalse(w.search.isEnabled() or w.find.isEnabled())
            self.assertTrue(w.details.hasFocus() and w.parent_action.isEnabled())
            self.assertIn("Could not read", w.heading.accessibleName())
            self.assertIn("parcel_ledger.dispatch", w.details.toPlainText())
            self.assertIn("Refresh to retry", w.details.toPlainText())
            self.assertNotIn("calculate_shipping", w.details.toPlainText())
            QTest.keyClick(w.details, Qt.Key_Up, Qt.AltModifier)
            self.ready()
            self.assertEqual(w.data["module"], "parcel_ledger")
            self.assertIn("No matches", w.search.accessibleDescription())
        finally:
            child.write_bytes(original)
        w.refresh.trigger()
        self.ready()
        self.assertTrue(w.search.hasFocus())
        QTest.keyClick(w.search, Qt.Key_Return)
        self.ready()
        self.assertEqual(w.data["module"], "parcel_ledger.dispatch")

    def test_failed_refresh_clears_alias_and_retries_the_same_module(self):
        f = build(self.project)
        w = self.open(f)
        root = f.package / "__init__.py"
        original = root.read_bytes()
        try:
            root.write_bytes(original.replace(b".rates.parcel", b".rates.letters"))
            w.refresh.trigger()
            self.ready(failed=True)
            self.assertIn("changed origin", w.details.toPlainText())
            self.assertFalse(w.parent_action.isEnabled())
            self.assertTrue(w.refresh.isEnabled())
        finally:
            root.write_bytes(original)
        w.refresh.trigger()
        self.ready()
        self.assertEqual(w.current()["origin"], "parcel_ledger.rates.parcel.quote")

    def test_unbroken_qualified_names_keep_both_panes_usable(self):
        f = build(self.project)
        module = "rate_" + "x" * 86
        call = "price_" + "y" * 180
        (f.package / (module + ".py")).write_text(
            f"def {call}(count:int): return count\n"
        )
        w = self.open(f)
        w.resize(640, 480)
        w.search.setText(module)
        QTest.keyClick(w.search, Qt.Key_Return)
        self.ready()
        QTest.keyClick(w.search, Qt.Key_Down)
        QTest.keyClick(w.results, Qt.Key_Return)
        self.app.processEvents()
        target = f"parcel_ledger.{module}.{call}"
        self.assertLessEqual(w.width(), 640)
        self.assertGreater(w.results.width(), 100)
        self.assertGreater(w.details.width(), 100)
        self.assertEqual(w.heading.accessibleName(), target)
        self.assertIn(target, w.details.toPlainText())
        self.assertEqual(w.results.currentItem().text(), call)


if __name__ == "__main__":
    unittest.main()
