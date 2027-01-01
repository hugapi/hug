"""Resolve one trusted library selection. No scan or invocation at lookup."""

import calendar
import colorsys
import importlib.util
import inspect
import json
import math
import os
import py_compile
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._library import resolve

from hug import _worker
from test_runtime import HUG


class StandardLibrary(unittest.TestCase):
    def check_response(self, module, name, types, inputs, expected):
        original = vars(module)[name]
        signature = inspect.signature(original)
        adapter = resolve(
            Path(module.__file__).parent, f"{module.__name__}.{name}", types=types
        )
        self.assertEqual(inspect.signature(original), signature)
        self.assertIs(vars(module)[name], original)
        self.assertEqual(adapter.__name__, name)
        self.assertEqual(adapter.__doc__, original.__doc__)
        self.assertEqual(
            [p.kind for p in inspect.signature(adapter).parameters.values()],
            [p.kind for p in signature.parameters.values()],
        )
        status, _, body = _worker.fixture_http(adapter, json.dumps(inputs))
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body), expected)

    def test_calendar(self):
        self.check_response(calendar, "isleap", {"year": "int"}, {"year": 2000}, True)
        with self.assertRaisesRegex(ValueError, "year"):
            resolve(Path(calendar.__file__).parent, "calendar.isleap", types={})

    def test_tuple_result(self):
        self.check_response(
            colorsys,
            "rgb_to_hsv",
            dict.fromkeys("rgb", "float"),
            {"r": 1, "g": 0, "b": 0},
            [0.0, 1.0, 1.0],
        )

    @unittest.skipUnless(
        getattr(math, "__file__", None), "No file-backed math extension"
    )
    def test_positional_only(self):
        self.check_response(math, "sqrt", {"x": "float"}, {"x": 81}, 9.0)


class TrustedSelection(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(sys, "path", [str(self.root), *sys.path]))
        self.selected = self.root / "exampleroot"
        self.selected.mkdir()
        self.marker = self.root / "imported"
        self.trap = f"from pathlib import Path\nPath({str(self.marker)!r}).touch()\n"
        (self.selected / "__init__.py").write_text(self.trap, encoding="utf-8")
        self.addCleanup(self.cleanup_modules)

    def cleanup_modules(self):
        for key in tuple(sys.modules):
            if key == "exampleroot" or key.startswith("exampleroot."):
                del sys.modules[key]

    def source(self, text):
        (self.selected / "calc.py").write_text(text, encoding="utf-8")

    def test_nested_package_and_explicit_call(self):
        self.source("""
from pathlib import Path

def quote(weight, /, *, international: bool = False) -> float:
    Path(__file__).with_name("called").touch()
    return weight * (4.50 if international else 1.25)
""")
        original_path = sys.path.copy()
        fn = resolve(self.root, "exampleroot.calc.quote", types={"weight": "float"})
        self.assertEqual(sys.path, original_path)
        self.assertTrue(self.marker.exists())
        self.assertFalse((self.selected / "called").exists())
        self.assertEqual(
            inspect.signature(fn).parameters["international"].default, False
        )
        self.assertEqual(_worker.fixture_http(fn, '{"weight":"heavy"}')[0], 400)
        self.assertFalse((self.selected / "called").exists())
        self.assertEqual(fn(10, international=True), 45)
        self.assertTrue((self.selected / "called").exists())

    def test_no_import_before_valid_selection_and_matching_root(self):
        self.source("def quote(n): return n\n")
        for target, options in (
            ("exampleroot", {}),
            ("exampleroot.missing.quote", {}),
            ("exampleroot.calc._private", {}),
            ("exampleroot..quote", {}),
            ("exampleroot.calc.quote", {"origin": "exampleroot.missing.quote"}),
            ("exampleroot.calc.quote", {"types": {"n": "eval()"}}),
            ("exampleroot.calc.quote", {"types": {"_actor": "str"}}),
        ):
            with self.subTest(target=target), self.assertRaises(ValueError):
                resolve(self.root, target, **({"types": {}} | options))
        shadow = self.root / "shadow"
        shadow.mkdir()
        (shadow / "exampleroot.py").write_text(self.trap, encoding="utf-8")
        sys.path.insert(0, str(shadow))
        with self.assertRaises(ValueError):
            resolve(self.root, "exampleroot.calc.quote", types={"n": "int"})
        self.assertFalse(self.marker.exists())

    def test_reexports_must_match_defining_module_and_selected_callable(self):
        self.source("def quote(n: int): return n\ndef other(n: int): return n\n")
        (self.selected / "__init__.py").write_text("from .calc import quote as price\n")
        for origin in (None, "exampleroot.calc.other"):
            with self.assertRaises(ValueError):
                resolve(self.root, "exampleroot.price", origin=origin, types={})
        fn = resolve(
            self.root, "exampleroot.price", origin="exampleroot.calc.quote", types={}
        )
        self.assertEqual(fn.__name__, "price")
        self.assertEqual(fn(3), 3)

    def test_competing_package_finder_cannot_execute_a_different_file(self):
        self.source("def quote(n: int): return n\n")
        shadow = self.root / "shadow.py"
        shadow.write_text(self.trap, encoding="utf-8")

        class Finder:
            def find_spec(self, name, path, target=None):
                if name == "exampleroot":
                    return importlib.util.spec_from_file_location(name, shadow)
                return None

        with (
            patch.object(sys, "meta_path", [Finder(), *sys.meta_path]),
            self.assertRaises(ValueError),
        ):
            resolve(self.root, "exampleroot.calc.quote", types={})
        self.assertFalse(self.marker.exists())

    def test_links_inside_the_root_are_not_regular_modules(self):
        ordinary = self.selected / "ordinary.py"
        ordinary.write_text("def quote(n: int): return n\n")
        folder = self.selected / "package"
        folder.mkdir()
        (folder / "__init__.py").write_text("def quote(n: int): return n\n")
        try:
            (self.selected / "calc.py").symlink_to(ordinary)
            (self.selected / "redirect").symlink_to(folder, target_is_directory=True)
        except OSError:
            self.skipTest("Symlink creation is not available")
        for module in ("calc", "redirect"):
            with self.subTest(module=module), self.assertRaises(ValueError):
                resolve(self.root, f"exampleroot.{module}.quote", types={})
        self.assertFalse(self.marker.exists())

    @unittest.skipUnless(os.name == "nt", "Windows verbatim paths and junctions")
    def test_verbatim_root_allows_an_ordinary_child_but_rejects_a_junction(self):
        self.source("def quote(n: int): return n\n")
        folder = self.selected / "ordinary"
        folder.mkdir()
        (folder / "__init__.py").write_text("def quote(n: int): return n\n")
        subprocess.run(
            [os.environ["COMSPEC"], "/d", "/c", "mklink", "/J", "redirect", "ordinary"],
            cwd=self.selected,
            capture_output=True,
            check=True,
            timeout=10,
        )
        root = Path("\\\\?\\" + str(self.root))
        with self.assertRaises(ValueError):
            resolve(root, "exampleroot.redirect.quote", types={})
        self.assertFalse(self.marker.exists())
        self.assertEqual(resolve(root, "exampleroot.calc.quote", types={})(3), 3)

    def test_registered_origin_is_not_available_through_an_alias(self):
        self.source('import hug\n@hug.get("/quotes")\ndef quote(n: int): return n\n')
        (self.selected / "__init__.py").write_text("from .calc import quote as price\n")
        with self.assertRaisesRegex(ValueError, "registered"):
            resolve(
                self.root,
                "exampleroot.price",
                origin="exampleroot.calc.quote",
                types={},
            )

    def test_new_registration_of_existing_function_is_not_bypassed(self):
        self.source("def quote(n: int): return n\n")
        (self.selected / "__init__.py").write_text(
            'import hug\nfrom .calc import quote\nhug.get("/quote")(quote)\n'
        )
        with self.assertRaisesRegex(ValueError, "registered"):
            resolve(
                self.root,
                "exampleroot.quote",
                origin="exampleroot.calc.quote",
                types={},
            )

        with self.assertRaisesRegex(ValueError, "registered"):
            resolve(self.root, "exampleroot.calc.quote", types={})

    def test_loaded_sibling_cannot_register_the_function_unnoticed(self):
        self.source("def quote(n: int): return n\n")
        (self.selected / "__init__.py").write_text("from . import routes\n")
        (self.selected / "routes.py").write_text(
            'import hug\nfrom .calc import quote\nhug.get("/quote")(quote)\n'
        )
        with self.assertRaisesRegex(ValueError, "registered"):
            resolve(self.root, "exampleroot.calc.quote", types={})

    def test_synthetic_signature_cannot_hide_a_provider_parameter(self):
        self.source("""
import inspect
def quote(n: int, _actor=None): return n
sig = inspect.signature(quote)
quote.__signature__ = sig.replace(parameters=[sig.parameters["n"]])
""")
        with self.assertRaisesRegex(ValueError, "signature"):
            resolve(self.root, "exampleroot.calc.quote", types={})

    def test_project_worker_reads_current_source_despite_a_matching_bytecode_timestamp(
        self,
    ):
        script = self.root / "receipt.py"
        text = """
from pathlib import Path
Path("old").touch()
raise RuntimeError("private detail")
def quote(n: int): return n
"""
        script.write_text(text)
        stamp = script.stat().st_mtime_ns
        py_compile.compile(
            str(script),
            doraise=True,
            invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
        )
        script.write_text(text.replace("old", "new"))
        os.utime(script, ns=(stamp, stamp))
        result = subprocess.run(
            [
                HUG,
                "web",
                "--html",
                "receipt.quote",
                "--library-root",
                str(self.root),
                "--trust-library",
                "--no-open",
            ],
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            cwd=self.root,
            timeout=10,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertNotIn("private detail", result.stderr + result.stdout)
        self.assertFalse((self.root / "old").exists())
        self.assertTrue((self.root / "new").exists(), result.stderr)

    def test_explicit_types_do_not_override_private_fields_or_live_contract(self):
        self.source("""
def quote(n: int): return n
def protected(n: int, _actor=None): pass
def secret(password: str): pass
def flexible(**kw): pass
def wrong(n=0): return n
""")
        for name, types in (
            ("quote", {"n": "float"}),
            ("quote", {"x": "int"}),
            ("protected", {}),
            ("secret", {}),
            ("flexible", {}),
            ("wrong", {"n": "bool"}),
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                resolve(self.root, f"exampleroot.calc.{name}", types=types)

    def test_no_dynamic_member_lookup_or_exception_details(self):
        self.source("""
from pathlib import Path
def __getattr__(name):
    Path(__file__).with_name("called").touch()
    raise ValueError("private detail")
""")
        with self.assertRaises(ValueError):
            resolve(self.root, "exampleroot.calc.missing", types={})
        self.assertFalse((self.selected / "called").exists())

    def test_import_exception_is_private(self):
        self.source('raise RuntimeError("private detail")')
        with self.assertRaises(ValueError) as error:
            resolve(self.root, "exampleroot.calc.quote", types={})
        self.assertNotIn("private detail", str(error.exception))
