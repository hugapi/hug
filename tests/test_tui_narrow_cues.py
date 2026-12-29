"""Keyboard cues must survive clipping by the actual dialog renderer."""

import curses
import unittest
from unittest.mock import Mock, patch

from hug.tui import Screen


class NarrowCueTests(unittest.TestCase):
    def setUp(self):
        self.window = Mock()
        for name in ("has_colors", "mouseinterval", "mousemask", "set_escdelay"):
            self.enterContext(patch("hug.tui.curses." + name, return_value=False))
        self.screen = Screen(self.window)

    def rendered(self):
        return [call.args[2].rstrip() for call in self.window.addstr.call_args_list]

    def test_resize_keeps_draft_and_complete_shortcuts_until_escape(self):
        self.window.getmaxyx.side_effect = [(12, 38), (16, 40), (24, 80)]
        self.window.get_wch.side_effect = [curses.KEY_RESIZE, curses.KEY_RESIZE, "\x1b"]
        self.assertIsNone(self.screen.ask("Note", value="Unsaved"))
        rows = self.rendered()
        self.assertEqual(rows.count(" Unsaved"), 3)
        self.assertEqual(rows.count("Ctrl+U Clear · Enter Apply"), 2)
        self.assertIn("Ctrl+U  Clear   ·   Enter  Apply", rows)

    def test_clear_and_apply_at_minimum_width(self):
        self.window.getmaxyx.return_value = (12, 30)
        self.window.get_wch.side_effect = ["\x15", "q", "\r"]
        self.assertEqual(self.screen.ask("Note", value="old"), "q")
        self.assertIn("^U Clear Enter Apply", self.rendered())

    def test_masked_input_names_sign_in_instead_of_apply(self):
        self.window.getmaxyx.side_effect = [(12, 38), (12, 30)]
        self.window.get_wch.side_effect = [curses.KEY_RESIZE, "\x1b"]
        self.assertIsNone(self.screen.ask("Auth", value="hidden", secret=True))
        rows = self.rendered()
        self.assertIn("Masked · Enter to sign in", rows)
        self.assertIn("Masked Enter Sign in", rows)
        self.assertNotIn("hidden", "".join(rows))


if __name__ == "__main__":
    unittest.main()
