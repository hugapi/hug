"""Offline script verification exercises both base and scripts installations."""

import importlib.util
import platform
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._requirements import verify


class BaseInstallTests(unittest.TestCase):
    def test_no_requirements_need_no_imports(self):
        with patch("builtins.__import__", side_effect=AssertionError):
            verify(None, [])

    def test_missing_optional_dependency(self):
        with (
            patch.dict(sys.modules, {"packaging.requirements": None}),
            self.assertRaises(ValueError) as caught,
        ):
            verify(None, ["pillow"])
        self.assertIn("hug[scripts]", str(caught.exception))
        self.assertIn(sys.executable, str(caught.exception))


@unittest.skipUnless(importlib.util.find_spec("packaging"), "requires hug[scripts]")
class ScriptTests(unittest.TestCase):
    def failure(self, python, dependencies):
        with self.assertRaises(ValueError) as caught:
            verify(python, dependencies)
        self.assertIn(sys.executable, str(caught.exception))
        return str(caught.exception)

    def test_python(self):
        current = platform.python_version()
        verify(f"=={current}", [])
        reason = self.failure(">=100", [])
        for expected in (current, ">=100", "HUG_PYTHON"):
            self.assertIn(expected, reason)
        self.assertIn("requires-python", self.failure("future", []))

    def test_missing_pillow_and_conditional_dependencies(self):
        from importlib import metadata

        with patch.object(
            metadata, "version", side_effect=metadata.PackageNotFoundError
        ) as lookup:
            verify(None, ['pillow; python_version >= "100"'])
            lookup.assert_not_called()
            reason = self.failure(None, ['pillow>=10; python_version >= "3"'])
            lookup.assert_called_once_with("pillow")
        for expected in ("pillow>=10", "not installed", "HUG_PYTHON"):
            self.assertIn(expected, reason)

    def test_installed_distribution_is_checked_without_import_or_network(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            dist = root / "hug_probe-2.4.dist-info"
            dist.mkdir()
            (dist / "METADATA").write_text("Name: hug-probe\nVersion: 2.4\n")
            (root / "hug_probe.py").write_text("raise AssertionError('imported')")
            with (
                patch.object(sys, "path", [path, *sys.path]),
                patch("socket.socket.connect", side_effect=AssertionError),
                patch("subprocess.Popen", side_effect=AssertionError),
            ):
                verify(">=3.11", ["Hug_Probe~=2.3", "hug-probe!=2.5"])
                reason = self.failure(None, ["hug-probe>=3"])
            self.assertIn("hug-probe>=3", reason)
            self.assertIn("found 2.4", reason)

    def test_invalid_or_unverifiable_requirements(self):
        for dependency in ("bad=>1", "pillow; broken_marker"):
            with self.subTest(dependency=dependency):
                self.assertIn("dependencies[0]", self.failure(None, [dependency]))
        for dependency in ("photo[extra]", "photo @ https://secret@example.org/pkg"):
            with self.subTest(dependency=dependency):
                reason = self.failure(None, [dependency])
                self.assertIn("Cannot verify photo", reason)
                self.assertNotIn("secret", reason)


if __name__ == "__main__":
    unittest.main()
