"""Wheel content identity is stricter than equal unpacked file hashes."""

import json
import runpy
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

DRIVER = Path(__file__).resolve().parents[1] / "tools/check_reproducibility.py"
compare = runpy.run_path(str(DRIVER))["compare"]
NATIVE = "hug/_native.abi3.so"
RECORD = "hug-3.0.0a2.dist-info/RECORD"
FILES = ((NATIVE, b"native"), (RECORD, b"manifest"))


class ReproducibilityTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.first = self.write("a")

    def write(self, folder, files=FILES, *, year=2026, comment=b""):
        path = self.root / folder / "hug-3.0.0a2-cp311-abi3-linux_x86_64.whl"
        path.parent.mkdir()
        with zipfile.ZipFile(path, "w") as archive:
            archive.comment = comment
            for name, content in files:
                archive.writestr(zipfile.ZipInfo(name, (year, 1, 1, 0, 0, 0)), content)
        return path

    def check_pair(self, second, status):
        result = subprocess.run(
            [sys.executable, "-IB", DRIVER, self.first, second],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn(str(self.root), result.stdout)
        return json.loads(result.stdout)

    def test_exact_files_pass_and_timestamp_difference_alone_fails(self):
        self.assertTrue(self.check_pair(self.write("longer name"), 0)["identical"])
        different = self.check_pair(self.write("timestamp", year=2025), 1)
        self.assertFalse(different["identical"])
        self.assertEqual(different["content_changed"], [])
        self.assertEqual(
            different["zip_fields_changed"], {"date_time": sorted((NATIVE, RECORD))}
        )

    def test_native_change_order_and_membership(self):
        changed = self.write("changed", [(NATIVE, b"other!"), ("extra", b"")])
        result = compare(self.first, changed)
        self.assertEqual(result["content_changed"], [NATIVE])
        self.assertEqual(result["removed"], [RECORD])
        self.assertEqual(result["added"], ["extra"])
        swapped = self.write("order", reversed(FILES), comment=b"different")
        result = compare(self.first, swapped)
        self.assertTrue(result["order_changed"])
        self.assertTrue(result["archive_comment_changed"])
        self.assertFalse(result["identical"])

    def test_reject_accidental_self_comparison_and_ambiguous_archives(self):
        with self.assertRaisesRegex(ValueError, "distinct"):
            compare(self.first, self.first)
        with self.assertWarns(UserWarning):
            duplicate = self.write("duplicate", FILES + FILES)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            compare(self.first, duplicate)
        with self.assertRaisesRegex(ValueError, "Empty"):
            compare(self.first, self.write("empty", []))
