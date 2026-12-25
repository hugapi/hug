"""Exercise competing HTTP writers across a stopped-store restore."""

import os
import secrets
import shutil
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import test_issue_recovery
from test_runtime import server


class PersistentRestartTests(unittest.TestCase):
    setUp = test_issue_recovery.IssueRecoveryTests.setUp
    call = test_issue_recovery.IssueRecoveryTests.call
    run_tool = test_issue_recovery.IssueRecoveryTests.run_tool

    def together(self, *requests):
        ready = Barrier(len(requests), timeout=10)

        def send(request):
            host, token, path, body, expected = request
            ready.wait()
            return self.call(host, token, path, body, expected=expected)

        with ThreadPoolExecutor(max_workers=len(requests)) as pool:
            return list(pool.map(send, requests))

    def test_competing_writes_and_owner_checks_survive_recovery(self):
        status = "/issues/status"
        with (
            server(self.root, "persistent.py", dev=True) as first,
            server(self.root, "persistent.py", dev=True) as second,
        ):
            ada, lin = self.together(
                (first, self.ada, "/issues", {"title": "Ada only"}, 200),
                (second, self.lin, "/issues", {"title": "Lin only"}, 200),
            )
            edit = {"issue_id": ada["issue_id"], "revision": 1, "status": "closed"}
            other = edit | {"issue_id": lin["issue_id"]}
            left, right, lin_result, _ = self.together(
                (first, self.ada, status, edit, 200),
                (second, self.ada, status, edit, 200),
                (second, self.lin, status, other, 200),
                (first, self.lin, status, edit, 403),
            )
            closed_ada = ada | {"revision": 2, "status": "closed"}
            closed_lin = lin | {"revision": 2, "status": "closed"}
            self.assertCountEqual(
                [left, right],
                [
                    {"applied": applied, "issue": closed_ada}
                    for applied in (True, False)
                ],
            )
            self.assertEqual(lin_result, {"applied": True, "issue": closed_lin})

        self.run_tool("backup", self.live, self.snapshot)
        self.run_tool(
            "restore", self.snapshot, self.restored, "--allow", "ada", "--allow", "lin"
        )
        directory = self.restored.parent
        for name in ("issues.py", "persistent.py"):
            shutil.copy(self.root / name, directory)
        old_ada, old_lin = self.ada, self.lin
        self.ada = os.environ["ISSUES_ADA_TOKEN"] = secrets.token_hex(32)
        self.lin = os.environ["ISSUES_LIN_TOKEN"] = secrets.token_hex(32)
        with (
            server(directory, "persistent.py", dev=True) as first,
            server(directory, "persistent.py", dev=True) as second,
        ):
            self.call(first, old_ada, expected=403)
            self.call(second, old_lin, expected=403)
            stale_ada, stale_lin, _, _ = self.together(
                (second, self.ada, status, edit, 200),
                (first, self.lin, status, other, 200),
                (first, self.ada, status, other, 403),
                (second, self.lin, status, edit, 403),
            )
            self.assertEqual(stale_ada, {"applied": False, "issue": closed_ada})
            self.assertEqual(stale_lin, {"applied": False, "issue": closed_lin})
            reopen = {"revision": 2, "status": "open"}
            updated = self.together(
                (first, self.ada, status, edit | reopen, 200),
                (second, self.lin, status, other | reopen, 200),
            )
            self.assertEqual(
                updated,
                [
                    {"applied": True, "issue": row | {"revision": 3}}
                    for row in (ada, lin)
                ],
            )

        self.run_tool("check", self.restored)
        with server(directory, "persistent.py", dev=True) as host:
            self.assertEqual(self.call(host, self.ada), [ada | {"revision": 3}])
            self.assertEqual(self.call(host, self.lin), [lin | {"revision": 3}])
