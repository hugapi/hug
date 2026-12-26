"""Recover a stale input without loading the old value into the preview."""

import json
import sys
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

from hug_studio.desktop import Studio

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop
import qt_examples
import qt_options


class Repair(qt_options.StudioCase):
    press = qt_examples.Examples.press
    approve = qt_examples.Examples.approve
    dialog = qt_examples.Examples.dialog
    saved = qt_examples.Examples.saved

    def test_rename_and_review_undo_redo(self):
        self.project(qt_examples.SHIPPING)
        self.path = self.root / "app.home.examples.json"
        source = qt_examples.ZERO | {"inputs": {"mass": 0, "international": False}}
        original = json.dumps({"version": 1, "cases": [source]}).encode()
        self.files[self.path.name] = original
        self.path.write_bytes(original)
        w = self.window = Studio(self.session)
        self.addCleanup(qt_desktop.Desktop.retire, w)
        w.watch.stop()
        w.show()
        self.wait(lambda: w.draft and w.selection and not w.pending)
        self.panel = w.examples
        self.assertFalse(self.panel.load.isVisible())
        d = self.dialog(self.panel.repair)
        self.press(d.review)
        self.assertIn("required field", d.problem.text())
        self.assertFalse(d.approve.isVisible())
        d.moves["mass"].setCurrentText("weight")
        self.press(d.review)
        self.assertIn('"weight": 0', d.diff.toPlainText())
        self.unchanged()
        self.saved(d, qt_examples.ZERO)
        self.assertTrue(self.panel.load.isVisible())
        d = self.dialog(self.panel.reverse)
        self.assertEqual(self.saved(d, source), original)
        self.assertTrue(self.panel.repair.isVisible())
        self.saved(self.dialog(self.panel.reverse), qt_examples.ZERO)
        self.assertIsNone(QApplication.activeModalWidget())
        self.unchanged()


if __name__ == "__main__":
    unittest.main()
