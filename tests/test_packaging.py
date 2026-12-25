"""Smoke tests against an installed Hug wheel. Run outside the source tree."""

import importlib.metadata
import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path

from hug import _native


class InstalledPackageTests(unittest.TestCase):
    def setUp(self):
        scripts = Path(sysconfig.get_path("scripts"))
        self.hug = scripts / ("hug.exe" if os.name == "nt" else "hug")

    def test_native_and_python_version_agree(self):
        version = _native.version()
        self.assertEqual(
            importlib.metadata.version("hug"), version.replace("-alpha.", "a")
        )
        self.assertEqual(self.native("--version").strip(), f"hug {version}")

    def test_help_needs_no_interpreter(self):
        self.assertIn("usage", self.native("--help").lower())

    def test_worker_uses_project_interpreter_without_path(self):
        with tempfile.TemporaryDirectory(prefix="hug project ") as project:
            Path(project, "app.py").write_text(
                "import sqlite3, sys\n"
                "def environment():\n"
                "    return sys.prefix + ' ' + sqlite3.sqlite_version\n",
                encoding="utf-8",
            )
            import sqlite3

            env = dict(os.environ, PATH=project)
            if sys.prefix != sys.base_prefix:
                env.pop("HUG_PYTHON", None)
                env["VIRTUAL_ENV"] = sys.prefix
            else:
                env["HUG_PYTHON"] = sys.executable
            result = subprocess.check_output(
                [self.hug, "run", "app.py:environment"],
                cwd=project,
                env=env,
                text=True,
                timeout=10,
            )
            self.assertEqual(result.strip(), f"{sys.prefix} {sqlite3.sqlite_version}")

    def test_native_payload_and_typing(self):
        with self.hug.open("rb") as binary:
            self.assertIn(
                binary.read(4)[:2],
                # ELF, Windows PE, little-endian Mach-O and universal Mach-O.
                (b"\x7fE", b"MZ", b"\xcf\xfa", b"\xca\xfe"),
            )
        package = Path(_native.__file__).parent
        self.assertTrue((package / "py.typed").is_file())
        self.assertTrue((package / "_native.pyi").is_file())
        self.assertFalse((package / "interface.py").exists(), "Hug 2 leaked into wheel")

    def native(self, option):
        with tempfile.TemporaryDirectory(prefix="hug native ") as empty:
            # No Python on PATH and no usable Python home, even via absolute paths.
            env = dict(os.environ, PATH=empty, PYTHONHOME=empty, VIRTUAL_ENV=empty)
            return subprocess.check_output(
                [self.hug, option], cwd=empty, env=env, text=True, timeout=10
            )


if __name__ == "__main__":
    unittest.main()
