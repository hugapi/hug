"""Exercise the native new-page dialog and installed pipe with no display or save."""

import os
import subprocess
import sysconfig
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from hug_studio.new_page import NewPage
from hug_studio.session import Session, StudioError

KEY = Qt.Key
BIN = Path(sysconfig.get_path("scripts"))
SUFFIX = ".exe" if os.name == "nt" else ""
CLI = BIN / ("hug" + SUFFIX)
BOARD = Path(__file__).resolve().parents[2] / "examples/board/board.py"
MARKER = b'from pathlib import Path\nPath(__file__).with_name("imported").touch()\n'


class Creation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Run in an offscreen Qt process.")

    def dialog(self, targets):
        d = NewPage(None, targets)
        self.addCleanup(d.close)
        d.show()
        self.app.processEvents()
        return d

    def project(self, source):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "posts.py"
        path.write_bytes(MARKER + source)
        tag = subprocess.check_output(
            [CLI, "--protocol"], text=True, timeout=10
        ).strip()
        args = [
            "--project",
            str(root.resolve()),
            "--hug",
            str(CLI),
            "--hug-protocol",
            tag,
        ]
        session = self.enterContext(Session(BIN / ("hug-studio" + SUFFIX), args))
        return root, session, self.dialog(session.request("project")["targets"])

    def test_keyboard_board_with_explicit_refresh_and_public_columns(self):
        source = BOARD.read_bytes().split(b"@hug.page")[0]
        root, session, d = self.project(source)
        self.assertEqual(
            d.payload()["intent"]["root"]["children"],
            [{"kind": "heading", "level": 1, "text": "Welcome"}],
        )
        self.assertFalse(d.link.isEnabled())
        self.assertFalse(d.columns.isEnabled())
        for control, value in [
            (d.heading, "Neighborhood board"),
            (d.path, "notices.py"),
            (d.name, "notices"),
            (d.route, "/posts"),
            (d.text, "Share a public update."),
        ]:
            self.assertTrue(control.hasFocus())
            control.selectAll()
            QTest.keyClicks(control, value)
            QTest.keyClick(control, KEY.Key_Tab)
        self.assertTrue(d.writer.hasFocus())
        QTest.keyClick(d.writer, KEY.Key_Down)
        QTest.keyClick(d.writer, KEY.Key_Tab)
        self.assertTrue(d.reader.hasFocus())
        QTest.keyClick(d.reader, KEY.Key_Down)
        self.assertFalse(d.preview.isEnabled())
        QTest.keyClick(d.reader, KEY.Key_Tab)
        self.assertTrue(d.columns.hasFocus())
        self.assertEqual(d.columns.text(), "")
        QTest.keyClicks(d.columns, "created, text")
        self.assertTrue(d.preview.isEnabled())
        self.assertIsNone(d.payload()["intent"]["root"]["children"][-1]["refresh_on"])
        QTest.keyClick(d.columns, KEY.Key_Tab)
        self.assertTrue(d.add.hasFocus())
        QTest.keyClick(d.add, KEY.Key_Tab)
        self.assertTrue(d.link.hasFocus())
        QTest.keyClick(d.link, KEY.Key_Space)
        for detail in (
            "Public page",
            "create_post(email, text)",
            "recent_posts",
            "after a successful submission",
        ):
            self.assertIn(detail, d.preview.accessibleDescription())
        QTest.keyClick(d.link, KEY.Key_Tab)
        self.assertTrue(d.preview.hasFocus())
        QTest.keyClick(d.preview, KEY.Key_Return)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(list(root.iterdir()), [root / "posts.py"])
        payload = d.payload()
        self.assertEqual(payload["intent"]["path"], "notices.py")
        page = session.request("create", mode="preview", **payload)["page"]
        self.assertEqual((page["name"], page["route"]), ("notices", "/posts"))
        heading, text, form, table = page["root"]["children"]
        self.assertEqual(heading["properties"]["text"]["value"], "Neighborhood board")
        self.assertEqual(text["properties"]["text"]["value"], "Share a public update.")
        self.assertEqual(form["target"], "create_post")
        self.assertEqual(table["target"], "recent_posts")
        self.assertEqual(table["fields"], ["created", "text"])
        self.assertEqual(
            table["properties"]["refresh_on"]["value"], "create_post_form.success"
        )
        self.assertEqual(list(root.iterdir()), [root / "posts.py"])
        self.assertEqual((root / "posts.py").read_bytes(), MARKER + source)

    def test_scope_and_changing_roles(self):
        item = {
            "file": "posts.py",
            "name": "recent",
            "fields": ["cursor"],
            "table_columns": ["_email", "text", "created"],
        }
        d = self.dialog(
            [
                item,
                dict(
                    item,
                    name="earlier",
                    fields=["year"],
                    filters=["year"],
                    table_columns=[],
                ),
                dict(item, name="post", fields=["text"]),
                dict(item, file="sub/module.py"),
                dict(item, standalone_only=True),
                dict(item, surfaces=["page"]),
                dict(item, removed=True),
            ]
        )
        self.assertEqual(d.writer.count(), 4)
        self.assertEqual(d.reader.count(), 3)
        d.writer.setCurrentIndex(3)
        d.reader.setCurrentIndex(1)
        choices = d.add.menu().actions()
        self.assertEqual([a.text() for a in choices], ["text", "created"])
        choices[1].trigger()
        self.assertFalse(choices[1].isEnabled())
        choices[0].trigger()
        self.assertEqual(d.columns.text(), "created, text")
        d.link.setChecked(True)
        d.reader.setCurrentIndex(2)
        self.assertFalse(d.link.isChecked())
        self.assertFalse(d.preview.isEnabled())
        self.assertEqual(d.columns.text(), "")
        d.reader.setCurrentIndex(1)
        self.assertEqual(d.columns.text(), "created, text")
        for invalid in ("_email", "text, text", "text,", ""):
            d.columns.setText(invalid)
            self.assertFalse(d.preview.isEnabled())
            self.assertIn("public column", d.problem.text())
        d.columns.setText("text")
        d.link.setChecked(True)
        d.writer.setCurrentIndex(0)
        self.assertFalse(d.link.isChecked())
        self.assertFalse(d.link.isEnabled())
        self.assertIsNone(d.payload()["intent"]["root"]["children"][-1]["refresh_on"])

    def test_empty_project_validation_and_cancel(self):
        d = self.dialog([])
        for control, bad in [
            (d.heading, " "),
            (d.path, "../app.py"),
            (d.name, "class"),
            (d.route, "//external"),
        ]:
            original = control.text()
            control.setText(bad)
            self.assertFalse(d.preview.isEnabled())
            self.assertTrue(d.problem.text())
            d.accept()
            self.assertTrue(d.isVisible())
            control.setText(original)
        self.assertTrue(d.preview.isEnabled())
        QTest.keyClick(d, KEY.Key_Escape)
        self.assertEqual(d.result(), QDialog.DialogCode.Rejected)
        self.assertFalse(d.isVisible())

    def test_backend_refuses_a_writer_that_requires_an_account(self):
        source = b"def note(text: str, *, _actor: str): raise AssertionError\n"
        root, session, d = self.project(source)
        d.writer.setCurrentIndex(1)
        self.assertIn("no sign-in provider", d.summary.text())
        with self.assertRaises(StudioError):
            session.request("create", mode="preview", **d.payload())
        d.writer.setCurrentIndex(0)
        page = session.request("create", mode="preview", **d.payload())["page"]
        self.assertEqual(len(page["root"]["children"]), 1)
        self.assertEqual(list(root.iterdir()), [root / "posts.py"])


if __name__ == "__main__":
    unittest.main()
