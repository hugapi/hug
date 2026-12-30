"""Offline selection uses the installed UI reader and a frozen file snapshot."""

import contextlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug import _mobile


class Phone(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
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
