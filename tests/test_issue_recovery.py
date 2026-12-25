"""Rehearse recovery through the installed worker and an offline SQLite copy."""

import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path

import test_issues
from test_runtime import FIXTURE, request, server

TOOL = Path(__file__).resolve().parents[1] / "research/issue-recovery.py"


class IssueRecoveryTests(unittest.TestCase):
    call = test_issues.IssueTests.call

    def setUp(self):
        test_issues.IssueTests.setUp(self)
        shutil.copy(FIXTURE.parents[1] / "issues/persistent.py", self.root)
        self.live = self.root / "issues.sqlite3"
        self.snapshot = self.root / "backup.sqlite3"
        self.restored = self.root / "recovered" / "issues.sqlite3"
        self.restored.parent.mkdir()
        self.run_tool("init", self.live)

    def run_tool(self, *args, rejected=False):
        result = subprocess.run(
            [sys.executable, "-IB", TOOL, *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 2 if rejected else 0, result.stderr)
        return result.stderr

    def rows(self, path, query):
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute(query).fetchall()

    def test_worker_round_trip(self):
        status = "/issues/status"
        with server(self.root, "persistent.py", dev=True) as host:
            first = self.call(host, self.ada, payload={"title": "Fix label"})
            other = self.call(host, self.lin, payload={"title": "Lin only"})
            edit = {"issue_id": first["issue_id"], "revision": 1, "status": "closed"}
            self.call(host, self.lin, status, edit, expected=403)
            changed = self.call(host, self.ada, status, edit)
            self.assertTrue(changed["applied"])
            self.assertTrue(self.call(host, self.lin, "/issues/revoke", {}))
        self.run_tool("backup", self.live, self.snapshot)
        before = self.snapshot.read_bytes()
        for token in (self.ada, self.lin):
            self.assertFalse(token.encode() in before)

        with server(self.root, "persistent.py", dev=True) as host:
            self.call(host, self.lin, expected=403)
            self.call(host, self.ada, payload={"title": "After backup"})
        self.run_tool(
            "restore", self.snapshot, self.restored, "--allow", "ada", "--allow", "lin"
        )
        self.run_tool("check", self.restored)
        for name in ("issues.py", "persistent.py"):
            shutil.copy(self.root / name, self.restored.parent)
        ada = os.environ["ISSUES_ADA_TOKEN"] = secrets.token_hex(32)
        lin = os.environ["ISSUES_LIN_TOKEN"] = secrets.token_hex(32)
        with server(self.restored.parent, "persistent.py", dev=True) as host:
            for denied in (self.ada, self.lin, lin):
                self.call(host, denied, expected=403)
                self.assertEqual(
                    request(host, Authorization=f"Bearer {denied}")[0], 403
                )
            self.assertEqual(self.call(host, ada), [changed["issue"]])
            code, _, page = request(host, Authorization=f"Bearer {ada}")
            self.assertEqual(code, 200)
            self.assertIn("Fix label", page)
            for hidden in ("After backup", "Lin only", first["issue_id"]):
                self.assertNotIn(hidden, page)
            self.call(
                host, ada, status, dict(edit, issue_id=other["issue_id"]), expected=403
            )
            self.assertEqual(
                self.call(host, ada, status, edit), dict(changed, applied=False)
            )
            self.assertTrue(
                self.call(host, ada, status, dict(edit, revision=2, status="open"))[
                    "applied"
                ]
            )
        history = "SELECT owner, revision, status, changed_at FROM issues JOIN history USING(issue_id) ORDER BY owner, revision"
        original = self.rows(self.snapshot, history)
        result = self.rows(self.restored, history)
        self.assertEqual(result[:2] + result[3:], original)
        self.assertEqual(
            [row[:3] for row in result],
            [
                ("ada", 1, "open"),
                ("ada", 2, "closed"),
                ("ada", 3, "open"),
                ("lin", 1, "open"),
            ],
        )
        self.assertEqual(self.rows(self.live, "SELECT COUNT(*) FROM issues"), [(3,)])
        self.assertEqual(self.snapshot.read_bytes(), before)

    def test_offline_restore_defaults_to_no_access_and_preserves_existing_data(self):
        self.run_tool("backup", self.live, self.snapshot)
        self.run_tool("restore", self.snapshot, self.restored)
        denied = "SELECT owner FROM revoked ORDER BY owner"
        self.assertEqual(self.rows(self.restored, denied), [("ada",), ("lin",)])
        self.assertEqual(self.rows(self.snapshot, denied), [])
        existing = self.restored.read_bytes()
        for command in (("init",), ("backup", self.live), ("restore", self.snapshot)):
            self.run_tool(*command, self.restored, rejected=True)
            self.assertEqual(self.restored.read_bytes(), existing)
        missing = self.root / "missing"
        self.run_tool("backup", missing, self.snapshot, rejected=True)
        self.assertFalse(missing.exists())
        Path(str(missing) + "-wal").write_bytes(b"previous data")
        self.run_tool("restore", self.snapshot, missing, rejected=True)
        self.assertFalse(missing.exists())

    def test_bad_store_never_published(self):
        for sql in (
            "PRAGMA user_version = 2",
            "PRAGMA application_id = 0",
            "CREATE TABLE unexpected (x)",
            "INSERT INTO history VALUES ('missing', 1, 'open', CURRENT_TIMESTAMP)",
            (
                "INSERT INTO issues VALUES ('a', 'ada', 'gap');"
                "INSERT INTO history VALUES ('a', 2, 'closed', CURRENT_TIMESTAMP)"
            ),
        ):
            with self.subTest(sql=sql):
                shutil.copyfile(self.live, self.snapshot)
                with closing(sqlite3.connect(self.snapshot)) as db:
                    db.execute("PRAGMA foreign_keys = OFF")
                    db.executescript(sql)
                for command in ("backup", "restore"):
                    self.run_tool(command, self.snapshot, self.restored, rejected=True)
                    self.assertFalse(self.restored.exists())

    def test_ignored_audit_and_revocation_cannot_claim_success(self):
        with closing(sqlite3.connect(self.live)) as db:
            for table in ("history", "revoked"):
                db.execute(
                    f"CREATE TRIGGER ignore_{table} BEFORE INSERT ON {table} BEGIN SELECT RAISE(IGNORE); END"
                )
        with server(self.root, "persistent.py", dev=True) as host:
            self.call(host, self.ada, payload={"title": "Discarded"}, expected=500)
            self.call(host, self.ada, "/issues/revoke", {}, expected=500)
            self.assertEqual(self.call(host, self.ada), [])
        self.assertEqual(self.rows(self.live, "SELECT COUNT(*) FROM issues"), [(0,)])
