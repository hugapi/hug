"""Follow one external example from a typed stub to a repaired signature."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG


class StubReview(unittest.TestCase):
    def test_source_and_expectation_change_independently(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = root / "file.py"
        companion = root / "file.quote.examples.json"
        imported = root / "imported"
        calls = root / "calls"
        stub = '''from pathlib import Path
Path("imported").touch()

def quote(weight: float, international: bool = False):
    """Calculate shipping."""
    with Path("calls").open("a") as log:
        log.write("x")
    raise NotImplementedError("private-canary")
'''
        source.write_text(stub)
        case = {
            "id": "overseas",
            "name": "International",
            "inputs": {"weight": 10, "international": True},
            "expectation": {"kind": "input"},
        }

        def save():
            companion.write_text(json.dumps({"version": 1, "cases": [case]}))

        def command(*args, status=0):
            result = subprocess.run(
                [HUG, *args],
                cwd=root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                check=False,
                timeout=10,
                capture_output=True,
                encoding="utf-8",
            )
            self.assertEqual(result.returncode, status, result)
            self.assertNotIn("private-canary", result.stdout + result.stderr)
            return result.stdout if result.stdout else result.stderr

        selected = ("test", "quote", "--example", "overseas")
        inspect = ("inspect", "quote", "--examples")
        save()
        self.assertIn("Inputs only", command(*inspect))
        self.assertIn("Input-only", command(*selected, status=2))
        self.assertFalse(imported.exists())

        case["expectation"] = {"kind": "returns", "value": 45}
        save()
        reviewed = companion.read_bytes()
        self.assertIn("hug test quote --example overseas", command(*inspect))
        self.assertIn("Expected 45", command("docs", "quote"))
        self.assertFalse(imported.exists())

        def observe(passed, kind, value):
            output = command(
                *selected, "--json", "--show-result", status=int(not passed)
            )
            report = json.loads(output)
            self.assertIs(report["passed"], passed)
            self.assertEqual(report["observed"], {"kind": kind, "value": value})

        observe(False, "raises", "NotImplementedError")
        wrong = stub.replace(
            'raise NotImplementedError("private-canary")',
            "return weight * (5.00 if international else 1.25)",
        )
        source.write_text(wrong)
        observe(False, "returns", 50.0)
        self.assertIn("Expected 45", command("run", "quote", "--help"))
        correct = wrong.replace("5.00", "4.50")
        source.write_text(correct)
        observe(True, "returns", 45.0)
        self.assertEqual(companion.read_bytes(), reviewed)
        self.assertEqual(calls.read_text(), "xxx")

        source.write_text(correct.replace("weight", "mass"))
        imported.unlink()
        self.assertIn("hug inspect quote --examples", command(*selected, status=2))
        stale = json.loads(command(*inspect, "--json"))["examples"]
        self.assertEqual(stale["cases"], [])
        self.assertIn("unknown inputs [weight]", stale["issues"][0])
        self.assertIn("required inputs missing [mass]", stale["issues"][0])
        self.assertNotIn("International", str(stale))
        command("docs", ".", "--examples", "--build", "stale", status=2)
        self.assertFalse((root / "stale").exists())
        self.assertFalse(imported.exists())

        case["inputs"]["mass"] = case["inputs"].pop("weight")
        save()
        self.assertIn("mass=10", command(*inspect))
        command("docs", ".", "--examples", "--build", "site")
        page = (root / "site/reference/file/quote/index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn("quote(mass=10, international=True)", page)
        self.assertIn("Expected result <code>45</code>", page)
        self.assertFalse(imported.exists())
        observe(True, "returns", 45.0)
        self.assertEqual(calls.read_text(), "xxxx")
