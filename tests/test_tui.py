"""Exercise the installed terminal host without accessing a live project."""

import curses
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from hug.tui import Application, Screen, clean


class TerminalTests(unittest.TestCase):
    def setUp(self):
        self.reader = {
            "kind": "table",
            "columns": ["Quantity"],
            "refresh": "record",
            "title": "History",
            "id": "history",
        }
        self.form = {
            "kind": "form",
            "title": "Record",
            "button": "Record",
            "id": "record",
            "fields": [],
            "clear_on_success": ["note"],
        }
        self.events = []
        self.screen = Mock()
        self.key = (None, "record")
        self.reply = {"result": "Saved"}
        self.app = Application(self)
        self.values = {"note": "007", "quantity": "12"}

    def respond(self, data):
        self.events.append(data["action"])
        if data["action"] == "open":
            return {"root": {"kind": "column", "children": [self.form, self.reader]}}
        if data["action"] == "read":
            return {"error": "Read failed"} if "submit" in self.events else {"rows": []}
        self.assertEqual(data["values"]["note"], "007")
        return self.reply

    def test_failed_refresh_never_replays_a_write(self):
        self.app.render(self.screen)
        self.app.render(self.screen)
        self.assertEqual(self.events, ["open", "read"])
        self.app.submit(self.screen, self.form, self.key, self.values)
        self.assertEqual(self.values, {"quantity": "12"})
        self.assertIn("Saved", self.screen.message)
        self.app.read(self.reader)
        self.assertEqual(self.events, ["open", "read", "submit", "read", "read"])

    def test_denial_and_invalid_input_retain_drafts(self):
        self.form["confirmation"] = "Continue?"
        self.screen.confirm.return_value = False
        self.app.submit(self.screen, self.form, self.key, self.values)
        self.assertEqual(self.events, ["open", "read"])
        self.screen.confirm.return_value = True
        self.reply = {"error": "Invalid", "errors": {"note": "Check note"}}
        self.app.submit(self.screen, self.form, self.key, self.values)
        self.assertEqual(self.values["note"], "007")
        self.assertEqual(self.events, ["open", "read", "submit"])

    def test_nonterminal_refused_before_import(self):
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root) / "opened"
            (Path(root) / "file.py").write_text(
                "from pathlib import Path\nPath('opened').touch()\ndef hello(name: str): return name\n"
            )
            cmd = Path(sys.executable).with_name("hug")
            result = subprocess.run(
                [cmd, "tui", "file.py"],
                cwd=root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                timeout=8,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"interactive terminal", result.stderr)
            self.assertFalse(marker.exists())

    def test_terminal_control_characters_are_inert(self):
        self.assertEqual(clean("Hi\x1b[2J\n"), "Hi [2J ")


class PointerTests(unittest.TestCase):
    def setUp(self):
        self.window = Mock()
        self.window.getmaxyx.return_value = (24, 84)
        for name in (
            "has_colors",
            "mouseinterval",
            "mousemask",
            "set_escdelay",
            "curs_set",
        ):
            self.enterContext(patch("hug.tui.curses." + name, return_value=False))
        self.screen = Screen(self.window)

    def test_menu_routes_once_without_submitting(self):
        session = Mock()
        page = {
            "root": {"kind": "heading", "text": "Example"},
            "navigation": {
                "route": "/",
                "view": "first",
                "menu": [
                    {"path": "/", "text": "Home"},
                    {"path": "/notes", "text": "Notes"},
                ],
            },
        }
        session.respond.return_value = page
        app = Application(session)
        self.window.get_wch.side_effect = [
            curses.KEY_MOUSE,
            curses.KEY_MOUSE,
            curses.KEY_MOUSE,
            "q",
        ]
        with patch(
            "hug.tui.mouse", side_effect=[("click", 10, 1), ("click", 60, 1), None]
        ):
            self.screen.loop(app)
        self.assertEqual(session.respond.call_count, 2)
        session.respond.assert_called_with(
            {"action": "navigate", "path": "/notes", "view": "first"}
        )

    def test_wrapped_tabs_rebuild_targets_and_keep_keyboard_shortcuts(self):
        app = Mock(title="Clock")

        def render(screen):
            screen.tabs(["Home", "Journal", "Today", "Activities"], 0, app.change)
            screen.button("Save", app.save)

        app.render.side_effect = render
        self.window.getmaxyx.side_effect = [(24, 84)] + [(17, 44)] * 4
        self.window.get_wch.side_effect = [
            curses.KEY_RESIZE,
            curses.KEY_MOUSE,
            curses.KEY_RIGHT,
            "3",
            "q",
        ]
        with patch("hug.tui.mouse", return_value=("click", 32, 2)):
            self.screen.loop(app)
        self.assertEqual(app.change.call_args_list, [call(3), call(1), call(2)])
        app.save.assert_not_called()

    def test_modal_owns_clicks_and_requires_explicit_confirmation(self):
        self.window.get_wch.side_effect = [
            curses.KEY_MOUSE,
            "\n",
            "y",
            "e",
            "s",
            "\n",
            curses.KEY_MOUSE,
        ]
        with patch("hug.tui.mouse", side_effect=[("click", 7, 1), ("click", 14, 13)]):
            self.assertFalse(self.screen.confirm("Save?"))
            self.assertTrue(self.screen.confirm("Save?"))
            self.assertTrue(self.screen.confirm("Save?"))

    def test_masked_dialog_cancel_never_draws_secret(self):
        self.window.get_wch.side_effect = ["x", "y", "z", curses.KEY_MOUSE]
        with patch("hug.tui.mouse", return_value=("click", 66, 13)):
            self.assertIsNone(self.screen.ask("Code", secret=True))
        self.assertNotIn("xyz", str(self.window.addstr.call_args_list))


if __name__ == "__main__":
    unittest.main()
