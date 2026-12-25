"""Validate disconnect accounting and the final quiet-period audit."""

import io
import json
import os
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "benchmarks" / "retention.py"


@unittest.skipUnless(sys.platform == "linux", "Linux procfs")
class Retention(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.driver = runpy.run_path(str(SCRIPT))

    def audit(self, after_quiet=False, **changes):
        tickets = [] if after_quiet else list(range(16, 32))
        record = {
            "worker": 99,
            "history": [32, 32],
            "started": tickets,
            "committed": tickets,
            **changes,
        }
        with patch.dict(self.driver["LOAD"], audit=lambda port: record):
            return self.driver["check_audit"](123, 99, 2, True, after_quiet=after_quiet)

    def test_detached_writes_still_need_exact_start_and_commit_sets(self):
        self.assertEqual(self.audit()["history"], [32, 32])
        for field in ("started", "committed"):
            for tickets in [
                list(range(17, 32)),
                [17, *range(17, 32)],
                [-1, *range(17, 32)],
            ]:
                with (
                    self.subTest(field=field, tickets=tickets),
                    self.assertRaises(RuntimeError),
                ):
                    self.audit(**{field: tickets})

    def test_last_idle_interval_cannot_hide_late_work_or_a_restart(self):
        self.assertEqual(self.audit(after_quiet=True)["worker"], 99)
        for change in [
            {"worker": 100},
            {"history": [32, 33]},
            {"started": [-1]},
            {"committed": [20]},
        ]:
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                self.audit(after_quiet=True, **change)

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_RETENTION") == "1", "opt-in loopback test"
    )
    def test_partial_disconnect_and_recovery_in_both_modes(self):
        args = [
            "--rounds",
            "2",
            "--rate",
            "3",
            "--disconnect",
            "8",
            "--tail",
            "1",
            "--growing-first",
        ]
        with (
            patch.object(sys, "argv", [str(SCRIPT), *args]),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.driver["main"]()
        report = json.loads(output.getvalue())
        self.assertEqual(
            [run["mode"] for run in report["trials"]], ["growing", "bounded"]
        )
        for run in report["trials"]:
            self.assertEqual(len(run["rounds"]), 2)
            self.assertEqual(len(run["quiet"]), 1)
            history = 32 if run["mode"] == "growing" else 0
            self.assertEqual(run["after_quiet"]["history"], [history, history])
            self.assertEqual(run["after_quiet"]["started"], [])
            self.assertEqual(run["after_quiet"]["committed"], [])
            for index, cycle in enumerate(run["rounds"]):
                tickets = list(range(16 * index, 16 * (index + 1)))
                self.assertEqual(cycle["audit"]["started"], tickets)
                self.assertEqual(cycle["audit"]["committed"], tickets)
                self.assertEqual(cycle["audit"]["worker"], run["after_quiet"]["worker"])
                self.assertEqual(
                    cycle["held"],
                    {
                        "offered": 16,
                        "confirmed_by_http": 8,
                        "disconnected": 8,
                        "verified_commits": 16,
                    },
                )
                for route in ("quote", "write", "asset"):
                    expected = "ok" if route == "asset" else "refusal"
                    self.assertEqual(cycle["load"][route]["outcomes"], {expected: 1})
