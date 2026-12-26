"""Manual recovery rehearsals with private markers and the installed Rust scan."""

import difflib
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from hug_studio.recovery import Recovery
from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_recovery_runtime import BUTTON, PRIVATE, STAGE
from test_runtime import HUG, SUFFIX, TRIPWIRE, protocol_args
from test_stub_runtime import SIGNATURE, SOURCE

GROUP = ".guibuilder-" + "a" * 32 + ".recovery"
PAGE = {
    "path": "app.py",
    "name": "estimate",
    "route": "/shipping",
    "heading": "Shipping estimate",
}
TRUSTED = b"""import hug
from actions import calculate_shipping


@hug.page("/shipping")
def estimate():
    form = hug.form(calculate_shipping)
    return hug.column(
        hug.heading("Shipping estimate"),
        form,
    )
"""


class Interrupted(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.backup = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def editor(self):
        args = ["--project", str(self.root), "--hug", str(HUG), *protocol_args()]
        return Session(HUG.with_name("hug-studio" + SUFFIX), args)

    def show(self, names, request):
        dialog = Recovery(None, names, request)
        self.addCleanup(dialog.close)
        dialog.open()
        self.app.processEvents()
        self.assertTrue(dialog.steps.isReadOnly())
        self.assertTrue(dialog.steps.hasFocus())
        self.assertNotIn("private-canary", dialog.steps.toPlainText())
        QTest.keyClick(dialog.steps, Qt.Key.Key_Tab)
        self.assertTrue(dialog.refresh.hasFocus())
        return dialog

    def guide(self, session):
        def request(op, payload, callback):
            self.assertEqual((op, payload), ("rescan", {}))
            try:
                callback(session.request(op, **payload), None)
            except StudioError as error:
                callback(None, str(error))

        return self.show(session.request("project")["recovery"], request)

    def test_complete_a_reviewed_pair_without_replacing_manual_work(self):
        with self.editor() as session:
            proposal = {"signature": SIGNATURE, "page": PAGE}
            review = session.request("stub", mode="review", **proposal)
            self.assertEqual(review["source"], SOURCE)
            patch = review["files"][1]
            self.assertEqual(patch["path"], "app.py")
            expected = difflib.unified_diff(
                [],
                TRUSTED.decode().splitlines(True),
                fromfile="/dev/null",
                tofile="app.py",
            )
            self.assertEqual(patch["diff"], "".join(expected))
            # Simulate an interrupted pair. The recovery record and staged
            # page are deliberately unrelated to the trusted earlier review.
            folder = self.root / GROUP
            folder.mkdir()
            (folder / "review.json").write_bytes(PRIVATE)
            (folder / "1.new").write_bytes(PRIVATE)
            writer = self.root / "actions.py"
            writer.write_text(SOURCE, encoding="utf-8")
            with self.assertRaisesRegex(StudioError, "interrupted"):
                session.request(
                    "stub",
                    mode="save",
                    digest=review["digest"],
                    acknowledged=True,
                    **proposal,
                )

        edited = SOURCE.replace(
            "raise NotImplementedError", "return weight * 1.25"
        ).encode()
        writer.write_bytes(edited)
        other = self.root / "notes.py"
        other.write_bytes(b"# Keep the independent edit.\n")
        with self.editor() as session:
            d = self.guide(session)
            self.assertIn("Grouped saves", d.steps.toPlainText())
            self.assertIn(GROUP, d.steps.toPlainText())
            QTest.keyClick(d.refresh, Qt.Key.Key_Return)
            self.assertTrue(d.isVisible())
            self.assertTrue(d.refresh.hasFocus())
            self.assertFalse((self.root / "app.py").exists())
            current = session.request("open", target=0)
            scope = {"target": 0, "revision": current["revision"]}
            run = session.request("runreview", **scope)
            with self.assertRaisesRegex(StudioError, "interrupted"):
                session.request("run", **scope, trust=True, approval=run["approval"])
            self.assertFalse(session.request("runstatus")["running"])
            # Model a human comparing the project and restoring only the
            # missing page from the reviewed, independent fixture.
            shutil.copytree(self.root, self.backup / "snapshot")
            with (self.root / "app.py").open("xb") as page:
                page.write(TRUSTED)
            folder.rename(self.backup / GROUP)
            QTest.keyClick(d.refresh, Qt.Key.Key_Space)
            self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
            targets = session.request("project")["targets"]
            index = next(i for i, t in enumerate(targets) if t["name"] == "estimate")
            self.assertEqual(
                session.request("open", target=index)["page"]["route"], "/shipping"
            )
            self.assertEqual(writer.read_bytes(), edited)
            self.assertEqual(other.read_bytes(), b"# Keep the independent edit.\n")
            self.assertEqual((self.root / "app.py").read_bytes(), TRUSTED)
            self.assertEqual((self.backup / GROUP / "1.new").read_bytes(), PRIVATE)

    def test_preserve_a_newer_title_and_require_a_fresh_review(self):
        source = TRIPWIRE.replace(b"Path(", b"Path(__file__).with_name(")
        path = self.root / "file.py"
        path.write_bytes(source)
        stage = self.root / STAGE
        settings = path.with_suffix(".hug.toml")
        with self.editor() as session:

            def review():
                current = session.request("open", target=0)
                draft = {
                    "target": 0,
                    "revision": current["revision"],
                    "overrides": current["overrides"] | BUTTON,
                }
                return draft | {"digest": session.request("review", **draft)["digest"]}

            stale = review()
            stage.write_bytes(PRIVATE)
            with self.assertRaisesRegex(StudioError, "interrupted"):
                session.request("save", **stale)
            d = self.guide(session)
            self.assertIn("Temporary files", d.steps.toPlainText())
            self.assertIn(STAGE, d.steps.toPlainText())
            self.assertFalse(settings.exists())
            hand = b'# Author note\n[calculate_shipping]\ntitle="Local quote"\n'
            settings.write_bytes(hand)
            stage.rename(self.backup / STAGE)
            QTest.keyClick(d.refresh, Qt.Key.Key_Space)
            self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
            with self.assertRaises(StudioError):
                session.request("save", **stale)
            self.assertEqual(settings.read_bytes(), hand)
            saved = session.request("save", **review())
            self.assertEqual(saved["overrides"], BUTTON | {"title": "Local quote"})
        self.assertTrue(settings.read_bytes().startswith(hand))
        self.assertEqual(path.read_bytes(), source)
        self.assertEqual((self.backup / STAGE).read_bytes(), PRIVATE)
        self.assertCountEqual(self.root.iterdir(), [path, settings])

    def test_incomplete_or_late_scans_cannot_dismiss_the_guide(self):
        replies = []
        d = self.show(
            ["old\n\u202e<b>/" + GROUP, STAGE],
            lambda op, payload, callback: replies.append(callback),
        )
        self.assertIn(r"old\u000a\u202e<b>/", d.steps.toPlainText())
        d.accept()
        self.assertTrue(d.isVisible())
        d.refresh.click()
        self.assertFalse(d.refresh.isEnabled())
        replies.pop()(None, "Check Python syntax.")
        self.assertIn("syntax", d.status.text())
        self.assertIn(GROUP, d.steps.toPlainText())
        d.refresh.click()
        replies.pop()({}, None)
        self.assertIn("Could not verify", d.status.text())
        d.refresh.click()
        replies.pop()({"recovery": [STAGE]}, None)
        self.assertNotIn("Grouped saves", d.steps.toPlainText())
        self.assertIn(STAGE, d.steps.toPlainText())
        d.refresh.click()
        QTest.keyClick(d, Qt.Key.Key_Escape)
        replies.pop()({"recovery": []}, None)
        self.assertEqual(d.result(), QDialog.DialogCode.Rejected)


if __name__ == "__main__":
    unittest.main()
