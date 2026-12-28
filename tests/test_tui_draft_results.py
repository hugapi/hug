"""A terminal result belongs to the submitted draft, even for nullable fields."""

import unittest
from unittest.mock import Mock

from hug.tui import Application, Screen


class DraftResults(unittest.TestCase):
    def setUp(self):
        self.session = Mock()
        self.session.respond.return_value = {}
        self.app = Application(self.session)
        self.key = (None, "quote")
        self.form = {
            "id": "quote",
            "title": "Quote",
            "button": "Calculate",
            "fields": [
                {
                    "name": "enabled",
                    "label": "Enabled",
                    "kind": "bool",
                    "nullable": True,
                    "default": True,
                },
                {"name": "note", "label": "Note", "kind": "str", "default": ""},
            ],
        }
        self.screen = Screen.__new__(Screen)
        self.screen.cols = 70
        self.screen.ask = Mock(return_value=None)
        self.app.results[self.key] = {"result": "Previous quote"}
        self.app.results[None, "other"] = {"result": "Other form"}

    def render(self):
        self.screen.rows = []
        self.app.form(self.screen, self.form)
        return {label: action for label, action, _ in self.screen.rows}

    def test_edit_null_and_reset_clear_only_this_result_without_submitting(self):
        for label, draft in [
            ("Enabled   ‹ [x] ›", {"enabled": False}),
            ("Set null", {"enabled": None}),
            ("Reset Enabled", {}),
        ]:
            with self.subTest(action=label):
                self.app.results[self.key] = {"result": "Previous quote"}
                rows = self.render()
                self.assertIn("Previous quote", rows)
                rows[label]()
                self.assertEqual(self.app.drafts[self.key], draft)
                self.assertNotIn("Previous quote", self.render())
                self.assertIn((None, "other"), self.app.results)
        self.session.respond.assert_called_once_with({"action": "open"})

    def test_cancel_keeps_result_and_edit_keeps_other_validation_errors(self):
        self.render()["Note   ‹  ›"]()
        self.assertIn("Previous quote", self.render())
        self.app.results[self.key] = {"errors": {"note": "Explain this quote"}}
        self.render()["Set null"]()
        self.assertIn("Explain this quote", self.render())
