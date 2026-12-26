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
