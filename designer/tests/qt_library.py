"""Keyboard-only browsing on the native editor pipe."""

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
        cls.app = QApplication.instance() or QApplication([])

    def ready(self):
        for _ in range(500):
            if self.window.job is None:
                break
            QTest.qWait(10)
        self.assertIsNotNone(self.window.data, self.window.statusBar().currentMessage())
        self.assertIsNone(self.window.job)

    def test_search_reexport_and_browse(self):
        f = build(self.project)
        before = snapshot(f.source)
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
        self.assertIn("parcel_ledger.rates.parcel.quote", w.details.toPlainText())
        self.assertIn("float", w.details.toPlainText())
        for term in ("rates", "letters", "sheets"):
            w.search.clear()
            QTest.keyClicks(w.search, term)
            QTest.keyClick(w.search, Qt.Key.Key_Return)
            self.ready()
        self.assertEqual(w.heading.text(), "parcel_ledger.rates.letters.quote")
        self.assertIn("sheets", w.details.toPlainText())
        w.parent_action.trigger()
        self.ready()
        self.assertEqual(w.data["module"], "parcel_ledger.rates")
        self.assertEqual(snapshot(f.source), before)
        self.assertEqual(f.imports() + f.calls(), [])


if __name__ == "__main__":
    unittest.main()
