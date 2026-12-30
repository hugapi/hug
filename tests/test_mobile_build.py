"""Offline selection uses the installed UI reader and a frozen file snapshot."""

import contextlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _mobile


@unittest.skipUnless(sys.platform == "linux", "Linux Android build host")
class Phone(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(contextlib.chdir(self.root))
        self.file = Path("app.py")
        self.file.write_text("def shipping(weight: float):\n    return weight * 1.25\n")

    def cli(self, target, *flags):
        env = os.environ.copy()
        env.pop("HUG_MOBILE_SDK", None)
        result = subprocess.run(
            [
                Path(sys.executable).with_name("hug"),
                "build",
                target,
                "--platform",
                *flags,
            ],
            env=env,
            check=False,
            text=True,
            capture_output=True,
            timeout=15,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr

    def test_snapshot_and_selection(self):
        source = b"""from pathlib import Path
Path(%r).touch()
def scale(x: int): return x * 7
def greet(name: str, excited: bool = False): return name
def _secret(): raise AssertionError
""" % str(self.root / "imported").encode()
        self.file.write_bytes(source)
        for target in ("app.py", ".", str(self.root)):
            self.assertEqual(
                _mobile.select(target), ("app", source, ["scale", "greet"])
            )
        for target in ("app.py:scale", "scale"):
            self.assertEqual(_mobile.select(target)[2], ["scale"])
        self.assertFalse(Path("imported").exists())
        self.assertIn("not selected", self.cli("app.py:_secret", "android"))
        Path("other.py").touch()
        self.assertIn("one entry", self.cli(".", "android"))

    def test_no_authority_from_naming_or_siblings(self):
        self.file.write_text(
            "__all__ = ['quote']\ndef quote(x: int): return x\ndef omit(): pass\n"
        )
        self.assertIn("not selected", self.cli("app.py:omit", "android"))
        self.file.write_text("import hug\n@hug.get('/admin')\ndef admin(): pass\n")
        self.assertNotIn("HUG_MOBILE_SDK", self.cli("app.py:admin", "android"))
        self.file.write_text("import thirdparty\ndef quote(x: int): return x\n")
        self.assertIn("self-contained", self.cli("app.py", "android"))
        Path("linked.py").symlink_to("app.py")
        self.assertNotIn("HUG_MOBILE_SDK", self.cli("linked.py", "android"))

    def test_setup_and_advanced_options(self):
        self.assertIn("HUG_MOBILE_SDK", self.cli("app.py", "android"))
        self.assertIn("Xcode", self.cli("app.py", "ios"))
        self.assertIn("surface.json", self.cli("app.py", "android", "--unsigned"))
        self.assertIn(
            "separate", self.cli("app.py", "android", "--include", "other.py")
        )
        Path("surface.json").write_text("{}")
        self.assertNotIn("HUG_MOBILE_SDK", self.cli(".", "android"))

    def test_actionable_alternatives(self):
        for platform, command in (("web", "web"), ("linux", "ui")):
            self.assertIn(f"hug {command} app.py", self.cli("app.py", platform))
        for args, suggestion in (
            (["app.py", "10"], "app.py shipping"),
            ([".", "shipping", "10"], "app shipping"),
        ):
            result = subprocess.run(
                [Path(sys.executable).with_name("hug"), "run", *args],
                check=False,
                text=True,
                capture_output=True,
                timeout=15,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(suggestion, result.stderr)

    def test_hidden_directory_and_companion(self):
        Path(".hugignore").write_text("app.py\n")
        self.assertIn("one entry", self.cli(".", "android"))
        Path("app.pyi").touch()
        self.assertIn("stubs", self.cli("app.py", "android"))

    def test_incomplete_and_mismatched_sdk_never_runs(self):
        from hug import _app_session, _bundle

        sdk = self.root / "sdk"
        mobile = sdk / "flutter/mobile"
        mobile.mkdir(parents=True)
        (mobile / "build_offline.py").write_text(
            "raise AssertionError('unexpected build')"
        )
        with (
            patch.dict(os.environ, HUG_MOBILE_SDK=str(sdk)),
            patch.object(
                sys, "argv", ["hug", "build", "app.py", "--platform", "android"]
            ),
        ):
            import io

            for expected in ("hug docs --manual", "differ from the wheel"):
                with (
                    contextlib.redirect_stderr(io.StringIO()) as errors,
                    self.assertRaises(SystemExit),
                ):
                    _bundle.main()
                self.assertIn(expected, errors.getvalue())
                (sdk / "flutter/runtime.py").write_bytes(
                    Path(_app_session.__file__).read_bytes()
                )

    def test_zip_launch_matches_reviewed_source_encoding(self):
        from runpy import run_path
        from zipfile import ZipFile

        builder = (
            Path(__file__).resolve().parents[1] / "flutter/mobile/build_offline.py"
        )
        package = run_path(str(builder))["package"]
        # Source archives can normalize file timestamps to the Unix epoch.
        module = self.root / "lib/python3.15/epoch.py"
        module.parent.mkdir(parents=True)
        module.write_bytes(b"value = 1")
        os.utime(module, (0, 0))
        for header in (b"\xef\xbb\xbf", b"# coding: latin-1\n# caf\xe9\n"):
            with self.subTest(header=header):
                source = header + b"def times(value: int): return value * 7\n"
                self.file.write_bytes(source)
                _, snapshot, names = _mobile.select("app.py")
                self.file.write_text("raise AssertionError('changed file imported')")
                with ZipFile("runtime.zip", "w") as archive:
                    package(archive, self.root, app=(snapshot, names))
                    self.assertEqual(archive.read("epoch.py"), module.read_bytes())
                    self.assertEqual(archive.read("workshop.py"), source)
                script = """
import sys, json, hug._native
sys.path.insert(0, "runtime.zip")
from mobile_entry import request
print(json.loads(request(b'{"action":"submit","id":"times","values":{"value":"6"}}'))["result"])
"""
                result = subprocess.run(
                    [sys.executable, "-I", "-c", script],
                    capture_output=True,
                    check=False,
                    text=True,
                    timeout=15,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), "42")
