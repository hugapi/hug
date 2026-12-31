"""Exercise explicit module commands through the installed launcher."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG


class PlainCommandMetadata(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "team.py").write_text(
            """
from __future__ import annotations
from pathlib import Path
from typing import Annotated
import hug

Path("imported").touch()

@hug.cli()
def choose(profile: Annotated[str, hug.Option("-p", env="TEAM_PROFILE")] = "d"):
    return profile

@hug.cli("order")
def buy(item: Annotated[str, hug.Argument(help="Product name")],
        count: Annotated[int, hug.Option("-c", prompt="How many")]):
    Path("called").touch()
    return [item, count]

@hug.cli()
def show(item: Annotated[str, hug.Argument(help="Item to show")]):
    return item

@hug.cli()
def invalid(value: Annotated[str, hug.Argument(), hug.Option("-v")]):
    Path("called").touch()

@hug.cli(result="stdout")
def greet(name="World", formal=False):
    print("Good morning" if formal else "Hello", name)
    return "not printed"

@hug.cli()
def announce() -> None:
    print("ready")

@hug.cli(output="json")
def record() -> None:
    pass

@hug.cli(result="data")
def data() -> None:
    pass

@hug.cli(show_extra="--name")
def welcome(name: str = "World") -> None:
    print("Hello", name)

@hug.cli()
def legacy():
    print("progress")
""",
            encoding="utf-8",
        )

    def cli(self, *args, profile=None, status=0):
        env = dict(os.environ, HUG_PYTHON=sys.executable)
        env.pop("TEAM_PROFILE", None)
        env.pop("CI", None)
        if profile is not None:
            env["TEAM_PROFILE"] = profile
        result = subprocess.run(
            [HUG, *args],
            env=env,
            check=False,
            cwd=self.root,
            input="42\n",
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, result)
        if status:
            self.assertEqual(result.stdout, "")
            return result.stderr
        return result.stdout

    def test_explicit_values_override_environment_and_default(self):
        args = ("run", "team.py", "choose")
        self.assertEqual(self.cli(*args), "d\n")
        self.assertEqual(self.cli(*args, profile="envv"), "envv\n")
        for flags in (("-p", "z"), ("--profile=z",)):
            self.assertEqual(self.cli(*args, *flags, profile="envv"), "z\n")

    def test_help_and_static_check_are_inert(self):
        self.cli("check", "team.py")
        self.assertFalse((self.root / "imported").exists())
        help_text = self.cli("run", "team.py", "choose", "-h")
        self.assertIn("-p, --profile", help_text)
        self.assertIn("[env var: TEAM_PROFILE]", help_text)
        self.assertIn("Item to show", self.cli("run", "team.py", "show", "--help"))
        self.assertIn("Product name", self.cli("run", "team.py", "order", "--help"))
        self.assertFalse((self.root / "called").exists())

    def test_pipe_does_not_prompt_and_invalid_value_can_be_corrected(self):
        args = ("run", "team.py", "order", "tea")
        for flags in ((), ("-c", "bad")):
            error = self.cli(*args, *flags, status=2)
            self.assertIn("count", error)
            self.assertNotIn("How many", error)
            self.assertFalse((self.root / "called").exists())
        self.assertEqual(self.cli(*args, "-c2"), '["tea",2]\n')
        self.assertTrue((self.root / "called").exists())

    def test_conflicting_hints_are_rejected_only_when_selected(self):
        error = self.cli("run", "team.py", "invalid", "text", status=2)
        self.assertIn("value: declare only one Argument or Option", error)
        self.assertFalse((self.root / "called").exists())

    def test_command_owns_stdout_without_a_rendered_result(self):
        args = ("run", "team.py", "greet")
        self.assertEqual(self.cli(*args), "Hello World\n")
        self.assertEqual(
            self.cli(*args, "--name", "Ada", "--formal"), "Good morning Ada\n"
        )
        self.assertIn("--name", self.cli(*args, "--help"))
        self.assertIn("--name", self.cli(*args, "--name", status=2))

    def test_explicit_none_output_and_public_option_error(self):
        run = ("run", "team.py")
        self.assertEqual(self.cli(*run, "announce"), "ready\n")
        for command in ("record", "data"):
            self.assertEqual(self.cli(*run, command), "null\n")
        self.assertEqual(self.cli(*run, "welcome", "--name", "Ada"), "Hello Ada\n")
        error = self.cli(*run, "welcome", "--", "--name", "Ada", status=2)
        self.assertIn("--name Ada", error)
        error = self.cli(*run, "welcome", "--", "--other", "private", status=2)
        self.assertNotIn("private", error)

    def test_legacy_stdout_is_unchanged(self):
        self.assertEqual(self.cli("run", "team.py", "legacy"), "progress\nnull\n")

    def test_nested_metadata_refused_before_dispatch(self):
        for owner in ("hug", "commands"):
            for annotation in (
                'hug.Option("-p", env="TEAM_PROFILE")',
                "hug.Argument()",
            ):
                (self.root / "bad.py").write_text(f"""
from typing import Annotated
from pathlib import Path
import hug
commands = hug.Group()
@{owner}.cli()
def read(p: Annotated[int, {annotation}] | None = None):
    Path("called").touch()
hug.mount(commands)
""")
                result = self.cli("run", "bad.py", "read", profile="3", status=2)
                self.assertIn("outermost Annotated", result)
                checked = subprocess.run(
                    [HUG, "check", "--runtime", "bad.py"],
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    cwd=self.root,
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                self.assertNotEqual(checked.returncode, 0)
                self.assertIn("outermost Annotated", checked.stdout + checked.stderr)
                self.assertFalse((self.root / "called").exists())

    def test_traceback_is_explicit_for_module_and_group(self):
        (self.root / "fault.py").write_text("""
from typing import Annotated
import hug
commands = hug.Group("tools")
@hug.cli("plain")
@commands.cli("fail")
def fail(p: Annotated[int | None, hug.Option("-p")] = None):
    raise RuntimeError("detail-canary")
hug.mount(commands)
""")
        for path in (["plain"], ["tools", "fail"]):
            public = self.cli("run", "fault.py", *path, status=1)
            self.assertIn("Command failed", public)
            self.assertNotIn("detail-canary", public)
            private = self.cli("run", "fault.py", "--traceback", *path, status=1)
            self.assertIn("RuntimeError: detail-canary", private)

    def test_ui_and_page_providers_cannot_fall_back_to_command_defaults(self):
        for kind in ("ui", "page"):
            for order in (True, False):
                declarations = [
                    '@hug.cli("purge")',
                    f'@hug.{kind}("/form", provide={{"_actor": deny}})',
                ]
                if order:
                    declarations.reverse()
                (self.root / "protected.py").write_text(
                    """
from pathlib import Path
import hug
def deny(request): raise PermissionError
"""
                    + "\n".join(declarations)
                    + """
def purge(n: int, *, _actor: str | None = None) -> str:
    Path("called").touch()
    return str(_actor)
"""
                )
                result = self.cli("run", "protected.py", "purge", "3", status=2)
                self.assertIn("CLI provide=", result)
                self.assertFalse((self.root / "called").exists())
