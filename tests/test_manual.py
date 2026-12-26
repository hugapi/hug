"""Exercise the native manual in a directory with no usable Python project."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

ROOT = Path(__file__).resolve().parents[1]


class Manual(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.work / "pyproject.toml").write_text("invalid =", encoding="utf-8")
        (self.work / "--manual").mkdir()
        (self.work / "--manual" / "README.md").write_text("unrelated", encoding="utf-8")

    def cli(self, *args, succeeds=True, project=False):
        result = subprocess.run(
            [HUG, *args],
            cwd=ROOT if project else self.work,
            capture_output=True,
            check=False,
            env=dict(
                os.environ,
                HUG_PYTHON="missing",
                PYTHONHOME="missing",
                TMPDIR=str(self.work / "absent"),
            ),
            timeout=30,
        )
        self.assertEqual(result.returncode == 0, succeeds, result.stderr)
        return (result.stdout + result.stderr).decode()

    def test_same_searchable_site_without_checkout(self):
        # Both renders share the checkout. CRLF can add a second space inside
        # wrapped inline code on the home page while still passing equality.
        self.assertEqual(
            (ROOT / "README.md").read_bytes().count(b"\r\n"),
            0,
            "Keep the manual's README.md in LF format on every platform",
        )
        source = self.work / "source"
        copy = self.work / "my copy"
        self.cli("docs", ".", "--build", source, project=True)
        self.cli("docs", "--manual", "--build", copy)

        def files(root):
            return {p.relative_to(root) for p in root.rglob("*") if p.is_file()}

        self.assertEqual(files(source), files(copy))
        self.assertIn(Path("_hug/index.js"), files(copy))
        home = (copy / "index.html").read_text(encoding="utf-8")
        self.assertEqual(home.count("<h1"), 1)
        self.assertIn("embrace simplicity.", home)
        for name in ("banner.png", "logo.png", "icon.png"):
            asset = Path("artwork/hug-3") / name
            self.assertIn(f"_hug/assets/{asset.as_posix()}", home)
            self.assertEqual(
                (copy / "_hug/assets" / asset).read_bytes(), (ROOT / asset).read_bytes()
            )
        for name in files(source):
            with self.subTest(path=name):
                self.assertTrue(
                    (copy / name).read_bytes() == (source / name).read_bytes(),
                    f"Update the bundled manual inputs for {name}",
                )

    def test_manual_discovery_and_bad_arguments(self):
        self.assertIn("--manual", self.cli("--help"))
        self.assertIn("--manual", self.cli("docs", "--help"))
        for args in [("--explain",), ("--build",), ("--no-open", "--build", "site")]:
            with self.subTest(args=args):
                self.assertIn(
                    "Usage: hug docs --manual",
                    self.cli("docs", "--manual", *args, succeeds=False),
                )
        self.assertFalse((self.work / "site").exists())
        self.assertIn(
            "already exists",
            self.cli("docs", "--manual", "--build", "--manual", succeeds=False),
        )
        self.assertEqual(
            (self.work / "--manual" / "README.md").read_text(encoding="utf-8"),
            "unrelated",
        )
