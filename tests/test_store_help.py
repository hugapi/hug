"""Explore local storage and page wiring in a fresh installed interpreter."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class StoreHelp(unittest.TestCase):
    def test_discover_then_bind_without_io(self):
        source = """
import sys
from dataclasses import dataclass
import hug

assert {"store", "docs"} <= set(dir(hug))
assert "hug.store" not in sys.modules and "hug.docs" not in sys.modules
assert "sqlite3" not in sys.modules
assert "cursor" in hug.table.__doc__ and "limit" in hug.table.__doc__
assert "refresh_on=composer.success" in hug.table.__doc__
assert "collection" in hug.store.sqlite.__doc__
assert "hug.docs" not in sys.modules

@dataclass
class Note:
    text: str

notes = hug.store.sqlite("notes.sqlite3").collection("notes", Note)
assert "sqlite3" not in sys.modules
from hug import store
assert store is hug.store
"""
        with tempfile.TemporaryDirectory() as directory:
            run = subprocess.run(
                [sys.executable, "-IB", "-c", source],
                cwd=directory,
                check=False,
                text=True,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(list(Path(directory).iterdir()), [])
