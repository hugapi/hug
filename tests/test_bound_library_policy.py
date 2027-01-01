"""Explicit imports and catalog selections have different evidence about aliases."""

import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._library import resolve

import hug
from test_library_bind import desktop
from test_runtime import HUG


class LibraryOrigin(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(sys, "path", [str(self.root), *sys.path]))
        package = self.root / "parcel_policy"
        package.mkdir()
        (package / "__init__.py").write_text(
            'from .rates import price as quote\n__all__ = ["quote"]\n'
        )
        (package / "rates.py").write_text(
            """
calls = []
__all__ = ["price", "next_price"]
def price(n):
    calls.append(n)
    return n * 2
def next_price(n):
    calls.append(n)
    return n * 3
"""
        )
        (package / "_internal.py").write_text("def price(n): return n\n")
        for suffix in ("", ".rates", "._internal"):
            self.addCleanup(sys.modules.pop, "parcel_policy" + suffix, None)
        self.package = importlib.import_module("parcel_policy")

    def select(self):
        return resolve(
            self.root,
            "parcel_policy.quote",
            origin="parcel_policy.rates.price",
            types={"n": "int"},
        )

    def test_catalog_requires_the_selected_public_alias_and_the_public_origin(self):
        rates = self.package.rates
        self.assertEqual(desktop(self.select()).submit({"n": "4"})["value"], 8)
        with (
            patch.object(self.package, "quote", rates.next_price),
            self.assertRaises(ValueError),
        ):
            self.select()
        for module in (rates, self.package):
            with patch.object(module, "__all__", []), self.assertRaises(ValueError):
                self.select()
        self.assertEqual(rates.calls, [4])

    def test_new_form_cannot_bind_a_displaced_or_hidden_definition(self):
        rates = self.package.rates
        imported = self.package.quote
        with (
            patch.object(rates, "price", rates.next_price),
            self.assertRaises(ValueError),
        ):
            hug.library.bind(imported, n=int)
        with patch.object(rates, "__all__", []), self.assertRaises(ValueError):
            hug.library.bind(imported, n=int)
        private = importlib.import_module("parcel_policy._internal")
        with patch.object(self.package, "quote", private.price):
            with self.assertRaises(ValueError):
                hug.library.bind(self.package.quote, n=int)
            with self.assertRaises(ValueError):
                self.select()
        self.assertEqual(rates.calls, [])

    def test_imported_object_is_explicit_and_never_redispatched_by_alias(self):
        rates = self.package.rates
        plan = desktop(hug.library.bind(self.package.quote, n=int))
        with patch.object(self.package, "quote", rates.next_price):
            self.assertEqual(plan.submit({"n": "6"})["value"], 12)
        self.assertEqual(rates.calls, [6])

    def test_runtime_check_explains_renamed_parameter_without_showing_application_data(
        self,
    ):
        (self.root / "app.py").write_text("""import hug
from parcel_policy import quote
action = hug.library.bind(quote, private_canary=int)
@hug.page("/")
def home(): return hug.form(action)
""")
        result = subprocess.run(
            [HUG, "check", "app.py", "--runtime", "--json"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(result.returncode, 1, result)
        self.assertNotIn("private_canary", result.stdout + result.stderr)
        (issue,) = json.loads(result.stdout)["diagnostics"]
        self.assertEqual(issue["code"], "HUG-LIBRARY-001")
        self.assertEqual(issue["line"], 3)
        self.assertIn("hug.library.bind", issue["correction"])
