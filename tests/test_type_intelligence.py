"""Static evidence is interpreter-specific and must never run target code."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _installed, _stubs


class TypeIntelligence(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(_installed, "_roots", return_value=(self.root,)))
        self.enterContext(patch.dict("os.environ", HUG_STUB_PATH=""))
        self.enterContext(patch.object(sys, "path", [str(self.root)]))

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_guard_imports_and_class_scope(self):
        program = """
from sys import version_info as v
import sys as system
from typing import TYPE_CHECKING as checking
if checking:
    def static(): ...
else:
    def actual(): ...
class Box:
    if v.major == 3 and v[:2] >= (3, 11):
        if system.platform.startswith('linux'):
            def parse(self): ...
if unknown():
    def missing(): ...
"""
        self.write("parcel.py", program)
        with patch.object(sys, "platform", "linux"):
            item = _installed.describe("parcel")
            self.assertEqual(
                [s["name"] for s in item["symbols"]], ["Box", "Box.parse", "actual"]
            )
            tree = _stubs.parse_stub(self.write("parcel.pyi", program))
            self.assertTrue(_stubs.overloads(tree, "static"))
            self.assertTrue(_stubs.overloads(tree, "Box.parse"))
            self.assertFalse(_stubs.overloads(tree, "actual"))
            self.assertFalse(_stubs.overloads(tree, "missing"))

    def test_nested_namespace_partial_and_separate_root(self):
        self.write("parcel/media/reader.py", "def read(x): ...")
        self.write("parcel/media/reader.pyi", "def read(x: int): ...")
        sys.path.append(str(self.root / "vendor"))
        self.write("vendor/parcel/media-stubs/__init__.pyi")

        def origin():
            return _installed.describe("parcel.media.reader")["symbols"][0]["source"]

        self.assertEqual(origin(), "source")
        self.write("vendor/parcel/media-stubs/py.typed", "partial\n")
        self.assertEqual(origin(), "adjacent")
        self.write("vendor/parcel/media-stubs/reader.pyi", "def read(x: str): ...")
        self.assertEqual(origin(), "stub-package")
