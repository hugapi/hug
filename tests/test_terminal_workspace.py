"""Keyboard interactions with the selected local object worker."""

import threading
import unittest
from unittest.mock import Mock

from hug._tui_objects import Objects


class TerminalWorkspace(unittest.TestCase):
    def setUp(self):
        self.s = Mock(rows=[])
        self.worker = Mock()
        self.view = Objects(self.worker)
        self.view.symbol = {"name": "probe", "signature": "()"}
        self.view.module = "sample"
        self.view.prepare()
        self.view.result = {"token": "opaque", "label": "selected"}
        self.view.objects = [self.view.result]

    def test_stop_discards_all_approvals_and_objects_without_replay(self):
        stopped = threading.Event()

        def request(message):
            if message["op"] == "stop":
                stopped.set()
                return {"ok": True, "objects": []}
            self.assertTrue(stopped.wait(3))
            return {"ok": False, "error": "interrupted"}

        self.worker.request.side_effect = request
        self.s.window.get_wch.return_value = "\x1b"
        self.view.grants.add(("sample", "probe"))
        self.view.run(self.s)
        self.assertEqual(
            [c.args[0]["op"] for c in self.worker.request.call_args_list],
            ["call", "stop"],
        )
        self.assertEqual(self.view.objects, [])
        self.assertFalse(self.view.grants)
        self.assertIsNone(self.view.result)
        self.assertIn("Stopped", self.s.message)

    def test_take_and_decode_are_deliberate(self):
        self.s.ask.return_value = "51"
        self.view.convert(self.s, "iterator")
        self.s.ask.return_value = "3"
        self.s.confirm.return_value = False
        self.view.convert(self.s, "iterator")
        self.s.choose.return_value = 1
        self.view.convert(self.s, "bytes")
        self.worker.request.assert_not_called()
        self.s.confirm.return_value = True
        self.worker.request.return_value = {"ok": True, "objects": []}
        self.view.convert(self.s, "iterator")
        self.worker.request.assert_called_with(
            {"op": "take", "token": "opaque", "limit": 3, "approval": "once"}
        )
        self.view.convert(self.s, "bytes")
        self.worker.request.assert_called_with(
            {"op": "decode", "token": "opaque", "encoding": "ascii", "approval": "once"}
        )
