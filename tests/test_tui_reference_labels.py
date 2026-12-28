"""A retained draft owns an ID, not a permanent copy of its display name."""

import curses
import unittest
from unittest.mock import Mock, patch

from hug.tui import Application


class ReferenceLabels(unittest.TestCase):
    def setUp(self):
        self.field = {
            "name": "activity",
            "label": "Activity",
            "kind": "int",
            "reference": True,
        }
        self.page = {
            "root": {
                "kind": "form",
                "id": "record",
                "title": "Record",
                "button": "Save",
                "fields": [self.field],
            }
        }
        self.session = Mock()
        self.session.respond.side_effect = [
            self.page,
            {"items": [{"id": "1", "label": "Paint"}]},
        ]
        self.app = Application(self.session)
        self.screen = Mock()
        self.screen.ask.return_value = ""
        key = (None, "record")
        self.draft = self.app.drafts[key] = {}
        with patch("hug.tui.menu", return_value=0):
            self.app.choose_reference(self.screen, key, self.field, self.draft)
        self.assertEqual(self.activity(), "Activity   ‹ Paint · #1 ›")

    def activity(self):
        self.screen.reset_mock()
        self.app.render(self.screen)
        return self.screen.line.call_args_list[0].args[0]

    def test_return_to_draft_after_rename_keeps_id_without_stale_name(self):
        self.app.open(self.page)
        self.assertEqual(self.activity(), "Activity   ‹ #1 ›")
        self.assertEqual(self.draft, {"activity": "1"})
        self.assertEqual(self.session.respond.call_count, 2)

    def test_refresh_drops_cached_label_without_an_extra_lookup(self):
        self.app.key(self.screen, curses.KEY_F5)
        self.assertEqual(self.activity(), "Activity   ‹ #1 ›")
        self.assertEqual(self.session.respond.call_count, 2)

    def test_replacing_row_does_not_reuse_another_ids_label(self):
        self.draft["activity"] = "2"
        self.assertEqual(self.activity(), "Activity   ‹ #2 ›")


if __name__ == "__main__":
    unittest.main()
