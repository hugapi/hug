"""Static discovery and trusted reflection share declarations without executing them."""

import calendar
import importlib.util
import inspect
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Annotated, Literal
from unittest.mock import patch

from hug._signatures import resolve, signature

from hug import _stubs


class StubTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, HUG_STUB_PATH=""))
        self.enterContext(patch.object(sys, "path", [str(self.root), *sys.path]))

    def write(self, path, text=""):
        result = self.root / path
        result.parent.mkdir(parents=True, exist_ok=True)
        result.write_text(text, encoding="utf-8")
        return result

    def load(self, source, stub, filename="shipping.py", module="_hug_target"):
        path = self.write(filename, source)
        self.write(path.with_suffix(".pyi"), stub)
        spec = importlib.util.spec_from_file_location(module, path)
        obj = importlib.util.module_from_spec(spec)
        self.enterContext(patch.dict(sys.modules, {module: obj}))
        spec.loader.exec_module(obj)
        return obj

    def test_unresolved_wire_types_do_not_restrict_managed_python(self):
        import statistics

        import hug

        self.assertEqual(hug.call(statistics.mean, [1, 2, 3]), 2)
        obj = self.load(
            "def identity(value): return value", "def identity(value: Unknown): ..."
        )
        value = object()
        self.assertIs(hug.call(obj.identity, value), value)

    def test_shipping_from_adjacent_stub(self):
        obj = self.load(
            "def calculate_shipping(weight, international=False):\n"
            "    return weight * (4.50 if international else 1.25)\n",
            "def calculate_shipping(weight: float, international: bool = ...) -> float: ...",
        )
        fn = obj.calculate_shipping
        sig, info = resolve(fn)
        self.assertEqual(
            str(sig), "(weight: float, international: bool = False) -> float"
        )
        self.assertEqual(
            info["annotations"],
            dict.fromkeys(("weight", "international", "return"), "adjacent"),
        )
        self.assertEqual(info["diagnostics"], [])
        self.assertEqual(fn.__annotations__, {})
        self.assertEqual(fn(*sig.bind(10).args), 12.5)

    def test_package_and_partial_stub_distribution(self):
        obj = self.load(
            "def price(n): ...",
            "def price(n: int): ...",
            "stockitem/__init__.py",
            "stockitem",
        )
        self.write("stockitem/py.typed")
        self.assertIs(signature(obj.price).parameters["n"].annotation, int)
        stub = self.write(
            "elsewhere/stockitem-stubs/__init__.pyi", "def price(n: float): ..."
        )
        sys.path.append(str(stub.parent.parent))
        self.assertEqual(_stubs.find_stub("stockitem"), stub)
        sig, info = resolve(obj.price)
        self.assertEqual(info["source"], "stub-package")
        self.assertIs(sig.parameters["n"].annotation, float)
        sub = self.write("stockitem/detail.pyi")
        self.assertIsNone(_stubs.find_stub("stockitem.detail"))
        self.write("elsewhere/stockitem-stubs/py.typed", "partial\n")
        self.assertEqual(_stubs.find_stub("stockitem.detail"), sub)
        own = self.write("elsewhere/stockitem-stubs/detail.pyi")
        self.assertEqual(_stubs.find_stub("stockitem.detail"), own)

    def test_static_discovery_never_imports_packages_or_runs_guard(self):
        sentinel = self.root / "ran"
        poison = f"open({str(sentinel)!r}, 'w')"
        self.write("forbidden_pkg/__init__.py", poison)
        self.write("forbidden_pkg/order.py", poison)
        path = self.write(
            "forbidden_pkg/order.pyi",
            f"if {poison}:\n    def bad(x: str): ...\nelse:\n    def bad(x: float): ...\n"
            "def ok(y: int): ...\n",
        )
        self.assertEqual(_stubs.find_stub("forbidden_pkg.order"), path)
        tree = _stubs.parse_stub(path)
        self.assertEqual(_stubs.overloads(tree, "bad"), ())
        self.assertEqual(_stubs.alternatives(tree, "ok"), ["(y: int)"])
        self.assertFalse(sentinel.exists())
        self.assertNotIn("forbidden_pkg", sys.modules)
        for name in ("../order", ".order", "", "a..b", "/tmp/order"):
            self.assertIsNone(_stubs.find_stub(name))

    def test_conditional_methods_and_version_ranges(self):
        path = self.write(
            "example.pyi",
            """
class A:
    if sys.version_info[:2] >= (3, 12):
        if sys.platform == "win32":
            def f(self, a: int): ...
        elif os.name == "posix":
            def f(self, a: str): ...
    else:
        def f(self, a: bytes): ...
""",
        )
        for platform, version, kind in (
            ("linux", (3, 11), "bytes"),
            ("linux", (3, 12), "str"),
            ("win32", (3, 12), "int"),
        ):
            with (
                patch.object(sys, "platform", platform),
                patch.object(sys, "version_info", version),
                patch.object(_stubs.os, "name", "posix"),
            ):
                self.assertEqual(
                    _stubs.alternatives(_stubs.parse_stub(path), "A.f"),
                    [f"(self, a: {kind})"],
                )
                self.assertEqual(
                    _stubs._supported("sys._monitoring"), version >= (3, 12)
                )

    def test_compiled_extension_filename_and_shadowing(self):
        stub = self.write("native_demo.pyi")
        origin = self.root / "native_demo.cpython-312-x86_64-linux-gnu.so"
        self.assertEqual(_stubs.find_stub("native_demo", origin), stub)
        self.assertIsNone(_stubs.find_stub("math", self.root / "math.py"))

    def test_offline_typeshed(self):
        import hug._local_calls  # noqa: F401 - preload before emptying sys.path

        with patch.object(sys, "path", []):
            sig, info = resolve(math.sqrt)
            self.assertEqual(info["source"], "typeshed")
            self.assertIn("_SupportsFloatOrIndex", info["overloads"][0])
            self.assertEqual(str(sig), "(x: float, /) -> float")
            self.assertEqual(
                signature(calendar.monthrange).return_annotation, tuple[int, int]
            )
            self.assertTrue(_stubs.find_stub("xml.etree.ElementTree").is_file())
            self.assertIs(signature(math.factorial).return_annotation, int)
            with self.assertRaises(TypeError):
                sig.bind(x=4)

    @unittest.skipUnless(hasattr(math, "integer"), "requires math.integer")
    def test_integer_reexport_requires_the_same_builtin(self):
        fn = math.factorial
        with (
            patch.object(math, "__file__", None, create=True),
            patch.object(math.integer, "__file__", None, create=True),
            patch.object(sys, "builtin_module_names", ("math", "_math_integer")),
        ):
            self.assertIs(signature(fn).return_annotation, int)
            with patch.object(sys, "builtin_module_names", ("math",)):
                self.assertIs(signature(fn).return_annotation, inspect.Signature.empty)
        with patch.object(math, "factorial", math.sqrt):
            self.assertIs(resolve(fn)[0].return_annotation, inspect.Signature.empty)
        self.write(
            "overrides/math/integer.pyi", "def factorial(n: int, /) -> float: ..."
        )
        os.environ["HUG_STUB_PATH"] = str(self.root / "overrides")
        sig, info = resolve(fn)
        self.assertIs(sig.return_annotation, float)
        self.assertEqual(info["source"], "override")

    def test_override_root_keeps_inline_and_runtime_defaults(self):
        fn = self.load(
            "def quote(x: int, y=3): ...", "def quote(x: int, y: str = ...): ..."
        ).quote
        self.write(
            "types/shipping.pyi", "def quote(x: str, y: int = 456789) -> bool: ..."
        )
        os.environ["HUG_STUB_PATH"] = os.pathsep.join(
            (str(self.root / "missing"), str(self.root / "types"))
        )
        sig, info = resolve(fn)
        self.assertEqual(str(sig), "(x: int, y: int = 3) -> bool")
        self.assertEqual(
            info["annotations"], {"x": "inline", "y": "override", "return": "override"}
        )
        self.assertIn("inline", info["diagnostics"][0])
        self.assertNotIn("456789", json.dumps(info))

    def test_compiled_overloads_and_external_precedence(self):
        before = inspect.signature(math.ceil)
        sig, info = resolve(math.ceil)
        self.assertEqual(info["source"], "typeshed")
        self.assertGreaterEqual(len(info["overloads"]), 2)
        self.assertIs(sig.parameters["x"].annotation, inspect.Parameter.empty)
        self.assertIn("x", info["unresolved_inputs"])
        self.write("external/math.pyi", "def ceil(x: float, /) -> int: ...")
        os.environ["HUG_STUB_PATH"] = str(self.root / "external")
        sig, info = resolve(math.ceil)
        self.assertEqual(info["annotations"], {"x": "override", "return": "override"})
        self.assertIs(sig.parameters["x"].annotation, float)
        self.assertEqual(math.ceil(*sig.bind(1.25).args), 2)
        self.write("external/math.pyi", "def ceil(*, stale: int) -> int: ...")
        sig, info = resolve(math.ceil)
        self.assertIn("x", info["unresolved_inputs"])
        self.assertEqual(sig, before)
        self.assertEqual(inspect.signature(math.ceil), before)

    def test_overloads_only_fill_shared_fields(self):
        fn = self.load(
            "def parse(data, *, limit): ...",
            """
@overload
def parse(data: bytes, *, limit: int) -> int: ...
@overload
def parse(data: str, *, limit: int) -> str: ...
""",
        ).parse
        sig, info = resolve(fn)
        self.assertEqual(str(sig), "(data, *, limit: int)")
        self.assertEqual(len(info["overloads"]), 2)
        self.assertIn("bytes", info["overloads"][0])
        self.assertIn("str", info["overloads"][1])
        self.assertEqual(len(info["diagnostics"]), 2)

    def test_incompatible_and_invalid_stubs_preserve_real_binding(self):
        fn = self.load("def parse(data, *, limit): ...", "").parse
        for stub in (
            "def parse(data: str, *, n: int): ...",
            "def parse(data: str, limit: int): ...",
            "def parse(data: str, *, limit: int = ...): ...",
            "def parse(",
            "def other(): ...",
        ):
            with self.subTest(stub=stub):
                self.write("shipping.pyi", stub)
                sig, info = resolve(fn)
                self.assertEqual(sig, inspect.signature(fn))
                self.assertTrue(info["diagnostics"])

    def test_no_expression_execution_and_private_annotations(self):
        sentinel = self.root / "ran"
        obj = self.load(
            "def parse(data, _private): raise AssertionError",
            f"""
import imaginary_module
def parse(data: open({str(sentinel)!r}, 'w'), _private: int) -> list[Missing]: ...
""",
        )
        sig, info = resolve(obj.parse)
        self.assertEqual(str(sig), "(data, _private)")
        self.assertEqual(len(info["diagnostics"]), 2)
        self.assertFalse(sentinel.exists())
        self.assertNotIn("imaginary_module", sys.modules)

    def test_aliases_nested_collections_and_variadics(self):
        fn = self.load(
            "def transform(item, /, *extras, mode, **config): ...",
            """
from typing import Optional as Maybe
Rows: TypeAlias = list[dict[str, tuple[int, ...]]]
def transform(item: "Rows", /, *extras: set[int], mode: Literal["a", "b"], **config: Maybe[bool]) -> Annotated[str, "label"]: ...
""",
        ).transform
        sig = signature(fn)
        self.assertEqual(
            sig.parameters["item"].annotation, list[dict[str, tuple[int, ...]]]
        )
        self.assertEqual(sig.parameters["extras"].annotation, set[int])
        self.assertEqual(sig.parameters["mode"].annotation, Literal["a", "b"])
        self.assertEqual(sig.parameters["config"].annotation, bool | None)
        self.assertEqual(sig.return_annotation, Annotated[str, "label"])

    def test_constructors_and_methods(self):
        cls = self.load(
            """
class Reader:
    def __init__(self, count): pass
    def read(self, count): pass
    @classmethod
    def build(cls, count): pass
    @staticmethod
    def write(count): pass
""",
            """
class Reader:
    def __init__(self, count: int) -> None: ...
    def read(self, count: int): ...
    @classmethod
    def build(cls, count: int): ...
    @staticmethod
    def write(count: int): ...
""",
        ).Reader
        for fn in (cls, cls.read, cls(1).read, cls.build, cls.write):
            with self.subTest(fn=fn):
                self.assertIs(signature(fn).parameters["count"].annotation, int)
        self.assertIs(signature(cls).return_annotation, inspect.Signature.empty)

    def test_declared_records_use_the_matching_live_class_without_construction(self):
        obj = self.load(
            """
from dataclasses import dataclass
from enum import Enum
from typing import TypedDict
class Size(Enum):
    SMALL = 1

@dataclass
class Box:
    count: int
    def __post_init__(self):
        raise AssertionError("never construct during inspection")

class Receipt(TypedDict):
    amount: float

def book(size, box): pass
""",
            """
class Size(Enum): ...
@dataclass
class Box:
    count: int
class Receipt(TypedDict):
    amount: float
def book(size: Size, box: Box) -> Receipt: ...
""",
        )
        sig = signature(obj.book)
        self.assertIs(sig.parameters["size"].annotation, obj.Size)
        self.assertIs(sig.parameters["box"].annotation, obj.Box)
        self.assertIs(sig.return_annotation, obj.Receipt)

    def test_nullable_defaults_and_identity_imports(self):
        fn = self.load(
            "def book(weight=1, flag=False, other=None, active=False): pass",
            "from builtins import bool as bool\n"
            "from typing import Optional as Maybe\n"
            "def book(weight: Maybe[float]=..., flag: int | None=..., "
            "other: Maybe[bool]=..., active: bool=...): ...",
        ).book
        sig, info = resolve(fn)
        self.assertEqual(sig.parameters["weight"].annotation, float | None)
        self.assertEqual(
            sig.parameters["flag"], inspect.signature(fn).parameters["flag"]
        )
        self.assertEqual(sig.parameters["other"].annotation, bool | None)
        self.assertIs(sig.parameters["active"].annotation, bool)
        self.assertEqual(info["suggestions"], {"flag": "bool"})
        self.assertIn("flag has a default incompatible", info["diagnostics"][0])

    def test_default_suggestions_are_not_binding_evidence(self):
        fn = self.load(
            "def book(count=4, _private=True): pass",
            "def book(count: str=..., _private: bool=...): ...",
        ).book
        sig, info = resolve(fn)
        self.assertEqual(sig, inspect.signature(fn))
        self.assertEqual(info["suggestions"], {"count": "int"})
        self.assertIn("default incompatible", info["diagnostics"][0])

    def test_cyclic_and_expanding_aliases_preserve_the_spelling(self):
        aliases = "\n".join(f"A{i} = tuple[A{i - 1}, A{i - 1}]" for i in range(1, 40))
        fn = self.load(
            "def book(size, box): pass",
            f"A0 = int\n{aliases}\nCycle = list[Cycle]\ndef book(size: A39, box: Cycle): ...",
        ).book
        sig, info = resolve(fn)
        self.assertEqual(sig, inspect.signature(fn))
        self.assertEqual(info["overloads"], ["(size: A39, box: Cycle)"])
        self.assertEqual(len(info["diagnostics"]), 2)

    def test_all_bundled_stubs_are_readable(self):
        paths = list(_stubs.find_stub("math").parent.rglob("*.pyi"))
        self.assertEqual(len(paths), 742)
        for path in paths:
            with self.subTest(path=path):
                _stubs.parse_stub(path)

    def test_installed_command_coerces_only_with_type_evidence(self):
        import subprocess

        from test_runtime import HUG

        self.write(
            "file.py",
            "def calculate_shipping(weight, international=False):\n    return weight * (4.5 if international else 1.25)\n",
        )
        stub = self.write(
            "file.pyi",
            "def calculate_shipping(weight: float, international: bool = False) -> float: ...",
        )

        def run(*args):
            return subprocess.run(
                [HUG, "run", "calculate_shipping", *args],
                cwd=self.root,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
                env={**os.environ, "HUG_PYTHON": sys.executable},
            )

        for args, result in ((["10"], "12.5"), (["10", "--international"], "45.0")):
            process = run(*args)
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertEqual(process.stdout.strip(), result)
        bad = run("oops")
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("invalid_float", bad.stderr)
        stub.unlink()
        bare = run("10")
        self.assertNotEqual(bare.returncode, 0)
        self.assertIn("weight", bare.stderr)
