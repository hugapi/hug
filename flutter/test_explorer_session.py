"""Exercise the installed Flutter adapter without a graphical session."""

import unittest
from unittest.mock import Mock

from hug._flutter_explorer import _Session


class ExplorerSessionTests(unittest.TestCase):
    def test_open_only_requests_inventory(self):
        explorer = Mock()
        explorer.request.return_value = {"modules": []}
        session = _Session(explorer)
        self.assertEqual(
            session.respond({"action": "open"}), {"explorer": {"modules": []}}
        )
        explorer.request.assert_called_once_with({"action": "inventory"})

    def test_busy_or_malformed_request_never_runs(self):
        explorer = Mock()
        session = _Session(explorer)
        with session.lock:
            self.assertIn("error", session.respond({"action": "run"}))
        self.assertIn("error", session.respond(["run"]))
        explorer.request.assert_not_called()

    def test_unexpected_failure_does_not_replay_or_leave_lock_held(self):
        explorer = Mock()
        explorer.request.side_effect = [RuntimeError("private"), {"modules": []}]
        session = _Session(explorer)
        failure = session.respond({"action": "run"})
        self.assertNotIn("private", failure["error"])
        self.assertEqual(explorer.request.call_count, 1)
        self.assertIn("explorer", session.respond({"action": "open"}))


if __name__ == "__main__":
    unittest.main()
