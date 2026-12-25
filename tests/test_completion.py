"""Launch completion must work before a Python environment is available."""

import os
import shutil
import subprocess
import unittest

import test_static_cli

PAGE = """import hug
from pathlib import Path
Path("imported").touch()

@hug.page("/review")
def review():
    return hug.text("Review")

def _helper(): pass
"""


class LaunchCompletion(unittest.TestCase):
    cli = test_static_cli.StaticCliTests.cli

    def setUp(self):
        test_static_cli.StaticCliTests.setUp(self)
        (self.root / "desk.py").write_text(PAGE, encoding="utf-8")

    def complete(self, *words):
        return self.cli("completion", "--", *words).stdout.splitlines()

    def test_compatible_options_before_and_after_target(self):
        self.assertEqual(
            self.complete("ui", "--"),
            ["--native", "--no-open", "--page", "--preview", "--sign-in", "--web"],
        )
        self.assertEqual(
            self.complete("design", "--"), ["--native", "--no-open", "--web"]
        )
        self.assertEqual(self.complete("ui", "--native", "--"), ["--page", "--sign-in"])
        self.assertEqual(self.complete("ui", "--web", "--"), ["--no-open", "--preview"])
        self.assertEqual(self.complete("ui", "--preview", "--"), ["--no-open", "--web"])
        self.assertEqual(self.complete("design", ".", "--web", "--"), ["--no-open"])
        self.assertEqual(self.complete("design", "--native", "--"), [])
        self.assertEqual(self.complete("ui", "calculate_shipping", "--s"), [])
        self.assertEqual(self.complete("ui", "desk.py", "--s"), ["--sign-in"])
        self.assertEqual(self.complete("ui", "--page", "/review", "--s"), ["--sign-in"])
        self.assertEqual(self.complete("ui", "--native", "--web", ""), [])
        self.assertEqual(self.complete("ui", "--native", "--native", "--s"), [])
        self.assertEqual(self.complete("ui", "--page", "--web", "--n"), [])

    def test_targets_respect_launch_mode_and_export_rules(self):
        for command in ("ui", "design"):
            for flags in (["--web"], ["--native"], ["--web", "--no-open"]):
                self.assertEqual(
                    self.complete(command, *flags, "calc"), ["calculate_shipping"]
                )
        self.assertIn(".", self.complete("design", "--web", ""))
        self.assertEqual(self.complete("ui", "--web", "--no-open", "de"), ["desk.py"])
        self.assertEqual(self.complete("ui", "--native", "rev"), [])
        self.assertEqual(self.complete("design", "--native", "rev"), ["review"])
        self.assertEqual(self.complete("ui", "--page", ""), [])
        self.assertEqual(self.complete("ui", "--page", "/r"), [])
        for name in ("_private.py", "bad name.py", "-option.py", "a=b.py"):
            (self.root / name).write_text(PAGE, encoding="utf-8")
        (self.root / "hidden.py").write_text("__all__ = []\n" + PAGE, encoding="utf-8")
        self.assertEqual(
            self.complete("ui", "--sign-in", "--page", "/review", "d"), ["desk.py"]
        )
        self.assertEqual(
            self.complete("ui", "--native", "--sign-in", ""), ["--page", "desk.py"]
        )

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash")
    def test_route_prefix_and_value_stay_in_shell(self):
        bash = shutil.which("bash")
        logger = self.root / "hug"
        logger.write_text(
            f"#!{bash}\nprintf '%s\\n' \"$@\" >> arguments\n", encoding="utf-8"
        )
        logger.chmod(0o700)
        script = self.cli("completion", "bash").stdout
        subprocess.run(
            [
                bash,
                "--noprofile",
                "--norc",
                "-c",
                script
                + """
COMP_WORDS=(hug ui --page /private)
COMP_CWORD=3
_hug_complete
COMP_WORDS=(hug ui --page --web --nat)
COMP_CWORD=4
_hug_complete
COMP_WORDS=(hug ui --page /private --sign-in de)
COMP_CWORD=5
_hug_complete
""",
            ],
            cwd=self.root,
            env={"PATH": str(self.root)},
            check=True,
            timeout=10,
        )
        self.assertEqual(
            (self.root / "arguments").read_text().splitlines(),
            ["completion", "--", "ui", "--page", "/", "--sign-in", "de"],
        )

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash")
    def test_bash_retains_launch_context(self):
        script = self.cli("completion", "bash").stdout
        result = subprocess.run(
            [
                shutil.which("bash"),
                "--noprofile",
                "--norc",
                "-c",
                script
                + """
COMP_WORDS=(hug ui --native --page /review --sign-in de)
COMP_CWORD=6
_hug_complete
printf '%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(hug design --web --no-open calc)
COMP_CWORD=4
_hug_complete
printf '%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(hug ui desk.py --page /review --s)
COMP_CWORD=5
_hug_complete
printf '%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(hug ui file.py : calculate_shipping --nat)
COMP_CWORD=5
_hug_complete
printf '%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(hug design file.py : calculate_shipping --we)
COMP_CWORD=5
_hug_complete
printf '%s\\n' "${COMPREPLY[@]}"
""",
            ],
            cwd=self.root,
            env={"PATH": str(self.binary.parent), "HUG_PYTHON": "missing-python"},
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        self.assertEqual(
            result.stdout.splitlines(),
            ["desk.py", "calculate_shipping", "--sign-in", "--native", "--web"],
        )
        self.assertFalse((self.root / "imported").exists())
