"""Check static inspection, CLI documentation and actual results independently."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG


class InspectExamples(unittest.TestCase):
    def test_examples_are_opt_in_and_report_expectations_without_invocation(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        file = root / "file.py"
        file.write_text('''import hug
from pathlib import Path
Path("imported").touch()

@hug.example(weight=10, international=True).named("International").returns(45)
@hug.example(weight=-1).named("Negative weight").raises(ValueError)
def quote(weight: float, international: bool = False):
    """Return shipping cost.

    >>> quote(10)
    12.5
    """
    Path("called").touch()
    if weight < 0:
        raise ValueError("negative")
    return weight * (4.5 if international else 1.25)
''')

        def cli(*args):
            return subprocess.run(
                [HUG, *args],
                cwd=root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                text=True,
                capture_output=True,
                timeout=10,
                check=True,
            ).stdout

        plain = json.loads(cli("inspect", "quote", "--json"))
        self.assertNotIn("examples", plain)
        self.assertNotIn("form_examples", plain)
        form = json.loads(cli("inspect", "quote", "--json", "--form-examples"))
        self.assertNotIn("examples", form)
        self.assertEqual(
            form["form_examples"],
            [
                {
                    "name": "International",
                    "inputs": {"weight": 10, "international": True},
                },
                {"name": "Negative weight", "inputs": {"weight": -1}},
                {"name": None, "inputs": {"weight": 10}},
            ],
        )
        cases = json.loads(cli("inspect", "quote", "--json", "--examples"))["examples"]
        self.assertEqual(cases["version"], 1)
        self.assertEqual(cases["issues"], [])
        self.assertEqual(
            [c["source"] for c in cases["cases"]], ["decorator", "decorator", "doctest"]
        )
        docs = cli("docs", "quote")
        self.assertIn("Expected 45", docs)
        self.assertIn("Expected exception ValueError", docs)
        self.assertFalse((root / "imported").exists())
        self.assertIn("International", cli("run", "quote", "--help"))
        self.assertFalse((root / "called").exists())
        self.assertIn("3 examples, 0 failed", cli("test", "quote"))
        self.assertTrue((root / "called").exists())

    def test_private_protected_and_unresolved_inputs_never_supply_drafts(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "file.py").write_text(
            """import hug
from pathlib import Path
Path("imported").touch()

@hug.example(note="private-canary")
def private(note: str, _actor=None): pass

@hug.example(password="private-canary")
def sensitive(password: str): pass

@hug.ui("/edit")
@hug.example(note="private-canary")
def registered(note: str): pass

@hug.example(note="private-canary")
def unknown(note): pass
""",
            encoding="utf-8",
        )
        data = subprocess.check_output(
            [HUG, "inspect", "file.py", "--json", "--form-examples"], cwd=root
        )
        self.assertNotIn(b"private-canary", data)
        self.assertNotIn(b"form_examples", data)
        self.assertFalse((root / "imported").exists())
