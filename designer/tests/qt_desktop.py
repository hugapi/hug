"""Installed desktop checks. Use an isolated Qt offscreen display."""

import os
import subprocess
import sys
import sysconfig
import tempfile
import time
import unittest
from pathlib import Path

from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLineEdit, QPlainTextEdit

from hug_studio.desktop import Studio
from hug_studio.session import Session

BIN = Path(sysconfig.get_path("scripts"))
SUFFIX = ".exe" if os.name == "nt" else ""
CLI = BIN / ("hug" + SUFFIX)
ROOT = Path(__file__).resolve().parents[2]
MARKER = b'from pathlib import Path\nPath(__file__).with_name("imported").touch()\n'


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication(["studio-test"])

    def wait(self, predicate):
        until = time.monotonic() + 6
        while time.monotonic() < until:
            self.app.processEvents()
            if predicate():
                return
            QTest.qWait(15)
        self.fail(self.window.statusBar().currentMessage())

    def open(self, example, name):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_runtime import source_argument

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "file.py"
        self.original = MARKER + (ROOT / "examples" / example).read_bytes()
        self.path.write_bytes(self.original)
        tag = subprocess.check_output([CLI, "--protocol"], text=True).strip()
        args = [
            "--source",
            source_argument(self.path),
            "--function",
            name,
            "--hug",
            str(CLI),
            "--hug-protocol",
            tag,
        ]
        self.session = self.enterContext(
            Session(BIN / ("hug-studio" + SUFFIX), args, native=True)
        )
        w = self.window = Studio(self.session)
        w.show()
        self.addCleanup(w.hide)
        self.wait(lambda: w.draft and w.selection)
        self.assertFalse((root / "imported").exists())
        self.assertFalse(
            any(
                "WebEngine" in o.metaObject().className()
                for o in w.findChildren(QObject)
            )
        )
        self.assertFalse(any("WebEngine" in name for name in sys.modules))
        return w

    def type_text(self, key, text):
        box = self.window.inspector.widget().findChild(QLineEdit, "prop-" + key)
        self.assertIsNotNone(box)
        box.setFocus()
        box.selectAll()
        QTest.keyClicks(box, text)
        self.wait(
            lambda: not self.window.preview_timer.isActive() and not self.window.pending
        )

    def review(self, value, accept=True):
        w = self.window
        w.review_action.trigger()
        self.wait(lambda: self.app.activeModalWidget() is not None)
        dialog = self.app.activeModalWidget()
        try:
            diff = dialog.findChild(QPlainTextEdit)
            self.assertIn(value, diff.toPlainText())
            self.assertTrue(diff.isReadOnly())
            buttons = dialog.findChild(QDialogButtonBox)
            self.assertTrue(
                buttons.button(QDialogButtonBox.StandardButton.Cancel).isDefault()
            )
        except BaseException:
            dialog.reject()
            raise
        if accept:
            buttons.button(QDialogButtonBox.StandardButton.Save).click()
        else:
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
        self.wait(lambda: not w.saving)

    def project(self, root):
        args = [
            "--project",
            str(root),
            "--hug",
            str(CLI),
            "--hug-protocol",
            subprocess.check_output([CLI, "--protocol"], text=True).strip(),
        ]
        self.session = self.enterContext(Session(BIN / ("hug-studio" + SUFFIX), args))
        w = self.window = Studio(self.session)
        w.show()
        self.addCleanup(w.hide)
        return w

    def test_typed_function_recovery_and_location(self):
        from PySide6.QtWidgets import QCheckBox

        from hug_studio.recovery import Recovery

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        stage = root / (".guibuilder-" + "a" * 32 + ".tmp")
        stage.write_bytes(b"opaque data")
        w = self.project(root)
        self.wait(lambda: isinstance(self.app.activeModalWidget(), Recovery))
        self.assertFalse(w.function_action.isEnabled())
        guide = self.app.activeModalWidget()
        self.assertIn(stage.name, guide.steps.toPlainText())
        self.assertNotIn("opaque data", guide.steps.toPlainText())
        backup = Path(self.enterContext(tempfile.TemporaryDirectory())) / stage.name
        stage.rename(backup)
        guide.refresh.click()
        self.wait(w.function_action.isEnabled)
        w.function_action.trigger()
        dialog = self.app.activeModalWidget()
        dialog.primary.click()
        self.wait(lambda: dialog.steps.currentIndex() == 1)
        dialog.acknowledge.click()
        dialog.primary.click()
        self.wait(lambda: w.draft and not w.pending)
        path = root / "actions.py"
        original = path.read_bytes()
        self.assertIn(b"raise NotImplementedError", original)
        w.source_action.trigger()
        self.wait(lambda: self.app.activeModalWidget() is not None)
        source = self.app.activeModalWidget()
        location = source.findChild(QLineEdit)
        self.assertEqual(location.text(), "actions.py:1")
        self.assertTrue(location.isReadOnly())
        source.reject()
        for removing in (True, False):
            w.reverse_function.trigger()
            self.wait(lambda: self.app.activeModalWidget() is not None)
            review = self.app.activeModalWidget()
            review.findChild(QCheckBox).click()
            review.findChild(QDialogButtonBox).button(
                QDialogButtonBox.StandardButton.Save
            ).click()
            self.wait(lambda: not w.saving and not w.pending)
            self.assertEqual(path.exists(), not removing)
        self.assertEqual(path.read_bytes(), original)
        revised = original.replace(
            b"raise NotImplementedError", b"return weight * 1.25"
        )
        path.write_bytes(revised)
        w.reverse_function.trigger()
        self.wait(lambda: not w.saving and not w.pending)
        self.assertIsNone(self.app.activeModalWidget())
        self.assertEqual(path.read_bytes(), revised)
        self.assertEqual(backup.read_bytes(), b"opaque data")

    def test_function_and_page(self):
        from PySide6.QtWidgets import QCheckBox

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        w = self.project(root)
        self.wait(w.function_action.isEnabled)
        w.function_action.trigger()
        dialog = self.app.activeModalWidget()
        dialog.pair.click()
        dialog.page.path.setText("shipping.py")
        dialog.primary.click()
        self.wait(lambda: dialog.steps.currentIndex() == 1)
        self.assertFalse(list(root.iterdir()))
        dialog.acknowledge.click()
        dialog.primary.click()
        self.wait(lambda: w.draft and not w.pending)
        self.assertEqual(w.draft.opened["name"], "calculate_shipping")
        contents = {p.name: p.read_bytes() for p in root.iterdir()}
        self.assertEqual(set(contents), {"actions.py", "shipping.py"})
        for removing in (True, False):
            w.reverse_function.trigger()
            self.wait(lambda: self.app.activeModalWidget() is not None)
            review = self.app.activeModalWidget()
            checkbox = review.findChild(QCheckBox)
            self.assertIn("both", checkbox.text())
            changes = next(
                c.toPlainText()
                for c in review.findChildren(QPlainTextEdit)
                if c.accessibleName() == "Python changes"
            )
            self.assertIn("actions.py", changes)
            self.assertIn("shipping.py", changes)
            checkbox.click()
            review.findChild(QDialogButtonBox).button(
                QDialogButtonBox.StandardButton.Save
            ).click()
            self.wait(lambda: not w.saving and not w.pending)
            self.assertEqual(
                {p.name: p.read_bytes() for p in root.iterdir()},
                {} if removing else contents,
            )

    def test_public_page(self):
        from PySide6.QtWidgets import QCheckBox

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        w = self.project(root)
        self.wait(lambda: w.new_action.isEnabled())
        path = root / "app.py"

        def decide(save):
            self.wait(lambda: self.app.activeModalWidget() is not None)
            review = self.app.activeModalWidget()
            changes = review.findChildren(QPlainTextEdit)
            self.assertTrue(any("Neighborhood" in x.toPlainText() for x in changes))
            confirm = review.findChild(QDialogButtonBox).button(
                QDialogButtonBox.StandardButton.Save
            )
            self.assertFalse(confirm.isEnabled())
            if save:
                review.findChild(QCheckBox).click()
                confirm.click()
            else:
                review.reject()
            self.wait(lambda: not w.saving and not w.pending)

        for save in (False, True):
            self.assertFalse(path.exists())
            if not save:
                w.new_action.trigger()
                form = self.app.activeModalWidget()
                form.heading.setText("Neighborhood")
            else:
                self.assertIs(self.app.activeModalWidget(), form)
                self.assertEqual(form.heading.text(), "Neighborhood")
            form.preview.click()
            decide(save)

        original = path.read_bytes()
        self.assertIn(b"Neighborhood", original)
        self.assertEqual(w.draft.opened["name"], "home")
        w.reverse_action.trigger()
        decide(True)
        self.assertFalse(path.exists())
        w.reverse_action.trigger()
        decide(True)
        self.assertEqual(path.read_bytes(), original)

    def test_native_run(self):
        from unittest.mock import patch

        from PySide6.QtWidgets import QCheckBox, QMessageBox, QPushButton

        w = self.open("shipping/file.py", "calculate_shipping")
        marker = self.path.parent / "imported"

        def review(approve, stale=False):
            w.runner.action.trigger()
            self.wait(lambda: self.app.activeModalWidget() is not None)
            dialog = self.app.activeModalWidget()
            self.assertEqual(dialog.windowTitle(), "Run saved Python")
            start = next(
                b for b in dialog.findChildren(QPushButton) if b.text() == "Run app"
            )
            self.assertFalse(start.isEnabled())
            self.assertFalse(marker.exists())
            if approve:
                dialog.findChild(QCheckBox).click()
                if stale:
                    self.path.write_bytes(self.original + b"# external revision\n")
                start.click()
            else:
                dialog.reject()
            self.wait(lambda: not w.runner.busy)

        review(False)
        review(True, True)
        self.assertFalse(marker.exists())
        self.assertIsNone(w.runner.process)
        w.reload()
        self.wait(lambda: not w.pending)
        review(True)
        self.wait(lambda: marker.exists() and w.runner.process)
        self.assertFalse(w.function_action.isEnabled())
        with patch.object(
            QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes
        ):
            w.runner.action.trigger()
        self.wait(lambda: not w.runner.busy and w.runner.process is None)
        self.assertTrue(w.function_action.isEnabled())

    def test_web_round_trip(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_runtime import api, server

        w = self.open("shipping/file.py", "calculate_shipping")
        # Accessibility clients replace text without generating a key event.
        w.inspector.widget().findChild(QLineEdit, "prop-label").setText("Native mass")
        self.wait(
            lambda: (
                w.review_action.isEnabled()
                and not w.preview_timer.isActive()
                and not w.pending
            )
        )
        self.review("Native mass")
        with server(
            self.path.parent,
            CLI,
            "design",
            "--web",
            "--no-open",
            "file.py:calculate_shipping",
            python=sys.executable,
        ) as url:
            doc = api(url, "open", target=0)
            self.assertIn("Native mass", doc["html"])
            edits = doc["overrides"]
            edits["fields"]["weight"]["label"] = "Web mass"
            draft = {"target": 0, "revision": doc["revision"], "overrides": edits}
            review = api(url, "review", **draft)
            api(url, "save", digest=review["digest"], **draft)
        self.wait(lambda: w.rows["weight"].text(0) == "Web mass")
        self.assertFalse(w.draft.dirty)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertFalse((self.path.parent / "imported").exists())

    def test_shipping(self):
        w = self.open("shipping/file.py", "calculate_shipping")
        self.assertEqual(w.selection, "weight")
        self.type_text("label", "Parcel mass")
        self.assertEqual(w.rows["weight"].text(0), "Parcel mass")
        w.undo_action.trigger()
        self.wait(lambda: w.rows["weight"].text(0) == "Weight")
        w.redo_action.trigger()
        self.wait(lambda: w.rows["weight"].text(0) == "Parcel mass")
        toml = self.path.with_suffix(".hug.toml")
        field = w.inspector.widget().findChild(QLineEdit, "prop-label")
        self.wait(field.isVisible)
        field.setFocus()
        self.wait(lambda: w.focusWidget() is field)
        self.review("Parcel mass", False)
        self.wait(
            lambda: (
                w.focusWidget() is not None
                and w.focusWidget().objectName() == "prop-label"
            )
        )
        self.assertFalse(toml.exists())
        self.review("Parcel mass")
        self.assertIn("Parcel mass", toml.read_text())
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertFalse(w.draft.dirty)
        self.assertFalse((self.path.parent / "imported").exists())

    def test_board(self):
        w = self.open("board/board.py", "home")
        w.select("0.0")
        self.type_text("text", "Neighborhood board")
        self.review("Neighborhood board")
        changed = self.original.replace(b"Post board", b"Neighborhood board")
        self.assertEqual(self.path.read_bytes(), changed)
        self.path.write_bytes(changed.replace(b"Neighborhood board", b"Spring board"))
        self.wait(lambda: w.rows["0.0"].text(0) == "Spring board")
        w.select("0.0")
        self.type_text("text", "Local draft")
        self.path.write_bytes(changed)
        self.wait(lambda: w.conflict)
        self.assertFalse(w.review_action.isEnabled())
        self.assertTrue(w.draft.dirty)
        self.assertEqual(self.path.read_bytes(), changed)
        self.assertFalse((self.path.parent / "imported").exists())


if __name__ == "__main__":
    unittest.main()
