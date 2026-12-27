"""Bounded lock-release and audience checks for the private Flutter bridge."""

import runpy
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from hug import _worker

fixtures = runpy.run_path(str(Path(__file__).with_name("test_peer_notices.py")))
runtime = fixtures["runtime"]
DENIED = {"denied": True}


class WaitChanges(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "app.py"
        path.write_text(fixtures["SOURCE"])
        self.module = _worker._load(path)
        template = runtime["Session"]()
        runtime["prepare"](
            template, self.module, path, None, lambda x: x, None, {"sign_in": True}
        )
        self.pool = self.enterContext(ThreadPoolExecutor(max_workers=8))
        self.accounts = runtime["_WebAccounts"](template)
        self.addCleanup(self.accounts.close)
        self.jo = self.login("Jo")
        self.kim = self.login("Kim")
        self.ren = self.login("Ren")
        self.module.calls.clear()

    def login(self, name, *, read=True):
        result = self.accounts.respond(
            {"action": "sign_in", "authorization": "test-" + name}
        )
        self.assertIs(result["wait_changes"], True)
        key = result["access"]
        if read:
            for table in ("left", "right"):
                self.assertIn("rows", self.request(key, "read", id=table))
        return key

    def request(self, key, action="wait_changes", **kwargs):
        return self.accounts.respond({"action": action, "access": key, **kwargs})

    def save(self, key, note="fixture"):
        return self.request(key, "submit", id="save", values={"note": note})

    def park(self, key, *ids):
        pending = self.pool.submit(self.request, key, ids=list(ids))
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            with self.accounts.lock:
                if key in self.accounts.waiters:
                    return pending
            if pending.done():
                self.fail(f"Premature wait response: {pending.result()}")
            time.sleep(0.002)
        self.fail("Could not enter the wait.")

    def test_only_requested_peer_success_wakes_without_consuming_notice(self):
        session, _, last = self.accounts.clients[self.kim]
        with patch.object(session.guard, "check", wraps=session.guard.check) as check:
            pending = self.park(self.kim, "right", "left")
            self.assertEqual(check.call_count, 1)
            self.assertEqual(self.request(self.kim, ids=["left"]), {"busy": True})
            self.assertIn("result", self.save(self.ren))
            self.assertIn("errors", self.save(self.jo, ""))
            self.assertIn(
                "result", self.request(self.jo, "submit", id="unrelated", values={})
            )
            self.assertFalse(pending.done())
            self.assertIn("result", self.save(self.jo))
            self.assertEqual(pending.result(2), {"changed": ["right", "left"]})
            self.assertEqual(check.call_count, 2)
        self.assertEqual(self.request(self.kim, ids=["right"]), {"changed": ["right"]})
        self.assertEqual(
            self.request(self.kim, "check_changes", id="right"), {"stale": True}
        )
        self.assertEqual(self.accounts.clients[self.kim][2], last)
        self.assertEqual(self.module.calls, ["save", "save"])
        self.assertIn("rows", self.request(self.kim, "read", id="right"))
        self.assertEqual(
            self.request(self.kim, ids=["right", "left"]), {"changed": ["left"]}
        )

    def test_refuse_arbitrary_unread_or_local_only_keys_without_disclosure(self):
        self.assertEqual(self.request("unknown", ids=["left"]), DENIED)
        self.assertEqual(
            self.request(self.login("Jo", read=False), ids=["left"]), DENIED
        )
        self.assertEqual(
            self.request(self.jo, ids=["left"], scope="blue_quarry"), DENIED
        )
        for ids in (
            None,
            [],
            "left",
            [None],
            [{}],
            ["left", "left"],
            ["local"],
            ["right", "missing"],
        ):
            self.assertEqual(self.request(self.kim, ids=ids), DENIED)
        self.assertEqual(self.accounts.waiters, {})
        self.assertEqual(self.module.calls, [])

    def test_recheck_access_and_page_audience_after_wake(self):
        for changed_scope in ("other", None):
            pending = self.park(self.kim, "left")
            if changed_scope:
                self.module.teams["Kim"] = changed_scope
            else:
                del self.module.teams["Kim"]
            self.assertIn("result", self.save(self.jo))
            self.assertEqual(pending.result(2), DENIED)
            self.assertNotIn(self.kim, self.accounts.clients)
            self.module.teams["Kim"] = self.module.teams["Jo"]
            self.kim = self.login("Kim")

    def test_failed_refresh_keeps_subscription_and_notice_until_successful_read(self):
        pending = self.park(self.kim, "left")
        self.module.failure = True
        self.assertIn("error", self.request(self.kim, "read", id="left"))
        self.assertFalse(pending.done())
        self.assertIn("result", self.save(self.jo))
        changed = {"changed": ["left"]}
        self.assertEqual(pending.result(2), changed)
        self.assertIn("error", self.request(self.kim, "read", id="left"))
        self.assertEqual(self.request(self.kim, ids=["left"]), changed)
        self.assertEqual(self.request(self.kim, "check_session"), {"connected": True})
        self.module.failure = False
        self.assertEqual(self.request(self.kim, "read", id="left"), {"rows": [["1"]]})
        self.assertEqual(
            self.request(self.kim, "check_changes", id="left"), {"stale": False}
        )
        self.assertEqual(self.module.calls, ["read", "save", "read", "read"])

    def test_reader_denial_wakes_wait_and_drops_all_notices(self):
        pending = self.park(self.kim, "left")
        self.module.failure = "deny"
        self.assertTrue(self.request(self.kim, "read", id="right")["denied"])
        self.assertEqual(pending.result(2), DENIED)
        self.assertNotIn(self.kim, self.accounts.clients)
        self.assertEqual(self.request(self.kim, ids=["left"]), DENIED)
        self.assertEqual(self.module.calls, ["read"])

    def test_timeout_rechecks_without_activity_or_read(self):
        self.assertEqual(self.accounts.WAIT_SECONDS, 20)
        self.accounts.WAIT_SECONDS = 0.01
        session, _, last = self.accounts.clients[self.jo]
        with patch.object(session.guard, "check", wraps=session.guard.check) as check:
            self.assertEqual(self.request(self.jo, ids=["right"]), {"changed": []})
            self.assertEqual(check.call_count, 2)
        self.assertEqual(self.accounts.clients[self.jo][2], last)
        self.assertEqual(self.module.calls, [])
        self.assertEqual(self.accounts.waiters, {})

    def test_expiry_logout_and_server_shutdown_release_waiters(self):
        pending = self.park(self.jo, "left")
        self.assertEqual(self.request(self.jo, "sign_out"), {"signed_out": True})
        self.assertEqual(pending.result(2), DENIED)
        pending = self.park(self.kim, "left")
        with self.accounts.lock:
            session, joined, _ = self.accounts.clients[self.kim]
            self.accounts.clients[self.kim] = (
                session,
                joined,
                time.monotonic() - self.accounts.IDLE_SECONDS,
            )
        self.accounts.expire()
        self.assertEqual(pending.result(2), DENIED)
        pending = self.park(self.ren, "right")
        self.accounts.close()
        self.assertEqual(pending.result(2), DENIED)
        self.assertEqual(self.accounts.waiters, {})

    def test_one_wait_each_at_capacity_still_allows_writes_and_sign_out(self):
        clients = [self.jo, self.kim, self.ren]
        while len(clients) < self.accounts.MAX_CLIENTS:
            clients.append(self.login("Jo"))
        waits = [self.park(key, "left") for key in clients]
        for key in clients:
            self.assertEqual(self.request(key, ids=["right"]), {"busy": True})
        self.assertIn("result", self.save(self.kim))
        self.assertEqual(waits[0].result(2), {"changed": ["left"]})
        self.assertFalse(waits[1].done())
        self.assertFalse(waits[2].done())
        self.accounts.close()
        for pending in waits:
            pending.result(2)
        self.assertEqual(self.accounts.waiters, {})


if __name__ == "__main__":
    unittest.main()
