"""Offline review of explicit per-registration HTTP deadlines."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug._registry import bindings

import hug
from test_registry import app
from test_runtime import HUG

APP = """
import hug
from pathlib import Path

@hug.get("/quote", timeout_ms=None)
@hug.post("/quote", timeout_ms=None)
def quote(timeout_ms: int) -> int:
    Path("called").touch()
    return timeout_ms
"""


class DeadlineDiffTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_deadline_is_binding_metadata_and_does_not_wrap_the_function(self):
        module = app(
            APP.replace("timeout_ms=None", "timeout_ms=1", 1)
            .replace("timeout_ms=None", "timeout_ms=2_147_483_647")
            .replace('Path("called").touch()', "pass")
        )
        entries = {item.kind: item for item in bindings(module)}
        self.assertEqual(entries["get"].timeout_ms, 1)
        self.assertEqual(entries["post"].timeout_ms, 2_147_483_647)
        self.assertIs(module.quote, entries["get"].function)
        self.assertEqual(module.quote(timeout_ms=0), 0)
        for decorator in (hug.get, hug.post):
            for invalid in [False, True, 0, -1, 2_147_483_648, 1.0, "10"]:
                with (
                    self.subTest(value=invalid),
                    self.assertRaisesRegex(ValueError, "timeout_ms"),
                ):
                    decorator("/quote", timeout_ms=invalid)
            with self.assertRaises(TypeError):
                decorator("/quote", None, 100)
        for decorator in (hug.cli, hug.stream, hug.ui, hug.page):
            with self.assertRaises(TypeError):
                decorator("/quote", timeout_ms=100)

    def export(self, source):
        (self.root / "app.py").write_text(source)
        result = subprocess.run(
            [HUG, "inspect", "--runtime", "app.py", "--json"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result)
        self.assertFalse((self.root / "called").exists())
        return json.loads(result.stdout)

    def compare(self, old, new, status):
        for name, snapshot in [("old", old), ("new", new)]:
            (self.root / name).write_text(json.dumps(snapshot))
        result = subprocess.run(
            [
                os.environ.get("HUG_BIN", HUG),
                "diff",
                "--strict",
                "--json",
                "old",
                "new",
            ],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON="missing", PATH=""),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("private-marker", result.stdout + result.stderr)
        if status == 2:
            self.assertIn("Invalid runtime snapshot", result.stderr)
            return None
        return json.loads(result.stdout)["changes"]

    def test_every_change_including_removal_requires_review(self):
        baseline = self.export(APP)
        omitted = self.export(APP.replace(", timeout_ms=None", ""))
        self.assertEqual(baseline, omitted)
        for item in baseline["bindings"]:
            self.assertNotIn("timeout_ms", item)
            self.assertEqual(item["inputs"][0]["name"], "timeout_ms")
        first = self.export(APP.replace("timeout_ms=None", "timeout_ms=1"))
        last = self.export(APP.replace("timeout_ms=None", "timeout_ms=2_147_483_647"))
        self.assertEqual(self.compare(first, first, 0), [])
        for old, new, before, after in [
            (baseline, first, "no deadline", "1 ms"),
            (first, last, "1 ms", "2147483647 ms"),
            (last, first, "2147483647 ms", "1 ms"),
            (last, omitted, "2147483647 ms", "no deadline"),
        ]:
            changes = self.compare(old, new, 1)
            self.assertEqual([c["binding"]["kind"] for c in changes], ["get", "post"])
            for change in changes:
                self.assertTrue(change["review"])
                self.assertEqual(change["kind"], "timeout_ms")
                self.assertIsNone(change["field"])
                self.assertIn(f"from {before} to {after}", change["message"])

    def test_invalid_snapshot_deadlines_are_rejected_without_echoing_values(self):
        snapshot = self.export(APP)
        base = snapshot["bindings"][0]
        for value in [False, True, 0, -1, 2_147_483_648, 1.0, "private-marker"]:
            item = base | {"timeout_ms": value}
            self.compare(snapshot, snapshot | {"bindings": [item]}, 2)
        for kind in ["cli", "stream", "ui", "page"]:
            item = base | {"kind": kind, "timeout_ms": 100}
            self.compare(snapshot, snapshot | {"bindings": [item]}, 2)
