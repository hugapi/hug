"""Portable private beta installation, using disposable checksummed fixtures."""

import hashlib
import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BETA = Path(__file__).resolve().parents[1] / "tools/beta"


@unittest.skipUnless(sys.platform == "linux", "Private beta targets Linux")
class PortableBeta(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.home = self.root / "Private home" / "beta"
        self.kit = self.root / "bundle"
        self.wheels = self.kit / "wheelhouse"
        self.wheels.mkdir(parents=True)
        self.install = runpy.run_path(str(BETA / "portable.py"))["install"]
        self.install.__globals__["interpreter"] = lambda: sys.executable
        self.libc = self.enterContext(patch("os.confstr", return_value="glibc 2.39"))
        self.receipt = self.kit / "verified.json"
        self.core = "hug-3.0.0a3-cp311-abi3-linux_x86_64.whl"
        self.source = "hug-3.0.0a3.tar.gz"
        self.report = self.write_kit()
        self.actions = []
        run = subprocess.run

        def simulate(action, **kwargs):
            if action[0] == self.home / "start":
                self.actions.append(action[1])
                return
            # Exercise actual staging and checksum checks. No wheel installation.
            return run(action, capture_output=True, **kwargs)

        self.enterContext(patch.object(subprocess, "run", simulate))

    def write_kit(self):
        def wheel(name):
            data = name.encode()
            (self.wheels / name).write_bytes(data)
            return hashlib.sha256(data).hexdigest()

        hashes = {
            name: wheel(name)
            for name in (
                self.core,
                "hug_flutter-0.1.0a2-py3-none-linux_x86_64.whl",
                "hug_studio-0.1.0a2-py3-none-linux_x86_64.whl",
            )
        }
        tag = "3.0.0-alpha.3+protocol.28"
        report = {
            "platform": "linux-x86_64",
            "protocol_upgrade_and_rollback": "passed",
            "declared_commits": {"core": "a" * 40, "studio": "b" * 40},
            "candidate": {
                "protocol": tag,
                "wheel": {"name": self.core, "sha256": hashes[self.core]},
                "sdist": {"name": self.source, "sha256": wheel(self.source)},
            },
            "previews": {
                "native": "ready",
                "web": "ready",
                "protocol": tag,
                "wheels": hashes,
            },
        }
        self.receipt.write_text(json.dumps(report))
        return report

    def test_fresh_and_repeat_preserve_project_and_run_launcher(self):
        self.install(self.kit, self.home)
        edited = self.home / "projects/blank/file.py"
        edited.write_bytes(b"# keep\r\n")
        self.install(self.kit, self.home)
        self.assertEqual(edited.read_bytes(), b"# keep\r\n")
        self.assertEqual(self.actions, ["update", "status"] * 2)
        self.assertEqual(
            json.loads((self.home / "next.json").read_bytes()), self.report
        )

    def test_damaged_archive_and_wheel_leave_home_absent(self):
        for name in self.source, self.core:
            with self.subTest(name=name):
                self.write_kit()
                (self.wheels / name).write_bytes(b"damaged")
                with self.assertRaises(subprocess.CalledProcessError):
                    self.install(self.kit, self.home)
                self.assertFalse(self.home.exists())
        self.assertEqual(self.actions, [])

    def test_refuse_modified_launcher_and_linked_home(self):
        self.install(self.kit, self.home)
        indirect = self.root / "linked"
        indirect.symlink_to(self.home, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "links"):
            self.install(self.kit, indirect)
        start = self.home / "start"
        start.write_text("custom")
        with self.assertRaisesRegex(ValueError, "Preserving different start"):
            self.install(self.kit, self.home)
        self.assertEqual(start.read_text(), "custom")
        self.assertEqual(self.actions, ["update", "status"])

    def test_libc_check_precedes_writes(self):
        for version in ("glibc 2.38", "glibc 2.9", "musl 1.2", None):
            with self.subTest(version=version):
                self.libc.return_value = version
                with self.assertRaisesRegex(ValueError, "require glibc 2.39"):
                    self.install(self.kit, self.home)
                self.assertFalse(self.home.parent.exists())
        self.libc.return_value = "glibc 2.40"
        self.install(self.kit, self.home)
        self.assertEqual(self.actions, ["update", "status"])

    def test_architecture_check_precedes_writes(self):
        install = runpy.run_path(str(BETA / "portable.py"))["install"]
        with (
            patch("platform.machine", return_value="aarch64"),
            self.assertRaisesRegex(ValueError, "Linux x86-64"),
        ):
            install(self.kit, self.home)
        self.assertFalse(self.home.exists())


if __name__ == "__main__":
    unittest.main()
