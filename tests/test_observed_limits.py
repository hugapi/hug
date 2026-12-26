"""Observed JSON must preserve scalar values without publishing unrelated text."""

import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG


class ObservationLimits(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "sample.py"

    def observe(self, expression, expected, *, status=0, worker=sys.executable):
        self.source.write_text(
            f"""import hug
@hug.example(n=1).named("sample").returns({expected!r})
def calculate(n: int):
    print("CANARY")
    return {expression}
""",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                HUG,
                "test",
                "calculate",
                "--example",
                "sample",
                "--json",
                "--show-result",
            ],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=str(worker)),
            timeout=10,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        self.assertNotIn("CANARY", result.stdout + result.stderr)
        self.assertEqual(result.returncode, status, result)
        if status == 2:
            self.assertEqual(result.stdout, "")
            self.assertIn("Cannot verify", result.stderr)
            return None
        report = json.loads(result.stdout)
        self.assertIs(report["passed"], status == 0)
        return report["observed"]

    def test_exact_public_values_including_mixed_numeric_comparisons(self):
        for actual, expected in (
            (-(2**63), -(2**63)),
            (2**63 - 1, 2**63 - 1),
            (2**53 + 1, float(2**53)),
            (float(2**53), 2**53 + 1),
            (123456789012345.67, 123456789012345.67),
            (5e-324, 5e-324),
            (-0.0, 0),
            ("Über 18446744073709551616", "Über 18446744073709551616"),
        ):
            with self.subTest(actual=actual):
                observation = self.observe(
                    repr(actual), expected, status=int(actual != expected)
                )
                self.assertEqual(observation, {"kind": "returns", "value": actual})
                value = observation["value"]
                self.assertIs(type(value), type(actual))
                if type(value) is float:
                    self.assertEqual(math.copysign(1, value), math.copysign(1, actual))

    def test_nonfinite_and_out_of_range_results_are_withheld(self):
        for expression in (
            "2**63",
            "-(2**63)-1",
            "float('nan')",
            "float('inf')",
            "['CANARY']",
        ):
            with self.subTest(expression=expression):
                self.assertEqual(
                    self.observe(expression, 0, status=1), {"kind": "withheld"}
                )

    @unittest.skipUnless(os.name == "posix", "POSIX mock interpreter")
    def test_incomplete_inconsistent_or_oversize_worker_reports_are_never_answers(self):
        worker = self.root / "worker"
        worker.write_text("#!/bin/sh\ncat >/dev/null\ncat reply\n")
        worker.chmod(0o700)
        reply = self.root / "reply"
        valid = '[true,{"kind":"returns","value":0}]'
        reply.write_text(valid)
        self.assertEqual(self.observe("0", 0, worker=worker)["value"], 0)
        for receipt in (
            valid[:-1],
            valid + " " * 32768,
            valid.replace("true", "false"),
            valid.replace(":0", ":false"),
            valid.replace(":0", ':"CANARY"'),
            valid.replace(":0", ':0,"extra":"CANARY"'),
            '[false,{"kind":"returns","value":-9223372036854775809}]',
            '[false,{"kind":"returns","value":18446744073709551616}]',
        ):
            with self.subTest(receipt=receipt[:80]):
                reply.write_text(receipt)
                self.observe("0", 0, status=2, worker=worker)
