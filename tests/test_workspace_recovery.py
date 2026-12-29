"""Only inert, completed steps survive an unexpected worker loss."""

import contextlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug._workspace import Workspace


class InterruptedWorkflow(unittest.TestCase):
    def setUp(self):
        self.workspace = Workspace()
        self.addCleanup(self.workspace.close)
        day = self.send(
            "call",
            module="datetime",
            name="date",
            args=[2024, 2, 29],
            approval="once",
            label="day",
        )
        self.token = day["result"]["token"]
        self.send(
            "invoke", token=self.token, name="isoformat", approval="once", label="text"
        )

    def send(self, op, **fields):
        reply = self.workspace.request(dict(fields, op=op))
        self.assertTrue(reply["ok"], reply)
        return reply

    def interrupt(self):
        self.workspace.timeout = 0.2
        reply = self.workspace.request(
            {
                "op": "call",
                "module": "time",
                "name": "sleep",
                "args": [10],
                "approval": "once",
            }
        )
        self.workspace.timeout = 30
        self.assertFalse(reply["ok"])
        self.assertTrue(reply["expired"])
        self.assertEqual(reply["objects"], [])
        self.assertNotIn("source", reply)
        self.assertIsNone(self.workspace._worker)

    def test_timeout_then_explicit_export_without_restarting(self):
        self.interrupt()
        self.assertEqual(self.send("list")["objects"], [])
        refused = self.workspace.request({"op": "source"})
        self.assertFalse(refused["ok"])
        self.assertTrue(refused["recoverable"])
        preview = self.send("source", prefix=True)
        self.assertIn("interrupted", preview["source"])
        self.assertNotIn("sleep", preview["source"])
        with tempfile.TemporaryDirectory() as folder, contextlib.chdir(folder):
            save = {"op": "save", "prefix": True, "filename": "completed.py"}
            self.assertFalse(self.workspace.request(dict(save, digest="old"))["ok"])
            self.assertFalse(Path("completed.py").exists())
            self.send(**save, digest=preview["digest"])
            source = Path("completed.py").read_text()
            self.assertEqual(source, preview["source"])
            subprocess.run(
                [sys.executable, "-I", "-c", source + "assert text == '2024-02-29'"],
                check=True,
            )
        self.assertIsNone(self.workspace._worker)
        self.send("reset")
        self.assertEqual(self.send("source")["source"], "")
        self.assertFalse(
            self.workspace.request({"op": "inspect", "token": self.token})["ok"]
        )

    def test_killed_process_then_stop_discards_recovery(self):
        process, _ = self.workspace._worker
        process.kill()
        process.wait()
        self.assertTrue(self.workspace.request({"op": "list"})["expired"])
        self.assertIn("isoformat", self.send("source", prefix=True)["source"])
        self.send("stop")
        self.assertEqual(self.send("source")["source"], "")

    def test_only_a_successful_new_call_replaces_the_interrupted_draft(self):
        self.interrupt()
        self.assertTrue(self.workspace.request({"op": "source"})["interrupted"])
        preview = self.send("source", prefix=True)
        call = {"op": "call", "module": "math", "name": "sqrt", "args": [9]}
        self.assertFalse(self.workspace.request(call)["ok"])
        self.assertFalse(
            self.workspace.request(call | {"args": [-1], "approval": "once"})["ok"]
        )
        self.assertEqual(self.send("source", prefix=True), preview)
        self.send(**call, approval="once")
        self.assertFalse(self.workspace.request({"op": "source", "prefix": True})["ok"])
        source = self.send("source")["source"]
        self.assertIn("math.sqrt(9)", source)
        self.assertNotIn("isoformat", source)
        self.assertFalse(
            self.workspace.request({"op": "inspect", "token": self.token})["ok"]
        )

    def test_stop_does_not_keep_a_copy(self):
        self.send("stop")
        self.assertFalse(self.workspace.request({"op": "source", "prefix": True})["ok"])
        self.assertEqual(self.send("source")["source"], "")
