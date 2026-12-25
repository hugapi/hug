"""Native insertion through the installed, import-free management protocol."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from hug_studio.insert import InsertDialog
from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qt_create import BIN, BOARD, CLI, MARKER, SUFFIX
from test_insert_runtime import APP, AUTH, FORM, TABLE, TASKS, WITH_FORM
from test_runtime import protocol_args

KEY = Qt.Key


class Insertion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def project(self, page="quotes", source=APP):
        root = self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory())
        ).resolve()
        self.before = {
            "app.py": source,
            "auth.py": AUTH,
            "tasks.py": TASKS,
            "posts.py": MARKER + BOARD.read_bytes().split(b"@hug.page")[0],
        }
        for name, content in self.before.items():
            (root / name).write_bytes(content)
        self.addCleanup(self.unchanged)
        args = ["--project", str(root), "--hug", str(CLI), *protocol_args()]
        self.session = self.enterContext(
            Session(BIN / ("hug-studio" + SUFFIX), args, native=True)
        )
        self.targets = self.session.request("project")["targets"]
        self.index = next(i for i, t in enumerate(self.targets) if t["name"] == page)
        self.doc = self.session.request("open", target=self.index)

    def unchanged(self):
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()}, self.before
        )

    def dialog(self, key="0", **changes):
        d = InsertDialog(None, self.doc | changes, key, self.targets)
        self.addCleanup(d.close)
        d.show()
        self.app.processEvents()
        return d

    def review(self, d):
        self.assertTrue(d.review.isEnabled(), d.problem.text())
        return self.session.request(
            "manage",
            operation=d.operation(),
            mode="review",
            target=self.index,
            revision=self.doc["revision"],
        )

    def test_nested_keyboard_placement_and_display_components(self):
        self.project()
        d = self.dialog("0.1.0")
        self.assertTrue(d.kind.hasFocus())
        QTest.keyClick(d.kind, KEY.Key_Down)
        self.assertEqual(d.kind.currentData(), "heading")
        for field in (d.kind, d.group, d.position):
            self.assertTrue(field.hasFocus())
            QTest.keyClick(field, KEY.Key_Tab)
        self.assertTrue(d.text.hasFocus())
        self.assertFalse(d.review.isEnabled())
        QTest.keyClicks(d.text, "Estimates")
        QTest.keyClick(d.text, KEY.Key_Tab)
        self.assertTrue(d.level.hasFocus())
        QTest.keyClick(d.level, KEY.Key_Up)
        QTest.keyClick(d.level, KEY.Key_Tab)
        self.assertTrue(d.review.hasFocus())
        QTest.keyClick(d.review, KEY.Key_Return)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        op = d.operation()
        self.assertEqual((op["parent"], op["index"]), ([1], 1))
        self.assertEqual(
            op["component"], {"kind": "heading", "text": "Estimates", "level": 3}
        )
        self.assertIn('hug.heading("Estimates", level=3)', self.review(d)["diff"])

        d = self.dialog("0.0")
        d.text.setText("Local rates")
        for name in ("Text", "Row", "Column"):
            d.kind.setCurrentText(name)
            self.assertEqual(d.operation()["index"], 1)
            children = self.review(d)["page"]["root"]["children"]
            self.assertEqual(children[1]["kind"], name.lower())
        d.group.setCurrentIndex(1)
        d.position.setCurrentIndex(0)
        self.assertEqual(d.operation()["parent"], [1])
        self.assertEqual(d.operation()["index"], 0)
        QTest.keyClick(d, KEY.Key_Escape)
        self.assertEqual(d.result(), QDialog.DialogCode.Rejected)

    def test_guarded_action_binding_and_stale_review(self):
        self.project("home")
        d = self.dialog("0.0")
        d.kind.setCurrentText("Form")
        self.assertFalse(d.review.isEnabled())
        d.target.setCurrentText("save · tasks.py")
        self.assertEqual(d.target.findText("identify · auth.py"), -1)
        self.assertEqual(d.binding.text(), "save_form")
        for name in ("hug", "_actor", "home", "save", "identify", "try", "x.y"):
            d.binding.setText(name)
            self.assertFalse(d.review.isEnabled())
            d.accept()
            self.assertTrue(d.isVisible())
        d.binding.setText("editor")
        self.assertEqual(d.operation()["component"], FORM)
        self.assertNotIn("actor", d.operation())
        self.assertIn("identify from auth.py", d.review.accessibleDescription())
        self.assertIn("save(text)", d.summary.text())
        d.caption.setText("Add task")
        review = self.review(d)
        self.assertIn('editor = hug.form(save, button="Add task")', review["diff"])
        self.assertIn("auth.identify", " ".join(review["review"]))
        self.before["auth.py"] += b"\n# external change\n"
        (self.root / "auth.py").write_bytes(self.before["auth.py"])
        with self.assertRaises(StudioError):
            self.review(d)

    def test_public_page_cannot_supply_account_or_unknown_function(self):
        self.project()
        sample = {"file": "local.py", "name": "outside", "fields": []}
        self.targets.extend(
            [
                dict(sample, file="../elsewhere.py"),
                dict(sample, file="sub/file.py"),
                dict(sample, file="sub\\file.py"),
                dict(sample, name="_secret"),
                dict(sample, standalone_only=True),
                dict(sample, removed=True),
                dict(sample, surfaces=["cli"]),
            ]
        )
        d = self.dialog()
        d.kind.setCurrentText("Form")
        actions = [d.target.itemData(i)["name"] for i in range(1, d.target.count())]
        for forbidden in ("home", "quotes", "outside", "_secret"):
            self.assertNotIn(forbidden, actions)
        d.target.setCurrentText("save · tasks.py")
        self.assertIn("No access provider", d.summary.text())
        with self.assertRaises(StudioError):
            self.review(d)
        d.target.setCurrentText("create_post · posts.py")
        self.assertIn("create_post(email, text)", d.summary.text())
        self.assertIn("from posts import create_post", self.review(d)["diff"])

    def test_public_columns_are_explicit_and_follow_only_the_selected_reader(self):
        self.project("home", WITH_FORM)
        d = self.dialog("0.1")
        d.kind.setCurrentText("Table")
        self.assertEqual(d.target.findText("create_post · posts.py"), -1)
        d.target.setCurrentText("recent_posts · posts.py")
        self.assertEqual(d.columns.text(), "")
        self.assertFalse(d.review.isEnabled())
        fields = d.add.menu().actions()
        self.assertEqual([a.text() for a in fields], ["text", "created"])
        fields[1].trigger()
        self.assertFalse(fields[1].isEnabled())
        fields[0].trigger()
        self.assertEqual(d.operation()["component"]["columns"], ["created", "text"])
        self.assertIsNone(d.operation()["component"]["refresh_on"])
        d.refresh.setCurrentText("editor.success")
        self.assertIn("after editor succeeds", d.summary.text())
        self.assertIn(
            "Visitors can read created, text.", d.review.accessibleDescription()
        )
        self.assertIn("on load", d.summary.text())
        self.assertNotIn("_email", self.review(d)["diff"])
        d.target.setCurrentText("mine · tasks.py")
        self.assertEqual(d.columns.text(), "")
        self.assertIsNone(d.refresh.currentData())
        self.assertTrue(d.add.isHidden())
        for invalid in ("_email", "text, text", "text,", "class", ""):
            d.columns.setText(invalid)
            self.assertFalse(d.review.isEnabled())
        d.columns.setText("text")
        d.refresh.setCurrentText("editor.success")
        d.rows.setValue(10)
        self.assertEqual(d.operation()["component"], TABLE | {"refresh_every": None})
        review = self.review(d)
        self.assertIn("refresh_on=editor.success", review["diff"])
        self.assertIn("tasks.mine", " ".join(review["review"]))

    def test_repeat_requires_explicit_confirmation_and_a_new_binding(self):
        self.project("home", WITH_FORM)
        d = self.dialog("0.1")
        d.kind.setCurrentText("Form")
        d.target.setCurrentText("save · tasks.py")
        self.assertFalse(d.review.isEnabled())
        QTest.keyClick(d.repeat, KEY.Key_Space)
        d.binding.setText("editor")
        self.assertFalse(d.review.isEnabled())
        d.binding.setText("second")
        self.assertTrue(d.operation()["repeat"])
        self.assertIn('key="save"', self.review(d)["diff"])
        d.target.setCurrentText("create_post · posts.py")
        self.assertFalse(d.operation()["repeat"])
        d.target.setCurrentText("save · tasks.py")
        self.assertFalse(d.repeat.isChecked())
        self.assertFalse(d.review.isEnabled())

    def test_single_root_wrapping_links_and_mounted_images(self):
        self.project(
            "help_page",
            b"""import hug
hug.assets("/assets", directory="public")

@hug.page("/help")
def help_page():
    return hug.heading("Information")

@hug.page("/contact")
def contact():
    return hug.heading("Contact us")
""",
        )
        d = self.dialog()
        d.kind.setCurrentText("Page link")
        d.text.setText("Ask us")
        self.assertFalse(d.review.isEnabled())
        d.route.setCurrentText("contact · /contact")
        self.assertIn("address", d.summary.text())
        root = self.review(d)["page"]["root"]
        self.assertEqual(root["kind"], "column")
        self.assertEqual(root["children"][1]["kind"], "link")
        d.kind.setCurrentText("Image")
        self.assertFalse(d.review.isEnabled())
        d.mount.setCurrentIndex(1)
        d.alt.setText("Entrance")
        for path in (
            "/external.png",
            "../public/logo.png",
            "file.svg",
            "http://example.org/a.png",
        ):
            d.filename.setText(path)
            self.assertFalse(d.review.isEnabled())
        d.filename.setText("gallery/door.jpg")
        self.assertIn("No image is loaded", d.summary.text())
        self.assertIn(
            'hug.image("/assets/gallery/door.jpg", alt="Entrance")',
            self.review(d)["diff"],
        )
        d.alt.clear()
        self.assertFalse(d.review.isEnabled())
        QTest.keyClick(d.decorative, KEY.Key_Space)
        self.assertFalse(d.alt.isEnabled())
        self.assertEqual(d.operation()["component"]["alt"], "")

    def test_opaque_or_shared_content_and_unknown_paths_are_blocked(self):
        self.project(
            "home",
            b"""import hug

@hug.page("/")
def home():
    return hug.column(hug.text("A"), dynamic())
""",
        )
        d = self.dialog()
        self.assertFalse(d.kind.isEnabled())
        self.assertTrue(d.summary.isHidden())
        d.text.setText("Example")
        self.assertFalse(d.review.isEnabled())
        with self.assertRaises(ValueError):
            d.operation()
        literal = {"root": {"kind": "text", "children": []}}
        for key, shared in (("0", True), ("0.4", False)):
            candidate = self.dialog(key, page=literal, readonly=None, shared=shared)
            candidate.text.setText("Extra text")
            self.assertFalse(candidate.review.isEnabled())


if __name__ == "__main__":
    unittest.main()
