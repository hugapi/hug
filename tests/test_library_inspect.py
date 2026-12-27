"""Trusted import, signature evidence and separate typed binding."""

import inspect
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug import _library_inspect
from test_runtime import HUG

TRUST = ("--inspect", "--trust-library", "--json")
BUILTIN = "math" in sys.builtin_module_names


class LibraryInspection(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def child(self, command, expected=0, *, diagnostic=None):
        result = subprocess.run(
            command,
            cwd=self.root,
            check=False,
            env={**os.environ, "HUG_PYTHON": sys.executable},
            capture_output=True,
            text=True,
            timeout=20,
        )
        combined = result.stdout + result.stderr
        self.assertNotIn("private-canary", combined)
        self.assertNotIn("Traceback", combined)
        self.assertEqual(result.returncode, expected, combined)
        if diagnostic:
            self.assertIn(diagnostic, result.stderr)
            self.assertEqual(result.stdout, "")
        return result.stdout

    def library(self, *args, expected=0):
        return self.child([HUG, "library", *args], expected)

    def test_builtin_guidance_and_explicit_origin(self):
        self.assertIn("--builtin", self.library("--help"))
        self.child(
            [HUG, "library", "missing_module_example.estimate", "--json"],
            2,
            diagnostic="hug library --help",
        )
        (self.root / "math.py").write_text(
            "from pathlib import Path\nPath('imported').touch()\n"
            "def sqrt(value: str): return value\n"
        )
        for flags in [
            (),
            ("--inspect",),
            (*TRUST, "--root", "."),
            (*TRUST, "--only"),
            (*TRUST, "--library-review", "old"),
        ]:
            self.child(
                [HUG, "library", "math.sqrt", "--builtin", *flags],
                2,
                diagnostic="--builtin --inspect --trust-library",
            )
        if BUILTIN:
            receipt = json.loads(self.library("math.sqrt", "--builtin", *TRUST))
            self.assertEqual(receipt["kind"], "builtin")
            self.assertEqual(receipt["fields"][0]["name"], "x")
        else:
            self.child(
                [HUG, "library", "math.sqrt", "--builtin", *TRUST],
                2,
                diagnostic="sys.builtin_module_names",
            )
        self.assertFalse((self.root / "imported").exists())

    def test_import_error_never_echoes_exception_or_source(self):
        (self.root / "app.py").write_text(
            "import hug\nraise ImportError('private-canary')\n"
            "@hug.page('/')\ndef home(): return hug.text('Hi')\n"
        )
        self.assertEqual(
            self.child([HUG, "web", "--html", "--no-open", "app.py"], expected=2), ""
        )

    def test_check_the_exact_review_before_import(self):
        module = self.root / "fees.py"
        module.write_text(
            "from pathlib import Path\nPath('seen').touch()\n"
            "def first(password): return password\n"
            "def quote(n): return n * 2\n"
        )
        target = "fees.quote"
        root = ("--root", str(self.root))
        catalog = json.loads(self.library(target, *root, "--json"))
        entry = next(c for c in catalog["callables"] if c["name"] == "quote")
        review = ("--library-review", entry["review"])
        for flags in [
            review,
            (*review, *TRUST),
            (*root, *review),
            (*root, *review, *TRUST, *review),
        ]:
            self.library(target, *flags, expected=2)
        marker = self.root / "seen"
        self.assertFalse(marker.exists())
        receipt = json.loads(self.library(target, *root, *review, *TRUST))
        self.assertEqual(receipt["fields"][0]["name"], "n")
        self.assertTrue(marker.exists())
        marker.unlink()
        module.write_text(module.read_text().replace("* 2", "* 3"))
        self.library(target, *root, *review, *TRUST, expected=2)
        self.assertFalse(marker.exists())

    def test_import_requires_separate_consent_and_never_calls(self):
        pkg = self.root / "rates"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("from .fees import calculate as quote\n")
        (pkg / "fees.py").write_text(
            """
from pathlib import Path
import atexit, os, sys
Path("imported").touch()
print("private-canary")
os.write(1, b'{"status":"private-canary"}')
os.write(2, b'private-canary')
atexit.register(print, 'private-canary', file=sys.stderr)
class Hidden:
    def __repr__(self):
        Path("represented").touch()
        return "private-canary"

def calculate(weight, /, label=Hidden(), *, international: bool = False):
    '''A private-canary docstring.'''
    Path("called").touch()
""",
            encoding="utf-8",
        )
        target = "rates.quote"
        for flags in [("--inspect",), ("--trust-library",), ("--only", *TRUST)]:
            self.library(target, *flags, expected=2)
        self.assertFalse((self.root / "imported").exists())
        result = json.loads(self.library(target, *TRUST))
        self.assertEqual(
            result,
            {
                "version": 1,
                "status": "inspected",
                "kind": "project",
                "target": target,
                "origin": "rates.fees.calculate",
                "fields": [
                    {
                        "name": "weight",
                        "required": True,
                        "binding": "positional_only",
                        "annotation": None,
                    },
                    {
                        "name": "label",
                        "required": False,
                        "binding": "positional_or_keyword",
                        "annotation": None,
                    },
                    {
                        "name": "international",
                        "required": False,
                        "binding": "keyword_only",
                        "annotation": "bool",
                    },
                ],
            },
        )
        self.assertTrue((self.root / "imported").exists())
        for name in ("represented", "called"):
            self.assertFalse((self.root / name).exists())

    def test_unavailable_receipt_omits_import_and_signature_details(self):
        command = [
            sys.executable,
            "-IB",
            "-c",
            """
from pathlib import Path
from hug._library_inspect import run
raise SystemExit(run(Path.cwd(), 'rates.price', {'kind':'project','origin':'rates.price'}))
""",
        ]
        for source in [
            "raise SystemExit('private-canary')",
            "def price(_actor): ...",
            "def price(api_key='private-canary'): ...",
            "def price(*values): ...",
            "import hug\n@hug.cli()\ndef price(x): ...",
            "def price(x): ...\nprice.__wrapped__ = lambda x: x",
        ]:
            with self.subTest(source=source):
                (self.root / "rates.py").write_text(source)
                receipt = self.child(command, expected=2)
                self.assertEqual(
                    json.loads(receipt), {"version": 1, "status": "unavailable"}
                )
        (self.root / "rates.py").write_text(
            "raise RuntimeError('private-canary')\ndef price(x): ..."
        )
        self.assertEqual(self.library("rates.price", *TRUST, expected=2), "")

    def test_opaque_math_signature_uses_only_its_actual_origin(self):
        flags = ("--builtin",) if BUILTIN else ()
        receipt = json.loads(self.library("math.sqrt", *TRUST, *flags))
        self.assertEqual(receipt["kind"], "builtin" if BUILTIN else "stdlib")
        self.assertEqual(
            receipt["fields"],
            [
                {
                    "name": "x",
                    "binding": "positional_only",
                    "annotation": None,
                    "required": True,
                }
            ],
        )
        if not BUILTIN:
            self.library("math.sqrt", *TRUST, "--builtin", expected=2)
        self.library("math.sqrt", "--inspect", "--builtin", expected=2)
        for name in (
            "math.pi",
            "math._private",
            "math.a.b",
            "math.missing",
            "sys.exit",
        ):
            self.library(name, *TRUST, "--builtin", expected=2)
        if BUILTIN:
            receipt = json.loads(self.library("math.pow", *TRUST, "--builtin"))
            self.assertEqual([f["name"] for f in receipt["fields"]], ["x", "y"])

    def test_no_builtin_fallback_or_substitution(self):
        resolve = _library_inspect.resolve_builtin
        for target, origin in [("math.pi", "math.pi"), ("math.sqrt", "math.sin")]:
            with self.assertRaises(ValueError):
                resolve(target, types={"x": "float"}, origin=origin)
        if not BUILTIN:
            with self.assertRaises(ValueError):
                resolve("math.sqrt", types={"x": "float"}, origin="math.sqrt")
            return
        with self.assertRaises(ValueError):
            resolve("math.sqrt", types={}, origin="math.sqrt")
        fn = resolve("math.sqrt", types={"x": "float"}, origin="math.sqrt")
        self.assertIs(
            inspect.signature(fn).parameters["x"].kind,
            inspect.Parameter.POSITIONAL_ONLY,
        )
        self.assertEqual(fn(81), 9)
        with self.assertRaises(ValueError):
            fn(-1)
