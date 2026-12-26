"""Exercise the native new-page dialog against the installed pipe in disposable projects."""

import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLineEdit,
    QPlainTextEdit,
    QTreeWidget,
)

from hug_studio.desktop import Studio
from hug_studio.new_page import NewPage
from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop
from test_actor_runtime import AUTH, LINE, PROVIDER, PUBLIC, SCOPED
from test_board_creation_runtime import ACTIONS

KEY = Qt.Key
BIN = Path(sysconfig.get_path("scripts"))
SUFFIX = ".exe" if os.name == "nt" else ""
CLI = BIN / ("hug" + SUFFIX)
BOARD = Path(__file__).resolve().parents[2] / "examples/board/board.py"
MARKER = b'from pathlib import Path\nPath(__file__).with_name("imported").touch()\n'


class Creation(unittest.TestCase):
    wait = qt_desktop.Desktop.wait

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Run in an offscreen Qt process.")

    def dialog(self, targets, **kwargs):
        d = NewPage(None, targets, **kwargs)
        self.addCleanup(d.close)
        d.show()
        self.app.processEvents()
        return d

    def session(self, root):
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
        return self.enterContext(
            Session(BIN / ("hug-studio" + SUFFIX), args, native=True)
        )

    def project(self, source):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "posts.py").write_bytes(MARKER + source)
        session = self.session(root)
        return root, session, self.dialog(session.request("project")["targets"])

    def setup_provider(self, existing):
        root = self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.before = {"auth.py": AUTH, "tasks.py": SCOPED}
        if existing is not None:
            self.before["app.py"] = existing
        for name, value in self.before.items():
            (root / name).write_bytes(value)
        self.editor = self.session(root)

    def with_provider(self, existing=None):
        self.setup_provider(existing)
        targets = self.editor.request("project")["targets"]
        actors = self.editor.request("actors")["actors"]
        opened = None
        if existing is not None:
            self.target = next(i for i, t in enumerate(targets) if t["name"] == "about")
            opened = self.editor.request("open", target=self.target)
            self.revision = opened["revision"]
        d = self.dialog(targets, actors=actors, opened=opened)
        self.assertEqual(d.access.count(), 3)
        self.assertIsNone(d.access.currentData())
        self.assertEqual(d.access.itemText(2), f"identify · auth.py:{LINE}")
        self.assertEqual(d.writer.findText("identify · auth.py"), -1)
        self.assertFalse(d.preview.isEnabled())
        return d

    def files(self):
        return {p.name: p.read_bytes() for p in self.root.iterdir()}

    def submit(self, d, *, mode="review", **options):
        if d.opened is None:
            return self.editor.request("create", mode=mode, **d.payload(), **options)
        return self.editor.request(
            "manage",
            mode=mode,
            target=self.target,
            revision=self.revision,
            operation=d.operation(),
            **options,
        )

    def test_shell_attach_review_cancel_and_explicit_save(self):
        self.setup_provider(PUBLIC)
        w = self.window = Studio(self.editor)

        def dispose():
            w.watch.stop()
            w.preview_timer.stop()
            w.hide()
            w.pool.waitForDone()
            w.deleteLater()
            self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        self.addCleanup(dispose)
        timer = QTimer(w)

        def choose_page():
            dialog = self.app.activeModalWidget()
            if dialog and dialog.findChild(QTreeWidget):
                timer.stop()
                dialog.findChild(QLineEdit).setText("about")
                dialog.accept()

        # The initial project picker runs a nested event loop.
        timer.timeout.connect(choose_page)
        timer.start(15)
        w.show()
        self.wait(lambda: w.draft and not w.pending)
        self.assertEqual(w.draft.opened["name"], "about")
        w.commands["attach"].trigger()
        self.wait(lambda: isinstance(self.app.activeModalWidget(), NewPage))
        form = self.app.activeModalWidget()
        self.assertEqual(form.path.text(), "app.py")
        form.name.setText("home")
        form.route.setText("/")
        self.assertFalse(form.preview.isEnabled())
        form.access.setCurrentIndex(2)
        form.writer.setCurrentText("save · tasks.py")
        form.reader.setCurrentText("summary · tasks.py")
        form.columns.setText("text")
        form.link.setChecked(True)
        for approve in (False, True):
            form.preview.click()
            self.wait(lambda: self.app.activeModalWidget() and not w.pending)
            review = self.app.activeModalWidget()
            self.assertIsNot(review, form, form.problem.text())
            details = {
                area.accessibleName(): area.toPlainText()
                for area in review.findChildren(QPlainTextEdit)
            }
            self.assertIn("auth.identify", details["Access and effects"])
            self.assertIn('provide={"_actor": identify}', details["Python changes"])
            save = review.findChild(QDialogButtonBox).button(
                QDialogButtonBox.StandardButton.Save
            )
            self.assertFalse(save.isEnabled())
            self.assertEqual(self.files(), self.before)
            if approve:
                review.findChild(QCheckBox).click()
                save.click()
                self.wait(lambda: not w.saving and not w.pending)
            else:
                review.reject()
                self.wait(lambda: self.app.activeModalWidget() is form)
                self.assertEqual(form.payload()["actor"], PROVIDER)
                self.assertTrue(form.link.isChecked())
        self.assertEqual(w.draft.opened["name"], "home")
        self.assertEqual(w.draft.opened["actor"]["name"], "identify")
        self.assertTrue(w.page_token)
        self.assertEqual(set(self.files()), set(self.before))

    def test_keyboard_provider_selection_and_private_account_review(self):
        d = self.with_provider()
        with self.assertRaises(ValueError):
            d.payload()
        d.accept()
        self.assertTrue(d.isVisible())
        d.text.setFocus()
        QTest.keyClick(d.text, KEY.Key_Tab)
        self.assertTrue(d.access.hasFocus())
        QTest.keyClick(d.access, KEY.Key_End)
        self.assertEqual(d.payload()["actor"], PROVIDER)
        QTest.keyClick(d.access, KEY.Key_Tab)
        self.assertTrue(d.writer.hasFocus())
        d.writer.setCurrentText("save · tasks.py")
        d.reader.setCurrentText("summary · tasks.py")
        d.columns.setText("text")
        d.poll.setText("30")
        d.page_size.setValue(5)
        d.link.setChecked(True)
        d.access.setCurrentIndex(1)
        self.assertEqual(d.poll.text(), "")
        self.assertEqual(d.page_size.value(), 20)
        self.assertFalse(d.link.isChecked())
        d.access.setCurrentIndex(2)
        d.link.setChecked(True)
        for phrase in (
            "identify in auth.py",
            "PermissionError",
            "save(text)",
            "summary",
            "after a successful submission",
            "can read text",
        ):
            self.assertIn(phrase, d.preview.accessibleDescription())
        d.name.setText("identify")
        self.assertFalse(d.preview.isEnabled())
        d.name.setText("home")
        self.assertTrue(d.preview.isEnabled())
        review = self.submit(d)
        notes = " ".join(review["review"])
        for detail in (
            "auth.identify",
            "Pass the verified account to tasks.save",
            "Pass the verified account to tasks.summary",
            "when save_form succeeds",
        ):
            self.assertIn(detail, notes)
        self.assertNotIn("canary", str(review))
        self.assertIn('provide={"_actor": identify}', review["diff"])
        self.assertEqual(self.files(), self.before)
        d.access.setCurrentIndex(1)
        self.assertFalse(d.link.isChecked())
        self.assertNotIn("actor", d.payload())
        self.assertIn("Public page", d.summary.toPlainText())
        with self.assertRaises(StudioError):
            self.submit(d)
        self.assertEqual(self.files(), self.before)

    def test_approval_and_rechecking_provider_for_creation_and_attachment(self):
        for existing in (None, PUBLIC):
            with self.subTest(attach=bool(existing)):
                d = self.with_provider(existing)
                if existing:
                    self.assertTrue(d.path.isReadOnly())
                    self.assertEqual(d.path.text(), "app.py")
                    self.assertFalse(d.name.text())
                    self.assertFalse(d.route.text())
                    d.name.setText("home")
                    d.route.setText("/")
                    self.assertFalse(d.preview.isEnabled())
                    d.path.setText("other.py")
                    d.access.setCurrentIndex(2)
                    self.assertFalse(d.preview.isEnabled())
                    d.path.setText("app.py")
                else:
                    d.access.setCurrentIndex(2)
                d.writer.setCurrentText("save · tasks.py")
                self.assertTrue(d.review.isEnabled(), d.problem.text())
                if existing:
                    self.assertEqual(d.operation()["kind"], "attach")
                    self.assertEqual(d.operation()["actor"], PROVIDER)
                review = self.submit(d)
                self.assertIn('provide={"_actor": identify}', review["diff"])
                commit = {"mode": "save", "digest": review["digest"]}
                with self.assertRaises(StudioError):
                    self.submit(d, **commit, acknowledged=False)
                self.assertEqual(self.files(), self.before)
                self.before["auth.py"] += b"# provider changed\n"
                (self.root / "auth.py").write_bytes(self.before["auth.py"])
                with self.assertRaises(StudioError):
                    self.submit(d, **commit, acknowledged=True)
                self.assertEqual(self.files(), self.before)
                (self.root / "auth.py").write_bytes(AUTH)
                saved = self.submit(d, **commit, acknowledged=True)
                reopened = self.editor.request("open", target=saved["target"])
                self.assertEqual(reopened["page"], review["page"])
                self.assertEqual(reopened["actor"], dict(PROVIDER, line=LINE))
                self.assertTrue(reopened["controls"][0]["receives_actor"])
                self.assertEqual(set(self.files()), {"app.py", "tasks.py", "auth.py"})
                if existing:
                    prior = self.editor.request("open", target=self.target)
                    self.assertNotIn("actor", prior)
                    self.assertEqual(prior["page"]["route"], "/about")
                d.close()

    def test_attachment_to_a_guarded_module_never_inherits_access(self):
        source = b"""import hug
from auth import identify

@hug.page("/about", provide={"_actor": identify})
def about(*, _actor):
    return hug.heading("Staff")
"""
        d = self.with_provider(source)
        d.name.setText("about")
        d.route.setText("/help")
        d.access.setCurrentIndex(1)
        self.assertFalse(d.preview.isEnabled())
        d.name.setText("help_page")
        d.route.setText("/about")
        self.assertFalse(d.preview.isEnabled())
        d.route.setText("/help")
        self.assertTrue(d.preview.isEnabled())
        self.assertIn("Each page has its own access rules.", d.summary.toPlainText())
        self.assertNotIn("actor", d.operation())
        review = self.submit(d)
        self.assertIn("No access provider", " ".join(review["review"]))
        self.assertIn('@hug.page("/help")', review["diff"])
        self.assertEqual(self.files(), self.before)

    def test_no_inference_from_request_parameter_or_stale_actor_index(self):
        item = {"file": "auth.py", "name": "identify", "fields": ["request"]}
        provider = {**item, "target": 0, "line": 5}
        for options in (
            [],
            [dict(provider, target=1)],
            [dict(provider, name="other")],
            [dict(provider, file="other.py")],
        ):
            d = self.dialog([item], actors=options)
            self.assertEqual(d.access.findText("identify · auth.py:5"), -1)
            if options:
                self.assertFalse(d.preview.isEnabled())
            d.close()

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
        self.assertTrue(d.caption.hasFocus())
        QTest.keyClicks(d.caption, " ")
        self.assertFalse(d.preview.isEnabled())
        d.caption.clear()
        QTest.keyClicks(d.caption, "Share a post")
        QTest.keyClick(d.caption, KEY.Key_Tab)
        self.assertTrue(d.success.clear.hasFocus())
        self.assertEqual(d.success.clear_names(), [])
        QTest.keyClick(d.success.clear, KEY.Key_Tab)
        self.assertTrue(d.success.focus.hasFocus())
        self.assertIsNone(d.success.focus_name())
        QTest.keyClick(d.success.focus, KEY.Key_Tab)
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
        self.assertTrue(d.page_size.hasFocus())
        self.assertEqual(d.page_size.value(), 20)
        QTest.keyClick(d.page_size, KEY.Key_Tab)
        self.assertTrue(d.poll.hasFocus())
        self.assertEqual(d.poll.text(), "")
        QTest.keyClick(d.poll, KEY.Key_Tab)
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
        self.assertTrue(d.summary.hasFocus())
        QTest.keyClick(d.summary, KEY.Key_Tab)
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
        self.assertEqual(form["properties"]["button"]["value"], "Share a post")
        self.assertEqual(table["target"], "recent_posts")
        self.assertEqual(table["fields"], ["created", "text"])
        self.assertEqual(
            table["properties"]["refresh_on"]["value"], "create_post_form.success"
        )
        self.assertEqual(list(root.iterdir()), [root / "posts.py"])
        self.assertEqual((root / "posts.py").read_bytes(), MARKER + source)

    def test_narrow_page_keeps_filters_and_long_names_reachable_by_keyboard(self):
        from PySide6.QtWidgets import QScrollArea

        for writer in (
            "post",
            "post_an_update_to_the_active_public_community_for_members_living_in_an_eligible_district",
        ):
            with self.subTest(writer=writer):
                source = f"""from typing import Literal

def {writer}(text: str):
    raise AssertionError

def messages(*, notification_preferences: Literal["all", "mentions"] = "all"):
    raise AssertionError
"""
                _, session, d = self.project(source.encode())
                d.resize(348, 332)
                d.writer.setCurrentIndex(1)
                d.reader.setCurrentIndex(1)
                d.columns.setText("text")
                d.poll.setFocus()
                self.app.processEvents()
                QTest.keyClick(d.poll, KEY.Key_Tab)
                filters = d.visitor_filters
                self.assertTrue(filters.hasFocus())
                QTest.keyClick(filters, KEY.Key_Space)
                self.app.processEvents()
                self.assertEqual(
                    d.findChild(QScrollArea).horizontalScrollBar().maximum(), 0
                )
                self.assertGreaterEqual(
                    filters.viewport().height(), filters.sizeHintForRow(0)
                )
                self.assertEqual(filters.item(0).checkState(), Qt.CheckState.Checked)
                QTest.keyClick(filters, KEY.Key_Tab)
                self.assertTrue(d.link.hasFocus())
                QTest.keyClick(d.link, KEY.Key_Tab)
                self.assertTrue(d.summary.hasFocus())
                self.assertTrue(d.summary.isReadOnly())
                self.app.processEvents()
                self.assertEqual(
                    d.summary.visibleRegion().boundingRect().height(),
                    d.summary.height(),
                )
                self.assertEqual(d.summary.horizontalScrollBar().maximum(), 0)
                summary = d.summary.toPlainText()
                self.assertIn(f"{writer}(text)", summary)
                self.assertIn("notification_preferences", summary)
                self.assertEqual(d.preview.accessibleDescription(), summary)
                QTest.keyClick(d.summary, KEY.Key_Tab)
                self.assertTrue(d.preview.hasFocus())
                review = session.request("create", mode="review", **d.payload())
                self.assertIn('filters=["notification_preferences"]', review["diff"])
                d.close()

    def test_ordered_filters_and_polling_follow_the_reviewed_table(self):
        root, session, d = self.project(
            ACTIONS.replace(b", *, _actor: str", b"").replace(b"_actor: str, ", b"")
        )
        d.writer.setCurrentText("post · posts.py")
        d.reader.setCurrentText("messages · posts.py")
        d.columns.setText("subject, text")
        d.text.setText("For visitors")
        self.assertEqual(d.payload()["filters"], [])
        filters = d.visitor_filters
        filters.setFocus()
        for key in (KEY.Key_End, KEY.Key_Space, KEY.Key_Home, KEY.Key_Space):
            QTest.keyClick(filters, key)
        original = d.payload()
        self.assertEqual(
            original["filters"], [{"path": [3], "names": ["status", "topic"]}]
        )
        self.assertIn("status, topic", d.preview.accessibleDescription())
        QTest.keyClick(filters, KEY.Key_Space)
        self.assertEqual(d.payload()["filters"][0]["names"], ["status"])
        self.assertEqual(original["filters"][0]["names"], ["status", "topic"])
        QTest.keyClick(filters, KEY.Key_Space)
        for value in ("0", "-1", "1.5", "1_0", "２", "4294967296", "9" * 100):
            d.poll.setText(value)
            self.assertFalse(d.preview.isEnabled())
            with self.assertRaisesRegex(ValueError, "seconds"):
                d.payload()
        for value in ("1", "4294967295", ""):
            d.poll.setText(value)
            self.assertTrue(d.preview.isEnabled())
            self.assertEqual(
                d.payload()["intent"]["root"]["children"][-1]["refresh_every"],
                int(value) if value else None,
            )
        for instructions in ("For visitors", ""):
            d.text.setText(instructions)
            payload = d.payload()
            self.assertEqual(payload["filters"][0]["path"], [3 if instructions else 2])
            review = session.request("create", mode="review", **payload)
            table = review["page"]["root"]["children"][-1]
            self.assertEqual(
                [(f["name"], f["default"]) for f in table["preview_filters"]],
                [("status", "open"), ("topic", "all")],
            )
        d.reader.setCurrentIndex(0)
        d.reader.setCurrentText("messages · posts.py")
        self.assertEqual(d.payload()["filters"], [])
        self.assertEqual([p.name for p in root.iterdir()], ["posts.py"])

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
        d.caption.setText("Send")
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
        self.assertEqual(d.caption.text(), "Send")
        d.writer.setCurrentIndex(0)
        self.assertEqual(d.caption.text(), "")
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
        self.assertIn("no sign-in provider", d.summary.toPlainText())
        with self.assertRaises(StudioError):
            session.request("create", mode="preview", **d.payload())
        d.writer.setCurrentIndex(0)
        page = session.request("create", mode="preview", **d.payload())["page"]
        self.assertEqual(len(page["root"]["children"]), 1)
        self.assertEqual(list(root.iterdir()), [root / "posts.py"])


if __name__ == "__main__":
    unittest.main()
