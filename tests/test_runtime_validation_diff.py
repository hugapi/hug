"""Registered forms retain their input rules in trusted runtime snapshots."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

FORM = """from dataclasses import dataclass
from pathlib import Path
from typing import Annotated
import hug

@dataclass
class Contact:
    address: Annotated[str, hug.Email()]

@hug.ui("/send")
def send(contact: Contact, title: Annotated[str, hug.NonEmpty()],
         body: Annotated[str, hug.NonEmpty(), hug.TextArea()]) -> int:
    Path("called").touch()
    return 1
"""


class ValidationDiffTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "app.py"

    def command(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args, "--json"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertFalse((self.root / "called").exists())
        return result

    def test_removing_validators_requires_review_even_when_types_stay_str(self):
        relaxed = (
            FORM.replace("Annotated[str, hug.Email()]", "str")
            .replace("Annotated[str, hug.NonEmpty()]", "str")
            .replace("hug.NonEmpty(), ", "")
        )
        for name, source in (("before", FORM), ("after", relaxed)):
            self.app.write_text(source, encoding="utf-8")
            result = self.command("inspect", "--runtime", "app.py")
            (self.root / name).write_text(result.stdout, encoding="utf-8")
        self.app.unlink()
        for left, right, status in (
            ("before", "before", 0),
            ("before", "after", 1),
            ("after", "before", 1),
        ):
            with self.subTest(left=left, right=right):
                result = self.command("diff", "--strict", left, right, status=status)
                report = json.loads(result.stdout)
                self.assertEqual(report["review"], bool(status))
                changes = report["changes"]
                expected = ["contact.address", "title", "body"] if status else []
                self.assertCountEqual([change["field"] for change in changes], expected)
                for change in changes:
                    self.assertEqual(change["binding"], {"kind": "ui", "name": "/send"})
                    self.assertEqual(change["kind"], "type")
                    self.assertTrue(change["review"])

    def test_standalone_file_hints_cannot_produce_a_registered_ui_snapshot(self):
        for size, mime in ((8, "image/png"), (16, "image/png"), (8, "image/jpeg")):
            with self.subTest(size=size, mime=mime):
                self.app.write_text(
                    f"""from pathlib import Path
from typing import Annotated
import hug

@hug.ui("/upload")
def upload(data: Annotated[bytes, hug.File(max_bytes={size}, accept="{mime}")]) -> int:
    Path("called").touch()
    return len(data)
""",
                    encoding="utf-8",
                )
                result = self.command("inspect", "--runtime", "app.py", status=1)
                self.assertEqual(result.stdout, "")
                self.assertIn("hug check --runtime", result.stderr)
                check = self.command("check", "--runtime", "app.py", status=1)
                (issue,) = json.loads(check.stdout)["diagnostics"]
                self.assertEqual(issue["code"], "HUG-PLAN-001")
