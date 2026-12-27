"""Run with the paired core and Flutter wheels via python -IB flutter/test_startup_hints.py."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug.docs import _executable

SOURCE = """from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

with Path("imported").open("a") as log:
    print("import", file=log)

Member = Literal["private-canary", "fictional"]

@dataclass
class Entry:
    author: Member
    added: datetime

_entries: list[Entry] = []

def create(item: Entry):
    Path("called").touch()
    _entries.append(item)

def entries() -> list[Entry]:
    return _entries
"""


class StartupHints(unittest.TestCase):
    def failure(self, target, source):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "journal.py").write_text(source, encoding="utf-8")
            run = subprocess.run(
                [_executable(), "web", "--no-open", target],
                cwd=root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                timeout=8,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertFalse((root / "called").exists())
            loaded = root / "imported"
            if loaded.exists():
                self.assertEqual(loaded.read_text().splitlines(), ["import"])
            self.assertEqual(run.stdout, "")
            self.assertNotEqual(run.returncode, 0)
            self.assertNotIn("private-canary", run.stderr)
            self.assertNotIn("Traceback", run.stderr)
            return run.stderr

    def test_local_module_and_named_diagnostics(self):
        for old, new, name, line, code, correction in [
            ("Member =", "Member:", "create", 9, "001", "Use ="),
            (
                "-> list[Entry]",
                "-> list[Entries]",
                "entries",
                22,
                "002",
                "list[Record]",
            ),
            (
                "added: datetime",
                "added: datetime.now",
                "entries",
                14,
                "003",
                "default_factory=datetime.now",
            ),
            (
                "author: Member",
                "author: Misspelled",
                "create",
                13,
                "004",
                "define or import",
            ),
        ]:
            for target in (".", name, "journal.py:" + name):
                with self.subTest(target=target, code=code):
                    error = self.failure(target, SOURCE.replace(old, new))
                    self.assertIn(f"journal.py:{line} [HUG-RECORD-{code}]", error)
                    self.assertIn(correction, error)

    def test_unrelated_failure_has_no_record_advice(self):
        error = self.failure(
            "create", SOURCE + 'raise RuntimeError("private-canary")\n'
        )
        self.assertIn("Could not import journal.py", error)
        self.assertNotIn("HUG-RECORD", error)


if __name__ == "__main__":
    unittest.main()
