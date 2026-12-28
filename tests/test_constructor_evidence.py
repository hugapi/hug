"""Subclasses sharing an inherited signature can have different input types."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _installed


class ConstructorEvidence(unittest.TestCase):
    def catalog(self, code):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(_installed, "_roots", return_value=(root,)))
        self.enterContext(patch.object(sys, "path", [str(root)]))
        self.enterContext(patch.dict(os.environ, HUG_STUB_PATH=""))
        (root / "cartons.py").write_text("raise AssertionError('imported')")
        (root / "cartons.pyi").write_text(code)
        result = _installed.describe("cartons")
        self.assertNotIn("cartons", sys.modules)
        return {
            s["name"]: s["parameters"][0] for s in result["symbols"] if s["parameters"]
        }

    def test_inherited_bindings_are_scoped_to_each_subclass(self):
        fields = self.catalog("""
from typing import Generic, TypeVar
T = TypeVar("T")
U = TypeVar("U")
class Box(Generic[T, U]):
    def __init__(self, data: list[tuple[U, T]]) -> None: ...
class First(Box[int, str]): ...
class Second(Box[float, bytes]): ...
class Unknown(Box[int]): ...
class Dynamic(Box[never_call(), str]): ...
""")
        self.assertEqual(fields["First"]["resolved"], "list[tuple[str, int]]")
        self.assertEqual(fields["Second"]["resolved"], "list[tuple[bytes, float]]")
        self.assertEqual(fields["First"]["annotation"], "list[tuple[U, T]]")
        for name in ("Box", "Unknown", "Dynamic"):
            self.assertNotIn("resolved", fields[name])

    def test_unused_arguments_do_not_contribute_record_constraints(self):
        fields = self.catalog("""
from typing import Generic, TypedDict, TypeVar
T = TypeVar("T")
U = TypeVar("U")
class Record(TypedDict):
    name: str
class Box(Generic[T, U]):
    def __init__(self, count: T, record: U) -> None: ...
class Ready(Box[int, Record]): ...
""")
        self.assertEqual(fields["Ready"]["resolved"], "int")
        self.assertNotIn("input_issue", fields["Ready"])
        self.assertNotIn("structures", fields["Ready"])

    @unittest.skipUnless(sys.version_info >= (3, 12), "requires PEP 695")
    def test_class_parameters_and_method_shadowing(self):
        fields = self.catalog("""
class Box[T]:
    def __init__(self, data: T) -> None: ...
class Ready(Box[int]): ...
class Other[T]:
    def __init__[T](self, data: T) -> None: ...
class Shadowed(Other[str]): ...
""")
        self.assertEqual(fields["Ready"]["resolved"], "int")
        self.assertNotIn("resolved", fields["Shadowed"])
