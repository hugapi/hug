"""Run after installing the Hug wheel and examples/inventory into one clean venv."""

import os
import subprocess
import sysconfig
import tempfile
import unittest
from pathlib import Path

from inventory import app

import hug

binary = Path(sysconfig.get_path("scripts")) / (
    "inventory.exe" if os.name == "nt" else "inventory"
)
runner = hug.CliRunner(app)


class InstalledInventory(unittest.TestCase):
    def test_installed_transcripts(self):
        root = self.enterContext(tempfile.TemporaryDirectory())

        for args, expected, fragment in (
            (["--help"], 0, "users"),
            (["--version"], 0, app.version),
            (["items", "set", "7", "5"], 0, '"stock":5'),
            (["items", "show", "8"], 1, "Unknown item"),
            (["users", "ls", "-sactive"], 0, '["Ada"]'),
            (["users", "--help"], 0, "list"),
            (["users", "list", "--help"], 0, "-s, --status"),
            (["users", "list"], 0, '["Ada","Lin"]'),
            (["users", "ls", "-s", "active"], 0, '["Ada"]'),
            (["users", "list", "--status=inactive"], 0, '["Lin"]'),
            (["users", "list", "--unknown"], 2, "Unknown option"),
            (["users", "list", "-s"], 2, "requires an argument"),
        ):
            actual = subprocess.run(
                [binary, *args],
                check=False,
                cwd=root,
                text=True,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=10,
            )
            result = runner.invoke(args, cwd=root, prog_name=binary.name)

            with self.subTest(args=args):
                self.assertEqual(
                    (actual.returncode, actual.stdout, actual.stderr),
                    (result.exit_code, result.stdout, result.stderr),
                )
                self.assertEqual(actual.returncode, expected)
                self.assertIn(fragment, actual.stderr if expected else actual.stdout)


if __name__ == "__main__":
    unittest.main()
