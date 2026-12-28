"""Reflow must not turn an edit into a submission."""

import curses
import unittest
from unittest.mock import Mock, patch

from hug.tui import Screen


class ResizeFocusTests(unittest.TestCase):
    def setUp(self):
        self.window = Mock()
        for name in (
            "has_colors",
            "mouseinterval",
            "mousemask",
            "set_escdelay",
            "curs_set",
        ):
            self.enterContext(patch("hug.tui.curses." + name, return_value=False))
        self.screen = Screen(self.window)
        self.actions = []
        self.app = Mock(title="Home", render=self.render)

    def render(self, screen):
        screen.button("Minutes Ago", self.actions.append, "other form")
        screen.paragraph(
            "Choose an activity. For a timer, enter the amount when you finish."
        )
        screen.button("Minutes Ago", self.actions.append, "edit")
        screen.paragraph("Must be at least 0 and at most 10080.")
        screen.button("Record", self.actions.append, "submit")

    def test_widen_does_not_submit_instead_of_editing(self):
        self.window.getmaxyx.side_effect = [(16, 40)] * 2 + [(24, 80)] * 2
        self.window.get_wch.side_effect = ["\t", curses.KEY_RESIZE, "\r", "q"]
        self.screen.loop(self.app)
        self.assertEqual(self.actions, ["edit"])

    def test_shrink_and_recover_preserves_submit_without_blind_enter(self):
        self.window.getmaxyx.side_effect = (
            [(24, 80)] * 3 + [(6, 20)] * 2 + [(16, 40)] * 2
        )
        self.window.get_wch.side_effect = [
            "\t",
            "\t",
            curses.KEY_RESIZE,
            "\r",
            curses.KEY_RESIZE,
            "\r",
            "q",
        ]
        self.screen.loop(self.app)
        self.assertEqual(self.actions, ["submit"])


if __name__ == "__main__":
    unittest.main()
