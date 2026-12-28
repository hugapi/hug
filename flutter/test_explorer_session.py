"""Exercise the installed Flutter adapter without a graphical session."""

import unittest
from unittest.mock import Mock, patch

from hug._flutter_explorer import _Session


class ExplorerSessionTests(unittest.TestCase):
    def test_private_display_policy_is_scoped_to_the_adapter(self):
        from hug._explorer import Explorer

        shared = Explorer("math.sqrt")
        self.assertTrue(_Session(shared).explorer.local_results)
        self.assertFalse(shared.local_results)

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
        for op in ("call", "invoke"):
            for revision in (None, "", False):
                unbound = dict(call, op=op, approval="once", revision=revision)
                response = session.respond(dict(message, request=unbound))
                self.assertFalse(response["ok"])
                self.assertIn("Load the current inputs", response["error"])
        workspace.request.assert_not_called()
        call["revision"] = "reviewed"
        self.assertEqual(session.respond(message)["error"], "Approve first")
        workspace.request.assert_called_once_with(call)
        explorer.request.assert_called_once_with({"action": "inventory"})

    def test_switch_reads_only_static_package_metadata(self):
        workspace = Mock()
        session = _Session(Mock(), workspace=workspace)
        with (
            patch(
                "hug._distributions.discover",
                return_value=[{"name": "Pillow", "roots": ["PIL"]}],
            ),
            patch("hug._explorer.Explorer") as explorer,
        ):
            self.assertEqual(
                session.respond({"action": "packages"})["packages"][0]["roots"], ["PIL"]
            )
            for invalid in ("../PIL", "math", "PIL.Image"):
                self.assertIn(
                    "error", session.respond({"action": "catalog", "target": invalid})
                )
            explorer.assert_not_called()
            explorer.return_value.request.return_value = {
                "modules": [],
                "external": True,
            }
            reply = session.respond({"action": "catalog", "target": "PIL"})
            self.assertTrue(reply["external"])
            explorer.return_value.request.assert_called_once_with(
                {"action": "inventory"}
            )
        workspace.request.assert_not_called()

    def test_only_explicit_stop_can_interrupt_an_invocation(self):
        workspace = Mock()
        workspace.request.return_value = {"ok": True, "objects": []}
        session = _Session(Mock(), workspace=workspace)
        with session.lock:
            for op in ("reset", "list", "call"):
                request = {"action": "workspace", "request": {"op": op}}
                self.assertIn("error", session.respond(request))
            reply = session.respond({"action": "workspace", "request": {"op": "stop"}})
            self.assertTrue(reply["ok"])
        workspace.request.assert_called_once_with({"op": "stop"})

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
