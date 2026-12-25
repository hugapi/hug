"""Check the approval shown in the list and the authority to commit it."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")
APP = Path(__file__).resolve().parents[1] / "examples/expenses/expenses.py"
LIMIT = 2**63 - 1


class Expenses(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        shutil.copy(APP, self.root)

    def invoke(self, actor, *args):
        env = dict(os.environ, HUG_PYTHON=sys.executable)
        if actor is None:
            env.pop("EXPENSES_ACTOR", None)
        else:
            env["EXPENSES_ACTOR"] = actor
        return subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )

    def command(self, actor, *args, status=0):
        result = self.invoke(actor, "run", "expenses.py", *map(str, args))
        self.assertEqual(result.returncode, status, result)
        if status:
            self.assertFalse(result.stdout)
            return result.stderr
        return result.stdout.strip()

    def rows(self, actor, *args):
        return json.loads(self.command(actor, "recent", *args))

    def denied(self, actor, expense):
        self.assertIn(
            "Approval denied", self.command(actor, "approve", expense, status=1)
        )

    def test_ignored_writes_never_report_success(self):
        ticket = self.command("alex", "submit", "Train", 500)
        with closing(sqlite3.connect(self.root / "expenses.sqlite3")) as db:
            db.executescript("""
                CREATE TRIGGER skip_insert BEFORE INSERT ON expenses
                BEGIN SELECT RAISE(IGNORE); END;
                CREATE TRIGGER skip_update BEFORE UPDATE ON expenses
                BEGIN SELECT RAISE(IGNORE); END;
            """)
        self.assertIn(
            "Expense was not recorded",
            self.command("alex", "submit", "Hotel", 750, status=1),
        )
        self.assertIn(
            "Approval was not recorded",
            self.command("max", "approve", ticket, status=1),
        )
        [row] = self.rows("alex")
        self.assertEqual((row["purpose"], row["status"]), ("Train", "pending"))

    def test_inclusive_limit_and_personal_totals(self):
        exact = self.command("alex", "submit", "Train", 50_000)
        above = self.command("alex", "submit", "Hotel", 50_001)
        hotel, train = self.rows("max")
        self.assertEqual(train["actions"], ["Approve"])
        self.assertEqual(hotel["actions"], [])
        self.denied("max", above)
        self.assertEqual(self.command("max", "approve", exact), "Approved")
        self.assertEqual(
            json.loads(self.command("alex", "totals")),
            {"pending": 50_001, "approved": 50_000},
        )
        self.assertEqual(self.rows("lee")[0]["actions"], ["Approve"])
        self.assertEqual(self.command("lee", "approve", above), "Approved")
        self.assertEqual(
            json.loads(self.command("max", "totals")), {"pending": 0, "approved": 0}
        )
        self.assertEqual(
            json.loads(self.command("alex", "totals")),
            {"pending": 0, "approved": 100_001},
        )
        self.assertEqual(self.rows("alex", "--before", above)[0]["purpose"], "Train")

    def test_self_approval_and_stale_actions(self):
        for actor in ("max", "lee"):
            expense = self.command(actor, "submit", "Parking", 125)
            self.assertEqual(self.rows(actor)[0]["actions"], [])
            self.denied(actor, expense)
        self.command("max", "approve", expense)
        self.denied("max", expense)
        latest = self.rows("max")[0]
        self.assertEqual(latest["status"], "approved")
        self.assertEqual(latest["approved_by"], "max")
        self.assertEqual(latest["actions"], [])

    def test_reads_and_writes_are_scoped_independently(self):
        expense = self.command("alex", "submit", "Studio bill", 100)
        for actor in ("jo", "pat"):
            self.assertEqual(self.rows(actor), [])
            self.denied(actor, expense)
        self.denied("max", 999)
        self.command("pat", "submit", "Warehouse bill", 100)
        self.assertEqual([row["purpose"] for row in self.rows("lee")], ["Studio bill"])
        self.assertEqual(self.rows("alex")[0]["status"], "pending")
        self.assertNotIn("team", self.rows("alex")[0])

    def test_identity_is_not_a_command_argument(self):
        inspect = self.invoke(None, "inspect", "--runtime", "expenses.py")
        self.assertEqual(inspect.returncode, 0, inspect)
        self.assertIn("CLI approve", inspect.stdout)
        for actor in (None, "unknown"):
            self.assertIn("EXPENSES_ACTOR", self.command(actor, "recent", status=1))
        self.assertFalse((self.root / "expenses.sqlite3").exists())
        expense = self.command("alex", "submit", "Pens", 100)
        for option in ("--actor", "--approved-by", "--role"):
            self.command("alex", "approve", expense, option, "lee", status=2)
        self.assertEqual(self.rows("alex")[0]["status"], "pending")

    def test_nonnegative_whole_cents(self):
        self.command("alex", "submit", "Bus", "0.5", status=2)
        self.command("alex", "submit", "Bus", -1, status=1)
        self.command("alex", "submit", "   ", 100, status=1)
        self.command("alex", "submit", "Courtesy ticket", 0)
        self.assertEqual([row["amount_cents"] for row in self.rows("alex")], [0])

    def test_combined_limit_is_inclusive_and_per_account(self):
        first = self.command("alex", "submit", "First", LIMIT - 1)
        self.command("lee", "approve", first)
        last = self.command("alex", "submit", "Last", 1)
        self.assertEqual(
            json.loads(self.command("alex", "totals")),
            {"pending": 1, "approved": LIMIT - 1},
        )
        error = self.command("alex", "submit", "One too many", 1, status=1)
        self.assertIn(f"would exceed the account limit of {LIMIT} cents", error)
        self.command("lee", "approve", last)
        self.command("alex", "submit", "Free", 0)
        self.assertEqual(
            json.loads(self.command("alex", "totals")),
            {"pending": 0, "approved": LIMIT},
        )
        self.assertEqual(len(self.rows("alex")), 3)
        self.command("jo", "submit", "Separate account", LIMIT)
        self.assertEqual(json.loads(self.command("jo", "totals"))["pending"], LIMIT)

    def test_legacy_over_limit_ledger_is_readable_and_preserved(self):
        self.command("alex", "submit", "Original", LIMIT)
        self.command("jo", "submit", "Original", LIMIT)
        path = self.root / "expenses.sqlite3"
        # Old versions could overflow one subtotal or only the combined amount.
        with closing(sqlite3.connect(path)) as db, db:
            db.executemany(
                "INSERT INTO expenses (team, submitted_by, purpose, amount_cents, approved_by) "
                "VALUES ('studio', ?, 'Legacy', 1, ?)",
                [("alex", None), ("jo", "lee")],
            )
        before = path.read_bytes()
        for actor in ("alex", "jo"):
            for args in [("totals",), ("submit", "Free", 0)]:
                error = self.command(actor, *args, status=1)
                self.assertIn("Existing expenses exceed the account limit", error)
                self.assertIn("Use recent", error)
                self.assertNotIn("OperationalError", error)
            self.assertEqual(
                [row["amount_cents"] for row in self.rows(actor)], [1, LIMIT]
            )
        self.assertEqual(path.read_bytes(), before)

    def test_concurrent_submitters_cannot_spend_the_last_cent_twice(self):
        self.command("alex", "submit", "First", LIMIT - 1)
        start = Barrier(2)

        def submit(purpose):
            start.wait(timeout=5)
            return self.invoke("alex", "run", "expenses.py", "submit", purpose, "1")

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, ("Train", "Bus")))
        codes = [result.returncode for result in results]
        self.assertCountEqual(codes, [0, 1], results)
        self.assertIn("would exceed the account limit", results[codes.index(1)].stderr)
        self.assertEqual(json.loads(self.command("alex", "totals"))["pending"], LIMIT)
        self.assertEqual(len(self.rows("alex")), 2)

    def test_concurrent_approvers_commit_once(self):
        expense = self.command("alex", "submit", "Travel", 2000)
        start = Barrier(2)

        def approve(actor):
            start.wait(timeout=5)
            return self.invoke(actor, "run", "expenses.py", "approve", expense)

        actors = ("max", "lee")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(approve, actors))
        codes = [result.returncode for result in results]
        self.assertCountEqual(codes, [0, 1], results)
        self.assertIn("Approval denied", results[codes.index(1)].stderr)
        self.assertEqual(self.rows("alex")[0]["approved_by"], actors[codes.index(0)])
