"""Diagnose local record startup failures using the installed source tools."""

import subprocess
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from hug import _diagnostics

BROKEN = """from dataclasses import dataclass
from pathlib import Path
from typing import Literal
Path("imported").touch()
Choice: Literal["private-canary"]
@dataclass
class Entry:
    author: Choice
def create(item: Entry):
    Path("called").touch()
"""


class RecordHints(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.path = Path("entries.py")
        self.path.write_text(BROKEN, encoding="utf-8")

    def tearDown(self):
        self.assertFalse(Path("imported").exists())
        self.assertFalse(Path("called").exists())

    def test_project_file_and_public_selection_share_import_free_advice(self):
        hint = _diagnostics.record_hint(".")
        self.assertTrue(hint.startswith("entries.py:5 [HUG-RECORD-001]"), hint)
        self.assertIn("Use =", hint)
        self.assertNotIn("private-canary", hint)
        for target in ("entries.py", "entries.py:create", "create"):
            self.assertEqual(_diagnostics.record_hint(target), hint)
        self.path.write_text(BROKEN.replace("Choice:", "Choice ="), encoding="utf-8")
        self.assertIsNone(_diagnostics.record_hint("create"))

    def test_unknown_list_clock_and_field_diagnostics(self):
        for change, code in [
            ("_members: list[Entries] = []", "002"),
            (
                "import datetime\n@dataclass\nclass Event:\n    recorded: datetime",
                "003",
            ),
            ("@dataclass\nclass Event:\n    data: Undeclared", "004"),
        ]:
            self.path.write_text(
                BROKEN.replace("Choice:", "Choice =") + change + "\n", encoding="utf-8"
            )
            self.assertIn(f"HUG-RECORD-{code}", _diagnostics.record_hint("entries.py"))
        self.path.write_text(BROKEN + "def create(): pass\n", encoding="utf-8")
        self.assertNotIn("HUG-FUNCTION", _diagnostics.record_hint("entries.py"))
        self.path.write_text("def broken(: pass", encoding="utf-8")
        self.assertIsNone(_diagnostics.record_hint("entries.py"))

    def test_skip_ambiguous_unknown_private_and_outside_selections(self):
        Path("other.py").write_text(BROKEN, encoding="utf-8")
        for target in (
            ".",
            "create",
            "missing",
            "entries.py:missing",
            "_hidden.py",
            "../entries.py",
            "entries.create",
            "--runtime",
            "entries.py:_secret",
            "entries.py:\n",
        ):
            with self.subTest(target=target):
                self.assertIsNone(_diagnostics.record_hint(target))
        self.assertIn("HUG-RECORD-001", _diagnostics.record_hint("entries.py:create"))

    def test_skip_symlink(self):
        try:
            Path("link.py").symlink_to(self.path)
        except OSError:
            self.skipTest("Cannot create symlink")
        self.assertIsNone(_diagnostics.record_hint("link.py"))

    def test_fail_closed_on_timeout_missing_executable_or_untrusted_evidence(self):
        for failure in [subprocess.TimeoutExpired("hug", 3), FileNotFoundError()]:
            with patch.object(_diagnostics.subprocess, "run", side_effect=failure):
                self.assertIsNone(_diagnostics.record_hint("entries.py"))
        diagnostic = {
            "code": "HUG-RECORD-001",
            "evidence": "source",
            "severity": "unresolved",
            "file": "entries.py",
            "line": 5,
            "reason": "reason",
            "correction": "fix",
        }
        for invalid in [
            {"code": "HUG-RECORD-999"},
            {"file": "private.py"},
            {"line": True},
            {"evidence": "runtime"},
            {"reason": "secret\n"},
            {"correction": "X" * 400},
        ]:
            response = {"evidence": "source", "diagnostics": [diagnostic | invalid]}
            with patch.object(_diagnostics, "_source", return_value=response):
                self.assertIsNone(_diagnostics.record_hint("entries.py"))
