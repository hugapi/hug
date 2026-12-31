"""Launch completion must work before a Python environment is available."""

import json
import os
import shutil
import subprocess
import unittest
from unittest.mock import patch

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

    def test_mounted_public_suggestions_and_descriptions_need_no_python(self):
        file = self.root / "people.py"
        file.write_text(
            """from typing import Annotated
import hug
raise AssertionError("must never run")

@hug.cli()
def greet(
    name: Annotated[tuple[str, ...], hug.Option(
        suggest=[("Ana", "Team lead"), ("Ben", "Engineer")],
        suggest_once=True,
        help="A teammate. {default}",
    )] = ("private-default",),
    password: Annotated[str, hug.Option(suggest=["private-word"])] = "",
    extra: Annotated[str, hug.Option(hidden=True, suggest=["private-hidden"])] = "",
):
    pass
"""
        )

        def query(*words, describe=True):
            result = subprocess.run(
                [
                    self.binary,
                    "completion",
                    "--stdin",
                    *(["--descriptions"] if describe else []),
                ],
                input="\n".join(["null", "run", "./people.py", "greet", *words, ""]),
                cwd=self.root,
                env={"HUG_PYTHON": str(self.root / "missing")},
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            self.assertFalse(result.stderr)
            self.assertNotIn("private", result.stdout)
            return result.stdout.splitlines()

        self.assertEqual(query("--name", ""), ["Ana\tTeam lead", "Ben\tEngineer"])
        self.assertEqual(query("--name", "Ana", "--name", ""), ["Ben\tEngineer"])
        self.assertEqual(query("--name=B"), ["--name=Ben\tEngineer"])
        self.assertEqual(query("--name", "A", describe=False), ["Ana"])
        self.assertEqual(query("--na"), ["--name\tA teammate."])
        for flag in ("--password", "--extra", "--unknown"):
            self.assertEqual(query(flag, ""), [])
        self.assertEqual(query("--", "--name", ""), [])

    def test_mounted_trace_only_shows_the_active_public_vocabulary(self):
        source = self.root / "people.py"
        source.write_text(
            """import hug
raise AssertionError("never import")
@hug.cli()
@hug.option("name", short="-n", aliases=("--person",), suggest=["Ana", "Ben"], suggest_once=True, trace_suggestions=True)
@hug.option("city", suggest=["Rome"])
def greet(name: tuple[str, ...] = ("private-default",), city: str = ""):
    raise AssertionError("never dispatch")
"""
        )

        def query(*words):
            result = subprocess.run(
                [self.binary, "completion", "--stdin", "--descriptions"],
                input="\n".join(["null", "run", "./people.py", "greet", *words, ""]),
                cwd=self.root,
                env={"HUG_PYTHON": str(self.root / "missing")},
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            self.assertNotIn("private", result.stdout + result.stderr)
            return result

        for prior in (
            ("-n", "Ana"),
            ("-nAna",),
            ("--person=Ana",),
            ("--name", "=", "Ana"),
        ):
            result = query("--city", "Rome", *prior, "--name", "B")
            self.assertEqual(result.stdout, "Ben\n")
            self.assertEqual(
                json.loads(result.stderr),
                {"words": ["--name", "Ana", "--name"], "redacted": []},
            )
        result = query("--name=private-value", "--name=private-prefix")
        self.assertEqual(result.stdout, "")
        self.assertEqual(
            json.loads(result.stderr),
            {"words": ["--name", None, "--name"], "redacted": [1]},
        )
        for args in (
            ("--name", "Ana", "--city", ""),
            ("--unknown", "Ana", "--name", ""),
            ("--", "--name", ""),
            ("--name", "--city", "--name", ""),
            ("--on", "private-target", "--name", ""),
            (*(["--name", "Ana"] * 33), "--name", ""),
        ):
            with self.subTest(args=args):
                self.assertEqual(query(*args).stderr, "")

        for annotation, setting in (
            ("str", 'env="NAMES"'),
            ("str", 'prompt="Name"'),
            ("str", "hidden=True"),
            ("str", "show_choices=False"),
            ("str", "hide_input=True"),
            ("str", 'aliases=("--api-key",)'),
            ("str", 'aliases=("--bad flag",)'),
            ("str", "path=True"),
            ("str", "case_sensitive=False"),
            ("bool", 'negative="--api-key"'),
            ("int", ""),
        ):
            source.write_text(
                f"""import hug
@hug.cli()
@hug.option("name", suggest=["private-word"], trace_suggestions=True, {setting})
def greet(name: {annotation}):
    pass
"""
            )
            with self.subTest(annotation=annotation, setting=setting):
                self.assertEqual(query("--name", "").stderr, "")

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash")
    def test_bash_mounted_trace_uses_stdin_and_filters_the_prefix_locally(self):
        (self.root / "people.py").write_text(
            """import hug
raise AssertionError("never import")
@hug.cli()
@hug.option(suggest=["Ana", "Ben", "Bea"], suggest_once=True, trace_suggestions=True)
def greet(name: tuple[str, ...] = ()):
    pass
"""
        )
        script = self.cli("completion", "bash").stdout
        for words, expected in (
            (("--name", "Ben", "--name", "B"), "Bea"),
            (("--name", "=", "Ben", "--name", "=", "B"), "Bea"),
            (("--name=Ben", "--name=B"), "--name=Bea"),
        ):
            result = subprocess.run(
                [
                    shutil.which("bash"),
                    "--noprofile",
                    "--norc",
                    "-c",
                    script
                    + """
COMP_WORDS=(hug run people.py greet "$@")
COMP_CWORD=$(($# + 3))
_hug_complete
printf '%s' "${COMPREPLY[*]}"
""",
                    "bash",
                    *words,
                ],
                cwd=self.root,
                env={"PATH": str(self.binary.parent), "HUG_PYTHON": "missing"},
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            self.assertEqual(result.stdout, expected, result)
            self.assertEqual(
                json.loads(result.stderr),
                {"words": ["--name", "Ben", "--name"], "redacted": []},
            )

    def test_command_names_are_independent_of_help_formatting(self):
        with patch.dict(os.environ, HUG_HELP_PANELS="0"):
            plain = self.complete("")
        with patch.dict(os.environ, HUG_HELP_PANELS="1", COLUMNS="60"):
            self.assertEqual(self.complete(""), plain)
        self.assertIn("web", plain)
        self.assertIn("execution", plain)
        self.assertNotIn("def", plain)
        self.assertNotIn("hug", plain)
        self.assertFalse((self.root / "imported").exists())

    def test_extension_review_options(self):
        self.assertIn("docs", self.complete("extensions", ""))
        self.assertIn("--extension", self.complete("mcp", "--"))
        self.assertIn("--explicit", self.complete("mcp", "--extension", "meter", "--"))
        self.assertFalse((self.root / "imported").exists())

    def test_destination_flags_need_no_interpreter_or_account(self):
        name = "calculate_shipping"
        commands = self.complete("")
        for action in ("execution", "deploy", "status", "rollback", "undeploy"):
            self.assertIn(action, commands)
        self.assertEqual(self.complete("deploy", ""), [name])
        self.assertEqual(self.complete("serve", name, "--"), ["--socket"])
        for action in ("run", "ui", "web", "inspect", "test"):
            flags = self.complete(action, name, "--")
            self.assertIn("--on", flags)
            self.assertIn("--aws", flags)
            self.assertNotIn("--on", self.complete(action, "desk.py", "--"))
            self.assertNotIn("--aws", self.complete(action, "file.py:" + name, "--"))
        for flag in ("--preview", "--native", "--web"):
            self.assertNotIn("--on", self.complete("ui", name, flag, "--"))
        self.assertIn("--on", self.complete("web", "--no-open", name, "--"))
        self.assertEqual(self.complete("test", "--on", "--"), ["--example"])
        self.assertEqual(self.complete("run", "--on", "--"), ["--remote-only"])
        for action in ("deploy", "status", "rollback", "undeploy"):
            self.assertEqual(self.complete(action, name, "--"), ["--aws"])
            flags = self.complete(action, "--aws", "--")
            self.assertIn("--profile", flags)
            self.assertIn("--account", flags)
            self.assertNotIn("--approve", flags)
            self.assertEqual("--build" in flags, action == "deploy")
            self.assertEqual("--plan" in flags, action != "status")

    def test_interpreter_inventory_never_suggests_library_import(self):
        self.assertEqual(self.complete("library", "--"), ["--builtins", "--search"])
        self.assertEqual(
            self.complete("library", "--search", "fees", "--"), ["--json", "--root"]
        )
        args = ("library", "--builtins")
        self.assertEqual(self.complete(*args, "--"), ["--json", "--trust-interpreter"])
        self.assertEqual(self.complete(*args, "--json", "--"), ["--trust-interpreter"])
        self.assertEqual(self.complete(*args, "--trust-interpreter", "--"), ["--json"])
        self.assertEqual(
            self.complete(*args, "--trust-interpreter", "--json", "--"), []
        )

    def test_library_project_mode_only_offers_source_options(self):
        args = ("library", "parcels")
        self.assertIn("--project", self.complete(*args, "--"))
        self.assertIn("--forms", self.complete(*args, "--"))
        self.assertEqual(self.complete(*args, "--forms", "--"), ["--json"])
        self.assertEqual(self.complete(*args, "--forms", "--json", "--"), [])
        self.assertEqual(self.complete(*args, "--project", "--"), ["--json", "--root"])
        self.assertEqual(
            self.complete(*args, "--root", "src", "--project", "--"), ["--json"]
        )
        self.assertEqual(
            self.complete(*args, "--project", "--root", "src", "--json", "--"), []
        )
        for flag in ("--trust-library", "--inspect", "--only", "--builtin"):
            self.assertNotIn("--project", self.complete(*args, flag, "--"))
        self.assertIn(
            "MODULE --project --root DIRECTORY", self.cli("library", "--help").stdout
        )

    def test_wrapper_conversions_are_alternatives(self):
        args = ("adapt", "kit.convert")
        self.assertIn("--field", self.complete(*args, "--"))
        self.assertIn("--guide", self.complete(*args, "--"))
        self.assertNotIn("--design", self.complete(*args, "--preview", "--"))
        self.assertNotIn("--preview", self.complete(*args, "--guide", "--"))
        self.assertEqual(
            self.complete(*args, "--result", ""), ["array", "columns", "items", "text"]
        )
        self.assertEqual(self.complete(*args, "--bytes", ""), ["ascii", "hex", "utf-8"])
        self.assertEqual(
            self.complete(*args, "--field", "label", "--construct", "--"),
            [
                "--design",
                "--json-input",
                "--output",
                "--overload",
                "--preview",
                "--required-only",
            ],
        )

    def test_example_editor_completion(self):
        self.assertEqual(self.complete("example", "quote", "--"), ["--tui", "--ui"])
        self.assertEqual(self.complete("example", "quote", "--tui", "--"), [])

    def test_fixture_review_completion(self):
        args = ("test", "desk.py:review", "--interfaces")
        self.assertEqual(
            self.complete(*args, "--"), ["--case", "--examples", "--json", "--plan"]
        )
        self.assertEqual(self.complete(*args, "--plan", "--"), ["--json"])
        self.assertEqual(self.complete(*args, "--plan", "--json", "--"), [])

    def test_example_completion_does_not_suggest_result_disclosure(self):
        args = ("test", "desk.py:review", "--example", "sample")
        self.assertEqual(self.complete(*args, "--"), ["--json"])
        self.assertEqual(self.complete(*args, "--json", "--"), [])

    def test_compatible_options_before_and_after_target(self):
        self.assertEqual(
            self.complete("ui", "--"),
            [
                "--flutter",
                "--native",
                "--no-open",
                "--page",
                "--preview",
                "--project-browser",
                "--sign-in",
                "--web",
            ],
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

    def test_explicit_project_browser(self):
        self.assertEqual(
            self.complete("web", "--project-browser", ".", "--"),
            ["--no-open", "--package"],
        )
        self.assertEqual(
            self.complete("ui", "--project-browser", "--package", "pkg", ""), ["."]
        )

    def test_web_has_only_browser_flags(self):
        self.assertEqual(self.complete("we"), ["web"])
        self.assertEqual(
            self.complete("web", "--"),
            [
                "--flutter",
                "--html",
                "--no-open",
                "--page",
                "--preview",
                "--project-browser",
            ],
        )
        self.assertEqual(
            self.complete("web", "desk.py", "--"),
            ["--explicit", "--no-open", "--page", "--preview"],
        )
        self.assertEqual(self.complete("web", "--preview", "--"), ["--no-open"])
        self.assertEqual(
            self.complete("web", "--no-open", "file.py:calculate_shipping", "--"),
            ["--preview"],
        )
        self.assertEqual(self.complete("web", "--preview", "--no-open", "--"), [])
        self.assertEqual(self.complete("web", "--preview", "--preview", ""), [])
        for args in (["--native"], ["--web"], ["--sign-in"]):
            self.assertEqual(self.complete("web", *args, ""), [])

    def test_explicit_renderers(self):
        self.assertEqual(self.complete("web", "--flutter", "--"), ["--no-open"])
        self.assertEqual(self.complete("ui", "--flutter", "--"), [])
        self.assertEqual(
            self.complete("web", "--html", "--"), ["--no-open", "--page", "--preview"]
        )

    def test_web_page_needs_a_file_and_keeps_the_route_private(self):
        self.assertEqual(
            self.complete("web", "--page", "/review", ""), ["--no-open", "desk.py"]
        )
        self.assertEqual(
            self.complete("web", "--no-open", "--page", "/review", ""), ["desk.py"]
        )
        self.assertEqual(
            self.complete("web", "desk.py", "--no-open", "--"),
            ["--explicit", "--page", "--preview"],
        )
        for path in ("", "review", "/../review", "/books/{book_id}", "//host"):
            self.assertEqual(self.complete("web", "--page", path, ""), [])
        for extra in ("--preview", "--sign-in", "--native", "calculate_shipping"):
            self.assertEqual(self.complete("web", "--page", "/review", extra, ""), [])
        self.assertEqual(self.complete("ui", "--web", "--page", "/review", ""), [])
        self.assertFalse((self.root / "imported").exists())

    def test_web_targets_follow_ui_web_without_imports(self):
        self.assertEqual(self.complete("web", "de"), ["desk.py"])
        self.assertEqual(
            self.complete("web", "--no-open", "calc"), ["calculate_shipping"]
        )
        self.assertEqual(self.complete("web", "rev"), [])
        self.assertEqual(self.complete("web", "--preview", "rev"), ["review"])
        self.assertFalse((self.root / "imported").exists())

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

    def test_private_context_is_not_a_temporary_command_or_live_form(self):
        (self.root / "books.py").write_text(
            """import hug
from typing import Literal
from pathlib import Path
Path("imported").touch()

@hug.page("/", provide={"_actor": identify})
def library(*, _actor): pass

def rename(title: str, *, mode: Literal["public", "local"]="local", _actor): pass
def resize(size: int, *, _trace=None): pass
""",
            encoding="utf-8",
        )
        for command in ("run", "serve", "ui", "web"):
            self.assertEqual(self.complete(command, "ren"), [])
            self.assertEqual(self.complete(command, "res"), ["resize"])
        for flag in ("--native", "--web", "--no-open"):
            self.assertEqual(self.complete("ui", flag, "ren"), [])
        for prefix in ("--", "--mode="):
            self.assertEqual(self.complete("run", "rename", prefix), [])
        for command in ("inspect", "docs", "test", "design"):
            self.assertEqual(self.complete(command, "ren"), ["rename"])
        self.assertEqual(self.complete("ui", "--preview", "ren"), ["rename"])
        self.assertEqual(self.complete("ui", "--sign-in", "bo"), ["books.py"])
        self.assertEqual(self.complete("ui", "--web", "bo"), ["books.py"])
        self.assertEqual(self.complete("dev", "bo"), ["books.py"])
        self.assertIn("rename", self.cli("list").stdout)
        self.assertFalse((self.root / "imported").exists())

    def test_registered_interfaces_and_file_inputs_use_their_own_launchers(self):
        (self.root / "tools.py").write_text(
            """import hug
from typing import Annotated

@hug.ui("/timer")
@hug.cli("ticks")
def seconds(minutes: int): pass

def upload(data: Annotated[bytes, hug.File(max_bytes=64)]): pass
""",
            encoding="utf-8",
        )
        for command in ("run", "serve", "ui", "web"):
            self.assertEqual(self.complete(command, "sec"), [])
        self.assertEqual(self.complete("run", "to"), ["tools.py"])
        self.assertEqual(self.complete("dev", "to"), ["tools.py"])
        self.assertEqual(self.complete("ui", "to"), [])
        self.assertEqual(self.complete("run", "up"), [])
        self.assertEqual(self.complete("serve", "up"), [])
        self.assertEqual(self.complete("deploy", "up"), [])
        self.assertEqual(self.complete("ui", "up"), ["upload"])
        self.assertEqual(self.complete("inspect", "sec"), ["seconds"])

    def test_ineligible_namesakes_still_make_a_bare_name_ambiguous(self):
        (self.root / "other.py").write_text(
            "def calculate_shipping(weight: float, *, _actor): pass\n",
            encoding="utf-8",
        )
        for command in ("run", "serve", "deploy", "ui", "web", "inspect"):
            self.assertEqual(self.complete(command, "calc"), [])

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash")
    def test_destination_and_route_values_stay_in_shell(self):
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
COMP_WORDS=(hug deploy calculate_shipping --aws --profile private)
COMP_CWORD=5
_hug_complete
COMP_WORDS=(hug run calculate_shipping --aws --account = private)
COMP_CWORD=6
_hug_complete
COMP_WORDS=(hug inspect --profile=private --aws --)
COMP_CWORD=4
_hug_complete
COMP_WORDS=(hug serve calculate_shipping --socket /private)
COMP_CWORD=4
_hug_complete
COMP_WORDS=(hug run calculate_shipping --on /private --rem)
COMP_CWORD=5
_hug_complete
COMP_WORDS=(hug status calculate_shipping --aws --account private --profile private --reg)
COMP_CWORD=8
_hug_complete
COMP_WORDS=(hug web --page /private)
COMP_CWORD=3
_hug_complete
COMP_WORDS=(hug web --page /private --no-open de)
COMP_CWORD=5
_hug_complete
COMP_WORDS=(hug ui --page /private)
COMP_CWORD=3
_hug_complete
COMP_WORDS=(hug ui --page --web --nat)
COMP_CWORD=4
_hug_complete
COMP_WORDS=(hug ui --page /private --sign-in de)
COMP_CWORD=5
_hug_complete
COMP_WORDS=(hug library parcels --root /private --project --)
COMP_CWORD=6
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
            [
                "completion",
                "--",
                "run",
                "--on",
                "--rem",
                "completion",
                "--",
                "status",
                "--aws",
                "--reg",
                "completion",
                "--",
                "web",
                "--page",
                "/",
                "--no-open",
                "de",
                "completion",
                "--",
                "ui",
                "--page",
                "/",
                "--sign-in",
                "de",
                "completion",
                "--",
                "library",
                "parcels",
                "--root",
                "directory",
                "--project",
                "--",
            ],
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
COMP_WORDS=(hug web calculate_shipping --aws --profile=private --acc)
COMP_CWORD=5
_hug_complete
printf '%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(hug web --no-open de)
COMP_CWORD=3
_hug_complete
printf '%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(hug web file.py : calculate_shipping --no-open --)
COMP_CWORD=6
_hug_complete
printf '%s\\n' "${COMPREPLY[@]}"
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
            [
                "--account",
                "desk.py",
                "--preview",
                "desk.py",
                "calculate_shipping",
                "--sign-in",
                "--native",
                "--web",
            ],
        )
        self.assertFalse((self.root / "imported").exists())
