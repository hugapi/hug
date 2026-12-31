"""Shared forms and checkboxes edited through the terminal view."""

import runpy
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Literal
from unittest.mock import Mock

import hug
from hug import tui, ui

written = Mock()


def save(
    title: str,
    count: int = 1,
    size: Literal["small", "large"] = "small",
    urgent: bool = False,
    note: str | None = None,
):
    """Record one synthetic entry."""
    if count < 1:
        raise hug.InputError("count", "Choose at least one.")
    written(title, count, size, urgent, note)


def erase(title: str = "all"):
    written("erase", title)


def text(view, w=40, h=40):
    rows = [""] * h
    for span in view.frame(w, h):
        assert 0 <= span.y < h
        rows[span.y] += span.text
    return "\n".join(rows)


class Forms(unittest.TestCase):
    def setUp(self):
        written.reset_mock(side_effect=True)

    def open(self, view, **kwargs):
        session = ui.session(view, state=dict)
        self.addCleanup(session.close)
        return tui.View(session, **kwargs)

    def press(self, app, *keys):
        for key in keys:
            app.key(key)

    def focus(self, app, name, kind="field"):
        app.focus = next(k for k in app.controls if k[1:] == (name, kind))
        app.explicit_focus = True

    def test_edit_correct_and_submit_once(self):
        app = self.open(lambda _: ui.column(hug.form(save), ui.display("List")))
        self.assertIn("required", text(app))
        self.press(app, "Enter", *"q F1", "Left", "Backspace", "End", "Enter")
        self.assertEqual(app.focus[1:], ("count", "field"))
        self.assertIn("Title: q 1", text(app))
        self.press(app, "Enter", "Backspace", "0", "Enter")
        self.press(app, "Enter", "Down", "Enter")
        self.focus(app, "urgent")
        self.press(app, " ")
        self.focus(app, None, "submit")
        self.press(app, "Enter")
        self.assertIn("! Choose at least one.", text(app))
        self.assertEqual(app.focus[1:], ("count", "field"))
        written.assert_not_called()
        self.press(app, "Enter", "Backspace", "3", "Tab")
        self.assertNotIn("Choose at least", text(app))
        self.focus(app, "note", "null")
        self.press(app, "Enter")
        self.assertIn("[ ] Note", text(app))
        self.focus(app, None, "submit")
        self.press(app, "Enter")
        written.assert_called_once_with("q 1", 3, "large", True, "")
        self.assertIn("Saved", text(app))
        for size in ((40, 16), (10, 4), (80, 24), (9, 3)):
            text(app, *size)
        written.assert_called_once()

    def test_defaults_and_escape_leave_the_draft_alone(self):
        app = self.open(lambda _: hug.form(save))
        self.press(app, "Enter", *"cat", "Enter", "Enter", "9", "Escape")
        self.assertIn("Count: 1", text(app))
        self.focus(app, None, "submit")
        self.press(app, "Enter")
        written.assert_called_once_with("cat", 1, "small", False, None)

    def test_unrelated_action_keeps_draft_and_moving_the_form_does_not_send(self):
        def view(state):
            def swap():
                state["wide"] = not state.get("wide")

            form = hug.form(save)
            button = ui.button("Swap", swap, key="swap", shortcuts=("s",))
            return (
                ui.row(button, form) if state.get("wide") else ui.column(form, button)
            )

        app = self.open(view)
        self.press(app, "Enter", *"sss", "Enter", "s")
        self.assertEqual(app.root["revision"], 1)
        self.assertIn("sss", text(app, 80, 24))
        written.assert_not_called()

    def test_literal_paste_newlines_and_limits(self):
        app = self.open(lambda _: hug.form(save))
        app.paste("ignored")
        self.assertIsNone(app.paste_limit)
        self.press(app, "Enter")
        for bad in (None, "\x1b[2J", "x" * 5000):
            app.paste(bad)
            self.assertIn("Paste rejected", text(app))
        app.paste("one\r\ntwo\tq")
        self.press(app, "Up", "End", "F4", "e", "\u0301", "Backspace")
        self.assertIn("one↵│↵two", text(app))
        self.press(app, "Down", "Home", "Delete", "Tab")
        self.focus(app, None, "submit")
        self.press(app, "Enter")
        self.assertEqual(written.call_args.args[0], "one\n\nwo\tq")

    def test_caret_stays_visible_and_ascii(self):
        app = self.open(lambda _: hug.form(save), ascii_only=True)
        self.press(app, "Enter")
        app.paste("界" * 60 + "\nend")
        frame = text(app, 24, 16)
        self.assertTrue(frame.isascii())
        self.assertIn("end|", frame)

    def test_destructive_form_needs_a_separate_choice(self):
        app = self.open(lambda _: hug.form(erase, destructive=True, button="Erase"))
        self.focus(app, None, "submit")
        self.press(app, "Enter")
        self.assertIn("permanently remove data", text(app, 40, 16).replace("\n", " "))
        self.press(app, "Enter")
        written.assert_not_called()
        self.press(app, "Enter", "Escape")
        written.assert_not_called()
        self.press(app, "Enter", "Down", "Enter")
        written.assert_called_once_with("erase", "all")

    def test_completed_write_with_a_broken_view_is_not_called_unknown(self):
        def view(_):
            if written.called:
                raise ValueError("private")
            return hug.form(save)

        app = self.open(view)
        self.press(app, "Enter", "x", "Enter")
        self.focus(app, None, "submit")
        self.press(app, "Enter")
        frame = text(app)
        self.assertIn("Action completed", frame)
        self.assertNotIn("private", frame)
        self.assertFalse(app.drafts)
        self.assertFalse(app.key("Enter"))
        written.assert_called_once()

    def test_family_board_conflict_and_pointer(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = Path(__file__).resolve().parents[1] / "examples/family_board/app.py"
        shutil.copy(source, directory)
        app = runpy.run_path(str(directory / "app.py"))
        one = self.open(app["board"])
        self.press(one, "Enter", *"Feed cat", "Enter", "Enter")
        self.assertIn("[ ] Feed cat", text(one))
        self.assertEqual(one.focus[1:], ("task", "field"))
        self.assertIn("Task: required", text(one))
        two = self.open(app["board"])
        x, y, *_ = next(hit for hit in one.hits if hit[3] == "chore-1")
        one.click(x + 1, y)
        self.assertIn("[x] Feed cat", text(one))
        two.focus, two.explicit_focus = "chore-1", True
        self.press(two, "Enter")
        frame = text(two, 40, 16)
        self.assertIn("Someone edited this chore.", frame)
        self.assertIn("new list.", frame)
        self.assertIn("[x] Feed cat", frame)
        self.assertEqual(app["chores"].get(1).revision, 2)


if __name__ == "__main__":
    unittest.main()
