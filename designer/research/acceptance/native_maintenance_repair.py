"""Repair the board writer's renamed input in a private native maintenance copy."""

import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QDialogButtonBox, QPlainTextEdit

from hug_studio.repair import RepairDialog

KEY = Qt.Key


class Repair:
    def repair(self, w, root, step):
        """Start on app.py:home at checkpoint 2 or 10. Return verified source bytes."""
        self.assertIn(step, (2, 10))
        self.assertFalse(root.is_symlink())
        self.assertIn(Path(tempfile.gettempdir()).resolve(), root.resolve().parents)
        self.wait(lambda: w.draft and not w.pending and not w.saving)
        previous = w.draft.opened
        self.assertEqual((previous["settings"], previous["name"]), ("app.py", "home"))
        self.assertFalse(w.draft.dirty)
        self.assertTrue(w.watch.isActive())
        action = w.commands["repair"]
        self.assertFalse(action.isEnabled())

        def files():
            self.assertEqual({p.name for p in root.iterdir()}, {"app.py", "posts.py"})
            for p in root.iterdir():
                self.assertTrue(
                    p.is_file() and not p.is_symlink() and p.stat().st_nlink == 1
                )
            return {p.name: p.read_bytes() for p in root.iterdir()}

        def replace(source, old, new):
            self.assertEqual(source.count(old), 1)
            return source.replace(old, new)

        def tab_to(control, limit):
            self.wait(lambda: self.app.focusWidget() is not None)
            for _ in range(limit):
                if control.hasFocus():
                    break
                QTest.keyClick(self.app.focusWidget(), KEY.Key_Tab)
            self.assertTrue(control.hasFocus())

        before = files()
        posts = replace(before["posts.py"], b"text: Annotated", b"message: Annotated")
        posts = replace(posts, b"Post(email, text,", b"Post(email, message,")
        self.assertIn(b"rows=5" if step == 2 else b"rows=7", posts)
        # Keep Post.text and the public table column. Only the two success
        # settings need repair after editing the writer in Python.
        expected = before["app.py"]
        for old in (b'clear_on_success=["text"]', b'focus_on_success="text"'):
            expected = replace(expected, old, old.replace(b"text", b"message"))
        (root / "posts.py").write_bytes(posts)
        stale = before | {"posts.py": posts}
        self.wait(lambda: action.isEnabled() and not w.pending)
        self.assertIs(w.previous, previous)
        w.activateWindow()
        self.wait(w.isActiveWindow)
        QTest.keySequence(w, QKeySequence("Alt+1"))
        repair = w.layer_actions["repair"]
        tab_to(repair, 24)
        QTest.keyClick(repair, KEY.Key_Space)
        self.wait(lambda: isinstance(self.app.activeModalWidget(), RepairDialog))
        form = self.app.activeModalWidget()
        (combo,) = form.replacements
        self.assertEqual(
            combo.accessibleName(), "Replacement input for create_post_form.text"
        )
        for name in ("clear_on_success", "focus_on_success"):
            self.assertIn(name, combo.accessibleDescription())
        self.assertIsNone(combo.currentData())
        self.assertFalse(form.review.isEnabled())
        self.wait(combo.hasFocus)
        QTest.keyClick(combo, KEY.Key_End)
        self.assertEqual(combo.currentData(), "message")
        self.assertTrue(form.review.isEnabled())

        for confirm in (False, True):
            self.assertEqual(combo.currentData(), "message")
            tab_to(form.review, 2)
            QTest.keyClick(form.review, KEY.Key_Return)
            self.wait(lambda: not w.pending and self.app.activeModalWidget())
            dialog = self.app.activeModalWidget()
            self.assertIsNot(dialog, form, form.review_error.text())
            details = {
                area.accessibleName(): area.toPlainText()
                for area in dialog.findChildren(QPlainTextEdit)
            }
            changes = [
                line
                for line in details["Python changes"].splitlines()
                if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
            ]
            self.assertEqual(
                changes,
                [
                    '-        clear_on_success=["text"],',
                    '-        focus_on_success="text",',
                    '+        clear_on_success=["message"],',
                    '+        focus_on_success="message",',
                ],
            )
            self.assertEqual(files(), stale)
            save = dialog.findChild(QDialogButtonBox).button(
                QDialogButtonBox.StandardButton.Save
            )
            self.assertFalse(save.isEnabled())
            if not confirm:
                QTest.keyClick(dialog, KEY.Key_Escape)
                self.wait(lambda: self.app.activeModalWidget() is form)
                self.assertEqual(files(), stale)
                continue
            approve = dialog.findChild(QCheckBox)
            tab_to(approve, 6)
            QTest.keyClick(approve, KEY.Key_Space)
            self.assertTrue(save.isEnabled())
            tab_to(save, 2)
            QTest.keyClick(save, KEY.Key_Space)

        self.wait(
            lambda: not w.pending and not w.saving and not self.app.activeModalWidget()
        )
        self.assertFalse(action.isEnabled())
        self.assertFalse(w.draft.dirty)
        writer, table = w.draft.opened["page"]["root"]["children"][-2:]
        self.assertEqual(writer["fields"], ["email", "message"])
        for name in ("clear_on_success", "focus_on_success"):
            self.assertEqual(writer["properties"][name]["value"], "message")
        self.assertEqual(
            table["properties"]["refresh_on"]["value"], "create_post_form.success"
        )
        self.assertEqual(
            table["fields"], ["created", "text"] if step == 2 else ["text", "created"]
        )
        repaired = {"app.py": expected, "posts.py": posts}
        self.assertEqual(files(), repaired)
        return repaired
