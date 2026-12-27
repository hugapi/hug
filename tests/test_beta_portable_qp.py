"""Offline companion checks. No interpreter, network or beta installation needed."""

import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / "tools/beta/portable_qp.py"
install = runpy.run_path(str(MODULE))["install"]


class PortableQuickPython(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name) / "private beta"
        self.home.mkdir()
        self.qp = self.home.parent / "qp"
        self.qp.mkdir()
        self.entry = self.home / "start-quickpython"
        self.tools = self.home / "quickpython"

    def test_bad_kit_never_runs_pip(self):
        with patch("subprocess.run") as run:
            with self.assertRaisesRegex(ValueError, "Missing or changed"):
                install(self.home, self.qp)
            wheel = self.qp / "changed.whl"
            wheel.write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "Missing or changed"):
                install(self.home, self.qp)
            (self.qp / "alias.whl").symlink_to(wheel)
            with self.assertRaisesRegex(ValueError, "ordinary"):
                install(self.home, self.qp)
            run.assert_not_called()
        self.assertFalse(self.entry.exists())
        self.assertFalse(self.tools.exists())

    def test_preserve_existing_launcher_and_refuse_dangling_link(self):
        self.entry.write_text("my shell")
        with patch("subprocess.run") as run:
            install(self.home, self.qp)
            self.assertEqual(self.entry.read_text(), "my shell")
            self.tools.symlink_to(self.home / "missing")
            with self.assertRaisesRegex(ValueError, "without links"):
                install(self.home, self.qp)
            run.assert_not_called()

    def test_failed_smoke_never_exposes_launcher(self):
        with (
            patch.dict(install.__globals__, checked_wheels=lambda _: []),
            patch(
                "subprocess.run",
                side_effect=[None, subprocess.CalledProcessError(1, "probe")],
            ) as run,
            self.assertRaises(subprocess.CalledProcessError),
        ):
            install(self.home, self.qp)
        first = run.call_args_list[0].args[0]
        self.assertIn("--no-index", first)
        self.assertIn("--target", first)
        self.assertEqual(list(self.home.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
