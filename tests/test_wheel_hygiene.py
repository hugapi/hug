"""Fail closed on accidental packaging changes before starting an install."""

import base64
import hashlib
import json
import os
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from test_packaging_tags import elf, pe

CHECK = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "tools/check_wheel.py")
)
INFO = "hug_dev-3.0.0a1.dist-info"
NATIVE = "_hug_dev/_native.pyd" if os.name == "nt" else "_hug_dev/_native.abi3.so"
BINARY = "hug_dev-3.0.0a1.data/scripts/" + ("hug.exe" if os.name == "nt" else "hug")


class WheelHygiene(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        platform = "win_amd64" if os.name == "nt" else "linux_x86_64"
        header = pe(0x8664) if os.name == "nt" else elf(62)
        self.wheel = self.root / f"hug_dev-3.0.0a1-cp311-abi3-{platform}.whl"
        (self.root / "pyproject.toml").write_text('[project]\nversion = "3.0.0a1"')
        (self.root / "setup.py").write_text("from setuptools import setup\nsetup()\n")
        (self.root / "LICENSE").write_bytes(b"License")
        (self.root / "python/_hug_dev").mkdir(parents=True)
        (self.root / "python/_hug_dev/__init__.py").write_bytes(b"pass\r\n")
        self.payload = {
            "_hug_dev/__init__.py": b"pass\n",
            NATIVE: header + b"extension",
            BINARY: header + b"command",
            f"{INFO}/licenses/LICENSE": b"License",
            f"{INFO}/WHEEL": f"Wheel-Version: 1.0\nTag: cp311-abi3-{platform}\n".encode(),
            f"{INFO}/METADATA": b"Name: hug-dev\nVersion: 3.0.0a1\n",
        }

    def archive(self, *, change=None, directories=()):
        rows = [f"{INFO}/RECORD,,\n"]
        for name, data in self.payload.items():
            digest = (
                base64.urlsafe_b64encode(hashlib.sha256(data).digest())
                .decode()
                .rstrip("=")
            )
            rows.append(f"{name},sha256={digest},{len(data)}\n")
        with ZipFile(self.wheel, "w") as archive:
            for directory, data in directories:
                archive.writestr(directory, data)
            for name, data in self.payload.items():
                archive.writestr(name, b"changed" if change == name else data)
            archive.writestr(f"{INFO}/RECORD", "".join(rows))
        return CHECK["verify_payload"](self.wheel, self.root)

    def test_clean_checkout_accepts_cross_platform_line_endings(self):
        self.assertGreater(self.archive(), 0)

    def test_receipt_identifies_exact_distribution_and_rejects_replacements(self):
        self.archive()
        source = self.root / "hug_dev-3.0.0a1.tar.gz"
        with self.assertRaises(FileNotFoundError):
            CHECK["distribution"](self.root)
        source.write_bytes(b"source")
        others = [
            self.root / f"{n}-3.0.0a1-py3-none-any.whl"
            for n in ("hug", "hug_cli", "hug_storage", "hug_tui")
        ]
        with self.assertRaises(FileNotFoundError):
            CHECK["distribution"](self.root)
        for path in others:
            path.write_bytes(path.name.encode())
        report = CHECK["distribution"](self.root)
        self.assertEqual(CHECK["distribution"](self.wheel), {"wheel": report["wheel"]})
        self.assertEqual(report["sdist"]["name"], source.name)
        self.assertNotIn(str(self.root), json.dumps(report))
        CHECK["verify_unchanged"](self.root, report)
        for path in (source, self.wheel, *others):
            original = path.read_bytes()
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Distribution changed"):
                CHECK["verify_unchanged"](self.root, report)
            path.write_bytes(original)
        (self.root / "hug_dev-3.0.0a3-cp311-abi3-linux_x86_64.whl").touch()
        with self.assertRaisesRegex(ValueError, "exactly one"):
            CHECK["verify_unchanged"](self.root, report)

    def test_manual_identity_tracks_names_and_bytes_independently_of_export_path(self):
        digest = CHECK["manual_identity"]
        first, second = self.root / "site", self.root / "another export"
        pages = {"index.html": b"Page\r\n", "_hug/index.js": b"Search"}
        for root, names in ((first, pages), (second, reversed(pages))):
            for name in names:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(pages[name])
        pairs = [
            (name, hashlib.sha256(pages[name]).hexdigest()) for name in sorted(pages)
        ]
        manifest = json.dumps(pairs, separators=(",", ":")).encode()
        self.assertEqual(
            digest(first), {"files": 2, "sha256": hashlib.sha256(manifest).hexdigest()}
        )
        self.assertEqual(digest(first), digest(second))
        (second / "index.html").write_bytes(b"Page\n")
        self.assertNotEqual(digest(first), digest(second))
        (second / "index.html").write_bytes(pages["index.html"])
        (second / "index.html").rename(second / "other.html")
        self.assertNotEqual(digest(first), digest(second))

    def mac_wheel(self, filename_arch, metadata_arch, native, binary):
        self.wheel = (
            self.root / f"hug_dev-3.0.0a1-cp311-abi3-macosx_11_0_{filename_arch}.whl"
        )
        self.payload[f"{INFO}/WHEEL"] = (
            f"Wheel-Version: 1.0\nTag: cp311-abi3-macosx_11_0_{metadata_arch}\n"
        ).encode()

        def lipo(command, *, text):
            self.assertEqual(command[:2], ["/usr/bin/lipo", "-archs"])
            self.assertTrue(text)
            return {self.payload[NATIVE]: native, self.payload[BINARY]: binary}[
                command[2].read_bytes()
            ]

        with patch("subprocess.check_output", side_effect=lipo):
            return self.archive()

    def test_accept_mac_wheels_with_both_binaries_matching_both_tags(self):
        for arch in ("arm64", "x86_64"):
            self.assertGreater(self.mac_wheel(arch, arch, arch, arch), 0)
        self.assertGreater(
            self.mac_wheel("universal2", "universal2", "arm64 x86_64", "x86_64 arm64"),
            0,
        )

    def test_reject_false_universal_tag_and_mismatched_macos_slices(self):
        for filename, metadata in [
            ("universal2", "universal2"),
            ("arm64", "universal2"),
            ("universal2", "arm64"),
        ]:
            with self.assertRaisesRegex(ValueError, "macosx_11_0_arm64"):
                self.mac_wheel(filename, metadata, "arm64", "arm64")
        with self.assertRaisesRegex(ValueError, "different architectures"):
            self.mac_wheel("arm64", "arm64", "arm64", "x86_64")

    def test_auditwheel_directories_must_be_empty_parents_of_payload_files(self):
        entries = [("_hug_dev/", b""), (f"{INFO}/licenses/", b"")]
        self.assertGreater(self.archive(directories=entries), 0)
        for entry in [("_hug_dev/", b"hidden"), ("extra/", b""), ("../", b"")]:
            with (
                self.subTest(entry=entry),
                self.assertRaisesRegex(ValueError, "directory"),
            ):
                self.archive(directories=[entry])

    def test_rejects_missing_executable_and_stale_package(self):
        with patch.dict(self.payload):
            del self.payload[BINARY]
            with self.assertRaisesRegex(ValueError, "missing"):
                self.archive()
        self.payload["_hug_dev/__init__.py"] = b"previous version"
        with self.assertRaisesRegex(ValueError, "differ"):
            self.archive()

    def test_rejects_accidental_extra_files_without_printing_them(self):
        self.payload[".env"] = b"do-not-log"
        with self.assertRaises(ValueError) as caught:
            self.archive()
        self.assertNotIn("do-not-log", str(caught.exception))

    def test_rejects_corrupt_native_payload(self):
        with self.assertRaisesRegex(ValueError, "RECORD"):
            self.archive(change=NATIVE)

    def test_rejects_inconsistent_version_metadata(self):
        self.payload[f"{INFO}/METADATA"] = b"Name: hug-dev\nVersion: 2.0.0\n"
        with self.assertRaisesRegex(ValueError, "version"):
            self.archive()

    def test_installer_environment_omits_credentials_and_project_overrides(self):
        inherited = {
            "GITHUB_TOKEN": "private",
            "PIP_INDEX_URL": "private",
            "HUG_PYTHON": "wrong",
            "PYTHONPATH": "wrong",
        }
        with patch.dict(os.environ, inherited):
            env = CHECK["clean_environment"](self.root, self.root / "scripts")
        self.assertTrue(inherited.keys().isdisjoint(env))
        self.assertEqual(env["PATH"], str(self.root / "scripts"))
        self.assertEqual(env["PIP_CONFIG_FILE"], os.devnull)
