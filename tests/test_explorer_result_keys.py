"""Run previews preserve string labels but cannot reuse projected keys."""

import json
import unittest

from hug._explorer import Explorer
from hug._explorer_call import _present


class ResultKeyTests(unittest.TestCase):
    def test_non_string_key_marks_the_whole_preview_incomplete(self):
        for key in (1, True, None, 2.5):
            with self.subTest(key=key):
                row = {str(key): "Amber"}
                reply = _present([{key: "Amber"}, row])
                self.assertEqual(reply["result"], [row, row])
                self.assertEqual(json.loads(reply["display"]), [row, row])
                self.assertTrue(reply["truncated"])
                self.assertIn("key types", reply["guidance"])

    def test_string_labels_alone_remain_complete(self):
        value = {"1": "Amber", "True": "On", "None": "Nil", "2.5": "Half"}
        reply = _present(value)
        self.assertEqual(reply["result"], value)
        self.assertFalse(reply["truncated"])
        self.assertNotIn("guidance", reply)

    def test_first_label_wins_and_hidden_or_oversized_keys_stay_out(self):
        for first, second in ((1, "1"), ("1", 1)):
            with self.subTest(first=first):
                reply = _present(
                    {
                        first: "first",
                        second: "OMITTED",
                        "_internal": "OMITTED",
                        1 << 800: "OMITTED",
                    }
                )
                self.assertEqual(reply["result"], {"1": "first"})
                self.assertNotIn("OMITTED", json.dumps(reply))
                self.assertTrue(reply["truncated"])

    def test_run_reports_loss_even_without_a_collision(self):
        app = Explorer()
        app.request({"action": "describe", "module": "ast"})
        reply = app.request(
            {
                "action": "run",
                "module": "ast",
                "symbol": "literal_eval",
                "values": {"node_or_string": "{1: 'Amber'}"},
            }
        )
        self.assertEqual(reply.get("result"), {"1": "Amber"}, reply)
        self.assertTrue(reply["truncated"])
        self.assertIn("key types", reply["guidance"])
