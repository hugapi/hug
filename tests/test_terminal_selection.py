"""Select from a retained object without trusting the visible preview."""

import unittest
from unittest.mock import Mock

from hug._tui_objects import Objects
from hug._workspace import Workspace


class TerminalSelection(unittest.TestCase):
    def setUp(self):
        self.screen = Mock()
        self.workspace = Workspace()
        self.addCleanup(self.workspace.close)
        self.view = Objects(self.workspace)
        self.view.module = "json"
        self.view.symbol = {"name": "loads", "signature": "(s)"}
        self.assertTrue(self.view.describe(self.screen, module="json", name="loads"))
        self.view.base = self.view.description
        self.view.prepare()
        self.view.args = ['{"0": ["first", "last"]}']
        self.view.label = "orders"
        self.screen.confirm_library.return_value = "once"
        self.view.run(self.screen)
        self.assertEqual(self.view.result["type"], "dict")

    def select(self, key):
        self.screen.ask.return_value = key
        self.view.select_item(self.screen)

    def test_quoted_key_then_negative_index_are_independent_calls(self):
        self.view.render(self.screen)
        shortcuts = {c.args[0]: c.args[2] for c in self.screen.shortcut.call_args_list}
        self.screen.ask.return_value = '"0"'
        self.screen.confirm.return_value = True
        shortcuts["s"]()
        question = self.screen.confirm.call_args.args[0]
        self.assertIn('orders["0"]', question)
        self.assertNotIn(self.view.objects[0]["token"], question)
        self.assertEqual(self.view.result["type"], "list")
        self.select("-1")
        self.assertEqual(self.screen.confirm.call_count, 2)
        self.assertEqual(self.view.result["preview"]["text"], "last")
        self.assertFalse(self.view.grants)
        source = self.workspace.request({"op": "source"})["source"]
        self.assertIn("operator.getitem(orders, '0')", source)
        self.assertIn("operator.getitem(result_2, -1)", source)

    def test_cancel_and_invalid_keys_leave_history_unchanged(self):
        for value in (None, "", "count", "true", "1.5", '["0"]', '{"$ref":"orders"}'):
            self.select(value)
        self.screen.confirm.assert_not_called()
        self.screen.confirm.return_value = False
        self.select('"0"')
        self.screen.confirm.assert_called_once()
        self.assertEqual(len(self.workspace.request({"op": "history"})["history"]), 1)
        self.assertEqual(self.view.result["label"], "orders")

    def test_failed_lookup_preserves_method_and_requires_fresh_review(self):
        self.view.prepare("get")
        self.view.args = ["0"]
        self.screen.confirm.return_value = True
        self.select("0")
        self.assertIn("KeyError", str(self.screen.dialog.call_args))
        self.assertEqual(self.view.result["label"], "orders")
        self.assertEqual(self.view.method, "get")
        self.assertEqual(self.view.args, ["0"])
        self.select('"0"')
        self.assertEqual(self.screen.confirm.call_count, 2)
        self.assertEqual(self.view.result["type"], "list")
