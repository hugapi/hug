"""Native appearance and menu editing against the installed Rust editor."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QPushButton

from hug_studio.session import Session, StudioError
from hug_studio.site import SiteDialog

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_navigation_runtime as stale
from test_runtime import HUG, SUFFIX, protocol_args, source_argument
from test_site_runtime import APP, AUTH, IMPORT, ROUTES, SITE, STYLED

KEY = Qt.Key


class Site(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def start(self, source=APP, *, limited=False):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.root / "app.py"
        self.auth = self.root / "auth.py"
        self.auth.write_bytes(AUTH)
        self.path.write_bytes(source)
        args = ["--project", str(self.root)]
        if limited:
            args = ["--source", source_argument(self.path), "--function", "home"]
        self.session = self.enterContext(
            Session(
                HUG.with_name("hug-studio" + SUFFIX),
                [*args, "--hug", str(HUG), *protocol_args()],
                native=True,
            )
        )
        self.targets = {
            t["name"]: i
            for i, t in enumerate(self.session.request("project")["targets"])
        }
        return self.open_page()

    def open_page(self, name="home"):
        self.target = self.targets[name]
        self.doc = self.session.request("open", target=self.target)
        d = SiteDialog(None, self.doc)
        self.addCleanup(self.dispose, d)
        d.open()
        self.app.processEvents()
        return d

    def dispose(self, dialog):
        dialog.close()
        dialog.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def check_disk(self, source, auth=AUTH):
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()},
            {"app.py": source, "auth.py": auth},
        )

    def manage(self, d, mode="review", **options):
        return self.session.request(
            "manage",
            target=self.target,
            revision=self.doc["revision"],
            mode=mode,
            operation=d.operation(),
            **options,
        )

    def save(self, d, review):
        return self.manage(d, "save", digest=review["digest"], acknowledged=True)

    def button(self, dialog, title):
        [button] = [
            b
            for b in dialog.findChildren(QPushButton)
            if b.text().replace("&", "") == title
        ]
        return button

    def test_keyboard_menu_then_review_guarded_disclosure_and_save(self):
        d = self.start()
        self.assertIsNone(d.operation()["site"])
        self.assertEqual(self.doc["site_routes"], ROUTES)
        self.assertFalse(d.destination.isEditable())
        self.assertFalse(d.review.isEnabled())
        self.assertTrue(d.classic.hasFocus())
        QTest.keyClick(d.classic, KEY.Key_Space)
        for control in (
            self.button(d, "Default style"),
            d.accent,
            d.pick,
            d.typography,
            d.spacing,
            d.links,
            d.destination,
        ):
            QTest.keyClick(self.app.focusWidget(), KEY.Key_Tab)
            self.assertTrue(control.hasFocus())

        for label, path in SITE["navigation"]:
            self.assertTrue(d.destination.hasFocus())
            self.assertFalse(d.add.isEnabled())
            QTest.keyClick(d.destination, KEY.Key_Down)
            self.assertEqual(d.destination.currentData(), path)
            if path == "/studio":
                self.assertIn("Guarded", d.destination.currentText())
            QTest.keyClick(d.destination, KEY.Key_Tab)
            self.assertTrue(d.add.hasFocus())
            QTest.keyClick(d.add, KEY.Key_Space)
            self.assertTrue(d.title.hasFocus())
            self.assertEqual(d.destination.findData(path), -1)
            QTest.keyClicks(d.title, label)
            QTest.keyClick(d.title, KEY.Key_Tab)
        self.assertIn("/studio", d.review.accessibleDescription())
        self.assertIn("Everyone", d.status.text())
        self.assertEqual(d.links.currentItem().text(2), "Guarded")
        self.assertEqual(d.operation(), {"kind": "site", "site": SITE})
        QTest.keyClick(d.destination, KEY.Key_Tab)
        self.assertTrue(d.review.hasFocus())
        QTest.keyClick(d.review, KEY.Key_Return)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertNotIn("site", self.doc)
        review = self.manage(d)
        self.assertIn("/studio is visible to all visitors", " ".join(review["review"]))
        self.assertEqual(review["site"], SITE)
        self.assertIn("hug.site(", review["diff"])
        self.check_disk(APP)
        self.save(d, review)
        self.check_disk(STYLED)
        reopened = self.open_page("studio")
        self.assertEqual(reopened.operation(), d.operation())
        self.assertFalse(reopened.review.isEnabled())
        self.check_disk(STYLED)

    def test_reorder_defaults_restore_and_remove(self):
        d = self.start(STYLED)
        d.down.click()
        self.assertTrue(d.links.hasFocus())
        self.assertEqual(d.title.text(), "Portfolio")
        self.assertEqual(d.operation()["site"]["navigation"][1], ["Portfolio", "/"])
        d.up.click()
        self.assertFalse(d.review.isEnabled())
        self.button(d, "Default style").click()
        self.assertEqual(
            d.operation()["site"], dict(SITE, accent=None, font=None, spacing=None)
        )
        d.remove.click()
        self.assertEqual(d.title.text(), "Shows & classes")
        self.assertEqual(d.operation()["site"]["navigation"], SITE["navigation"][1:])
        self.button(d, "Clear site").click()
        self.assertIsNone(d.operation()["site"])
        self.button(d, "Restore saved").click()
        self.assertEqual(d.operation()["site"], SITE)
        self.assertEqual(self.doc["site"], SITE)
        self.button(d, "Clear site").click()
        self.assertIn("Remove", d.status.text())
        review = self.manage(d)
        self.check_disk(STYLED)
        self.save(d, review)
        self.check_disk(APP)

    def test_repair_keeps_label_position_and_refuses_concurrent_write(self):
        d = self.start(stale.APP)
        self.assertTrue(d.links.hasFocus())
        self.assertEqual(d.links.currentItem().text(2), "Missing")
        self.assertFalse(d.review.isEnabled())
        self.assertIn("Replace", d.status.text())
        d.accept()
        self.assertTrue(d.isVisible())
        self.assertEqual(d.destination.currentText(), "Choose a page")
        d.destination.setCurrentIndex(1)
        self.assertEqual(d.destination.currentData(), "/archive")
        d.replace.click()
        self.assertTrue(d.title.hasFocus())
        self.assertEqual(d.operation()["site"], stale.FIX)
        self.assertFalse(d.destination.isEnabled())
        review = self.manage(d)
        self.assertIn("missing destinations", " ".join(review["review"]))
        elsewhere = stale.APP + b"# independent change\n"
        self.path.write_bytes(elsewhere)
        with self.assertRaises(StudioError):
            self.save(d, review)
        self.check_disk(elsewhere)
        d.close()
        fresh = self.open_page()
        fresh.destination.setCurrentIndex(1)
        fresh.replace.click()
        self.save(fresh, self.manage(fresh))
        self.check_disk(stale.EXPECTED + b"# independent change\n")

    def test_empty_declaration_requires_explicit_removal(self):
        source = APP.replace(IMPORT, IMPORT + b"hug.site()\r\n")
        d = self.start(source)
        self.assertFalse(d.review.isEnabled())
        self.assertEqual(d.operation()["site"], self.doc["site"])
        self.button(d, "Clear site").click()
        self.assertTrue(d.review.isEnabled())
        self.assertIsNone(d.operation()["site"])
        self.button(d, "Restore saved").click()
        self.assertFalse(d.review.isEnabled())
        self.check_disk(source)

    def test_partial_selection_cannot_remove_unseen_links(self):
        d = self.start(STYLED, limited=True)
        self.assertIn("full file", d.status.text())
        self.assertFalse(self.button(d, "Clear site").isEnabled())
        self.assertFalse(d.review.isEnabled())
        self.assertFalse(d.title.isEnabled())
        self.assertEqual(d.operation()["site"], SITE)
        QTest.keyClick(d, KEY.Key_Escape)
        self.assertEqual(d.result(), QDialog.DialogCode.Rejected)
        self.check_disk(STYLED)

    def test_labels_local_colors_and_installed_contrast_check(self):
        d = self.start(STYLED)
        for invalid in (" ", "  Shows  & classes "):
            d.title.setText(invalid)
            self.assertFalse(d.review.isEnabled())
            self.assertIn("distinct", d.status.text())
        d.title.setText("First page")
        d.accent.setText("url(https://example.invalid)")
        self.assertFalse(d.review.isEnabled())
        self.assertIn("six-digit", d.status.text())
        d.accent.setText("#ffffff")
        with self.assertRaisesRegex(StudioError, "darker"):
            self.manage(d)

        def pick():
            dialog = self.app.activeModalWidget()
            dialog.setCurrentColor(QColor("#225e98"))
            dialog.accept()

        QTimer.singleShot(10, pick)
        d.pick.click()
        self.assertEqual(d.accent.text(), "#225e98")
        d.typography.setCurrentText("Mono")
        d.spacing.setCurrentText("Compact")
        review = self.manage(d)
        self.assertEqual(
            review["site"],
            dict(
                SITE,
                accent="#225e98",
                font="mono",
                spacing="compact",
                navigation=[["First page", "/"], *SITE["navigation"][1:]],
            ),
        )
        self.auth.write_bytes(AUTH + b"# changed\n")
        with self.assertRaises(StudioError):
            self.save(d, review)
        self.check_disk(STYLED, AUTH + b"# changed\n")


if __name__ == "__main__":
    unittest.main()
