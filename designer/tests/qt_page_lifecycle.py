"""Exercise reviewed address changes in the installed offscreen Qt shell."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialogButtonBox,
    QPlainTextEdit,
)

from hug_studio.desktop import Studio
from hug_studio.page_actions import PageCommand
from hug_studio.session import Session

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop as qt
import test_manage_runtime as board
from test_runtime import HUG, SUFFIX, protocol_args, source_argument

KEY = Qt.Key
BUTTON = QDialogButtonBox.StandardButton
# A typed provider lets the editor project the guarded form and table.
SOURCE = board.PROTECTED.replace(
    b"member(request):", b"member(request) -> str:"
).replace(b"from hug import store", b"from hug import store\n" + qt.MARKER)
COPY = (
    SOURCE
    + b"\n\n"
    + SOURCE[SOURCE.index(b"@hug.page") :]
    .replace(b'"/"', b'"/posts"')
    .replace(b"def home(", b"def posts_view(")
)
RENAMED = COPY.replace(b"def posts_view(", b"def bulletin(")
MOVED = RENAMED.replace(b'"/posts"', b'"/bulletin"')
REMOVED = SOURCE + b"\n\n\n"


class PageLifecycle(unittest.TestCase):
    wait = qt.Desktop.wait
    replay = board.ManageRuntime.replay

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = root / "board.py"
        self.path.write_bytes(SOURCE)
        args = [
            "--source",
            source_argument(self.path),
            "--function",
            "home",
            "--hug",
            str(HUG),
            *protocol_args(),
        ]
        session = self.enterContext(
            Session(HUG.with_name("hug-studio" + SUFFIX), args, native=True)
        )
        w = self.window = Studio(session)
        self.addCleanup(self.dispose)
        w.show()
        self.wait(lambda: w.draft and not w.pending)
        self.check(SOURCE, "home", "/")

    def dispose(self):
        w = self.window
        w.watch.stop()
        w.preview_timer.stop()
        w.hide()
        w.pool.waitForDone()
        w.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def check(self, expected, name, route):
        w = self.window
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(self.path.read_bytes(), expected)
        names = [t["name"] for t in w.targets if not t.get("removed")]
        self.assertCountEqual(
            names, ["home", name] if name and name != "home" else ["home"]
        )
        if name is None:
            self.assertIsNone(w.draft)
            self.assertIsNone(w.target)
            self.assertFalse(w.rows)
            self.assertEqual(w.tree.topLevelItemCount(), 0)
            self.assertFalse(w.canvas._handles)
            self.assertFalse(w.commands["remove"].isEnabled())
            self.assertFalse(w.source_action.isEnabled())
            self.assertTrue(w.choose_action.isEnabled())
            return
        self.assertEqual(w.targets[w.target]["name"], name)
        self.assertIn(name, w.windowTitle())
        self.assertFalse(w.draft.dirty)
        doc = w.draft.opened
        self.assertEqual((doc["name"], doc["page"]["route"]), (name, route))
        self.assertEqual(doc["actor"]["name"], "member")
        self.assertEqual(w.rows["0.0"].text(0), "Post board")
        form, table = w.nodes["0.1"], w.nodes["0.2"]
        self.assertEqual(
            (form["target"], table["target"]), ("create_post", "recent_posts")
        )
        self.assertEqual(table["fields"], ["created", "text"])
        self.assertEqual(
            table["properties"]["refresh_on"]["value"], form["binding"] + ".success"
        )

    def command(self, kind, **values):
        action = self.window.commands[kind]
        self.assertTrue(action.isEnabled())
        action.trigger()
        self.wait(lambda: isinstance(self.app.activeModalWidget(), PageCommand))
        form = self.app.activeModalWidget()
        for index, (key, value) in enumerate(values.items()):
            if index:
                QTest.keyClick(self.app.focusWidget(), KEY.Key_Tab)
            field = getattr(form, key)
            self.assertTrue(field.hasFocus())
            field.selectAll()
            QTest.keyClicks(field, value)
        QTest.keyClick(self.app.focusWidget(), KEY.Key_Return)
        return form

    def review(self, expected, note, action="Save page change"):
        w = self.window
        self.wait(lambda: not w.pending and self.app.activeModalWidget())
        dialog = self.app.activeModalWidget()
        self.assertNotIsInstance(dialog, PageCommand, w.statusBar().currentMessage())
        readers = {
            area.accessibleName(): area for area in dialog.findChildren(QPlainTextEdit)
        }
        self.assertTrue(readers["Python changes"].isReadOnly())
        self.assertTrue(readers["Access and effects"].isReadOnly())
        self.assertIn(note, readers["Access and effects"].toPlainText())
        before = self.path.read_bytes()
        self.assertEqual(
            self.replay(before, readers["Python changes"].toPlainText()), expected
        )
        box = dialog.findChild(QDialogButtonBox)
        self.assertTrue(box.button(BUTTON.Cancel).isDefault())
        save = box.button(BUTTON.Save)
        self.assertEqual(save.text(), action)
        self.assertFalse(save.isEnabled())
        approve = dialog.findChild(QCheckBox)
        self.wait(readers["Access and effects"].hasFocus)
        for widget in (readers["Python changes"], approve):
            QTest.keyClick(self.app.focusWidget(), KEY.Key_Tab)
            self.assertTrue(widget.hasFocus())
        QTest.keyClick(approve, KEY.Key_Space)
        self.assertTrue(save.isEnabled())
        self.assertFalse(save.isDefault())
        self.assertTrue(box.button(BUTTON.Cancel).isDefault())
        self.assertEqual(self.path.read_bytes(), before)
        return save

    def click(self, save):
        QTest.keyClick(self.app.focusWidget(), KEY.Key_Tab)
        # Qt follows the platform's button order. On macOS Cancel
        # can precede Save, but both must stay in the keyboard path.
        if not save.hasFocus():
            cancel = save.parentWidget().button(BUTTON.Cancel)
            self.assertTrue(cancel.hasFocus())
            QTest.keyClick(cancel, KEY.Key_Tab)
        self.assertTrue(save.hasFocus())
        QTest.keyClick(save, KEY.Key_Space)
        w = self.window
        self.wait(lambda: not w.pending and not w.saving and not w.loading)

    def test_guarded_copy_name_address_and_removal_with_reviewed_undo_redo(self):
        prior = (SOURCE, "home", "/")
        for kind, values, after, note in [
            (
                "duplicate",
                {"name": "posts_view", "route": "/posts"},
                (COPY, "posts_view", "/posts"),
                "same actor provider",
            ),
            (
                "rename",
                {"name": "bulletin"},
                (RENAMED, "bulletin", "/posts"),
                "address stays /posts",
            ),
            (
                "route",
                {"route": "/bulletin"},
                (MOVED, "bulletin", "/bulletin"),
                "No redirect",
            ),
            ("remove", {}, (REMOVED, None, None), "stored records remain"),
        ]:
            self.command(kind, **values)
            self.click(self.review(after[0], note))
            self.check(*after)
            reverse = self.window.reverse_page
            for title, state in [
                ("Undo page change", prior),
                ("Redo page change", after),
            ]:
                self.assertTrue(reverse.isEnabled())
                self.assertEqual(reverse.text(), title)
                reverse.trigger()
                self.click(self.review(state[0], note, title))
                self.check(*state)
            prior = after

    def test_route_collision_cancel_and_external_edit_leave_original_registration(self):
        d = self.command("duplicate", name="posts_view", route="/")
        self.wait(lambda: not self.window.pending and d.isVisible())
        self.assertTrue(d.review_error.text())
        self.assertEqual(d.name.text(), "posts_view")
        self.check(SOURCE, "home", "/")
        d.route.setText("/posts")
        QTest.keyClick(d.route, KEY.Key_Return)
        self.review(COPY, "same handlers")
        # Return on acknowledgement must cancel, even after it enabled Save.
        QTest.keyClick(self.app.focusWidget(), KEY.Key_Return)
        self.wait(d.isVisible)
        self.assertFalse(d.review_error.isVisible())
        self.assertEqual(d.route.text(), "/posts")
        self.check(SOURCE, "home", "/")
        QTest.keyClick(d.route, KEY.Key_Return)
        save = self.review(COPY, "same handlers")
        other = SOURCE + b"\n# Independent change\n"
        self.path.write_bytes(other)
        self.click(save)
        self.assertTrue(d.isVisible())
        self.assertTrue(d.review_error.isVisible())
        self.assertEqual(d.name.text(), "posts_view")
        self.assertFalse(self.window.reverse_page.isEnabled())
        self.check(other, "home", "/")

    def test_source_changed_during_undo_keeps_the_other_edit(self):
        self.command("duplicate", name="posts_view", route="/posts")
        self.click(self.review(COPY, "same handlers"))
        self.check(COPY, "posts_view", "/posts")
        self.window.reverse_page.trigger()
        undo = self.review(SOURCE, "same actor provider", "Undo page change")
        manual = COPY + b"\n# Keep the copy.\n"
        self.path.write_bytes(manual)
        self.click(undo)
        self.assertIsNone(self.app.activeModalWidget())
        self.assertIn("changed", self.window.statusBar().currentMessage())
        self.check(manual, "posts_view", "/posts")

    def test_last_registration_is_preserved(self):
        d = self.command("remove")
        self.wait(lambda: not self.window.pending and d.isVisible())
        self.assertIn("at least one", d.review_error.text())
        QTest.keyClick(d, KEY.Key_Escape)
        self.check(SOURCE, "home", "/")
        self.assertFalse(self.window.reverse_page.isEnabled())


if __name__ == "__main__":
    unittest.main()
