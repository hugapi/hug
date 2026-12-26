"""Build the board from its two public functions through the installed native editor."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialogButtonBox,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QWidget,
)

from hug_studio.canvas import PagePreviews
from hug_studio.chooser import Chooser
from hug_studio.desktop import Studio
from hug_studio.new_page import NewPage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_create
import qt_desktop
from test_layout_runtime import changed_lines

KEY = Qt.Key
POSTS = qt_create.MARKER + qt_create.BOARD.read_bytes().split(b"@hug.page")[0]
PAGE = b"""import hug
from board import create_post, recent_posts


@hug.page("/")
def home():
    create_post_form = hug.form(
        create_post,
        clear_on_success=["text"],
        focus_on_success="text",
    )
    return hug.column(
        hug.heading("Post board"),
        create_post_form,
        hug.table(
            recent_posts,
            columns=["created", "text"],
            page_size=10,
            refresh_on=create_post_form.success,
            refresh_every=15,
        ),
    )
"""


class BoardCreation(unittest.TestCase):
    wait = qt_desktop.Desktop.wait

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def open_page(self):
        root = self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory())
        ).resolve()
        (root / "board.py").write_bytes(POSTS)
        w = self.window = Studio(qt_create.Creation.session(self, root))
        self.addCleanup(qt_desktop.Desktop.retire, w)
        timer = QTimer(w)

        # The project chooser runs a nested event loop before the editor opens.
        def choose():
            picker = self.app.activeModalWidget()
            if isinstance(picker, Chooser):
                timer.stop()
                for button in picker.findChildren(QPushButton):
                    if button.text() == "New page":
                        QTest.keyClick(button, KEY.Key_Space)
                        return
                picker.reject()

        timer.timeout.connect(choose)
        timer.start(10)
        w.show()
        self.wait(lambda: isinstance(self.app.activeModalWidget(), NewPage))
        return self.app.activeModalWidget()

    def assert_files(self, saved=False):
        expected = {"board.py": POSTS}
        if saved:
            expected["app.py"] = PAGE
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()}, expected
        )

    def review(self, removing=False):
        w = self.window
        self.wait(lambda: not w.pending and self.app.activeModalWidget())
        dialog = self.app.activeModalWidget()
        self.assertNotIsInstance(dialog, NewPage)
        details = {
            a.accessibleName(): a.toPlainText()
            for a in dialog.findChildren(QPlainTextEdit)
        }
        notes = details["Access and effects"]
        for term in (
            "GET and POST /",
            "No access provider",
            "public inputs [email, text]",
            'columns ["created", "text"]',
            "Refresh recent_posts when create_post_form succeeds",
            "Poll recent_posts every 15 seconds",
        ):
            self.assertIn(term, notes)
        self.assertNotIn("_email", notes)
        prefix = "-" if removing else "+"
        self.assertEqual(
            changed_lines(details["Python changes"]),
            [prefix + line for line in PAGE.decode().splitlines()],
        )
        save = dialog.findChild(QDialogButtonBox).button(
            QDialogButtonBox.StandardButton.Save
        )
        self.assertFalse(save.isEnabled())
        self.assert_files(saved=removing)
        return dialog, save

    def confirm(self, dialog, save):
        self.wait(
            lambda: (
                dialog.isActiveWindow()
                and self.app.focusWidget() is not None
                and dialog.isAncestorOf(self.app.focusWidget())
            )
        )
        consent = dialog.findChild(QCheckBox)
        for target, limit in ((consent, 6), (save, 2)):
            for _ in range(limit):
                if target.hasFocus():
                    break
                self.assertIsNotNone(self.app.focusWidget())
                QTest.keyClick(self.app.focusWidget(), KEY.Key_Tab)
            self.assertTrue(target.hasFocus(), repr(self.app.focusWidget()))
            self.assertTrue(target.isEnabled())
            QTest.keyClick(target, KEY.Key_Space)
        self.wait(lambda: not self.window.saving and not self.window.pending)

    def compose(self, d):
        self.assertIsNone(d.writer.currentData())
        self.assertIsNone(d.reader.currentData())
        d.heading.setText("Post board")
        self.wait(d.isActiveWindow)
        d.writer.setFocus()
        self.wait(d.writer.hasFocus)
        QTest.keyClick(d.writer, KEY.Key_Down)
        self.assertEqual(d.writer.currentText(), "create_post · board.py")
        clear, focus = d.success.clear, d.success.focus
        self.assertEqual(
            [clear.item(i).text() for i in range(clear.count())], ["email", "text"]
        )
        QTest.keyClick(d.writer, KEY.Key_Tab)
        self.assertTrue(d.caption.hasFocus())
        self.assertFalse(d.caption.text())
        QTest.keyClick(d.caption, KEY.Key_Tab)
        self.assertTrue(clear.hasFocus())
        QTest.keyClick(clear, KEY.Key_End)
        QTest.keyClick(clear, KEY.Key_Space)
        QTest.keyClick(clear, KEY.Key_Tab)
        self.assertTrue(focus.hasFocus())
        QTest.keyClick(focus, KEY.Key_End)
        self.assertEqual(d.success.clear_names(), ["text"])
        self.assertEqual(d.success.focus_name(), "text")

        QTest.keyClick(focus, KEY.Key_Tab)
        self.assertTrue(d.reader.hasFocus())
        QTest.keyClick(d.reader, KEY.Key_Down)
        self.assertEqual(d.reader.currentText(), "recent_posts · board.py")
        QTest.keyClick(d.reader, KEY.Key_Tab)
        self.assertTrue(d.columns.hasFocus())
        QTest.keyClicks(d.columns, "_email")
        self.assertFalse(d.preview.isEnabled())
        d.columns.clear()
        declared = {a.text(): a for a in d.add.menu().actions()}
        self.assertEqual(set(declared), {"created", "text"})
        for name in ("created", "text"):
            declared[name].trigger()
        self.assertEqual(d.columns.text(), "created, text")
        self.assertEqual(d.visitor_filters.count(), 0)
        self.assertFalse(d.visitor_filters.isVisible())
        self.assertFalse(d.link.isChecked())
        self.assertEqual(d.page_size.value(), 20)
        self.assertEqual(d.poll.text(), "")
        QTest.keyClick(d.columns, KEY.Key_Tab)
        self.assertTrue(d.add.hasFocus())
        QTest.keyClick(d.add, KEY.Key_Tab)
        self.assertTrue(d.page_size.hasFocus())
        d.page_size.selectAll()
        QTest.keyClicks(d.page_size, "10")
        QTest.keyClick(d.page_size, KEY.Key_Tab)
        self.assertTrue(d.poll.hasFocus())
        QTest.keyClicks(d.poll, "0")
        self.assertFalse(d.preview.isEnabled())
        self.assertIn("seconds", d.problem.text())
        d.poll.selectAll()
        QTest.keyClicks(d.poll, "15")
        QTest.keyClick(d.poll, KEY.Key_Tab)
        self.assertTrue(d.link.hasFocus())
        QTest.keyClick(d.link, KEY.Key_Space)
        QTest.keyClick(d.link, KEY.Key_Tab)
        self.assertTrue(d.summary.hasFocus())
        QTest.keyClick(d.summary, KEY.Key_Tab)
        self.assertTrue(d.preview.hasFocus(), d.problem.text())
        self.assertIn("15 seconds", d.preview.accessibleDescription())

    def assert_inert(self, review):
        sheet = review.findChild(PagePreviews).canvas.widget()
        submit = sheet.findChild(QPushButton, "submit")
        table = sheet.findChild(QTableWidget)
        self.assertFalse(submit.isDefault() or submit.autoDefault())
        for widget in (
            submit,
            table,
            sheet.findChild(QLineEdit, "email"),
            sheet.findChild(QLineEdit, "text"),
        ):
            self.assertTrue(widget.isVisible())
            self.assertFalse(widget.isEnabled())
        self.assertEqual(table.rowCount(), 0)
        self.assertEqual(
            [table.horizontalHeaderItem(i).text() for i in range(table.columnCount())],
            ["Created", "Text"],
        )

    def test_review_traversal_survives_native_buttons_losing_tab_focus(self):
        form = self.open_page()
        self.compose(form)
        QTest.keyClick(form.preview, KEY.Key_Return)
        dialog, save = self.review()
        self.wait(dialog.isActiveWindow)
        consent = dialog.findChild(QCheckBox)
        buttons = dialog.findChild(QDialogButtonBox)
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self.wait(lambda: save.isVisible() and cancel.isVisible())
        # Model native styles skipping push buttons in the normal focus chain.
        for button in (cancel, save):
            button.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        consent.setFocus()
        self.wait(consent.hasFocus)
        QTest.keyClick(consent, KEY.Key_Tab)
        self.assertTrue(cancel.hasFocus())
        QTest.keyClick(cancel, KEY.Key_Backtab)
        self.assertTrue(consent.hasFocus())
        QTest.keyClick(consent, KEY.Key_Space)
        ordered = sorted(
            (cancel, save), key=lambda b: b.x(), reverse=dialog.isRightToLeft()
        )
        canvas = dialog.findChild(PagePreviews).canvas
        selected = next(
            b for b in canvas.findChildren(QPushButton, "canvasLayer") if b.isChecked()
        )
        # A platform reordering during enable can put the canvas between
        # the two buttons. Test both sides of the boundary.
        QWidget.setTabOrder(ordered[0], selected)
        for button in ordered:
            button.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        for key, sequence in (
            (KEY.Key_Tab, [*ordered, selected]),
            (KEY.Key_Backtab, [*reversed(ordered), consent]),
        ):
            for target in sequence:
                QTest.keyClick(self.app.focusWidget(), key)
                self.assertTrue(target.hasFocus(), repr(self.app.focusWidget()))
        QTest.keyClick(consent, KEY.Key_Space)
        self.assertFalse(save.isEnabled())
        QTest.keyClick(consent, KEY.Key_Tab)
        self.assertTrue(cancel.hasFocus())
        QTest.keyClick(cancel, KEY.Key_Tab)
        self.assertNotIn(self.app.focusWidget(), (consent, cancel, save, None))
        QTest.keyClick(self.app.focusWidget(), KEY.Key_Escape)
        self.wait(lambda: self.app.activeModalWidget() is form)
        self.assert_files()
        form.reject()

    def test_create_review_cancel_save_and_undo(self):
        d = self.open_page()
        self.compose(d)
        QTest.keyClick(d.preview, KEY.Key_Return)
        review, _ = self.review()
        self.assert_inert(review)
        QTest.keyClick(review, KEY.Key_Escape)
        self.wait(lambda: self.app.activeModalWidget() is d)
        self.assert_files()
        self.assertTrue(d.link.isChecked())
        self.assertEqual(d.poll.text(), "15")
        d.preview.click()
        self.confirm(*self.review())
        self.assert_files(saved=True)
        w = self.window
        self.assertEqual(w.draft.opened["name"], "home")
        _, writer, reader = w.draft.opened["page"]["root"]["children"]
        self.assertEqual(writer["fields"], ["email", "text"])
        self.assertEqual(reader["fields"], ["created", "text"])
        self.assertEqual(
            reader["properties"]["refresh_on"]["value"], writer["binding"] + ".success"
        )
        self.assertTrue(w.reverse_action.isEnabled())
        w.reverse_action.trigger()
        self.confirm(*self.review(removing=True))
        self.assert_files()
        self.assertIsNone(w.draft)


if __name__ == "__main__":
    unittest.main()
