"""Round-trip a linked board between installed native and web clients."""

import os
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QPushButton,
)

from hug_studio.chooser import Chooser
from hug_studio.desktop import Studio
from hug_studio.new_page import NewPage
from hug_studio.session import Session

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop as qt
from test_runtime import HUG, api, protocol_args, server, source_argument

POSTS = (
    qt.MARKER
    + (qt.ROOT / "examples/board/board.py").read_bytes().split(b"@hug.page")[0]
)
CREATED = b"""import hug
from posts import create_post, recent_posts


@hug.page("/")
def home():
    create_post_form = hug.form(create_post)
    return hug.column(
        hug.heading("Community board"),
        hug.text("Share neighborhood news."),
        create_post_form,
        hug.table(
            recent_posts,
            columns=["created", "text"],
            page_size=20,
            refresh_on=create_post_form.success,
        ),
    )
"""
REVISED = CREATED.replace(b"Community board", b"Block news").replace(
    b"hug.form(create_post)", b'hug.form(create_post, button="Post update")'
)


class Board(unittest.TestCase):
    wait = qt.Desktop.wait

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    @contextmanager
    def native(self, *selection):
        args = [*selection, "--hug", str(HUG), *protocol_args()]
        with Session(qt.BIN / ("hug-studio" + qt.SUFFIX), args) as session:
            w = self.window = Studio(session)
            w.show()
            try:
                yield w
            finally:
                qt.Desktop.retire(w)

    def linked(self, page):
        writer, reader = page["root"]["children"][-2:]
        self.assertEqual(writer["target"], "create_post")
        self.assertEqual(reader["target"], "recent_posts")
        self.assertEqual(reader["fields"], ["created", "text"])
        self.assertEqual(
            reader["properties"]["refresh_on"]["value"], writer["binding"] + ".success"
        )

    def new_page(self, w):
        # Open remains a separate, keyboard-accessible route from the overview.
        timer = QTimer(w)
        deadline = time.monotonic() + 5

        def start():
            picker = self.app.activeModalWidget()
            if not isinstance(picker, Chooser):
                return
            if time.monotonic() >= deadline:
                timer.stop()
                picker.reject()
                return
            if picker.search.hasFocus():
                timer.stop()
                for button in picker.findChildren(QPushButton):
                    if button.text() == "New page":
                        for _ in range(12):
                            if button.hasFocus():
                                QTest.keyClick(button, Qt.Key.Key_Space)
                                return
                            focused = self.app.focusWidget()
                            if not focused:
                                break
                            QTest.keyClick(focused, Qt.Key.Key_Tab)
                        break
                picker.reject()

        timer.timeout.connect(start)
        timer.start(15)
        self.wait(
            lambda: w.overview or isinstance(self.app.activeModalWidget(), NewPage)
        )
        if w.overview:
            w.choose_action.trigger()
        self.wait(
            lambda: (
                isinstance(self.app.activeModalWidget(), NewPage)
                and self.app.activeModalWidget().heading.hasFocus()
            )
        )
        return self.app.activeModalWidget()

    def create(self, root, *, configure=None):
        with self.native("--project", str(root)) as w:
            form = self.new_page(w)
            form.heading.setText("Community board")
            form.text.setText("Share neighborhood news.")
            form.writer.setCurrentText("create_post · posts.py")
            form.reader.setCurrentText("recent_posts · posts.py")
            form.columns.setText("created, text")
            QTest.keyClick(form.link, Qt.Key.Key_Space)
            if configure is not None:
                configure(form)
            form.preview.click()
            self.wait(lambda: self.app.activeModalWidget() is not None)
            dialog = self.app.activeModalWidget()
            fields = {
                c.accessibleName(): c.toPlainText()
                for c in dialog.findChildren(QPlainTextEdit)
            }
            self.assertIn("No access provider", fields["Access and effects"])
            self.assertIn(
                "refresh_on=create_post_form.success", fields["Python changes"]
            )
            self.assertNotIn("_email", fields["Python changes"])
            save = dialog.findChild(QDialogButtonBox).button(
                QDialogButtonBox.StandardButton.Save
            )
            self.assertFalse(save.isEnabled())
            self.assertEqual(list(root.iterdir()), [root / "posts.py"])
            QTest.keyClick(dialog.findChild(QCheckBox), Qt.Key.Key_Space)
            self.assertTrue(save.isEnabled())
            save.click()
            self.wait(lambda: w.draft and not w.saving and not w.pending)
            self.linked(w.draft.opened["page"])

    def test_website_and_native_site_share_source(self):
        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QLabel
        from test_site_runtime import AUTH, SITE, STYLED

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        source = root / "app.py"
        source.write_bytes(STYLED)
        (root / "auth.py").write_bytes(AUTH)
        with self.native(
            "--source", source_argument(source), "--function", "home"
        ) as w:
            self.wait(lambda: w.draft is not None)
            self.assertEqual(w.draft.opened["site"], SITE)
            menu = w.canvas.findChild(QLabel, "siteNavigation")
            self.assertEqual(
                menu.text(), "Portfolio   ·   Shows & classes   ·   Studio"
            )
            self.assertEqual(menu.textFormat(), Qt.TextFormat.PlainText)
            title = next(
                l for l in w.canvas.findChildren(QLabel) if l.text() == "Nora Vale"
            )
            self.assertEqual(title.font().styleHint(), QFont.StyleHint.Serif)
            with server(
                root,
                HUG,
                "design",
                "--web",
                "--no-open",
                "app.py:home",
                python=sys.executable,
            ) as url:
                opened = api(url, "open", target=0)
                self.assertEqual(w.draft.opened["revision"], opened["revision"])
                self.assertEqual(opened["site"], SITE)
                self.assertIn("Shows &amp; classes", opened["html"])
                self.assertIn("#245c90", opened["html"].lower())

            w.commands["site"].trigger()
            scoped = self.app.activeModalWidget()
            self.assertFalse(scoped.review.isEnabled())
            self.assertIn("full file", scoped.status.text())
            scoped.reject()

        with self.native("--source", source_argument(source)) as w:
            from PySide6.QtWidgets import QLineEdit

            def choose_home():
                chooser = self.app.activeModalWidget()
                if chooser is None:
                    QTimer.singleShot(10, choose_home)
                    return
                chooser.findChild(QLineEdit).setText("home")
                chooser.accept()

            QTimer.singleShot(0, choose_home)
            self.wait(lambda: w.draft is not None)

            def save_review():
                self.wait(
                    lambda: (
                        self.app.activeModalWidget() is not None
                        and self.app.activeModalWidget() is not dialog
                    )
                )
                review = self.app.activeModalWidget()
                changes = next(
                    c.toPlainText()
                    for c in review.findChildren(QPlainTextEdit)
                    if c.accessibleName() == "Python changes"
                )
                self.assertIn('spacing="compact"', changes)
                review.findChild(QCheckBox).click()
                review.findChild(QDialogButtonBox).button(
                    QDialogButtonBox.StandardButton.Save
                ).click()
                self.wait(lambda: not w.saving and not w.pending)

            self.assertTrue(w.commands["site"].isEnabled())
            w.commands["site"].trigger()
            dialog = self.app.activeModalWidget()
            dialog.spacing.setCurrentIndex(dialog.spacing.findData("compact"))
            self.assertTrue(dialog.review.isEnabled(), dialog.status.text())
            dialog.review.click()
            self.wait(lambda: not w.pending)
            self.assertFalse(dialog.isVisible(), dialog.review_error.text())
            save_review()
            self.assertEqual(
                source.read_bytes(),
                STYLED.replace(b'spacing="comfortable"', b'spacing="compact"'),
            )
            self.assertEqual(w.draft.opened["site"], dict(SITE, spacing="compact"))
            self.assertTrue(w.reverse_page.isEnabled())
            w.reverse_page.trigger()
            save_review()
        self.assertEqual(source.read_bytes(), STYLED)
        self.assertEqual({p.name for p in root.iterdir()}, {"app.py", "auth.py"})

    def test_repair_after_renaming_an_input_reopens_the_same_form(self):
        from qt_presentation_repair import CHANGED, NAME, PYTHON, SAVED

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        source = root / "file.py"
        settings = root / "file.hug.toml"
        source.write_bytes(PYTHON)
        settings.write_bytes(SAVED)
        with self.native("--source", source_argument(source), "--function", NAME) as w:
            self.wait(lambda: w.draft and not w.pending)
            source.write_bytes(CHANGED)
            w.poll()
            self.wait(w.fix_settings.isVisible)
            w.fix_settings.click()
            dialog = self.app.activeModalWidget()
            field = dialog.fields["weight"]
            field.setCurrentIndex(field.findData("mass"))
            dialog.order.setCurrentIndex(dialog.order.findData("remap"))
            dialog.primary.click()
            self.wait(lambda: dialog.steps.currentIndex() == 1)
            self.assertEqual(settings.read_bytes(), SAVED)
            self.assertTrue(dialog.tabs.isTabVisible(1))
            dialog.primary.click()
            self.wait(lambda: not w.fix_settings.isVisible() and not w.pending)
            self.assertEqual(w.rows["mass"].text(0), "Mass (kg)")
            self.assertEqual(source.read_bytes(), CHANGED)
            self.assertIn(b"[calculate_shipping.fields.mass]", settings.read_bytes())
            self.assertEqual(
                {p.name for p in root.iterdir()}, {"file.py", "file.hug.toml"}
            )

    def test_grouped_repair_preserves_external_implementation(self):
        from PySide6.QtWidgets import QComboBox, QLineEdit
        from qt_repair import EDITED, ORIGINAL, PAGE, REPLY, expected

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        for name, data in (
            ("app.py", PAGE),
            ("reply.py", REPLY),
            ("posts.py", ORIGINAL),
        ):
            (root / name).write_bytes(data)
        with self.native("--project", str(root)) as w:

            def choose():
                dialog = self.app.activeModalWidget()
                if not dialog:
                    QTimer.singleShot(10, choose)
                    return
                dialog.findChild(QLineEdit).setText("home")
                dialog.accept()

            QTimer.singleShot(0, choose)
            self.wait(lambda: w.draft is not None and not w.pending)
            previous = w.draft.opened
            (root / "posts.py").write_bytes(EDITED)
            w.poll()
            self.wait(lambda: w.commands["repair"].isEnabled())
            self.assertIs(w.previous, previous)
            w.commands["repair"].trigger()
            form = self.app.activeModalWidget()
            first, second = form.replacements
            first.setCurrentText("body")
            self.assertFalse(form.review.isEnabled())
            second.setCurrentText("note")
            form.review.click()

            def approve():
                self.wait(lambda: self.app.activeModalWidget() is not None)
                review = self.app.activeModalWidget()
                changes = next(
                    c.toPlainText()
                    for c in review.findChildren(QPlainTextEdit)
                    if c.accessibleName() == "Python changes"
                )
                self.assertIn("app.py", changes)
                self.assertIn("reply.py", changes)
                pages = next(
                    c
                    for c in review.findChildren(QComboBox)
                    if c.accessibleName() == "Affected pages"
                )
                self.assertEqual(pages.count(), 2)
                pages.setCurrentIndex(1)
                review.findChild(QCheckBox).click()
                review.findChild(QDialogButtonBox).button(
                    QDialogButtonBox.StandardButton.Save
                ).click()
                self.wait(lambda: not w.pending and not w.saving)

            approve()
            self.assertEqual((root / "app.py").read_bytes(), expected(PAGE))
            self.assertEqual(
                (root / "reply.py").read_bytes(),
                expected(REPLY).replace(b"body", b"note"),
            )
            w.reverse_page.trigger()
            approve()
            self.assertEqual(
                {p.name: p.read_bytes() for p in root.iterdir()},
                {"app.py": PAGE, "reply.py": REPLY, "posts.py": EDITED},
            )

    def test_shared_definition_displays_each_audience(self):
        from PySide6.QtWidgets import QComboBox, QLineEdit
        from qt_section_edit import AUTH, DISPLAY, OTHER

        from hug_studio.canvas import PagePreviews

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        source = root / "app.py"
        source.write_bytes(DISPLAY + OTHER)
        (root / "auth.py").write_bytes(AUTH)
        with self.native("--project", str(root)) as w:

            def choose():
                picker = self.app.activeModalWidget()
                if not picker:
                    QTimer.singleShot(15, choose)
                    return
                picker.findChild(QLineEdit).setText("home")
                picker.accept()

            QTimer.singleShot(0, choose)
            self.wait(lambda: w.draft is not None)
            w.select("0.1")
            self.assertTrue(w.commands["edit_section"].isEnabled())
            w.commands["edit_section"].trigger()
            form = self.app.activeModalWidget()
            form.choice.setCurrentIndex(2)
            self.assertEqual(form.text.toPlainText(), "Bring ID.")
            form.text.setPlainText("Bring a pass.")
            form.review.click()

            def inspect(expected):
                self.wait(lambda: self.app.activeModalWidget() is not None)
                review = self.app.activeModalWidget()
                view = review.findChild(PagePreviews)
                pages = view.findChild(QComboBox)
                self.assertEqual(pages.count(), 2)
                self.assertIn("guarded", pages.itemText(1))
                for index, title in enumerate(("Front desk", "Staff desk")):
                    pages.setCurrentIndex(index)
                    labels = [l.text() for l in view.canvas.findChildren(QLabel)]
                    self.assertIn(title, labels)
                    self.assertIn(expected, labels)
                    self.assertNotIn("Developer-only instructions.", labels)
                review.findChild(QCheckBox).click()
                review.findChild(QDialogButtonBox).button(
                    QDialogButtonBox.StandardButton.Save
                ).click()
                self.wait(lambda: not w.pending and not w.saving)

            inspect("Bring a pass.")
            self.assertEqual(
                source.read_bytes(),
                DISPLAY.replace(b"Bring ID.", b"Bring a pass.") + OTHER,
            )
            w.reverse_page.trigger()
            inspect("Bring ID.")
            self.assertEqual(source.read_bytes(), DISPLAY + OTHER)
            self.assertEqual({p.name for p in root.iterdir()}, {"app.py", "auth.py"})

    def test_link_survives_web_revision_and_fresh_native_session(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        source = root / "app.py"
        (root / "posts.py").write_bytes(POSTS)
        self.create(root)
        self.assertEqual(source.read_bytes(), CREATED)
        with server(
            root,
            HUG,
            "design",
            "--web",
            "--no-open",
            "app.py:home",
            python=sys.executable,
        ) as url:
            opened = api(url, "open", target=0)
            self.linked(opened["page"])
            draft = {
                "target": 0,
                "revision": opened["revision"],
                "edits": [
                    {"op": "text", "path": [0], "value": "Block news"},
                    {"op": "button", "path": [2], "value": "Post update"},
                ],
            }
            review = api(url, "layout", mode="review", **draft)
            self.linked(review["page"])
            self.assertIn("Post update", review["diff"])
            self.assertEqual(source.read_bytes(), CREATED)
            saved = api(url, "layout", mode="save", digest=review["digest"], **draft)
            self.assertEqual(source.read_bytes(), REVISED)
            api(
                url, "layout", mode="save", digest=review["digest"], status=409, **draft
            )

        with self.native(
            "--source", source_argument(source), "--function", "home"
        ) as w:
            self.wait(lambda: w.draft and w.selection)
            self.assertEqual(w.draft.opened["revision"], saved["revision"])
            self.linked(w.draft.opened["page"])
            self.assertEqual(w.rows["0.0"].text(0), "Block news")
            self.assertEqual(w.rows["0.2"].text(0), "Post update")
            w.select("0.3")
            labels = [item.text() for item in w.inspector.widget().findChildren(QLabel)]
            self.assertIn("created, text", labels)
            self.assertIn("create_post_form.success", labels)
            self.assertFalse(w.draft.dirty)

        self.assertEqual(
            {p.name: p.read_bytes() for p in root.iterdir()},
            {"posts.py": POSTS, "app.py": REVISED},
        )


if __name__ == "__main__":
    unittest.main()
