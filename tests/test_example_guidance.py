"""Explain which reviewed examples a person can run."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

SOURCE = """from pathlib import Path
import hug
Path("imported").touch()

@hug.example(weight=10, express=True).named("Next day").returns(45)
@hug.example(weight=-1).named("Invalid").raises(ValueError)
@hug.example(weight=1).named("Preview")
def quote(weight: float, express: bool = False):
    with Path("calls").open("a") as log:
        print(weight, file=log)
    if weight < 0:
        raise ValueError()
    return weight * (4.5 if express else 1.25)
"""
CASE = {
    "id": "zero",
    "name": "Free sample",
    "inputs": {"weight": 0},
    "expectation": {"kind": "returns", "value": 0},
}


class ExampleGuidance(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root / "parcel.py"
        self.file.write_text(SOURCE)
        self.cases = self.root / "parcel.quote.examples.json"
        self.companion(CASE)

    def companion(self, case):
        self.cases.write_text(json.dumps({"version": 1, "cases": [case]}))

    def cli(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            capture_output=True,
            check=False,
            encoding="utf-8",
            timeout=10,
            env=dict(
                os.environ,
                HUG_PYTHON="missing" if args[0] == "inspect" else sys.executable,
            ),
        )
        self.assertEqual(result.returncode, status, result)
        return result

    def test_readable_inspection_offers_only_runnable_commands(self):
        result = self.cli("inspect", "quote", "--examples")
        text = result.stdout
        self.assertEqual(result.stderr, "")
        self.assertIn("Next day (Python decorator, id decorator:5)", text)
        self.assertIn("quote(weight=10, express=True)", text)
        self.assertIn("Expected result 45", text)
        self.assertIn("Expected exception ValueError", text)
        self.assertIn("Inputs only", text)
        self.assertIn("Free sample (Companion file, id zero)", text)
        self.assertNotIn('"cases":', text)
        data = json.loads(self.cli("inspect", "quote", "--json", "--examples").stdout)
        self.assertEqual(data["examples"]["version"], 1)
        self.assertEqual(
            [case["id"] for case in data["examples"]["cases"]],
            ["decorator:5", "decorator:6", "decorator:7", "zero"],
        )
        self.assertFalse((self.root / "imported").exists())
        commands = [
            line.strip()
            for line in text.splitlines()
            if line.strip().startswith("hug test")
        ]
        self.assertEqual(
            commands,
            [
                'hug test quote --example "Next day"',
                "hug test quote --example Invalid",
                "hug test quote --example zero",
            ],
        )
        for command in commands:
            self.assertIn("PASS", self.cli(*shlex.split(command)[1:]).stdout)
        self.assertEqual(
            (self.root / "calls").read_text().splitlines(), ["10", "-1", "0"]
        )

    def test_plain_test_keeps_companions_opt_in(self):
        result = self.cli("test", "quote")
        self.assertIn("hug inspect quote --examples", result.stderr)
        self.assertIn("hug test quote --example NAME_OR_ID", result.stderr)
        self.assertEqual((self.root / "calls").read_text().splitlines(), ["10", "-1"])
        self.file.write_text(
            "\n".join(line for line in SOURCE.splitlines() if not line.startswith("@"))
        )
        result = self.cli("test", "quote", status=2)
        self.assertIn("no runnable examples in Python", result.stderr)
        self.assertIn("hug test quote --example", result.stderr)
        self.assertNotIn("Free sample", result.stderr)
        self.assertEqual((self.root / "calls").read_text().splitlines(), ["10", "-1"])

    def test_stale_cases_withhold_commands_but_show_corrections(self):
        self.companion(CASE | {"inputs": {"stale": "CANARY"}})
        text = self.cli("inspect", "quote", "--examples").stdout
        self.assertIn("Companion case 1", text)
        self.assertNotIn("CANARY", text)
        self.assertNotIn("hug test", text)
        self.assertFalse((self.root / "imported").exists())

    def test_alias_collision_and_shell_punctuation_use_safe_unique_selectors(self):
        self.file.write_text(SOURCE.replace("Next day", "$(unexpected)"))
        self.companion(CASE | {"id": "Invalid"})
        text = self.cli("inspect", "quote", "--examples").stdout
        self.assertIn("hug test quote --example decorator:5", text)
        self.assertIn("hug test quote --example decorator:6", text)
        self.assertIn('hug test quote --example "Free sample"', text)
        self.assertNotIn("--example Invalid", text)
        self.assertNotIn("--example $", text)

    def test_other_wrappers_still_require_runtime_verification(self):
        self.file.write_text(SOURCE.replace("def quote", "@custom\ndef quote"))
        result = self.cli("inspect", "quote", "--examples")
        self.assertIn("Decorators may change the signature", result.stderr)
        self.assertFalse((self.root / "imported").exists())
