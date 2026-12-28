"""Generic evidence belongs to the selected declaration, never a live object."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _installed


class GenericEvidence(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(_installed, "_roots", return_value=(self.root,)))
        self.enterContext(patch.object(sys, "path", [str(self.root)]))
        self.enterContext(patch.dict("os.environ", HUG_STUB_PATH=""))
        self.write("__init__.py", "raise AssertionError('imported')")

    def write(self, file, source):
        path = self.root / "parcel_generic" / file
        path.parent.mkdir(exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path

    def describe(self, source):
        self.write("__init__.pyi", source)
        item = _installed.describe("parcel_generic")
        self.assertFalse(any(k.split(".")[0] == "parcel_generic" for k in sys.modules))
        return next(s for s in item["symbols"] if s["name"] == "pack")

    def test_imported_alias_arguments_keep_their_own_scope(self):
        self.write("exports.pyi", "from .model import Rows as Batch")
        self.write(
            "model.pyi",
            """
from typing import TypeAlias, TypeVar as TV, Annotated
T = TV("T")
U = TV("U")
Count = bytes
Pair: TypeAlias = tuple[U, T, U]
Rows: TypeAlias = list[Annotated[Pair[T, U], never_call()]]
""",
        )
        fn = self.describe("""
from . import exports as e
from typing import TypeVar
Count = int
T = TypeVar('T')
def pack(rows: 'e.Batch[Count, str]', other: e.Batch[T, Count]) -> e.Batch[str, bytes]: ...
""")
        rows, other = fn["parameters"]
        self.assertEqual(rows["annotation"], "'e.Batch[Count, str]'")
        self.assertEqual(rows["resolved"], "list[tuple[int, str, int]]")
        self.assertNotIn("type_variables", rows)
        self.assertIn(
            {
                "name": "parcel_generic.model.Rows",
                "source": "adjacent",
                "arguments": ["int", "str"],
            },
            rows["aliases"],
        )
        self.assertEqual(other["resolved"], "list[tuple[T, int, T]]")
        self.assertEqual(other["type_variables"], ["T"])
        self.assertEqual(fn["return_type"]["resolved"], "list[tuple[str, bytes, str]]")
        self.assertNotIn("never_call", str(fn))

    def test_variables_bounds_constraints_and_unresolved_identifiers(self):
        self.write(
            "model.pyi",
            """
import typing_extensions as te
_T = te.TypeVar('_T', covariant=True)
Bound = te.TypeVar('Bound', bound='bytes')
Choice = te.TypeVar('Choice', int, str)
""",
        )
        fn = self.describe("""
from typing import Iterable
from .model import _T as Item, Bound, Choice
def pack(items: Iterable[Item], b: Iterable[Bound], c: Iterable[Choice], unknown: Iterable[T]) -> Item: ...
""")
        items, bound, constrained, unknown = fn["parameters"]
        self.assertEqual(items["resolved"], "Iterable[_T]")
        self.assertEqual(items["type_variables"], ["_T"])
        self.assertEqual(fn["return_type"]["type_variables"], ["_T"])
        self.assertEqual(bound["resolved"], "Iterable[bytes]")
        self.assertEqual(bound["aliases"][0]["bound"], "bytes")
        self.assertEqual(constrained["resolved"], "Iterable[int | str]")
        self.assertEqual(constrained["aliases"][0]["constraints"], ["int", "str"])
        self.assertNotIn("resolved", unknown)
        for field in (bound, constrained, unknown):
            self.assertNotIn("type_variables", field)

    def test_generic_record_and_overloads(self):
        self.write(
            "model.pyi",
            """
from typing import Generic, TypedDict, TypeVar
T = TypeVar("T")
class Record(TypedDict, Generic[T]):
    value: T
    password: str
""",
        )
        fn = self.describe("""
from typing import overload, TypeVar, Iterable
from .model import Record
T = TypeVar("T")
@overload
def pack(items: Iterable[T]) -> Record[T]: ...
@overload
def pack(items: Iterable[int]) -> Record[int]: ...
""")
        first, second = fn["variants"]
        self.assertEqual(first["parameters"][0]["type_variables"], ["T"])
        self.assertNotIn("type_variables", second["parameters"][0])
        self.assertEqual(first["return_type"]["type_variables"], ["T"])
        record = second["return_type"]["structures"]["parcel_generic.model.Record"]
        self.assertEqual(record["kind"], "TypedDict")
        self.assertEqual(record["source"], "adjacent")
        self.assertEqual(record["fields"], {"value": "T"})

    def test_no_partial_evidence_for_invalid_or_oversized_substitution(self):
        fn = self.describe("""
from typing import TypeVar
T = TypeVar("T")
Fake = custom.TypeVar("Fake")
Wrong = TypeVar("Different")
Dynamic = TypeVar("Dynamic", **options)
Restricted = TypeVar("Restricted", bound=bytes)
Pair = tuple[T, T]
Loop = list[Loop[T]]
Limited = list[Restricted]
def pack(a: Pair[str, bytes], b: Loop[int], c: Fake, d: Wrong, e: Dynamic,
         f: Limited[str], g: Pair[never_call()], h: Pair[Pair[Pair[Pair[Pair[int]]]]]): ...
""")
        for field in fn["parameters"]:
            with self.subTest(field=field):
                for key in ("resolved", "aliases", "type_variables"):
                    self.assertNotIn(key, field)

    def test_shadowed_factory_is_unknown(self):
        fn = self.describe("""
from typing import TypeVar, Iterable
def TypeVar(name): ...
T = TypeVar("T")
def pack(items: Iterable[T]): ...
""")
        self.assertNotIn("type_variables", fn["parameters"][0])

    def test_generic_choices_and_literals_preserve_data(self):
        fn = self.describe("""
from typing import TypeVar, Optional, Literal
T = TypeVar("T")
Maybe = Optional[T]
def pack(mode: Maybe[Literal["T", "raw"]], value: Maybe[T]): ...
""")
        mode, value = fn["parameters"]
        self.assertEqual(mode["choices"], ["T", "raw"])
        self.assertNotIn("type_variables", mode)
        self.assertEqual(value["resolved"], "T | None")
        self.assertEqual(value["type_variables"], ["T"])

    def test_ambiguous_names(self):
        self.write("model.pyi", "from typing import TypeVar\nT = TypeVar('T')")
        fn = self.describe("""
from .model import T as Imported
def pack(items: tuple[Imported, T]): ...
""")
        self.assertNotIn("type_variables", fn["parameters"][0])

    @unittest.skipUnless(
        sys.version_info >= (3, 12), "type statements require Python 3.12"
    )
    def test_explicit_order_and_bounds(self):
        fn = self.describe("""
type Reversed[A, B] = tuple[B, A]
type Restricted[T: bytes] = list[T]
def pack(items: Reversed[int, str], bad: Restricted[str]): ...
""")
        items, bad = fn["parameters"]
        self.assertEqual(items["resolved"], "tuple[str, int]")
        self.assertNotIn("resolved", bad)
