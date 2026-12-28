"""Installed discovery must remain inert even for broken or untrusted packages."""

import sys
import tempfile
import unittest
from importlib.machinery import EXTENSION_SUFFIXES
from pathlib import Path
from unittest.mock import patch

from hug import _installed


class InstalledCatalog(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(_installed, "_roots", return_value=(self.root,)))
        self.enterContext(patch.dict("os.environ", HUG_STUB_PATH=""))

    def write(self, name, source):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path

    def test_call_snapshot_detects_changes_to_reexported_stub_even_with_same_mtime(
        self,
    ):
        import os

        self.write("catalogsample/__init__.py", "from .api import entry")
        self.write("catalogsample/api.py", "def entry(x): return x")
        stub = self.write("catalogsample/api.pyi", "def entry(x: int): ...")
        snapshot = _installed._Revision()
        _installed.describe("catalogsample", _revision=snapshot)
        self.assertTrue(snapshot.unchanged())
        info = stub.stat()
        stub.write_text("def entry(x: str): ...")
        os.utime(stub, ns=(info.st_atime_ns, info.st_mtime_ns))
        self.assertFalse(snapshot.unchanged())

    def test_package_navigation_reads_only_the_opened_level(self):
        from hug._explorer import Explorer
        from hug._tui_explorer import Library

        self.write("catalogsample/__init__.py", "raise AssertionError")
        self.write("catalogsample/extra/__init__.py", "raise AssertionError")
        self.write("catalogsample/extra/_hidden.py", "raise AssertionError")
        self.write(
            "catalogsample/extra/leaf.py", "def size(value: str): return len(value)"
        )
        self.write("other.py", "raise AssertionError")
        app = Explorer("catalogsample")
        browser = Library(app)
        leaf = "catalogsample.extra.leaf"
        self.assertNotIn(leaf, app.modules)
        browser.describe("catalogsample.extra")
        self.assertIn(leaf, browser.modules)
        self.assertNotIn("catalogsample.extra._hidden", app.modules)
        browser.describe(leaf)
        self.assertIn("size", browser.symbols)
        self.assertIn("error", app.request({"action": "describe", "module": "other"}))
        self.assertNotIn("catalogsample", sys.modules)

    def test_conditional_origins_stay_read_only(self):
        self.write(
            "catalogsample/__init__.py",
            """
if choose_runtime():
    from .fallback import Reader, optional
else:
    try:
        from ._extension import Reader, _private
    except ImportError:
        from .fallback import Reader
if maybe():
    from .fallback import Partial
raise AssertionError
""",
        )
        self.write("catalogsample/fallback.py", "class Reader: pass")
        (reader,) = _installed.describe("catalogsample")["symbols"]
        self.assertEqual(reader["name"], "Reader")
        self.assertEqual(reader["kind"], "unknown")
        self.assertFalse(reader["signature"])
        self.assertIn("catalogsample._extension.Reader", reader["reason"])
        self.assertIn("catalogsample.fallback.Reader", reader["reason"])
        self.assertNotIn("catalogsample", sys.modules)

    def test_package_reexport_preserves_public_identity(self):
        init = self.write(
            "catalogsample/__init__.py",
            "from ._core import encode as convert\n__all__=['convert']\nraise AssertionError\n",
        )
        source = "def encode(text: str | bytes, /, *, strict: bool=False) -> bytes:\n    'Convert text.'\n    raise AssertionError\n"
        file = self.write("catalogsample/_core.py", source)
        self.write("catalogsample/other.py", "raise AssertionError")
        self.write("unrelated.py", "raise AssertionError")
        self.assertEqual(
            _installed.resolve("catalogsample.convert"), ("catalogsample", "convert")
        )
        self.assertEqual(
            [m["name"] for m in _installed.inventory("catalogsample")],
            ["catalogsample", "catalogsample.other"],
        )
        with patch("importlib.util.find_spec", side_effect=AssertionError):
            item = _installed.describe("catalogsample")
        self.assertNotIn("catalogsample", sys.modules)
        self.assertEqual(item["origin"], str(init))
        self.assertEqual(item["exports"], ["convert"])
        (member,) = item["symbols"]
        self.assertEqual(
            (member["name"], member["defined_in"], member["original"]),
            ("convert", "catalogsample._core", "encode"),
        )
        self.assertEqual(member["doc"], "Convert text.")
        self.assertEqual(member["parameters"][0]["annotation"], "str | bytes")
        self.assertEqual(
            [p["kind"] for p in member["parameters"]],
            ["POSITIONAL_ONLY", "KEYWORD_ONLY"],
        )
        self.assertEqual(
            item["revision"], _installed.describe("catalogsample")["revision"]
        )
        file.write_text(source.replace("False", "True"))
        self.assertNotEqual(
            item["revision"], _installed.describe("catalogsample")["revision"]
        )

    def test_extension_never_loaded(self):
        self.write("catalogsample" + EXTENSION_SUFFIXES[0], "invalid binary")
        self.assertTrue(_installed.describe("catalogsample")["reason"])
        self.write("catalogsample.pyi", "def convert(text: bytes, /) -> str: ...")
        item = _installed.describe("catalogsample")
        self.assertEqual(item["kind"], "extension")
        self.assertEqual(item["symbols"][0]["source"], "adjacent")
        self.assertEqual(
            _installed.describe("catalogsample", use_stubs=False)["symbols"], []
        )

    def test_deny_invalid_private_and_ambiguous_modules(self):
        self.write("catalogsample.py", "raise AssertionError")
        self.write("catalogsample/__init__.py", "raise AssertionError")
        for name in (
            "catalogsample",
            "math.sqrt",
            "../oops",
            "_private",
            "missing_catalogsample",
            "foo..bar",
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                _installed.resolve(name)

    def test_stale_stub_diagnostic_and_class_method(self):
        self.write(
            "catalogsample.py",
            "class Box:\n    @classmethod\n    def parse(cls, x: str): ...",
        )
        self.write(
            "catalogsample.pyi",
            "class Box:\n    @classmethod\n    def parse(cls, y: int): ...",
        )
        self.assertEqual(
            _installed.resolve("catalogsample.Box.parse"),
            ("catalogsample", "Box.parse"),
        )
        item = _installed.describe("catalogsample")
        self.assertIn("differs from source", item["diagnostics"][0])
        self.assertEqual(item["symbols"][1]["signature"], "(x: str)")

    def test_namespace_and_separate_stub_distribution(self):
        self.write("catalogsample/tools.py", "def convert(x): ...")
        self.write("catalogsample-stubs/tools.pyi", "def convert(x: str) -> int: ...")
        item = _installed.describe("catalogsample.tools")
        self.assertEqual(item["symbols"][0]["source"], "stub-package")
        self.assertEqual(item["symbols"][0]["signature"], "(x: str) -> int")

    def test_package_function_can_share_child_name(self):
        self.write("catalogsample/__init__.py", "def date(year): ...")
        self.write("catalogsample/date.py", "def other(): ...")
        self.assertEqual(
            _installed.resolve("catalogsample.date"), ("catalogsample", "date")
        )
        self.assertEqual(
            _installed.resolve("catalogsample.date.other"),
            ("catalogsample.date", "other"),
        )

    def test_cross_package_star_and_renamed_class(self):
        self.write("catalogsample/__init__.py", "from sampletools import *")
        self.write(
            "sampletools/__init__.py",
            "from ._impl import Box as Public\n__all__=['Public']",
        )
        self.write(
            "sampletools/_impl.py",
            "class Box:\n    @staticmethod\n    def parse(n: int): ...",
        )
        item = _installed.describe("catalogsample")
        method = next(s for s in item["symbols"] if s["name"] == "Public.parse")
        self.assertEqual(
            (method["defined_in"], method["original"]),
            ("sampletools._impl", "Box.parse"),
        )

    def test_only_known_runtime_conditions(self):
        self.write(
            "catalogsample.py",
            "import sys\nif sys.version_info >= (3, 11):\n    def real(): ...\nif TYPE_CHECKING:\n    def pretend(): ...\nif probe():\n    def dynamic(): ...",
        )
        self.assertEqual(
            [s["name"] for s in _installed.describe("catalogsample")["symbols"]],
            ["real"],
        )

    def test_sensitive_variants_private_defaults_and_authored_routes(self):
        self.write("catalogsample/__init__.py", "from ._core import *")
        self.write(
            "catalogsample/_core.py",
            """
import hug as framework
from hug import post as route
API_KEY = 'hidden-canary'
@framework.get()
def first(x): ...
@route()
def second(y): ...
def optional(*, _provider='hidden-canary'): ...
def secret(password='hidden-canary'): ...
def generic(key='hidden-canary'): ...
class Box:
    def __init__(self, token='hidden-canary'): ...
""",
        )
        self.write(
            "catalogsample/_core.pyi",
            """
from typing import overload
@overload
def secret(password: str = 'hidden-canary'): ...
@overload
def secret(password: bytes = b'hidden-canary'): ...
""",
        )
        item = _installed.describe("catalogsample")
        self.assertNotIn("hidden-canary", str(item))
        members = {s["name"]: s for s in item["symbols"]}
        for name in ("first", "second", "optional", "secret", "Box"):
            self.assertTrue(members[name]["requires_own_interface"])
            self.assertTrue(members[name]["reason"])
            self.assertFalse(members[name]["parameters"])
            self.assertFalse(members[name]["overloads"])
        self.assertEqual(members["generic"]["signature"], "(key=...)")

    def test_private_tail_omitted_without_leaking_expression(self):
        self.write(
            "catalogsample.py",
            """
def escape(text, _sub='hidden-canary'): pass
def hidden(_secret='hidden-canary'): pass
def required(x, _impl): pass
def gap(x, _impl='hidden-canary', later=True): pass
class Base:
    def __init__(self, password='hidden-canary'): pass
class Child(Base): pass
""",
        )
        item = _installed.describe("catalogsample")
        self.assertNotIn("hidden-canary", str(item))
        forms = {s["name"]: s for s in item["symbols"]}
        self.assertEqual(forms["escape"]["signature"], "(text)")
        for name in ("hidden", "required", "gap", "Base", "Child"):
            self.assertTrue(forms[name]["requires_own_interface"])

    def test_reexported_class_sharing_child_name(self):
        self.write("catalogsample/__init__.py", "from .reader import reader")
        self.write(
            "catalogsample/reader.py",
            """
class reader:
    def parse(self, text): return text
    def other(self): pass
def other(): pass
raise AssertionError
""",
        )
        self.assertEqual(
            _installed.resolve("catalogsample.reader"), ("catalogsample", "reader")
        )
        self.assertEqual(
            _installed.resolve("catalogsample.reader.parse"),
            ("catalogsample", "reader.parse"),
        )
        self.assertEqual(
            _installed.resolve("catalogsample.reader.other"),
            ("catalogsample.reader", "other"),
        )
        self.assertNotIn("catalogsample", sys.modules)

    def test_conditional_revision_stable_across_hash_seeds(self):
        import os
        import subprocess

        self.write(
            "catalogsample/__init__.py",
            """
__all__ = ["size", "distance", "weight", "height"]
if enabled():
    from .fast import size, distance, weight, height
else:
    from .units import size
    from .length import distance
    from .mass import weight
    from .vertical import height
""",
        )
        fast = ""
        for module, name in zip(
            ("units", "length", "mass", "vertical"),
            ("size", "distance", "weight", "height"),
        ):
            fn = f"def {name}(x: int): return x\n"
            fast += fn
            self.write(f"catalogsample/{module}.py", fn)
        self.write("catalogsample/fast.py", fast)
        code = """
import sys
from pathlib import Path
from hug import _installed
_installed._roots = lambda: (Path(sys.argv[1]),)
data = _installed.describe("catalogsample")
assert all(s["conditional_origins"] for s in data["symbols"])
print(data["revision"])
"""
        revisions = {
            subprocess.check_output(
                [sys.executable, "-B", "-c", code, str(self.root)],
                env=dict(os.environ, PYTHONHASHSEED=seed),
            )
            for seed in ("1", "2", "3")
        }
        self.assertEqual(len(revisions), 1)
