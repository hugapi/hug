"""Run the first-minutes listings with the installed CLI in an empty project."""

import re
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

ROOT = Path(__file__).resolve().parents[1]
GUIDE = (ROOT / "docs/first-minutes.md").read_text(encoding="utf-8")
ORIGINAL, VALIDATED, EXTENDED = re.findall(r"```python\n(.*?)```", GUIDE, re.DOTALL)


class FirstMinutes(unittest.TestCase):
    def setUp(self):
        self.project = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.project / "file.py"
        self.file.write_text(ORIGINAL, encoding="utf-8")

    def greet(self, *args, error=False):
        result = subprocess.run(
            [HUG, "run", "greet", *args],
            cwd=self.project,
            timeout=10,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode != 0, error, result)
        return (result.stderr if error else result.stdout).strip()

    def test_greeting_and_recovery(self):
        driver = runpy.run_path(str(ROOT / "tools/check_first_minutes.py"))
        self.assertEqual(ORIGINAL, driver["SOURCE"])
        self.assertIn("name is required", self.greet(error=True))
        self.assertEqual(self.greet(""), "Hello, .")
        self.assertEqual(self.greet("Timothy"), "Hello, Timothy.")
        error = self.greet("Timothy", "--exited", error=True)
        self.assertIn("Unknown option --exited. Did you mean --excited?", error)
        self.assertIn("--excited", self.greet("--help"))
        self.assertEqual(self.greet("Timothy", "--excited"), "Hello, Timothy!")

    def test_inspection_is_static_and_help_only_imports(self):
        self.file.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            + ORIGINAL.replace("    return", '    Path("called").touch()\n    return'),
            encoding="utf-8",
        )
        subprocess.run(
            [HUG, "inspect", "greet"],
            cwd=self.project,
            check=True,
            timeout=10,
            capture_output=True,
        )
        self.assertFalse((self.project / "imported").exists())
        self.assertIn("--excited", self.greet("--help"))
        self.assertTrue((self.project / "imported").exists())
        self.greet("Timothy", "--exited", error=True)
        self.assertFalse((self.project / "called").exists())
        self.greet("Timothy")
        self.assertTrue((self.project / "called").exists())

    def test_optional_validation(self):
        self.file.write_text(VALIDATED, encoding="utf-8")
        for name in ("", "   "):
            self.assertIn("whitespace", self.greet(name, error=True))
        self.assertEqual(self.greet("Timothy"), "Hello, Timothy.")

    def test_extend_without_breaking_previous_calls(self):
        self.file.write_text(EXTENDED, encoding="utf-8")
        self.assertEqual(self.greet("Timothy"), "Hello, Timothy.")
        self.assertEqual(
            self.greet("Timothy", "--prefix", "Welcome"), "Welcome, Timothy."
        )
