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

    def test_alias_chain_from_independent_stubs_and_freshness(self):
        self.write("parcel/__init__.py", "from .convert import encode")
        self.write("parcel/convert.py", "def encode(mode): ...")
        sys.path.append(str(self.root / "vendor"))
        self.write("vendor/parcel-stubs/__init__.pyi")
        self.write(
            "vendor/parcel-stubs/convert.pyi",
            """
from . import hints as h
def encode(mode: 'h.Mode') -> list['h.Record']: ...
""",
        )
        self.write(
            "vendor/parcel-stubs/hints.pyi",
            """
from .common import Format as Mode
from typing import TypedDict
class Record(TypedDict):
    name: str
    size: int
    password: str
""",
        )
        stub = self.write(
            "vendor/parcel-stubs/common.pyi",
            """
from typing import Annotated as A, TypeAlias as Alias, Literal as L
Format: Alias = A[L['hex', 'raw'], do_not_call()]
raise AssertionError
""",
        )
        item = _installed.describe("parcel")
        (symbol,) = item["symbols"]
        (field,) = symbol["parameters"]
        self.assertEqual(field["annotation"], "'h.Mode'")
        self.assertEqual(field["resolved"], "Literal['hex', 'raw']")
        self.assertEqual(field["choices"], ["hex", "raw"])
        self.assertEqual(
            field["aliases"],
            [{"name": "parcel.common.Format", "source": "stub-package"}],
        )
        record = symbol["return_type"]["structures"]["parcel.hints.Record"]
        self.assertEqual(
            record, {"kind": "TypedDict", "fields": {"name": "str", "size": "int"}}
        )
        self.assertNotIn("do_not_call", str(symbol))
        self.assertNotIn("parcel", sys.modules)
        stub.write_text(stub.read_text().replace("hex", "oct"))
        self.assertNotEqual(item["revision"], _installed.describe("parcel")["revision"])
        self.assertNotIn(
            "resolved",
            _installed.describe("parcel", use_stubs=False)["symbols"][0]["parameters"][
                0
            ],
        )

    def test_type_only_imports_constraints_and_structures(self):
        self.write(
            "parcel/__init__.py",
            """
import typing as t
from dataclasses import dataclass
from enum import Enum
if t.TYPE_CHECKING:
    from .types import Count
    def ghost(): ...
T = t.TypeVar("T", int, str)
class Shade(Enum):
    LIGHT = compute()
    DARK = 2
@dataclass
class Item:
    name: str = "default-canary"
class Pair(t.NamedTuple):
    left: int
    right: int
def pack(a: 'Count', b: t.Sequence[T], c: Shade, d: Pair) -> 'Item': ...
""",
        )
        self.write(
            "parcel/types.py",
            "from typing import TypeAlias\nCount: TypeAlias = 'int | None'\nraise AssertionError",
        )
        item = _installed.describe("parcel")
        by_name = {s["name"]: s for s in item["symbols"]}
        self.assertNotIn("ghost", by_name)
        fn = by_name["pack"]
        a, b, c, d = fn["parameters"]
        self.assertEqual(a["resolved"], "int | None")
        self.assertEqual(b["resolved"], "Sequence[int | str]")
        self.assertEqual(c["structures"]["parcel.Shade"]["members"], ["LIGHT", "DARK"])
        self.assertEqual(d["structures"]["parcel.Pair"]["kind"], "NamedTuple")
        self.assertEqual(
            fn["return_type"]["structures"]["parcel.Item"]["fields"], {"name": "str"}
        )
        self.assertNotIn("default-canary", str(fn))

    def test_unknown_cycles_calls_mixed_literals_and_overloads(self):
        self.write(
            "parcel.py",
            """
from typing import Literal, overload
A = B
B = A
def invalid(a: 'A', b: 'do_not_call()', c: Literal['a', 2], d: 'bad['): ...
@overload
def parse(x: Literal['a','b'] | None): ...
@overload
def parse(x: Literal['c'] | str): ...
""",
        )
        symbols = {s["name"]: s for s in _installed.describe("parcel")["symbols"]}
        for field in symbols["invalid"]["parameters"]:
            self.assertNotIn("choices", field)
            self.assertNotIn("resolved", field)
        first, second = symbols["parse"]["variants"]
        self.assertEqual(first["parameters"][0]["choices"], ["a", "b"])
        self.assertNotIn("choices", second["parameters"][0])

    def test_same_shape_conflicts_and_alternate_shapes_are_visible(self):
        self.write("parcel.py", "def parse(x: int) -> bytes: ...")
        self.write("parcel.pyi", "def parse(x: str) -> bool: ...")
        item = _installed.describe("parcel")
        self.assertIn(
            "adjacent annotations differ from source for x, return",
            item["diagnostics"][0],
        )
        self.assertEqual(item["symbols"][0]["source"], "adjacent")
        self.write(
            "parcel.pyi",
            """
from typing import overload
@overload
def parse(x: int) -> bytes: ...
@overload
def parse(x: int, *, mode: str) -> str: ...
""",
        )
        item = _installed.describe("parcel")
        self.assertIn("overload 2", item["diagnostics"][0])
        self.assertEqual(len(item["symbols"][0]["variants"]), 2)

    def test_linked_broken_and_overridden_type_files(self):
        self.write(
            "parcel/__init__.py", "from .model import Kind\ndef parse(x: Kind): ..."
        )
        path = self.write("parcel/model.pyi", "Kind = int")
        path.unlink()
        path.symlink_to(self.write("alternate.pyi", "Kind = str"))
        item = _installed.describe("parcel")
        self.assertTrue(any("Linked" in d for d in item["diagnostics"]))
        parse = next(s for s in item["symbols"] if s["name"] == "parse")
        self.assertNotIn("resolved", parse["parameters"][0])
        path.unlink()
        path.write_text("Kind = (")
        self.assertTrue(_installed.describe("parcel")["diagnostics"])
        self.write("override/parcel/model.pyi", "Kind = bool")
        with patch.dict("os.environ", HUG_STUB_PATH=str(self.root / "override")):
            item = _installed.describe("parcel")
        parse = next(s for s in item["symbols"] if s["name"] == "parse")
        field = parse["parameters"][0]
        self.assertEqual(field["resolved"], "bool")
        self.assertEqual(field["aliases"][0]["source"], "override")
