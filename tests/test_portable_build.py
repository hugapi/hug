"""Portable build boundaries, without a network or a local interpreter tree."""

import platform
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _portable
from hug._bundle import _launcher


@unittest.skipUnless(
    sys.platform == "linux" and platform.machine() == "x86_64", "Linux x86-64 runtime"
)
class Portable(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "sender"
        (self.source / "bin").mkdir(parents=True)
        (self.source / "bin/python").touch()
        self.output = self.root / "recipient"
        self.wheel = self.root / "hug-1-py3-none-any.whl"
        self.wheel.write_bytes(b"invalid")
        self.bundle = {
            "target": "work.py",
            "files": {"work.py": "raise AssertionError", "items.csv": "a,b\n"},
        }

    def build(self):
        _portable.build(
            self.output, self.source, [self.wheel], self.bundle, b"{}", _launcher
        )

    def test_clean_copy_and_explicit_resources(self):
        with patch.object(_portable, "_install", return_value={}):
            self.build()
        self.assertEqual((self.output / "app/items.csv").read_text(), "a,b\n")
        self.assertNotIn(str(self.root), (self.output / "launch").read_text())
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertTrue((self.output / "launch").is_file())

    def test_reject_outside_link_and_unrelated_packages(self):
        link = self.source / "external"
        link.symlink_to("../sender-private")
        with self.assertRaisesRegex(ValueError, "link"):
            self.build()
        self.assertFalse(self.output.exists())
        link.unlink()
        site = self.source / "site-packages"
        site.mkdir()
        (site / "private.py").touch()
        with self.assertRaisesRegex(ValueError, "clean runtime"):
            self.build()
        self.assertFalse(self.output.exists())

    def test_install_failure_cleans_new_tree(self):
        with self.assertRaises(OSError):
            self.build()
        self.assertFalse(self.output.exists())
        self.assertTrue(self.source.exists())
