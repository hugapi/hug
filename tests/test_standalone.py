"""Run the trusted installer without Hug on its import path."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


@unittest.skipUnless(sys.platform == "linux", "Linux offline installer")
class Standalone(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="gift ")))
        self.app = self.root / "gift.py"
        self.app.write_text(
            'from pathlib import Path\nPath("imported").touch()\ndef greet(): return 42\n'
        )
        self.bundle = self.root / "greet.hug"
        self.helper = self.root / "greet.hug-installer"
        self.wheel = self.root / "hug-1-py3-none-any.whl"
        with zipfile.ZipFile(self.wheel, "w") as archive:
            archive.writestr(
                "never.pth", 'import pathlib; pathlib.Path("imported").touch()'
            )
        others = [
            self.root / f"{n}-1-py3-none-any.whl"
            for n in ("hug_cli", "hug_storage", "hug_tui", "hug_dev")
        ]
        for path in others:
            path.write_bytes(self.wheel.read_bytes())
        self.wheels = [self.wheel, *others]
        self.hug = [part for path in self.wheels for part in ("--wheel", path)]

    def command(self, *args, error=None, helper=False):
        command = (
            [sys.executable, "-ISB", self.helper]
            if helper
            else [sys.executable, "-IB", "-m", "hug._bundle"]
        )
        result = subprocess.run(
            [*command, *args],
            check=False,
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 2 if error else 0, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if error:
            self.assertIn(error, result.stderr)
        return result.stdout

    def test_inventory_and_consent(self):
        files = {
            "gift.pyi": "def greet() -> int: ...",
            "gift.hug.toml": "",
            "gift.greet.examples.json": "{}",
            "requirements.txt": "-r private.txt",
        }
        for name, content in files.items():
            (self.root / name).write_text(content)
        self.command(
            "build",
            "greet",
            "--standalone",
            *self.hug,
            "--include",
            "requirements.txt",
            "--capability",
            "write a marker",
        )
        before = set(self.root.iterdir())
        args = ("install", self.bundle)
        inspected = self.command(*args, "--inspect", helper=True)
        self.assertEqual(inspected, self.command(*args, "--inspect"))
        info = json.loads(inspected)
        self.assertIn("--interfaces [--plan]", info["launch"])
        self.assertIn("--example NAME", info["launch"])
        self.assertEqual(
            info["wheels_sha256"],
            {
                path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in self.wheels
            },
        )
        self.assertEqual(info["source"]["target"], "gift.py:greet")
        self.assertEqual(
            info["source"]["files"], files | {"gift.py": self.app.read_text()}
        )
        self.assertEqual(info["source"]["capabilities"], ["write a marker"])
        self.command(*args, helper=True, error="--accept-wheels")
        self.command(
            *args, "--inspect", "--accept-wheels", helper=True, error="Inspect before"
        )
        self.assertEqual(before, set(self.root.iterdir()))
        self.assertFalse((self.root / "imported").exists())

    def test_helper_is_independent_of_application(self):
        self.command("build", "greet", "--standalone", *self.hug)
        self.app.write_text("def second(): pass")
        self.command("build", "second", "--standalone", *self.hug)
        self.assertEqual(
            self.helper.read_bytes(), (self.root / "second.hug-installer").read_bytes()
        )
        self.command("build", "second", "--output", "source.hug")
        self.command("install", "source.hug", helper=True, error="ordinary source")
        self.command(
            "install", "source.hug", "--accept-wheels", error="Only standalone"
        )

    def test_bad_inputs_and_existing_helper(self):
        self.command("build", "greet", "--wheel", self.wheel, error="--standalone")
        self.command("build", "greet", "--standalone", error="--wheel")
        self.command(
            "build",
            "greet",
            "--standalone",
            "--wheel",
            self.wheel,
            error="Missing hug-cli, hug-dev",
        )
        args = ("build", "greet", "--standalone", *self.hug)
        self.command(*args, "--wheel", self.wheel, error="only one")
        self.helper.write_text("original")
        self.command(*args, error="already exists")
        self.assertEqual(self.helper.read_text(), "original")
        self.assertFalse(self.bundle.exists())

    def test_archive_rejects_unexpected_paths_and_corruption(self):
        for name in ("../hug-1-py3-none-any.whl", "__main__.py", "launch"):
            with zipfile.ZipFile(self.bundle, "w") as archive:
                archive.writestr("hug-source-1.json", "{}")
                archive.writestr(name, "")
            self.command("install", self.bundle, "--inspect", error="wheel filename")
        self.bundle.write_bytes(b"PK\x03\x04broken")
        self.command("install", self.bundle, "--inspect", error="zip file")

    def test_failed_wheel_rolls_back(self):
        self.command("build", "greet", "--standalone", *self.hug)
        self.command(
            "install",
            self.bundle,
            "--accept-wheels",
            helper=True,
            error="Offline install failed",
        )
        self.assertFalse((self.root / "greet").exists())
        partial = self.root / "greet" / ".runtime"
        partial.mkdir(parents=True)
        marker = partial / "pyvenv.cfg"
        marker.write_text("interrupted")
        self.command(
            "install",
            self.bundle,
            "--accept-wheels",
            helper=True,
            error="already exists. Use --to",
        )
        self.assertEqual(marker.read_text(), "interrupted")

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_WHEEL"), "provide a local Linux wheel"
    )
    def test_real_offline_install(self):
        self.command(
            "build",
            "greet",
            "--standalone",
            *(p for w in os.environ["HUG_TEST_WHEEL"].split() for p in ("--wheel", w)),
        )
        self.command("install", self.bundle, "--accept-wheels", helper=True)
        installed = self.root / "greet"
        usage = json.loads(
            self.command("install", self.bundle, "--inspect", helper=True)
        )["launch"]
        denied = subprocess.run(
            [installed / "launch", "unknown"],
            capture_output=True,
            check=False,
            text=True,
            timeout=5,
        )
        self.assertEqual(denied.returncode, 2)
        self.assertEqual(denied.stderr.strip(), "Use " + usage)
        self.assertFalse((installed / "imported").exists())
        output = subprocess.check_output(
            [installed / "launch", "run"],
            cwd=self.root,
            env={"PATH": os.defpath},
            text=True,
            timeout=15,
        )
        self.assertEqual(output.strip(), "42")
        self.assertTrue((installed / "imported").exists())
