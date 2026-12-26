"""Keyboard edits for the seven visual board maintenance cards."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QDialogButtonBox, QLineEdit, QPlainTextEdit

KEY = Qt.Key
STANDARD = QKeySequence.StandardKey
EXPECTED = {
    2: "page_size=10,",
    3: 'hug.heading("Dispatches")',
    4: 'button="Share"',
    5: 'columns=["text", "created"]',
    6: "refresh_every=15,",
    7: 'hug.text("Please use fictional data.")',
    10: "refresh_every=15,",
}


class Edits:
    """Use the installed window and the bounded wait from qt_roundtrip.Board."""

    def _tab_to(self, widget):
        self.wait(lambda: self.app.focusWidget() is not None)
        for _ in range(20):
            if widget.hasFocus():
                return
            QTest.keyClick(self.app.focusWidget(), KEY.Key_Tab)
        self.fail(f"Could not tab to {widget.accessibleName() or widget.objectName()}")

    def _replace(self, field, text):
        self._tab_to(field)
        QTest.keySequence(field, QKeySequence(STANDARD.SelectAll))
        QTest.keyClicks(field, text)
        self.assertEqual(field.text(), text)

    def _page_form(self, w, step):
        if step == 7:
            QTest.keySequence(w.tree, QKeySequence("Ctrl+I"))
        else:
            options = w.layer_actions["options"]
            self._tab_to(options)
            QTest.keyClick(options, KEY.Key_Space)
        self.wait(lambda: self.app.activeModalWidget() is not None)
        form = self.app.activeModalWidget()
        if step == 7:
            self.assertEqual(form.kind.currentData(), "text")
            self.assertEqual(form.position.currentData(), 1)
            self._replace(form.text, "Please use fictional data.")
        else:
            self.assertEqual(form.connection.currentText(), "create_post_form.success")
            if step == 2:
                self._replace(form.rows, "10")
            elif step == 5:
                self._tab_to(form.columns)
                QTest.keyClick(form.columns, KEY.Key_Down)
                self.assertEqual(form.columns.currentItem().text(), "text")
                self._tab_to(form.up)
                QTest.keyClick(form.up, KEY.Key_Space)
            elif step == 6:
                self._replace(form.seconds, "15")
            elif step == 10:
                self.assertTrue(form.polling.isChecked())
                self._tab_to(form.polling)
                QTest.keyClick(form.polling, KEY.Key_Space)
        self.assertTrue(form.review.isEnabled())
        return form

    def edit(self, w, step):
        """Review twice and save once. The driver compares both files after each card."""
        self.assertIn(step, EXPECTED)
        self.wait(lambda: w.draft and not w.pending and not w.loading)
        revision = w.draft.opened["revision"]
        w.activateWindow()
        self.wait(w.isActiveWindow)
        QTest.keySequence(w, QKeySequence("Alt+1"))
        self._tab_to(w.tree)
        QTest.keyClick(w.tree, KEY.Key_Home)
        # Card 7 adds the reminder after the heading, moving the table down one.
        index = {3: 0, 4: 1, 7: 0, 10: 3}.get(step, 2)
        for _ in range(index + 1):
            QTest.keyClick(w.tree, KEY.Key_Down)
        self.assertEqual(w.selection, f"0.{index}")

        if step in (3, 4):
            form = None
            prop, text = ("text", "Dispatches") if step == 3 else ("button", "Share")
            field = w.inspector.widget().findChild(QLineEdit, "prop-" + prop)
            QTest.keySequence(w.tree, QKeySequence("Alt+3"))
            self._replace(field, text)
            self.wait(lambda: w.preview_generation == w.generation and not w.pending)
            self.assertTrue(w.review_action.isEnabled())
            self.assertEqual(w.tree.currentItem().text(0), text)
        else:
            form = self._page_form(w, step)
            operation = form.operation()

        def review_changes():
            if form is None:
                QTest.keySequence(field, QKeySequence(STANDARD.Save))
            else:
                self._tab_to(form.review)
                QTest.keyClick(form.review, KEY.Key_Space)
            self.wait(
                lambda: (
                    self.app.activeModalWidget()
                    and self.app.activeModalWidget() is not form
                )
            )
            dialog = self.app.activeModalWidget()
            fields = {
                item.accessibleName(): item.toPlainText()
                for item in dialog.findChildren(QPlainTextEdit)
            }
            if form is not None:
                self.assertTrue(fields["Access and effects"])
                return dialog, fields["Python changes"]
            return dialog, fields["Proposed changes"]

        review, first = review_changes()
        direction = "-" if step == 10 else "+"
        self.assertTrue(
            any(
                line.startswith(direction) and EXPECTED[step] in line
                for line in first.splitlines()
            ),
            first,
        )
        QTest.keyClick(review, KEY.Key_Escape)
        self.wait(lambda: not w.saving and self.app.activeModalWidget() is form)
        self.assertEqual(w.draft.opened["revision"], revision)
        if form is None:
            w.activateWindow()
            self.wait(field.hasFocus)
            self.assertEqual(field.text(), text)
            self.assertTrue(w.draft.dirty)
        else:
            self.assertEqual(form.operation(), operation)

        review, second = review_changes()
        self.assertEqual(second, first)
        save = review.findChild(QDialogButtonBox).button(
            QDialogButtonBox.StandardButton.Save
        )
        if form is not None:
            self.assertFalse(save.isEnabled())
            consent = review.findChild(QCheckBox)
            self._tab_to(consent)
            QTest.keyClick(consent, KEY.Key_Space)
        self.assertTrue(save.isEnabled())
        self._tab_to(save)
        QTest.keyClick(save, KEY.Key_Space)
        self.wait(
            lambda: (
                not w.saving
                and not w.loading
                and not w.pending
                and w.draft.opened["revision"] != revision
            )
        )
        self.assertFalse(w.draft.dirty)
