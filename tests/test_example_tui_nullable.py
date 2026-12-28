"""Keep the current JSON value visible on a narrow terminal."""

import unittest
from unittest.mock import Mock

from hug._example_tui import Author
from hug.tui import fit


class NullableExampleEditor(unittest.TestCase):
    def test_optional_input_shows_value_before_hint_and_edits_raw_json(self):
        author = Author(None)
        report = {
            "fields": [{"name": "enabled", "type": "bool | None", "required": False}],
            "examples": {"cases": []},
        }
        for inputs, display, raw in [
            ({}, "(default)", ""),
            ({"enabled": None}, "null", "null"),
            ({"enabled": False}, "false", "false"),
        ]:
            with self.subTest(inputs=inputs):
                case = {"name": "Quote", "inputs": inputs, "expect": 7}
                author.choices("quote", report, [case], True)
                author.select(1)
                screen = Mock()
                screen.ask.return_value = None
                author.form(screen)
                text, edit, *args = screen.button.call_args_list[0].args
                # Screen.draw reserves ten columns for padding and controls.
                self.assertIn(display, fit(text, 42 - 10))
                edit(*args)
                self.assertEqual(screen.ask.call_args.args[1], raw)
                self.assertEqual(author.values["input", "enabled"], raw)
