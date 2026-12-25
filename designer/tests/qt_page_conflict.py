"""Review, denial and retry in a real native page window. Run offscreen."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialogButtonBox,
    QLineEdit,
    QPlainTextEdit,
)

from hug_studio.desktop import Studio
from hug_studio.session import Session

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, SUFFIX, protocol_args, source_argument

BUTTON = QDialogButtonBox.StandardButton
APP = b"""from pathlib import Path
import hug
from auth import identify

Path(__file__).with_name("imported").touch()

def publish(message: str, *, _actor: str):
    raise AssertionError("no calls")

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    editor = hug.form(publish)
    return hug.column(hug.heading("Board"), editor)
"""
AUTH = b"""def identify(request) -> str:
    raise PermissionError
"""
ROUTED = APP.replace(b'@hug.page("/",', b'@hug.page("/news",')


class PageConflict(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Use a separate offscreen Qt process.")
        cls.protocol = protocol_args()

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Qt conflicts "))
        )
        self.page = self.root / "app.py"
        self.provider = self.root / "auth.py"
        self.page.write_bytes(APP)
        self.provider.write_bytes(AUTH)
        args = [
            "--source",
            source_argument(self.page),
            "--function",
            "home",
            "--hug",
            str(HUG),
            *self.protocol,
        ]
        session = self.enterContext(
            Session(
                HUG.with_name("hug-studio" + SUFFIX),
                args,
                native=True,
            )
        )
        self.w = Studio(session)
        self.w.show()
        self.w.watch.stop()  # Drive the real poll explicitly at each boundary.
        self.addCleanup(self.w.hide)
        self.wait(lambda: self.w.draft and not self.w.pending)
        self.assertEqual(self.w.draft.opened["actor"]["name"], "identify")

    def wait(self, ready):
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            self.app.processEvents()
            if ready():
                return
            QTest.qWait(10)
        dialog = self.app.activeModalWidget()
        self.fail(
            (self.w.statusBar().currentMessage(), dialog and dialog.windowTitle())
        )

    def check_files(self, page=APP, provider=AUTH, **extra):
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()},
            {"app.py": page, "auth.py": provider, **extra},
        )

    def command(self, name):
        action = self.w.commands[name]
        self.assertTrue(action.isEnabled())
        action.trigger()
        return self.app.activeModalWidget()

    def review(self, expected):
        self.wait(lambda: self.app.activeModalWidget() and not self.w.pending)
        dialog = self.app.activeModalWidget()
        self.assertTrue(self.w.saving, self.w.statusBar().currentMessage())
        self.assertFalse(self.w.reload_action.isEnabled())
        areas = {
            item.accessibleName(): item for item in dialog.findChildren(QPlainTextEdit)
        }
        diff = areas["Python changes"]
        self.assertTrue(diff.isReadOnly())
        self.assertIn(expected, diff.toPlainText())
        self.assertIn("identify", areas["Access and effects"].toPlainText())
        buttons = dialog.findChild(QDialogButtonBox)
        save = buttons.button(BUTTON.Save)
        self.assertTrue(buttons.button(BUTTON.Cancel).isDefault())
        self.assertFalse(save.isEnabled())
        approval = dialog.findChild(QCheckBox)
        self.assertFalse(approval.isChecked())
        approval.setFocus()
        QTest.keyClick(approval, Qt.Key.Key_Space)
        self.assertTrue(save.isEnabled())
        self.assertFalse(save.isDefault())
        return save

    def route_review(self):
        form = self.command("route")
        form.route.setText("/news")
        form.accept()
        return form, self.review("/news")

    def back(self, form, error=True):
        self.wait(lambda: not self.w.saving and not self.w.pending)
        self.assertIs(self.app.activeModalWidget(), form)
        self.assertEqual(form.review_error.isVisible(), error)
        if error:
            self.assertTrue(form.review_error.text())
            self.assertEqual(
                form.review_error.text(), self.w.statusBar().currentMessage()
            )
        self.assertIsNone(self.w.page_token)

    def test_denied_route_corrected_cancelled_and_reviewed_again(self):
        form = self.command("route")
        form.route.setText("news")
        form.accept()
        self.back(form)
        self.assertIn("route", form.review_error.text())
        self.assertEqual(form.route.text(), "news")
        self.check_files()
        form.route.setText("/news")
        form.accept()
        self.review("/news")
        QTest.keyClick(self.app.activeModalWidget(), Qt.Key.Key_Escape)
        self.back(form, False)
        self.assertEqual(form.route.text(), "/news")
        self.check_files()
        form.accept()
        self.review("/news").click()
        self.wait(lambda: not self.w.saving and not self.w.pending)
        self.assertEqual(self.w.draft.opened["page"]["route"], "/news")
        self.assertTrue(self.w.reverse_page.isEnabled())
        self.check_files(ROUTED)

    def test_provider_changes_during_review_preserve_success_choices(self):
        self.w.select("0.1")
        form = self.command("options")
        form.focus.setCurrentText("message")
        QTest.keyClick(form.clear, Qt.Key.Key_Space)
        wanted = form.operation()
        form.review.click()
        save = self.review('clear_on_success=["message"]')
        changed = AUTH + b"# revised policy\n"
        self.provider.write_bytes(changed)
        save.click()
        self.back(form)
        self.assertEqual(form.operation(), wanted)
        self.assertIn("changed", form.review_error.text())
        self.w.poll()
        self.assertFalse(self.w.pending)
        self.check_files(provider=changed)
        form.review.click()
        self.back(form)
        self.assertEqual(form.operation(), wanted)
        before = self.w.draft.opened["revision"]
        form.reject()
        self.w.poll()
        self.wait(lambda: self.w.draft.opened["revision"] != before)
        self.check_files(provider=changed)

    def test_renamed_during_review_stays_read_only_until_reload_succeeds(self):
        form, save = self.route_review()
        changed = APP.replace(b"def home(", b"def archive(")
        self.page.write_bytes(changed)
        save.click()
        self.back(form)
        self.assertEqual(form.route.text(), "/news")
        form.reject()
        self.w.poll()
        self.wait(lambda: not self.w.pending)
        for attempt in range(2):
            if attempt:
                self.w.reload_action.trigger()
                self.wait(lambda: not self.w.pending)
            self.assertIn("unavailable", self.w.statusBar().currentMessage())
            self.assertIn("Reload", self.w.statusBar().currentMessage())
            self.assertTrue(self.w.conflict)
            self.assertFalse(self.w.inspector.isEnabled())
            self.assertFalse(self.w.commands["route"].isEnabled())
            self.assertFalse(self.w.source_action.isEnabled())
            self.assertTrue(self.w.reload_action.isEnabled())
            self.assertEqual(self.w.draft.opened["name"], "home")
            self.check_files(changed)
        self.w.poll()
        self.assertFalse(self.w.pending)
        self.page.write_bytes(APP)
        self.w.reload_action.trigger()
        self.wait(lambda: not self.w.pending)
        self.assertFalse(self.w.conflict)
        self.assertTrue(self.w.commands["route"].isEnabled())
        self.assertEqual(self.w.draft.opened["page"]["route"], "/")
        self.check_files()

    def test_interrupted_write_stops_save_then_requires_fresh_review(self):
        form, save = self.route_review()
        marker = self.root / (".guibuilder-" + "b" * 32 + ".tmp")
        marker.write_bytes(b"unreviewed partial bytes")
        save.click()
        self.back(form)
        self.assertIn("recovery", form.review_error.text().lower())
        self.assertNotIn("partial bytes", form.review_error.text())
        self.assertEqual(form.route.text(), "/news")
        self.check_files(**{marker.name: b"unreviewed partial bytes"})
        form.reject()
        self.w.recovery_action.trigger()
        self.wait(lambda: self.app.activeModalWidget() and not self.w.pending)
        guide = self.app.activeModalWidget()
        self.assertIn(marker.name, guide.steps.toPlainText())
        self.assertNotIn("partial bytes", guide.steps.toPlainText())
        backup = Path(self.enterContext(tempfile.TemporaryDirectory())) / marker.name
        marker.rename(backup)
        guide.refresh.click()
        self.wait(lambda: self.app.activeModalWidget() is None and not self.w.pending)
        self.check_files()
        _, save = self.route_review()
        save.click()
        self.wait(lambda: not self.w.saving and not self.w.pending)
        self.check_files(ROUTED)
        self.assertEqual(backup.read_bytes(), b"unreviewed partial bytes")

    def test_external_edit_blocks_reviewed_undo_and_preserves_its_direction(self):
        _, save = self.route_review()
        save.click()
        self.wait(lambda: not self.w.saving and not self.w.pending)
        self.check_files(ROUTED)
        token = self.w.page_token
        self.w.reverse_page.trigger()
        undo = self.review("/news")
        changed = ROUTED + b"# hand change\n"
        self.page.write_bytes(changed)
        undo.click()
        self.wait(lambda: not self.w.saving and not self.w.pending)
        self.assertIsNone(self.app.activeModalWidget())
        self.assertIn("changed", self.w.statusBar().currentMessage())
        self.assertEqual(self.w.page_token, token)
        self.assertIn("Undo", self.w.reverse_page.text())
        self.assertTrue(self.w.reverse_page.isEnabled())
        self.check_files(changed)
        self.w.reverse_page.trigger()
        self.wait(lambda: not self.w.pending)
        self.assertFalse(self.w.saving)
        self.assertIsNone(self.app.activeModalWidget())
        self.check_files(changed)

    def test_caption_changed_on_disk_after_review_does_not_replace_local_draft(self):
        self.w.select("0.0")
        field = self.w.inspector.widget().findChild(QLineEdit, "prop-text")
        field.setText("My caption")
        self.wait(lambda: not self.w.preview_timer.isActive() and not self.w.pending)
        self.assertFalse(self.w.commands["route"].isEnabled())
        self.w.review_action.trigger()
        self.wait(lambda: self.app.activeModalWidget() is not None)
        dialog = self.app.activeModalWidget()
        self.assertIn("My caption", dialog.findChild(QPlainTextEdit).toPlainText())
        changed = APP.replace(b"Board", b"Elsewhere")
        self.page.write_bytes(changed)
        dialog.findChild(QDialogButtonBox).button(BUTTON.Save).click()
        self.wait(lambda: not self.w.saving and not self.w.pending)
        self.assertTrue(self.w.draft.dirty)
        self.assertIn("changed", self.w.statusBar().currentMessage())
        self.w.poll()
        self.wait(lambda: self.w.conflict)
        self.assertEqual(self.w.rows["0.0"].text(0), "My caption")
        self.assertFalse(self.w.review_action.isEnabled())
        self.assertFalse(self.w.commands["route"].isEnabled())
        self.check_files(changed)


if __name__ == "__main__":
    unittest.main()
