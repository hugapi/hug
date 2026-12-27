"""Check the signed-in app bridge without opening sockets."""

import json
import runpy
import tempfile
import unittest
from pathlib import Path

from hug import _worker

runtime = runpy.run_path(str(Path(__file__).with_name("runtime.py")))
SOURCE = """import hug

teams = {"Kim": "blue_quarry", "Jo": "blue_quarry", "Ren": "oak_hill", "Nat": "oak_hill"}
calls = []
failure = False

def identify(request):
    if request.authorization.removeprefix("test-") not in teams:
        raise PermissionError
    return request.authorization.removeprefix("test-")

def save(note: str, *, _actor):
    if not note:
        raise hug.InputError("note", "Enter a note.")
    calls.append("save")
    return "Saved"

def unrelated(*, _actor):
    return "Done"

def rows(*, _actor):
    calls.append("read")
    if failure == "deny":
        raise PermissionError("private detail")
    if failure:
        raise RuntimeError("private detail")
    return [{"count": 1}]

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    entry = hug.form(save)
    return hug.column(
        entry,
        hug.form(unrelated),
        hug.table(rows, key="left", columns=["count"], refresh_on=entry.success, notify_peers=teams[_actor]),
        hug.table(rows, key="right", columns=["count"], invalidate_on=entry.success, notify_peers=teams[_actor]),
        hug.table(rows, key="local", columns=["count"], refresh_on=entry.success),
    )
"""


class Notices(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "example.py"
        path.write_text(SOURCE)
        self.module = _worker._load(path)
        template = runtime["Session"]()
        runtime["prepare"](
            template, self.module, path, None, lambda x: x, None, {"sign_in": True}
        )
        self.accounts = runtime["_WebAccounts"](template)
        self.addCleanup(self.accounts.close)
        self.jo = self.login("Jo")
        self.kim = self.login("Kim")
        self.ren = self.login("Ren")
        self.nat = self.login("Nat")
        for access in (self.jo, self.kim, self.ren, self.nat):
            for table in ("left", "right"):
                self.assertIn("rows", self.send(access, "read", table))
        self.module.calls.clear()

    def login(self, name):
        reply = self.accounts.respond(
            {"action": "sign_in", "authorization": "test-" + name}
        )
        self.assertNotIn(self.module.teams[name], json.dumps(reply))
        self.assertTrue(reply["root"]["children"][2]["check_changes"])
        self.assertNotIn("check_changes", reply["root"]["children"][-1])
        return reply["access"]

    def send(self, access, action="check_changes", key="left", **extra):
        return self.accounts.respond(
            dict(access=access, action=action, id=key, **extra)
        )

    def save(self, access, note="test"):
        return self.send(access, "submit", "save", values={"note": note})

    def test_only_linked_success_in_same_audience_and_one_flag_per_placement(self):
        self.assertIn("errors", self.save(self.jo, ""))
        self.assertIn("result", self.send(self.jo, "submit", "unrelated", values={}))
        self.assertEqual(self.send(self.kim), {"stale": False})
        self.assertIn("result", self.save(self.jo))
        self.assertIn("result", self.save(self.jo))
        before = self.accounts.clients[self.kim][2]
        for _ in range(2):
            self.assertEqual(self.send(self.kim), {"stale": True})
        self.assertEqual(self.accounts.clients[self.kim][2], before)
        self.assertEqual(self.send(self.kim, key="local"), {"denied": True})
        self.assertEqual(self.send(self.jo), {"stale": False})
        self.assertEqual(self.send(self.ren), {"stale": False})
        self.assertEqual(self.send(self.nat), {"stale": False})
        self.assertEqual(self.send(self.login("Kim")), {"stale": False})
        self.assertIn("result", self.save(self.ren))
        self.assertEqual(self.send(self.nat), {"stale": True})
        self.assertEqual(self.send(self.jo), {"stale": False})
        self.assertEqual(self.module.calls, ["save"] * 3)
        self.module.failure = True
        self.assertIn("error", self.send(self.kim, "read"))
        self.assertEqual(self.send(self.kim), {"stale": True})
        self.module.failure = False
        self.assertEqual(self.send(self.kim, "read"), {"rows": [["1"]]})
        self.assertEqual(self.send(self.kim), {"stale": False})
        self.assertEqual(self.send(self.kim, key="right"), {"stale": True})
        self.assertEqual(self.module.calls, ["save"] * 3 + ["read", "read"])

    def test_changed_scope_revocation_expiry_and_foreign_requests_disclose_nothing(
        self,
    ):
        self.save(self.jo)
        self.assertEqual(self.send(self.kim, audience="blue_quarry"), {"denied": True})
        self.assertEqual(self.send("expired"), {"denied": True})
        self.module.teams["Kim"] = "oak_hill"
        self.assertEqual(self.send(self.kim), {"denied": True})
        self.assertNotIn(self.kim, self.accounts.clients)
        del self.module.teams["Jo"]
        self.assertEqual(self.send(self.jo), {"denied": True})
        self.accounts.IDLE_SECONDS = 0
        self.assertEqual(self.send(self.nat), {"denied": True})
        self.assertEqual(self.accounts.clients, {})
        self.assertEqual(self.module.calls, ["save"])

    def test_no_subscription_before_a_read_and_end_access_on_reader_denial(self):
        new_tab = self.login("Kim")
        self.save(self.jo)
        self.assertEqual(self.send(new_tab), {"stale": False})
        self.assertEqual(self.send(self.kim), {"stale": True})
        self.module.failure = "deny"
        self.assertTrue(self.send(self.kim, "read")["denied"])
        self.assertEqual(self.send(self.kim), {"denied": True})
        self.assertNotIn(self.kim, self.accounts.clients)
