"""Compare source and live public inputs once, before temporary adapter use."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, server

REPLACEMENT = """import os
from pathlib import Path
assert "HUG_INTERNAL_SIGNATURE" not in os.environ
Path("imported").touch()

def units(function):
    def converted(weight: str, _private_marker="hidden-value"):
        Path("called").touch()
        return "input=" + weight
    return converted

@units
def shipping(weight: float):
    raise AssertionError
"""


class SignatureDrift(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root / "rates.py"
        self.file.write_text(REPLACEMENT)

    def invoke(self, *args, status=0):
        run = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, HUG_INTERNAL_SIGNATURE="invalid"
            ),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(run.returncode, status, run)
        return run

    def changed(self, warning):
        self.assertEqual(warning.count("Runtime signature differs"), 1)
        self.assertIn("input 1", warning)
        self.assertIn("float -> str", warning)
        self.assertIn("functools.wraps", warning)
        for private in ("_private_marker", "hidden-value", "weight"):
            self.assertNotIn(private, warning)

    def test_source_never_imports_and_help_never_calls_either_function(self):
        source = self.invoke("inspect", "shipping", "--json")
        self.assertIn('"control":"number"', source.stdout)
        self.assertFalse((self.root / "imported").exists())
        self.changed(self.invoke("run", "shipping", "--help").stderr)
        self.assertTrue((self.root / "imported").exists())
        self.assertFalse((self.root / "called").exists())
        result = self.invoke("run", "shipping", "abc")
        self.changed(result.stderr)
        self.assertEqual(result.stdout, "input=abc\n")

    def test_server_warns_before_first_request(self):
        for api in (False, True):
            with self.subTest(api=api):
                errors = self.root / "errors"
                with server(self.root, "shipping", api=api, stderr_path=errors):
                    self.changed(errors.read_text())
                    self.assertFalse((self.root / "called").exists())

    def test_obscured_signature_explains_forwarding_without_private_names(self):
        self.file.write_text("""def units(function):
    def _internal(*_private_args, **_private_kwargs):
        raise AssertionError
    return _internal

@units
def shipping(weight: float):
    raise AssertionError
""")
        warning = self.invoke("run", "shipping", "--help", status=2).stderr
        self.assertIn("functools.wraps", warning)
        self.assertIn("typed wrapper", warning)
        self.assertNotIn("_private", warning)
        self.assertNotIn("_internal", warning)

    def test_changed_public_shape_omits_names_choices_and_defaults(self):
        self.file.write_text("""from typing import Literal
def replace(fn):
    def converted(*, replacement_marker: str = "hidden-value", extra: int = 0):
        raise AssertionError
    return converted

@replace
def shipping(original_marker: Literal["private-option"]):
    raise AssertionError
""")
        warning = self.invoke("run", "shipping", "--help").stderr
        for fact in (
            "1 -> 2",
            "name",
            "keyword_only",
            "required -> optional",
            "choices -> str",
        ):
            self.assertIn(fact, warning)
        for private in ("marker", "hidden-value", "private-option"):
            self.assertNotIn(private, warning)

    def test_wraps_matches_known_and_unresolved_inputs_and_script_requirements(self):
        self.file.write_text("""# /// script
# dependencies = []
# ///
from functools import wraps
from typing import Literal

def keep(fn):
    @wraps(fn)
    def call(*args, **kwargs):
        raise AssertionError
    return call

Alias = float

@keep
def shipping(weight: Alias, /, express: bool, *, speed: Literal["first","second"] | None = None):
    raise AssertionError
""")
        warning = self.invoke("run", "shipping", "--help").stderr
        self.assertIn("Script requirements verified", warning)
        self.assertNotIn("Runtime signature differs", warning)
