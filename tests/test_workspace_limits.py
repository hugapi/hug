"""Recovery at installed workspace limits."""

import unittest

from hug._workspace import Workspace


class WorkspaceLimits(unittest.TestCase):
    def setUp(self):
        self.workspace = Workspace()
        self.addCleanup(self.workspace.close)

    def send(self, op, **fields):
        return self.workspace.request({"op": op, **fields})

    def test_release_drops_a_result_but_does_not_erase_history(self):
        call = {"module": "math", "name": "sqrt", "args": [9], "approval": "once"}
        for _ in range(256):
            reply = self.send("call", **call)
            self.assertTrue(reply["ok"], reply.get("error"))
        self.assertEqual(len(reply["objects"]), 256)
        token = reply["result"]["token"]
        self.assertEqual(len(self.send("release", token=token)["objects"]), 255)
        denied = self.send("call", **call)
        self.assertFalse(denied["ok"])
        self.assertIn(
            "Operation limit reached. Export source and reset.", denied["error"]
        )
        self.assertEqual(len(self.send("history")["history"]), 256)
        self.assertTrue(self.send("source")["ok"])
        self.assertTrue(self.send("reset")["ok"])
        self.assertEqual(len(self.send("call", **call)["objects"]), 1)

    def test_source_budget_diagnostic_preserves_export(self):
        for _ in range(11):
            reply = self.send(
                "call",
                module="builtins",
                name="len",
                args=["x" * 200_000],
                approval="once",
            )
            if not reply["ok"]:
                break
        self.assertFalse(reply["ok"])
        self.assertEqual(
            reply["error"], "Session source is too large. Export and reset first."
        )
        self.assertEqual(len(self.send("source")["objects"]), 10)
