"""Installed, import-free review of the application and its optional declarations."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "tool.py"
        self.source.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "def cost(weight): return weight * 2\n"
        )
        self.stub = self.root / "tool.pyi"
        self.stub.write_text("def cost(weight: float) -> float: ...\n")

    def cli(self, *args, status=0):
        result = subprocess.run(
            [Path(sys.executable).with_name("hug"), *args],
            cwd=self.root,
            capture_output=True,
            timeout=10,
            check=False,
            text=True,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertFalse((self.root / "imported").exists())
        return result.stderr if status else result.stdout

    def test_adjacent_and_changed_binding(self):
        self.assertIn("weight: float", self.cli("review"))
        item = json.loads(self.cli("inspect", "cost", "--types", "--json"))["items"][0]
        self.assertEqual(item["source"], "adjacent")
        self.assertEqual(item["diagnostics"], [])
        self.assertEqual(item["fields"][0]["control"], "number")
        self.assertEqual(item["fields"][0]["cli"], "weight")
        (self.root / "before.json").write_text(self.cli("inspect", "cost", "--json"))
        self.source.write_text(
            self.source.read_text().replace(
                "cost(weight)", "cost(weight, express: bool = False)"
            )
        )
        review = self.cli("review", "cost", "--against", "before.json")
        for hint in (
            "--express",
            "Stub binding differs",
            "checkbox",
            "no explicit example",
        ):
            self.assertIn(hint, review)

    def test_compiled_and_missing(self):
        text = self.cli("inspect", "math.sqrt", "--types")
        self.assertIn("typeshed", text)
        self.assertIn("Suggested input x · number", text)
        self.assertIn("float", text)
        self.assertNotIn("Traceback", self.cli("review", "math.nonexistent", status=2))

    def test_external_declarations_preserve_overloads_without_loading(self):
        folder = self.root / "parcel"
        folder.mkdir()
        (folder / "__init__.py").write_text(self.source.read_text())
        (folder / "__init__.pyi").write_text(
            "from typing import overload\n"
            "@overload\ndef cost(weight: float) -> float: ...\n"
            "@overload\ndef cost(weight: int) -> int: ...\n"
        )
        with patch.dict(os.environ, HUG_STUB_PATH=str(self.root)):
            item = json.loads(self.cli("inspect", "parcel.cost", "--types", "--json"))[
                "items"
            ][0]
        self.assertEqual(item["source"], "override")
        self.assertEqual(item["implementation"], "unverified")
        self.assertEqual(len(item["declarations"]), 2)

    def test_async_mismatch(self):
        self.stub.write_text("async def cost(weight: float) -> float: ...\n")
        self.assertIn("Stub binding differs", self.cli("review", "cost"))
