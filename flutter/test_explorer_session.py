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

    def test_workspace_is_explicit_private_and_shares_the_invocation_lock(self):
        explorer = Mock()
        explorer.request.return_value = {"modules": []}
        workspace = Mock()
        workspace.request.return_value = {"ok": False, "error": "Approve first"}
        call = {"op": "call", "module": "PIL.Image", "name": "new"}
        message = {"action": "workspace", "request": call}
        self.assertIn("error", _Session(explorer).respond(message))
        session = _Session(explorer, workspace=workspace)
        self.assertTrue(session.respond({"action": "open"})["explorer"]["workspace"])
        with session.lock:
            self.assertIn("error", session.respond(message))
        self.assertIn("error", session.respond(dict(message, approval="once")))
        workspace.request.assert_not_called()
        self.assertEqual(session.respond(message)["error"], "Approve first")
        workspace.request.assert_called_once_with(call)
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
