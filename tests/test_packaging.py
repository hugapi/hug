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

    def test_dependency_notices_are_available_offline(self):
        distribution = importlib.metadata.distribution("hug-dev")
        licenses = distribution.metadata.get_all("License-File", [])
        self.assertCountEqual(licenses, ["LICENSE", "THIRD_PARTY_NOTICES.txt"])
        files = [
            p
            for p in distribution.files or ()
            if p.as_posix().endswith(".dist-info/licenses/THIRD_PARTY_NOTICES.txt")
        ]
        self.assertEqual(len(files), 1)
        text = files[0].read_text(encoding="utf-8")
        self.assertIn("Hug native dependency notices", text)
        self.assertIn("ruff_python_parser ", text)
        self.assertIn("pyo3 ", text)

    def test_native_and_python_version_agree(self):
        from hug import _worker

        version = _native.version()
        self.assertEqual(version, _worker._VERSION)
        self.assertEqual(_native.PROTOCOL, _worker._PROTOCOL)
        for name in ("hug", "hug-cli", "hug-storage", "hug-tui", "hug-dev"):
            self.assertEqual(
                importlib.metadata.version(name), version.replace("-alpha.", "a")
            )
        self.assertEqual(self.native("--version").strip(), f"hug {version}")
        self.assertEqual(
            self.native("--protocol").strip(), f"{version}+protocol.{_native.PROTOCOL}"
        )

    def test_build_identity(self):
        from hug._build_id import identity

        actual = subprocess.check_output(
            [self.hug, "--build-id"],
            text=True,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
        ).strip()
        with self.assertRaises(subprocess.CalledProcessError):
            subprocess.run(
                [self.hug, "--build-id", "extra"], check=True, capture_output=True
            )
        self.assertRegex(actual, r"^hug \S+ sha256 [a-f0-9]{64}$")
        self.assertEqual(actual, identity(self.hug))
        with tempfile.TemporaryDirectory() as folder:
            other = Path(folder) / "launcher"
            other.write_bytes(b"different build")
            self.assertNotEqual(actual, identity(other))

    def test_incompatible_worker_stops_before_import(self):
        version = _native.version()
        tag = f"{version}+protocol.{_native.PROTOCOL}"
        # A relative venv path can contain ".." that the child normalizes.
        # Resolving symlinks here would bypass the venv.
        python = os.path.normpath(sys.executable)
        # Simulate a partial upgrade only inside a fresh interpreter. The
        # installed files stay untouched, including in a shared environment.
        for case, cli, reason in (
            ("legacy-cli", version, "protocol missing"),
            ("old-cli", version + "+protocol.0", "protocol 0"),
            ("old-worker", tag, f"adapter {version} protocol 0"),
            ("old-extension", tag, f"extension {version} protocol 0"),
            ("legacy-extension", tag, f"extension {version} protocol missing"),
            ("wrong-version", tag, "extension 2.0"),
            ("missing", tag, "extension unavailable"),
        ):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as project:
                script = Path(project, "app.py")
                script.write_text(
                    'from pathlib import Path\nPath("imported").touch()\n'
                    "def quote(): return 1\n",
                    encoding="utf-8",
                )
                result = subprocess.run(
                    [
                        python,
                        "-I",
                        "-B",
                        "-c",
                        """
import sys
case = sys.argv.pop(1)
if case == "missing":
    sys.modules["hug._native"] = None
from hug import _worker
if case == "old-worker":
    _worker._PROTOCOL = "0"
elif case == "old-extension":
    _worker._native.PROTOCOL = "0"
elif case == "legacy-extension":
    del _worker._native.PROTOCOL
elif case == "wrong-version":
    _worker._native.version = lambda: "2.0"
sys.exit(_worker.main())
""",
                        case,
                        cli,
                        "run",
                        script,
                        "quote",
                    ],
                    cwd=project,
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                self.assertFalse(Path(project, "imported").exists())
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertFalse(result.stdout)
                for expected in (
                    version,
                    reason,
                    python,
                    "pip install",
                    "HUG_PYTHON",
                ):
                    self.assertIn(expected, result.stderr)
                self.assertNotIn("Traceback", result.stderr)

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
