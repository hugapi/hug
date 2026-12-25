"""Text constraints belong in command help. Browser dimensions do not."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

CONTACT = """from pathlib import Path
from typing import Annotated
import hug

def contact(
    email: Annotated[str, hug.Email()],
    text: Annotated[str, hug.NonEmpty(), hug.TextArea(rows=6)],
    *,
    subject: Annotated[str, hug.NonEmpty()] | None,
    notes: Annotated[str, hug.TextArea()] = "hidden-canary",
):
    Path("called").touch()
    return text
"""


class TextRules(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "file.py").write_text(CONTACT, encoding="utf-8")

    def command(self, *args, code=0):
        result = subprocess.run(
            [HUG, "run", "contact", *args],
            cwd=self.root,
            check=False,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn("hidden-canary", result.stdout + result.stderr)
        return result.stderr if code else result.stdout

    def test_help_explains_rules_and_omits_presentation(self):
        help_text = self.command("--help")
        self.assertIn(
            "email Text (must be an email address such as name@example.org)", help_text
        )
        self.assertIn("text Text (must be more than whitespace) (required)", help_text)
        self.assertIn(
            "--subject Text (must be more than whitespace) / --null-subject", help_text
        )
        self.assertIn("--notes Text (default hidden)", help_text)
        self.assertNotIn("TextArea", help_text)
        self.assertFalse((self.root / "called").exists())

    def test_corrections_precede_execution_and_keep_whitespace(self):
        for args, correction in [
            (
                ("bad", "hello", "--null-subject"),
                "email must be an email address such as name@example.org.",
            ),
            (
                ("name@example.org", "  ", "--null-subject"),
                "text must be more than whitespace.",
            ),
            (
                ("name@example.org", "hello", "--subject", ""),
                "subject must be more than whitespace.",
            ),
        ]:
            with self.subTest(args=args):
                self.assertIn(correction, self.command(*args, code=2))
                self.assertFalse((self.root / "called").exists())
        self.assertEqual(
            self.command("name@example.org", "  hello  ", "--null-subject"),
            "  hello  \n",
        )
        self.assertTrue((self.root / "called").exists())
