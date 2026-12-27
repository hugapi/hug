"""The plugin is data only and runs against the current shell's Hug CLI."""

import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BETA = Path(__file__).resolve().parents[1] / "tools/beta"


class QuickPythonMenu(unittest.TestCase):
    def test_targets(self):
        menu = runpy.run_path(str(BETA / "quickpython_hug.py"))["MENU"]
        self.assertEqual(menu["menu"], "Hug")
        design, ui, run, command = menu["actions"]
        self.assertEqual(design["command"], ["hug", "design", "{file}"])
        self.assertEqual(ui["command"], ["hug", "ui", "{name}"])
        self.assertEqual(run["command"], ["hug", "run", "{file}:{arg}"])
        self.assertEqual(command["command"], ["hug", "run", "{file}"])
        for action in (run, command):
            self.assertTrue(action["pause"])
            self.assertTrue(action["prompt"])

    def test_companion_writes_plugin_next_to_editor(self):
        install = runpy.run_path(str(BETA / "portable_qp.py"))["install"]
        with tempfile.TemporaryDirectory() as scratch:
            home = Path(scratch)
            with (
                patch.dict(install.__globals__, checked_wheels=lambda _: []),
                patch("subprocess.run"),
            ):
                install(home, home / "wheels")
            menu = json.loads((home / "quickpython/hug.json").read_text())
            self.assertEqual(
                menu, runpy.run_path(str(BETA / "quickpython_hug.py"))["MENU"]
            )

    def test_launcher_supports_disable_and_override(self):
        launcher = runpy.run_path(str(BETA / "portable_qp.py"))["EDITOR"]
        with tempfile.TemporaryDirectory(prefix="beta shell ") as scratch:
            root = Path(scratch) / "quickpython"
            (root / "lib/bin").mkdir(parents=True)
            (root / "lib/bin/qp").write_text(
                'import os; print(os.environ["QUICKPYTHON_PLUGINS"])'
            )

            for setting in (None, "", "/other/menu.json"):
                env = {
                    "HUG_BETA_HOME": scratch,
                    "HUG_PYTHON": sys.executable,
                    "PATH": os.defpath,
                }
                if setting is not None:
                    env["QUICKPYTHON_PLUGINS"] = setting
                output = subprocess.check_output(
                    ["bash", "-c", launcher], env=env, text=True
                )
                expected = str(root / "hug.json") if setting is None else setting
                self.assertEqual(output.rstrip(), expected)


if __name__ == "__main__":
    unittest.main()
