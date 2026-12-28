"""Drafts and explicitly copied results stay local to one terminal window."""

import unittest
from unittest.mock import Mock

from hug._explorer import Explorer
from hug._tui_explorer import Library


class TerminalExplorer(unittest.TestCase):
    def test_receiver_and_recent(self):
        view = Library(Explorer("datetime.date"))
        screen = Mock()
        screen.confirm.return_value = True
        view.values = {"year": "2024", "month": "2", "day": "29"}
        view.run(screen)
        self.assertEqual(view.reply["result"], "2024-02-29")
        screen.choose.side_effect = lambda _, items: items.index("date.isoformat")
        view.methods(screen)
        self.assertEqual(view.title, "datetime.date.isoformat")
        self.assertEqual(view.values["new.day"], "29")
        self.assertEqual(view.reply, {})
        view.run(screen)
        self.assertEqual(view.reply["result"], "2024-02-29")
        screen.choose.side_effect = lambda _, items: items.index("datetime.date")
        view.reopen(screen)
        self.assertEqual(view.title, "datetime.date")
        self.assertEqual(view.values, {})
        self.assertEqual(view.reply, {})
        self.assertEqual(screen.confirm.call_count, 2)

    def test_copy_requires_confirmation(self):
        view = Library(Explorer("math.sqrt"))
        screen = Mock()
        screen.confirm.return_value = True
        screen.choose.return_value = 0
        view.values = {"x": "81"}
        view.run(screen)
        screen.confirm.return_value = False
        view.use_last(screen)
        self.assertEqual(view.values, {"x": "81"})
        screen.confirm.return_value = True
        view.use_last(screen)
        self.assertEqual(view.values, {"x": "9.0"})
        self.assertEqual(view.reply, {})
        view.run(screen)
        self.assertEqual(view.reply["result"], 3)
