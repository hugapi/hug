"""Single-function entry points share the named CLI executor."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from unittest.mock import patch

import hug


class ScriptCommands(unittest.TestCase):
    def test_commands_requires_selection_before_setup(self):
        calls = []

        def prepare(verbose: bool = False):
            """Internal setup details."""
            calls.append(verbose)

        app = hug.commands(prepare, cli_help="Manage teams.")
        self.assertIsInstance(app, hug.CLI)
        team = hug.commands(name="team")

        @team.cli
        def create(name: str):
            calls.append(name)

        app.include(team)
        runner = hug.CliRunner(app)
        for args, status in (
            ([], 2),
            (["--help"], 0),
            (["--verbose", "team"], 2),
            (["team", "create", "--help"], 0),
            (["team", "create"], 2),
            (["team", "--invalid"], 2),
            (["--completion", "bash"], 0),
        ):
            result = runner.invoke(args, prog_name="teams")
            self.assertEqual(result.exit_code, status, result)
            self.assertNotIn("Internal setup", result.stdout + result.stderr)
            if not args:
                self.assertIn("Manage teams.", result.stdout)
        self.assertEqual(calls, [])
        self.assertEqual(
            runner.invoke(["--verbose", "team", "create", "Ada"]).exit_code, 0
        )
        create(name="Lin")
        self.assertEqual(calls, [True, "Ada", "Lin"])

        def initialize():
            calls.append("init")

        app = hug.commands(initialize, default=initialize, cli_help="Start a team.")
        app.cli(create)
        runner = hug.CliRunner(app)
        self.assertEqual(runner.invoke(["--help"]).exit_code, 0)
        self.assertEqual(runner.invoke([]).exit_code, 0)
        self.assertEqual(runner.invoke(["create", "Ada"]).exit_code, 0)
        self.assertEqual(calls, [True, "Ada", "Lin", "init", "init", "Ada"])
        with self.assertRaises(TypeError):
            hug.commands(default=prepare)
        with self.assertRaises(TypeError):
            hug.commands(require_command=False)
        with self.assertRaises(TypeError):
            hug.commands("team")

    def test_command_help_retains_registration_order_without_setup(self):
        calls = []
        app = hug.CLI(require_command=True, callback=lambda: calls.append("setup"))
        child = hug.CLI("users")

        @child.cli(aliases=("remove",))
        def delete():
            calls.append("delete")

        @child.cli
        def create():
            calls.append("create")

        app.include(child)

        @app.cli
        def about():
            calls.append("about")

        runner = hug.CliRunner(app)
        implicit = runner.invoke([])
        root = runner.invoke(["--help"])
        self.assertEqual((implicit.exit_code, root.exit_code), (2, 0))
        self.assertEqual(implicit.stdout, root.stdout)
        self.assertLess(root.stdout.index("  users"), root.stdout.index("  about"))
        nested = runner.invoke(["users", "--help"])
        self.assertEqual(nested.exit_code, 0, nested)
        positions = [
            nested.stdout.index("  " + key) for key in ("delete", "remove", "create")
        ]
        self.assertEqual(positions, sorted(positions))
        self.assertIn(
            "Did you mean 'create'?", runner.invoke(["users", "crate"]).stderr
        )
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["users", "create"]).exit_code, 0)
        self.assertEqual(calls, ["setup", "create"])

    def test_required_command_can_send_missing_help_to_stderr(self):
        calls = []

        def main() -> None:
            calls.append("setup")

        app = hug.CLI(callback=main, require_command="stderr")
        result = hug.test.invoke(app)
        self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
        self.assertIn("Usage:", result.stderr)
        self.assertIn("Show this help.", result.stderr)

        child = hug.CLI("users")

        @child.cli
        def create():
            calls.append("create")

        app.include(child)
        runner = hug.CliRunner(app)
        for args in ([], ["users"]):
            missing = runner.invoke(args)
            self.assertEqual((missing.exit_code, missing.stdout), (2, ""), missing)
            self.assertIn("Usage:", missing.stderr)
            for flag in ("--help", "-h"):
                explicit = runner.invoke([*args, flag])
                self.assertEqual(
                    (explicit.exit_code, explicit.stderr), (0, ""), explicit
                )
                self.assertEqual(explicit.stdout, missing.stderr)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["users", "create"]).exit_code, 0)
        self.assertEqual(calls, ["setup", "create"])
        with self.assertRaises(TypeError):
            hug.CLI(require_command="maybe")
        with self.assertRaises(ValueError):
            hug.CLI(require_command="stderr", default=main)

    def test_command_name_is_scoped_to_dispatch(self):
        seen = []

        async def before():
            seen.append(hug.console.command_name())

        child = hug.CLI("user")
        app = hug.CLI(callback=before)

        def nested():
            seen.append(hug.console.command_name())

        @child.cli(aliases=("new",))
        def create(name: str):
            seen.append(hug.console.command_name())
            self.assertEqual(hug.CliRunner(nested).invoke([]).exit_code, 0)
            seen.append(hug.console.command_name())
            raise RuntimeError(name)

        app.include(child)
        runner = hug.CliRunner(app)
        self.assertIsNone(hug.console.command_name())
        self.assertEqual(runner.invoke(["user", "create", "--help"]).exit_code, 0)
        self.assertEqual(runner.invoke(["user", "create"]).exit_code, 2)
        self.assertEqual(seen, [])
        result = runner.invoke(["user", "new", "private"])
        self.assertEqual(result.exit_code, 1, result)
        self.assertNotIn("private", result.stderr)
        self.assertEqual(seen, ["user create", "user create", None, "user create"])
        self.assertIsNone(hug.console.command_name())

    def test_passthrough_preserves_words(self):
        calls = []

        def forward(args: Annotated[list[str], hug.Argument(passthrough=True)]):
            calls.append(args.copy())
            args.append("modified")

        runner = hug.CliRunner(forward)
        for words in (
            [],
            [],
            ["--name", "Ada", "-vv", "--name=Sam", "", "a b", "-"],
            ["--foo", "--", "--help", "--", "--traceback"],
        ):
            result = runner.invoke(words)
            self.assertEqual(
                (result.exit_code, result.stdout, result.stderr), (0, "", ""), result
            )
        self.assertEqual(
            calls,
            [
                [],
                [],
                ["--name", "Ada", "-vv", "--name=Sam", "", "a b", "-"],
                ["--foo", "--help", "--", "--traceback"],
            ],
        )
        for argv in (["--help"], ["first", "-h"]):
            result = runner.invoke(argv)
            self.assertEqual(result.exit_code, 0, result)
            self.assertIn("[args]...", result.stdout)
            self.assertIn("accepts flags", result.stdout)
        self.assertEqual(
            runner.invoke([], default_map={"args": ["--other"]}).exit_code, 2
        )
        self.assertEqual(len(calls), 4)
        forward(["--help"])
        self.assertEqual(calls[-1], ["--help"])

    def test_passthrough_extracts_only_declared_switches(self):
        seen = []

        @hug.argument("args", passthrough=True)
        @hug.option("all_", "--all", "-a")
        def forward(args: list[str], all_: bool = False):
            seen.append((args, all_))

        runner = hug.CliRunner(forward)
        for argv, words, flag in (
            ([], [], False),
            (
                ["-zaq", "data", "--unknown=a", "-x=a"],
                ["-zq", "data", "--unknown=a", "-x=a"],
                True,
            ),
            (["--all", "--", "-az", "--help", "--"], ["-az", "--help", "--"], True),
            (["--all-", "--no-all-", "-"], ["--all-", "--no-all-", "-"], False),
        ):
            result = runner.invoke(argv)
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(seen[-1], (words, flag))
        for argv in (["-a", "--all"], ["--all=x"], ["-a=x"]):
            result = runner.invoke(argv)
            self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(runner.invoke(["-a", "--help"]).exit_code, 0)
        self.assertEqual(len(seen), 4)
        forward(["-a"])
        self.assertEqual(seen[-1], (["-a"], False))

    def test_passthrough_validates_before_setup(self):
        seen = []
        app = hug.CLI(callback=lambda: seen.append("setup"))

        @app.cli
        def forward(
            args: Annotated[
                list[str],
                hug.Argument(passthrough=True, check=lambda args: "--deny" not in args),
            ],
        ):
            seen.append(args)

        runner = hug.CliRunner(app)
        self.assertEqual(runner.invoke(["forward", "--deny"]).exit_code, 2)
        self.assertEqual(seen, [])
        self.assertEqual(runner.invoke(["forward", "--color=always"]).exit_code, 0)
        self.assertEqual(seen, ["setup", ["--color=always"]])

    def test_passthrough_rejects_ambiguous_inputs(self):
        marker = hug.Argument(passthrough=True)

        def ordinary(args: Annotated[list[str], hug.Argument()]):
            self.fail("ordinary argument accepted an unknown option")

        def mixed(args: Annotated[list[str], marker], flag: bool = False):
            self.fail("mixed input")

        def wrong(args: Annotated[list[int], marker]):
            self.fail("wrong type")

        def default(args: Annotated[list[str] | None, marker] = None):
            self.fail("default")

        def twice(
            args: Annotated[list[str], marker], rest: Annotated[list[str], marker]
        ):
            self.fail("two passthroughs")

        @hug.option("label", "-l")
        def valued(args: Annotated[list[str], marker], label: str = ""):
            self.fail("value option")

        for fn in (ordinary, mixed, wrong, default, twice, valued):
            result = hug.CliRunner(fn).invoke(["--unknown"])
            self.assertEqual(result.exit_code, 2, result)
        with self.assertRaises(ValueError):
            hug.Argument(env="ARGS", passthrough=True)
        with self.assertRaises(TypeError):
            hug.Argument(passthrough=1)
        with self.assertRaisesRegex(TypeError, "passthrough"):
            hug.Command(mixed)

    @patch.object(sys, "argv", ["team"])
    def test_default_command(self):
        seen = []

        async def start():
            seen.append("started")
            print("ready")

        app = hug.CLI(default=start, callback=start)

        @app.cli
        def run(name: str):
            seen.append(name)

        runner = hug.CliRunner(app)
        for args, code in [
            (["--help"], 0),
            (["--completion", "bash"], 0),
            (["--version"], 0),
            (["run", "--help"], 0),
            (["bad"], 2),
            (["run"], 2),
            (["--bad"], 2),
        ]:
            self.assertEqual(runner.invoke(args).exit_code, code, args)
        self.assertEqual(seen, [])
        result = runner.invoke([])
        self.assertEqual(
            (result.exit_code, result.stdout, result.stderr), (0, "ready\n", ""), result
        )
        self.assertEqual(seen, ["started"])
        self.assertEqual(runner.invoke(["run", "Ada"]).exit_code, 0)
        self.assertEqual(seen, ["started", "started", "Ada"])

    def test_default_is_root_only(self):
        seen = []

        def home():
            seen.append("home")

        def setup(limit: int = 2):
            seen.append(limit)

        child = hug.CLI("users", default=home)

        @child.cli
        def create():
            seen.append("create")

        app = hug.CLI(default=home, callback=setup)
        app.include(child)
        runner = hug.CliRunner(app)
        self.assertEqual(runner.invoke(["--limit", "bad"]).exit_code, 2)
        self.assertEqual(runner.invoke(["users"]).exit_code, 0)
        self.assertEqual(seen, [])
        self.assertEqual(runner.invoke(["--limit", "3"]).exit_code, 0)
        self.assertEqual(seen, [3, "home"])
        self.assertEqual(runner.invoke(["users", "create"]).exit_code, 0)
        self.assertEqual(seen, [3, "home", 2, "create"])

    def test_default_authority_and_failure(self):
        seen = []

        def home():
            seen.append("home")
            raise RuntimeError("private")

        def deny(request):
            seen.append("deny")
            return False

        denied = hug.CliRunner(hug.CLI(default=home, requires=deny)).invoke([])
        self.assertEqual(denied.exit_code, 1, denied)
        self.assertEqual(seen, ["deny"])
        app = hug.CLI(default=home)
        failure = hug.CliRunner(app).invoke([])
        self.assertEqual(failure.exit_code, 1, failure)
        self.assertNotIn("private", failure.stderr)
        self.assertEqual(seen, ["deny", "home"])
        hug.CLI(requires=deny).cli(home)
        self.assertEqual(hug.CliRunner(app).invoke([]).exit_code, 2)
        self.assertEqual(seen, ["deny", "home"])
        with self.assertRaises(ValueError):
            hug.CLI(default=home, require_command=True)
        with self.assertRaises(TypeError):
            hug.CLI(default=lambda name: name)

    def test_command_discovery_settings(self):
        seen = []
        child = hug.CLI("users")

        @child.cli
        def create():
            seen.append("create")

        @child.cli
        def createnew():
            seen.append("createnew")

        app = hug.CLI(
            callback=lambda: seen.append("setup"),
            completion=False,
            suggest_commands=False,
            require_command=True,
        )
        app.include(child)
        runner = hug.CliRunner(app)
        for args in ([], ["users"]):
            missing = runner.invoke(args)
            self.assertEqual(missing.exit_code, 2, missing)
            self.assertFalse(missing.stderr)
            self.assertIn("Usage:", missing.stdout)
            explicit = runner.invoke([*args, "--help"])
            self.assertEqual(explicit.exit_code, 0)
            self.assertEqual(missing.stdout, explicit.stdout)
            self.assertNotIn("--completion", explicit.stdout)
        for args in (["--completion", "bash"], ["users", "crate"], ["user"]):
            error = runner.invoke(args)
            self.assertEqual((error.exit_code, error.stdout), (2, ""), error)
            self.assertNotIn("Did you mean", error.stderr)
            self.assertNotIn("create", error.stderr)
        self.assertEqual(seen, [])
        self.assertEqual(runner.invoke(["users", "create"]).exit_code, 0)
        self.assertEqual(seen, ["setup", "create"])
        for key in ("suggest_commands", "completion", "require_command"):
            with self.assertRaises(TypeError):
                hug.CLI(**{key: 1})

    def test_typo_lists_matches_without_dispatch(self):
        group = hug.CLI()

        @group.cli
        def create():
            self.fail("must not autocorrect")

        @group.cli
        def createnew():
            self.fail("must not autocorrect")

        runner = hug.CliRunner(group)
        typo = runner.invoke(["crate"])
        self.assertEqual(typo.exit_code, 2)
        self.assertIn("Did you mean 'create' or 'createnew'?", typo.stderr)
        unknown = runner.invoke(["private"])
        self.assertNotIn("Did you mean", unknown.stderr)
        self.assertNotIn("private", unknown.stderr)

    def test_module_usage_and_explicit_script_names(self):
        with TemporaryDirectory() as tmp:
            package = Path(tmp, "tasks")
            package.mkdir()
            (package / "__init__.py").touch()
            source = """import hug
app = hug.CLI()
@app.cli
def start():
    raise AssertionError("help must not run the command")
if __name__ == "__main__":
    app()
"""
            (package / "tool.py").write_text(source)
            (package / "__main__.py").write_text("from .tool import app\napp()\n")
            for args, label in (
                (["-m", "tasks"], "python -m tasks"),
                (["-m", "tasks.tool"], "python -m tasks.tool"),
                (["tasks/tool.py"], "tool.py"),
            ):
                for command in ([], ["start"]):
                    result = subprocess.run(
                        [sys.executable, "-E", *args, *command, "--help"],
                        capture_output=True,
                        text=True,
                        cwd=tmp,
                        check=True,
                        timeout=10,
                    )
                    self.assertEqual(result.stderr, "")
                    self.assertIn(
                        "Usage: " + " ".join([label, *command]) + " [OPTIONS]",
                        result.stdout,
                    )

    def test_command_help_is_independent_of_python_documentation(self):
        app = hug.CLI(epilog="See the manual.")

        @app.cli(help="Public description.", epilog="Example command.")
        def create():
            """Private Python notes."""
            self.fail("Help must not run the handler")

        @app.cli
        def show():
            """Visible instructions.\fPrivate Python notes."""
            self.fail("Help must not run the handler")

        self.assertEqual(create.__doc__, "Private Python notes.")
        runner = hug.CliRunner(app)
        for args, expected, ending in (
            ([], "Public description.", "See the manual."),
            (["create"], "Public description.", "Example command."),
            (["show"], "Visible instructions.", "Show this help."),
        ):
            result = runner.invoke([*args, "--help"])
            self.assertEqual(result.exit_code, 0, result)
            self.assertIn(expected, result.stdout)
            self.assertNotIn("Private", result.stdout)
            self.assertTrue(result.stdout.rstrip().endswith(ending), result.stdout)
            self.assertFalse(result.stderr)
        with self.assertRaises(ValueError):
            hug.CLI(markup="html")
        with self.assertRaises(TypeError):
            app.cli(help=123)

    def test_markup_dependency_only_on_help(self):
        from unittest.mock import patch

        app = hug.CLI(markup="rich")

        @app.cli
        def greet():
            """[green]Welcome[/green]"""
            print("[literal]")

        with patch.dict(sys.modules, {"rich.console": None}):
            runner = hug.CliRunner(app)
            self.assertEqual(runner.invoke(["greet"]).stdout, "[literal]\n")
            result = runner.invoke(["greet", "--help"])
            self.assertEqual(result.exit_code, 2)
            self.assertIn("Install rich", result.stderr)
            self.assertFalse(result.stdout)

    def test_completion_skips_formatted_descriptions_without_rich(self):
        for mode in ("rich", "markdown"):
            app = hug.CLI(markup=mode)

            @app.cli
            def greet(name: str = "World"):
                """Welcome a visitor."""
                self.fail("completion ran the command")

            with patch.dict(sys.modules, {"rich.console": None}):
                for shell in ("bash", "fish", "zsh", "powershell"):
                    with self.subTest(mode=mode, shell=shell):
                        result = hug.test.invoke(
                            app, "--completion", shell, prog_name="example"
                        )
                        self.assertEqual(
                            (result.exit_code, result.stderr), (0, ""), result
                        )
                        self.assertIn("greet", result.stdout)
                        self.assertNotIn("Welcome a visitor", result.stdout)

    def test_run_rich_only_requires_rich_for_help(self):
        import io
        from contextlib import redirect_stderr, redirect_stdout

        calls = []

        def show(name: str):
            """[bold]Show[/bold] a name."""
            calls.append(name)
            print(name)

        with patch.dict(sys.modules, {"rich.console": None}):
            for args, status in ((["--help"], 2), (["[red]Ada[/red]"], 0)):
                out, err = io.StringIO(), io.StringIO()
                with (
                    patch.object(sys, "argv", ["sample.py", *args]),
                    redirect_stdout(out),
                    redirect_stderr(err),
                    self.assertRaises(SystemExit) as stopped,
                ):
                    hug.run_rich(show)
                self.assertEqual(stopped.exception.code, status)
                if status:
                    self.assertFalse(out.getvalue())
                    self.assertEqual(
                        err.getvalue(), "Install rich to render formatted help.\n"
                    )
                    self.assertEqual(calls, [])
                else:
                    self.assertEqual(out.getvalue(), "[red]Ada[/red]\n")
                    self.assertFalse(err.getvalue())
        self.assertEqual(calls, ["[red]Ada[/red]"])
        self.assertIn("[bold]Show[/bold]", hug.test.invoke(show, "--help").stdout)

    def test_rich_script_help_respects_existing_declarations(self):
        @hug.cli(markup="markdown")
        def markdown_report():
            self.fail("conflicting help ran the command")

        result = hug.test.invoke(markdown_report, rich_help=True)
        self.assertEqual(result.exit_code, 2)
        self.assertIn("Markdown", result.stderr)
        self.assertFalse(result.stdout)
        with self.assertRaises(TypeError):
            hug.run_rich(hug.CLI())
        with self.assertRaises(TypeError):
            hug.CliRunner(hug.CLI(), rich_help=True)
        with self.assertRaises(TypeError):
            hug.test.invoke(markdown_report, rich_help="yes")

    def test_rich_script_help_is_local_to_the_invocation(self):
        try:
            import rich.console  # noqa: F401
        except ImportError:
            self.skipTest("Install rich to test styled help")
        calls = []

        def report(name: str):
            r"""Show a [bold]report[/bold] for list\[str]."""
            calls.append(name)

        runner = hug.CliRunner(report, rich_help=True)
        help_result = runner.invoke(["--help"])
        self.assertEqual(help_result.exit_code, 0, help_result)
        self.assertIn("Show a report for list[str].", help_result.stdout)
        self.assertIn("[bold]report[/bold]", hug.test.invoke(report, "--help").stdout)
        self.assertEqual(runner.invoke([]).exit_code, 2)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["one"]).exit_code, 0)
        report("two")
        self.assertEqual(calls, ["one", "two"])

    def test_optional_rich_rendering(self):
        try:
            import rich.console  # noqa: F401
        except ImportError:
            self.skipTest("Install rich to test styled help")
        for mode, title in (
            ("rich", "[green]Create[/green]"),
            ("markdown", "**Create**"),
        ):
            app = hug.CLI(markup=mode, cli_help=title)

            @app.cli(help=title, epilog="Done :sparkles:")
            def create(
                name: Annotated[
                    str, hug.Argument("Person :sparkles:", metavar="[red]USER[/red]")
                ],
            ):
                self.fail("Help must not run the handler")

            runner = hug.CliRunner(app)
            listing = runner.invoke(["--help"])
            self.assertIn("create  Create", listing.stdout)
            result = runner.invoke(["create", "--help"])
            self.assertEqual(result.exit_code, 0, result)
            self.assertIn("Person ✨", result.stdout)
            self.assertIn("[red]USER[/red]", result.stdout)
            self.assertNotIn(title, result.stdout)
            self.assertNotIn("\x1b", result.stdout)
            self.assertTrue(result.stdout.rstrip().endswith("Done ✨"))

    def test_help_panels_and_deprecation(self):
        app = hug.CLI()
        calls = []

        @app.cli(panel="Maintenance", deprecated=True)
        def clean(
            target: Annotated[str, hug.Argument(panel="Files")],
            keep: Annotated[bool, hug.Option(panel="Files")] = False,
            secret: Annotated[bool, hug.Option(hidden=True, panel="Private")] = False,
        ):
            """Remove files."""
            calls.append(target)
            print(target)

        runner = hug.CliRunner(app)
        listing = runner.invoke(["--help"])
        self.assertIn(
            "Maintenance:\n  clean  (deprecated) Remove files.", listing.stdout
        )
        detail = runner.invoke(["clean", "--help"])
        self.assertIn("(deprecated)", detail.stdout)
        self.assertEqual(detail.stdout.count("Files:"), 1)
        files = detail.stdout.split("Files:")[1]
        self.assertIn("target", files)
        self.assertIn("--keep", files)
        self.assertNotIn("Private", detail.stdout)
        self.assertNotIn("secret", detail.stdout)
        self.assertFalse(detail.stderr or listing.stderr or calls)
        result = runner.invoke(["clean", "data"])
        self.assertEqual(result.stdout, "data\n")
        self.assertIn("deprecated", result.stderr)
        self.assertEqual(calls, ["data"])
        for marker in (hug.Option, hug.Argument, app.cli, hug.cli):
            with self.assertRaises(ValueError):
                marker(panel="Files\nInjected")

    def test_argument_docstrings(self):
        def greet(
            name: str, loud: Annotated[bool, hug.Option(help="Explicit")] = False
        ):
            """Greet a person.

            Args:
                name: Person to greet
                loud: From docstring
            """
            self.fail("Help must not run the function")

        result = hug.CliRunner(greet).invoke(["--help"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertIn("Greet a person.", result.stdout)
        self.assertRegex(result.stdout, r"name .*Person to greet")
        self.assertRegex(result.stdout, r"--loud .*Explicit")
        self.assertNotIn("From docstring", result.stdout)

        def example(name: str):
            """Args:
            name: Keep this
                and its continuation
            """

        self.assertIn(
            "and its continuation", hug.CliRunner(example).invoke(["--help"]).stdout
        )

    def test_explicit_module_guard_keeps_imports_inert(self):
        with TemporaryDirectory() as directory:
            script = Path(directory) / "hello.py"
            body = """import hug
from pathlib import Path

def greet(name: str):
    Path("called").touch()
    print(name)

"""

            def invoke(*args):
                return subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-c",
                        "import sys; sys.path.insert(0, '.'); " + args[0],
                        *args[1:],
                    ],
                    cwd=directory,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=10,
                )

            script.write_text(body + "hug.run_if_main(__name__, greet)")
            marker = Path(directory) / "called"
            imported = invoke(
                "import hello; assert 'hug._commands' not in sys.modules", "unused"
            )
            self.assertEqual(
                (imported.returncode, imported.stdout, imported.stderr), (0, "", "")
            )
            self.assertFalse(marker.exists())
            for args, status in (
                (("--help",), 0),
                ((), 2),
                (("--unknown",), 2),
                (("Ada",), 0),
            ):
                outputs = []
                for guard in (
                    'if __name__ == "__main__": hug.run(greet)',
                    "hug.run_if_main(__name__, greet)",
                ):
                    script.write_text(body + guard)
                    marker.unlink(missing_ok=True)
                    result = invoke(
                        'import runpy; runpy.run_module("hello", run_name="__main__", alter_sys=True)',
                        *args,
                    )
                    self.assertEqual(result.returncode, status, result)
                    self.assertEqual(marker.exists(), args == ("Ada",))
                    outputs.append((result.stdout, result.stderr))
                self.assertEqual(*outputs)
            self.assertEqual(outputs[0], ("Ada\n", ""))
            direct = invoke("import hello; assert hello.greet('Ben') is None")
            self.assertEqual(
                (direct.returncode, direct.stdout, direct.stderr), (0, "Ben\n", "")
            )

    def test_explicit_module_guard_checks_the_name_before_dispatch(self):
        class Pretender(str):
            def __eq__(self, other):
                raise AssertionError

        with self.assertRaisesRegex(TypeError, "__name__"):
            hug.run_if_main(Pretender("__main__"), self.fail)
        with self.assertRaisesRegex(TypeError, "function or a Group"):
            hug.run_if_main("__main__", object())
        app = hug.CLI()
        calls = []

        @app.cli
        def greet():
            calls.append("greet")

        self.assertIsNone(hug.run_if_main("hello", app))
        self.assertEqual(calls, [])
        with (
            patch.object(sys, "argv", ["hello.py", "greet"]),
            self.assertRaises(SystemExit) as stopped,
        ):
            hug.run_if_main("__main__", app)
        self.assertEqual(stopped.exception.code, 0)
        self.assertEqual(calls, ["greet"])

    def test_script(self):
        with TemporaryDirectory() as directory:
            script = Path(directory) / "hello.py"
            script.write_text("""import hug

def greet(name: str, loud: bool = False):
    print(name.upper() if loud else name)

if __name__ == "__main__":
    hug.run(greet)
""")

            def invoke(*args):
                return subprocess.run(
                    [sys.executable, "-I", *args],
                    cwd=directory,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=10,
                )

            imported = invoke(
                "-c", "import runpy; runpy.run_path('hello.py')['greet']('Ada')"
            )
            self.assertEqual(
                (imported.returncode, imported.stdout, imported.stderr),
                (0, "Ada\n", ""),
            )
            result = invoke(script, "Ada", "--loud")
            self.assertEqual(
                (result.returncode, result.stdout, result.stderr), (0, "ADA\n", "")
            )
            help_result = invoke(script, "--help")
            self.assertIn("Usage: hello.py [OPTIONS] {name}", help_result.stdout)
            self.assertNotIn("greet", help_result.stdout)
            missing = invoke(script)
            self.assertEqual((missing.returncode, missing.stdout), (2, ""))
            self.assertIn("name", missing.stderr)

    def test_variadic_paths_and_trailing_word(self):
        events = []

        def collect(files: list[Path], message: str, /, loud: bool = False):
            events.append((files, message, loud))

        runner = hug.CliRunner(collect)
        self.assertIn("{files}... {message}", runner.invoke(["--help"]).stdout)
        for argv in ([], ["alone"], ["--files=a", "message"]):
            self.assertEqual(runner.invoke(argv).exit_code, 2)
        self.assertEqual(events, [])
        result = runner.invoke(["a", "--loud", "--", "--file", "done"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(events, [([Path("a"), Path("--file")], "done", True)])

    def test_collection_validation_before_setup(self):
        from enum import StrEnum

        class Food(StrEnum):
            apple = "Apple"
            pear = "Pear"

        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def groceries(items: list[Food] = [Food.pear]):  # noqa: B006 - verify default isolation
            events.append(tuple(items))
            items.clear()

        @app.cli
        def pair(names: tuple[str, str] = ("private", "default"), /):
            events.append(names)

        runner = hug.CliRunner(app)
        help_text = runner.invoke(["pair", "--help"]).stdout
        self.assertIn("exactly 2 values", help_text)
        self.assertNotIn("private", help_text)
        for args in (
            ["pair", "only"],
            ["pair", "a", "b", "c"],
            ["groceries", "--items", "Other"],
        ):
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(events, [])
        for args in (
            ["pair"],
            ["pair", "Ada", "Jo"],
            ["groceries"],
            ["groceries"],
            ["groceries", "--items", "Apple", "--items", "Pear"],
        ):
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(
            events,
            [
                "setup",
                ("private", "default"),
                "setup",
                ("Ada", "Jo"),
                "setup",
                (Food.pear,),
                "setup",
                (Food.pear,),
                "setup",
                (Food.apple, Food.pear),
            ],
        )
        self.assertIs(events[-1][0], Food.apple)

    def test_option_checks_precede_setup(self):
        events = []

        def validate(value, *, name):
            events.append((name, value))
            if value is None:
                raise hug.CommandError("Choose a user.")
            if value == "private":
                raise ValueError("secret details")
            return value == "Camila"

        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def greet(user: Annotated[str | None, hug.Option(check=validate)] = None):
            events.append("handler")

        runner = hug.CliRunner(app)
        self.assertEqual(runner.invoke(["greet", "--help"]).exit_code, 0)
        self.assertEqual(
            runner.invoke(["--completion", "bash"], prog_name="users").exit_code, 0
        )
        self.assertEqual(events, [])
        for name in (None, "private", "other"):
            result = runner.invoke(["greet"] + (["--user", name] if name else []))
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("Invalid value for '--user'", result.stderr)
            self.assertNotIn("secret", result.stderr)
            if not name:
                self.assertIn("Choose a user.", result.stderr)
            self.assertEqual(events, [("user", name)])
            events.clear()
        self.assertEqual(runner.invoke(["greet", "--user", "Camila"]).exit_code, 0)
        self.assertEqual(events, [("user", "Camila"), "setup", "handler"])

    def test_function_completion_and_version(self):
        events = []

        def check(value):
            events.append(value)
            return True

        @hug.cli(version="Users 1.0")
        def users(
            name: Annotated[str, hug.Option(check=check, suggest=["Ada", "Lin"])],
        ):
            return name

        runner = hug.CliRunner(users)
        for shell in ("bash", "zsh", "fish", "powershell"):
            script = runner.invoke(["--completion", shell], prog_name="users")
            self.assertEqual(script.exit_code, 0, script)
            for word in ("--name", "--version", "Ada", "Lin"):
                self.assertIn(word, script.stdout)
        self.assertIn("--version", runner.invoke(["--help"]).stdout)
        for args in (["--version"], ["--name", "Jo", "--version"]):
            version = runner.invoke(args)
            self.assertEqual((version.exit_code, version.stdout), (0, "Users 1.0\n"))
        for args in (
            ["--version", "--unknown=private"],
            ["--name", "--version"],
            ["--version", "--name"],
            ["--", "--version"],
        ):
            bad = runner.invoke(args)
            self.assertEqual((bad.exit_code, bad.stdout), (2, ""), bad)
            self.assertNotIn("private", bad.stderr)
        self.assertEqual(events, [])
        self.assertEqual(runner.invoke(["--name=--version"]).stdout, "--version\n")
        self.assertEqual(events.pop(), "--version")
        self.assertEqual(runner.invoke(["--name", "Jo"]).stdout, "Jo\n")
        self.assertEqual(events, ["Jo"])
        with self.assertRaises(ValueError):
            hug.Option(suggest=["word with spaces"])

    def test_version_checks_only_explicit_preceding_options_in_input_order(self):
        calls = []

        def check(value, *, name):
            calls.append((name, value))
            if value == "reject":
                raise hug.CommandError("Not allowed")
            if value == "private":
                raise ValueError("private")

        def authorize(request):
            calls.append("authorize")
            return True

        @hug.cli(version="Teams 1", requires=authorize)
        @hug.option("team", "-t", "--team-id", check=check, check_before_version=True)
        @hug.option("region", check=check, check_before_version=True)
        @hug.option("note", check=check)
        def show(
            team: str, region: str = "a", note: str = "none", verbose: bool = False
        ):
            calls.append("handler")

        runner = hug.CliRunner(show)
        for args, expected in (
            (["--version"], []),
            (["--version", "--team-id", "reject"], []),
            (["--note", "reject", "--version"], []),
            (["-tfirst", "--version", "--region", "reject"], [("team", "first")]),
            (
                ["--region=before", "--team-id=x=y", "--version"],
                [("region", "before"), ("team", "x=y")],
            ),
            (["-t=--version", "--version"], [("team", "--version")]),
        ):
            with self.subTest(args=args):
                calls.clear()
                result = runner.invoke(args, default_map={"region": "reject"})
                self.assertEqual(
                    (result.exit_code, result.stdout, result.stderr),
                    (0, "Teams 1\n", ""),
                )
                self.assertEqual(calls, expected)

        for word in ("reject", "private"):
            calls.clear()
            result = runner.invoke(["-t", word, "--version"])
            self.assertEqual((result.exit_code, result.stdout), (2, ""))
            self.assertEqual(calls, [("team", word)])
            self.assertNotIn("private", result.stderr)
            if word == "reject":
                self.assertIn("Not allowed", result.stderr)

        calls.clear()
        for tail in (
            ["--bad"],
            ["--region"],
            ["--team-id=again"],
            ["--help"],
            ["--", "extra"],
        ):
            result = runner.invoke(["-t", "first", "--version", *tail])
            self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(runner.invoke(["--help"]).exit_code, 0)
        self.assertEqual(runner.invoke(["--completion", "bash"]).exit_code, 0)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["-t", "ok"]).exit_code, 0)
        self.assertEqual(
            calls,
            [("team", "ok"), ("region", "a"), ("note", "none"), "authorize", "handler"],
        )
        calls.clear()
        show("reject")
        self.assertEqual(calls, ["handler"])

    def test_version_check_requires_explicit_public_text(self):
        with self.assertRaises(TypeError):
            hug.Option(check_before_version=0)
        with self.assertRaises(ValueError):
            hug.Option(check_before_version=True)
        for index, (kind, settings, version) in enumerate(
            (
                (str, {}, None),
                (int, {}, "1"),
                (Literal["yes", "no"], {}, "1"),
                (str, {"prompt": True}, "1"),
                (str, {"env": "TEAM"}, "1"),
                (str, {"hidden": True}, "1"),
                (str, {"names": ("--api-key",)}, "1"),
            )
        ):

            @hug.cli(f"invalid-version-{index}", version=version)
            def show(
                team: Annotated[
                    kind, hug.Option(check=bool, check_before_version=True, **settings)
                ],
            ):
                self.fail("Invalid command ran")

            result = hug.CliRunner(show).invoke(["--help"])
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("check_before_version", result.stderr)

    def test_argument_check_and_option_date(self):
        from datetime import datetime

        seen = []

        def check(value):
            seen.append(value)
            return value == "Jo"

        def greet(
            name: Annotated[str, hug.Argument(check=check, suggest=["Jo", "Jane"])],
            day: Annotated[datetime, hug.Option(formats=("%d/%m/%Y",))],
        ):
            return f"{name} {day.date()}"

        runner = hug.CliRunner(greet)
        script = runner.invoke(["--completion", "bash"], prog_name="greet")
        self.assertIn('"positional": [["Jo", "Jane"]]', script.stdout)
        self.assertEqual(runner.invoke(["--help"]).exit_code, 0)
        self.assertEqual(seen, [])
        result = runner.invoke(["Mo", "--day", "29/02/2024"])
        self.assertEqual(result.exit_code, 2, result)
        self.assertIn("Invalid value for 'name'", result.stderr)
        result = runner.invoke(["Jo", "--day", "29/02/2024"])
        self.assertEqual(result.stdout, "Jo 2024-02-29\n")
        self.assertEqual(seen, ["Mo", "Jo"])

    def test_counted_flags(self):
        events = []

        def show(
            message: str,
            verbose: Annotated[int, hug.Option("-v", count=True, env="LEVEL")] = 0,
            quiet: Annotated[bool, hug.Option("-q")] = False,
            name: Annotated[str, hug.Option("-n")] = "",
        ):
            events.append((message, verbose, quiet, name))

        runner = hug.CliRunner(show)
        for argv in (
            ["-v=1", "x"],
            ["--verbose=3", "x"],
            ["-v3", "x"],
            ["-v", "-n", "-v", "x", "y"],
        ):
            self.assertEqual(runner.invoke(argv).exit_code, 2)
        self.assertEqual(events, [])
        self.assertIn("repeat", runner.invoke(["--help"]).stdout)
        for argv in (["ok"], ["-qvvnAda", "hi", "--verbose"], ["-v", "--", "-v"]):
            result = runner.invoke(argv, env={"LEVEL": "7"})
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(
            events, [("ok", 7, False, ""), ("hi", 3, True, "Ada"), ("-v", 1, False, "")]
        )

    def test_required_and_bounded_counts(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def report(
            verbose: Annotated[int, hug.Option("-v", count=True), hug.Range(gt=0)],
            quiet: Annotated[
                int, hug.Range(ge=0, lt=4), hug.Option("-q", count=True, env="QUIET")
            ] = 0,
        ):
            events.append((verbose, quiet))

        runner = hug.CliRunner(app)
        result = runner.invoke(["report", "--help"])
        self.assertIn("0<x", result.stdout)
        self.assertIn("[required]", result.stdout)
        self.assertIn("0<=x<4", result.stdout)
        self.assertIn("repeat to increase", result.stdout)
        for args, level, message in (
            ([], None, "Missing option"),
            (["-q"], None, "--verbose"),
            (["-vqqqq"], None, "less than 4"),
            (["--verbose=1"], None, "takes no value"),
            (["-v"], "-1", "greater than or equal to 0"),
            (["--verbose"], "4", "less than 4"),
        ):
            result = runner.invoke(["report", *args], env={"QUIET": level})
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertIn(message, result.stderr)
        self.assertEqual(events, [])
        for args, level in ((["-v"], None), (["-vvqqq"], "4"), (["--verbose"], "2")):
            result = runner.invoke(["report", *args], env={"QUIET": level})
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(events, ["setup", (1, 0), "setup", (2, 3), "setup", (1, 2)])
        report(3)
        self.assertEqual(events[-1], (3, 0))

    def test_root_count(self):
        events = []

        def setup(verbose: Annotated[int, hug.Option("-v", count=True)] = 0):
            events.append(verbose)

        app = hug.CLI(callback=setup)

        @app.cli
        def show():
            events.append("show")

        runner = hug.CliRunner(app)
        self.assertEqual(runner.invoke(["-vv", "show", "--help"]).exit_code, 0)
        self.assertEqual(events, [])
        self.assertEqual(runner.invoke(["-vv", "show"]).exit_code, 0)
        self.assertEqual(events, [2, "show"])

    def test_explicit_date_formats(self):
        from datetime import datetime

        events = []

        def display(
            day: Annotated[datetime, hug.Argument(formats=("%Y-%m-%d", "%m/%d/%Y"))],
        ):
            events.append(day)

        runner = hug.CliRunner(display)
        self.assertIn("%m/%d/%Y", runner.invoke(["--help"]).stdout)
        for value in ("02/30/2024", "2024-02-01T01:02:03", "secret"):
            result = runner.invoke([value])
            self.assertEqual(result.exit_code, 2)
            self.assertNotIn(value, result.stderr)
        self.assertEqual(events, [])
        for value in ("2024-02-29", "02/29/2024"):
            self.assertEqual(runner.invoke([value]).exit_code, 0)
        self.assertEqual(events, [datetime(2024, 2, 29)] * 2)

    def test_path_preflight_before_setup(self):
        from unittest.mock import patch

        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def edit(
            config: Annotated[
                Path,
                hug.Option(
                    path="file", exists=True, readable=True, writable=True, resolve=True
                ),
            ],
        ):
            events.append(config)

        runner = hug.CliRunner(app)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "example.txt"
            args = ["edit", "--config", str(path)]
            self.assertEqual(runner.invoke(args).exit_code, 2)
            path.write_text("original")
            with patch("os.access", return_value=False) as access:
                self.assertEqual(runner.invoke(["edit", "--help"]).exit_code, 0)
                access.assert_not_called()
                self.assertEqual(runner.invoke(args).exit_code, 2)
            self.assertEqual(events, [])
            result = runner.invoke(["edit", "--config", "example.txt"], cwd=directory)
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(events, ["setup", path.resolve()])
            self.assertEqual(path.read_text(), "original")

    def test_each_invalid_field_gets_one_diagnostic_line(self):
        def quote(account: int, age: int):
            self.fail("Invalid input reached the handler")

        runner = hug.CliRunner(quote)
        result = runner.invoke(["bad", "bad"])
        self.assertEqual(result.exit_code, 2)
        first, second = result.stderr.splitlines()
        self.assertIn("account / invalid_integer", first)
        self.assertIn("age / invalid_integer", second)
        forged = runner.invoke(["--unknown\nage / invalid_integer"])
        self.assertEqual(forged.exit_code, 2)
        self.assertEqual(len(forged.stderr.splitlines()), 1)
        self.assertIn(r"\x0a", forged.stderr)

    def test_control_characters_are_data(self):
        events = []

        def echo(text: str):
            events.append(text)
            print(text, end="")

        runner = hug.CliRunner(echo)
        raw = "日本\x1b[2J\x9b\t\r\n\x7f"
        escaped = r"日本\x1b[2J\x9b\x09\x0d\x0a\x7f"
        error = runner.invoke(["--input-" + raw + "=private"])
        self.assertEqual((error.exit_code, error.stdout), (2, ""))
        self.assertIn("--input-" + escaped, error.stderr)
        self.assertNotIn("private", error.stderr)
        self.assertEqual(events, [])
        self.assertEqual(runner.invoke([raw]).stdout, raw)
        self.assertEqual(events, [raw])

        def reject():
            raise hug.console.CommandError(raw)

        self.assertEqual(hug.CliRunner(reject).invoke([]).stderr, f"Error: {escaped}\n")

    def test_typed_words(self):
        from ipaddress import IPv4Network

        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def show(network: IPv4Network, data: bytes):
            events.append((network, data))

        runner = hug.CliRunner(app)
        result = runner.invoke(["show", "private-data", "word"])
        self.assertEqual(result.exit_code, 2)
        self.assertNotIn("private-data", result.stderr)
        self.assertEqual(events, [])
        result = runner.invoke(["show", "192.0.2.0/24", "café"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(
            events, ["setup", (IPv4Network("192.0.2.0/24"), "café".encode())]
        )

    def test_list_default_repair_preserves_the_declared_item_type(self):
        events = []
        for item, word, expected in (
            (str, "word", "word"),
            (int, "17", 17),
            (float, "2.5", 2.5),
            (bool, "yes", True),
        ):
            with self.subTest(item=item):

                def invalid(tags: list[item] = []):  # noqa: B006 - rejected declaration
                    self.fail("invalid default reached the handler")

                result = hug.test.invoke(invalid, "--help")
                self.assertEqual(result.exit_code, 2, result)
                self.assertIn(
                    f"tags: list[{item.__name__}] | None = None", result.stderr
                )
                self.assertIn(f"tags: tuple[{item.__name__}, ...] = ()", result.stderr)

                def immutable(tags: tuple[item, ...] = ()):
                    events.append(tags)

                for args, values in (
                    ((), ()),
                    (("--tags", word, "--tags", word), (expected, expected)),
                ):
                    result = hug.test.invoke(immutable, *args)
                    self.assertEqual(result.exit_code, 0, result)
                    self.assertEqual(events.pop(), values)
                immutable()
                self.assertEqual(events.pop(), ())

                def repaired(tags: list[item] | None = None):
                    events.append(tags)

                self.assertEqual(hug.test.invoke(repaired).exit_code, 0)
                self.assertEqual(
                    hug.test.invoke(repaired, "--tags", word, "--tags", word).exit_code,
                    0,
                )
                self.assertEqual(events.pop(), [expected, expected])
                self.assertIsNone(events.pop())

    def test_typed_list_repair_keeps_fallback_private(self):
        def invalid(tags: list[str] = ["private-fallback"]):  # noqa: B006
            self.fail("invalid default reached the handler")

        def repaired(tags: tuple[str, ...] = ("private-fallback",)):
            return ", ".join(tags)

        for args in ((), ("--tags", "one"), ("--help",), ("--completion", "bash")):
            result = hug.test.invoke(invalid, *args)
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("tags: tuple[str, ...]", result.stderr)
            self.assertNotIn("private-fallback", result.stdout + result.stderr)
        for args in (("--help",), ("--completion", "bash")):
            result = hug.test.invoke(repaired, *args)
            self.assertEqual(result.exit_code, 0, result)
            self.assertNotIn("private-fallback", result.stdout + result.stderr)
        self.assertEqual(hug.test.invoke(repaired).stdout, "private-fallback\n")
        self.assertEqual(hug.test.invoke(repaired, "--tags", "new").stdout, "new\n")
        self.assertEqual(repaired(), "private-fallback")

    def test_untyped_list_default_diagnostic_keeps_contents_private(self):
        for default in ([], [1], [[1, "private-default"]]):

            def show(tags=default):
                self.fail("invalid default reached the handler")

            for args in ((), ("--tags", "17"), ("--help",), ("--completion", "bash")):
                result = hug.test.invoke(show, *args)
                self.assertEqual(result.exit_code, 2, result)
                self.assertEqual(result.stdout, "")
                self.assertIn("mutable list default", result.stderr)
                self.assertIn("tags: list[str] | None = None", result.stderr)
                self.assertNotIn("private-default", result.stderr)

    def test_infer_immutable_tuple_columns_from_public_defaults(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def show(pair=(1, "private-default")):
            events.append(pair)

        runner = hug.CliRunner(app)
        help_result = runner.invoke(["show", "--help"])
        self.assertEqual(help_result.exit_code, 0, help_result)
        self.assertIn("exactly 2", help_result.stdout)
        self.assertNotIn("private-default", help_result.stdout)
        for args in (["--pair", "x", "word"], ["--pair", "2"]):
            result = runner.invoke(["show", *args])
            self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(events, [])
        self.assertEqual(runner.invoke(["show"]).exit_code, 0)
        self.assertEqual(runner.invoke(["show", "--pair", "2", "word"]).exit_code, 0)
        show()
        self.assertEqual(
            events,
            [
                "setup",
                (1, "private-default"),
                "setup",
                (2, "word"),
                (1, "private-default"),
            ],
        )

        def flags(settings=(False, 0.5, "hello")):
            events.append(settings)

        self.assertEqual(
            hug.test.invoke(flags, "--settings", "yes", "1.5", "ok").exit_code, 0
        )
        self.assertEqual(events[-1], (True, 1.5, "ok"))
        for default in ((), (object(),), ([],), [1]):

            def unsupported(value=default):
                self.fail("unsupported inference reached handler")

            self.assertEqual(hug.test.invoke(unsupported).exit_code, 2)

    def test_datetime_opt_in_keeps_local_datetime_strict(self):
        from datetime import datetime

        calls = []

        def local(day: datetime):
            calls.append(day)

        def show(day: hug.PydanticDatetime):
            calls.append(day)

        self.assertEqual(hug.test.invoke(local, "2024-02-29").exit_code, 2)
        with patch.dict(sys.modules, {"pydantic": None}):
            help_result = hug.test.invoke(show, "--help")
            self.assertIn("<datetime>", help_result.stdout)
            result = hug.test.invoke(show, "private-date")
            self.assertEqual(result.exit_code, 2)
            self.assertIn("install Pydantic 2", result.stderr)
            self.assertNotIn("private-date", result.stderr)
        self.assertEqual(calls, [])
        show(datetime(2024, 2, 29))
        self.assertEqual(calls, [datetime(2024, 2, 29)])

    def test_pydantic_datetime_validation_and_typed_defaults(self):
        from datetime import UTC, datetime

        try:
            from pydantic import TypeAdapter
        except ImportError:
            self.skipTest("requires Pydantic 2")

        calls = []
        app = hug.CLI(callback=lambda: calls.append("setup"))

        @app.cli
        def show(day: hug.PydanticDatetime):
            calls.append(day)

        runner = hug.CliRunner(app)
        with patch.object(TypeAdapter, "validate_python", side_effect=AssertionError):
            self.assertIn("<datetime>", runner.invoke(["show", "--help"]).stdout)
        for word in ("private-date", "2023-02-29"):
            result = runner.invoke(["show", word])
            self.assertEqual(result.exit_code, 2)
            self.assertIn("Invalid value for 'day'", result.stderr)
            self.assertNotIn(word, result.stderr)
        self.assertEqual(calls, [])
        for word, expected in (
            ("2024-02-29", datetime(2024, 2, 29)),
            ("0", datetime(1970, 1, 1, tzinfo=UTC)),
            ("1970-01-01T00:00:00Z", datetime(1970, 1, 1, tzinfo=UTC)),
        ):
            result = runner.invoke(["show", word])
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(calls[-2:], ["setup", expected])

        def schedule(day: hug.PydanticDatetime):
            calls.append(day)

        value = datetime(2024, 2, 29, 12, 34)
        self.assertEqual(
            hug.test.invoke(schedule, default_map={"day": value}).exit_code, 0
        )
        self.assertIs(calls[-1], value)

    def test_constrained_uuid_checks_supplied_and_default_values_before_setup(self):
        from uuid import UUID

        try:
            from pydantic import UUID4, TypeAdapter
        except ImportError:
            self.skipTest("requires Pydantic 2")

        calls = []
        valid = UUID("d48edaa6-871a-4082-a196-4daab372d4a1")
        wrong = UUID("f47ac10b-58cc-11cf-a447-001122334455")
        app = hug.CLI(callback=lambda: calls.append("setup"))

        @app.cli
        def show(user_id: UUID4):
            calls.append(user_id)

        runner = hug.CliRunner(app)
        with patch.object(TypeAdapter, "validate_python", side_effect=AssertionError):
            self.assertIn("UUID4", runner.invoke(["show", "--help"]).stdout)
        for word in (str(wrong), "private-input"):
            denied = runner.invoke(["show", word])
            self.assertEqual(denied.exit_code, 2)
            self.assertIn("Invalid value for 'user_id'", denied.stderr)
            self.assertNotIn(word, denied.stderr)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["show", str(valid)]).exit_code, 0)
        self.assertEqual(calls, ["setup", valid])

        def lookup(user_id: UUID4 = wrong):
            calls.append(user_id)

        invalid = hug.test.invoke(lookup)
        self.assertEqual(invalid.exit_code, 2)
        self.assertIn("--user-id", invalid.stderr)
        self.assertEqual(calls, ["setup", valid])
        self.assertEqual(
            hug.test.invoke(lookup, default_map={"user_id": valid}).exit_code, 0
        )
        self.assertEqual(calls, ["setup", valid, valid])

    def test_constrained_paths_keep_types_and_never_create_the_target(self):
        try:
            from pydantic import DirectoryPath, FilePath, NewPath, TypeAdapter
        except ImportError:
            self.skipTest("requires Pydantic 2")

        seen = []
        app = hug.CLI(callback=lambda: seen.append("setup"))

        @app.cli
        def backup(config: FilePath, source: DirectoryPath, output: NewPath):
            seen.append((config, source, output))

        with TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "private-config"
            config.write_text("unchanged")
            target = root / "new"
            runner = hug.CliRunner(app)
            with patch.object(
                TypeAdapter, "validate_python", side_effect=AssertionError
            ):
                help_text = runner.invoke(["backup", "--help"]).stdout
                for label in ("FilePath", "DirectoryPath", "NewPath"):
                    self.assertIn(label, help_text)
                script = runner.invoke(["--completion", "bash"], prog_name="archive")
                self.assertEqual(script.exit_code, 0, script)
                self.assertIn('["/"]', script.stdout)
            for paths, key in (
                ((root, root, target), "config"),
                ((config, config, target), "source"),
                ((config, root, config), "output"),
                ((config, root, target / "child"), "output"),
            ):
                result = runner.invoke(["backup", *map(str, paths)])
                self.assertEqual(result.exit_code, 2, result)
                self.assertIn(f"Invalid value for '{key}'", result.stderr)
                self.assertNotIn(directory, result.stderr)
                self.assertEqual(result.stdout, "")
            self.assertEqual(seen, [])
            result = runner.invoke(["backup", str(config), str(root), str(target)])
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(seen, ["setup", (config, root, target)])
            self.assertEqual(list(root.iterdir()), [config])
            self.assertEqual(config.read_text(), "unchanged")

    def test_optional_validator(self):
        try:
            from pydantic import AfterValidator
        except ImportError:
            self.skipTest("requires Pydantic 2")

        events = []

        def normalize(word):
            events.append("validate")
            if word == "bad":
                raise ValueError("private error")
            return word.upper()

        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def show(word: Annotated[str, AfterValidator(normalize)]):
            events.append(word)

        runner = hug.CliRunner(app)
        self.assertEqual(runner.invoke(["show", "--help"]).exit_code, 0)
        self.assertEqual(events, [])
        failed = runner.invoke(["show", "bad"])
        self.assertEqual(failed.exit_code, 2)
        self.assertNotIn("private", failed.stderr)
        self.assertEqual(events, ["validate"])
        self.assertEqual(runner.invoke(["show", "ok"]).exit_code, 0)
        self.assertEqual(events, ["validate", "validate", "setup", "OK"])

    def test_negative_short_flag(self):
        events = []

        def action(
            force: Annotated[bool, hug.Option("-f", negative="-F")] = True,
            verbose: Annotated[bool, hug.Option("-v")] = False,
        ):
            events.append((force, verbose))

        runner = hug.CliRunner(action)
        for flag in ("--force", "--no-force", "-f", "-F"):
            self.assertIn(flag, runner.invoke(["--help"]).stdout)
            self.assertEqual(runner.invoke([flag]).exit_code, 0)
        self.assertEqual(runner.invoke(["-Fv"]).exit_code, 0)
        for args in (["-Ff"], ["-F=true"], ["--no-force", "-F"]):
            self.assertEqual(runner.invoke(args).exit_code, 2)
        self.assertEqual(events, [(True, False), (False, False)] * 2 + [(False, True)])
        with self.assertRaises(ValueError):
            hug.Option(negative="-h")

    def test_required_boolean_prompt(self):
        calls = []
        app = hug.CLI(callback=lambda: calls.append("setup"))

        @app.cli
        def remove(force: Annotated[bool, hug.Option(prompt="Delete?", short="-f")]):
            calls.append(force)

        runner = hug.CliRunner(app)
        with patch.dict("os.environ", {}, clear=True):
            help_text = runner.invoke(["remove", "--help"]).stdout
            self.assertIn("--force / --no-force [required]", help_text)
            for args in (
                ["--no-input", "remove"],
                ["remove", "--force=false"],
                ["remove", "--force", "--no-force"],
            ):
                self.assertEqual(runner.invoke(args, input="y\n").exit_code, 2)
            self.assertEqual(runner.invoke(["remove"]).exit_code, 2)
            with self.assertRaises(TypeError):
                remove()
            self.assertEqual(calls, [])
            for args, answer, expected in (
                (["--no-force"], "y", False),
                (["--force"], "n", True),
                (["-f"], "n", True),
                ([], "n", False),
                ([], "y", True),
            ):
                result = runner.invoke(["remove", *args], input=answer + "\n")
                self.assertEqual(result.exit_code, 0, result.stderr)
                self.assertEqual("Delete?" in result.stderr, not args)
                self.assertEqual(calls, ["setup", expected])
                calls.clear()

        def conflict(
            force: Annotated[bool, hug.Option(prompt="Delete?")], no_force: str = ""
        ):
            calls.append(force)

        result = hug.CliRunner(conflict).invoke(["--no-force"])
        self.assertEqual(result.exit_code, 2)
        self.assertIn("Conflicting option --no-force", result.stderr)
        self.assertEqual(calls, [])

        app = hug.CLI(callback=remove)

        @app.cli
        def submit():
            calls.append("submit")

        runner = hug.CliRunner(app)
        for flag, expected in (("--force", True), ("--no-force", False)):
            result = runner.invoke([flag, "submit"])
            self.assertEqual(result.exit_code, 0, result.stderr)
            self.assertEqual(calls, [expected, "submit"])
            calls.clear()

    def test_boolean_prompt(self):
        from unittest.mock import patch

        events = []

        def remove(force: Annotated[bool, hug.Option(prompt="Delete?")] = False):
            if force:
                events.append("removed")

        runner = hug.CliRunner(remove)
        with patch.dict("os.environ", {}, clear=True):
            for answer in ("", "\n", "maybe\n", "y --other\n"):
                self.assertEqual(runner.invoke([], input=answer).exit_code, 2)
            for answer in ("n", "No", "false"):
                result = runner.invoke([], input=answer + "\n")
                self.assertEqual(result.exit_code, 0)
                self.assertIn("Delete? [y/n]:", result.stderr)
            self.assertEqual(events, [])
            for answer in ("y", "YES", "true"):
                self.assertEqual(runner.invoke([], input=answer + "\n").exit_code, 0)
            result = runner.invoke(["--force"], input="n\n")
            self.assertEqual((result.exit_code, result.stderr), (0, ""))
            self.assertEqual(events, ["removed"] * 4)

    def test_runner(self):
        calls = []

        async def greet(name: Annotated[str, hug.Option(prompt="Name")]):
            calls.append(name)
            if name == "private":
                raise PermissionError("hidden")
            if name == "exit":
                raise hug.Exit(6)
            return name

        runner = hug.CliRunner(greet)
        self.assertEqual(runner.invoke(["--help"]).exit_code, 0)
        self.assertEqual(runner.invoke(["--bad"]).exit_code, 2)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke([], input="Ada\n").exit_code, 0)
        denied = runner.invoke(["--name", "private"])
        self.assertEqual(denied.exit_code, 1)
        self.assertNotIn("hidden", denied.stderr)
        self.assertEqual(runner.invoke(["--name", "exit"]).exit_code, 6)
        self.assertEqual(calls, ["Ada", "private", "exit"])

    def test_declared_policy(self):
        @hug.cli(output="json")
        def data():
            print("progress")
            return 123

        result = hug.CliRunner(data).invoke([])
        self.assertEqual((result.stdout, result.stderr), ("123\n", "progress\n"))

    def test_plain_print_with_declaration(self):
        @hug.cli()
        def hello():
            print("Hello")

        result = hug.CliRunner(hello).invoke([])
        self.assertEqual(
            (result.exit_code, result.stdout, result.stderr), (0, "Hello\n", "")
        )

    def test_group_policy(self):
        events = []
        app = hug.Group(callback=lambda: events.append("setup"))

        @app.cli
        def action():
            events.append("call")

        self.assertEqual(hug.CliRunner(action).invoke([]).exit_code, 2)
        self.assertEqual(events, [])
        self.assertEqual(hug.CliRunner(app).invoke(["action"]).exit_code, 0)
        self.assertEqual(events, ["setup", "call"])

    def test_positional_defaults_and_environment(self):
        calls = []

        def greet(
            name: Annotated[
                str, hug.Argument(env=("TEST_HUG_PRIMARY", "TEST_HUG_OTHER"))
            ] = "World",
            /,
            *,
            loud: bool = False,
        ):
            calls.append(name)
            return name.upper() if loud else name

        runner = hug.CliRunner(greet)
        env = {"TEST_HUG_PRIMARY": "Ada", "TEST_HUG_OTHER": "Lin"}
        help_result = runner.invoke(["--help"], env=env)
        self.assertIn("[name]", help_result.stdout)
        self.assertNotIn("Ada", help_result.stdout)
        self.assertNotIn("--name", help_result.stdout)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["--name", "Joe"]).exit_code, 2)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["--loud", "Joe"], env=env).stdout, "JOE\n")
        self.assertEqual(runner.invoke([], env=env).stdout, "Ada\n")
        env["TEST_HUG_PRIMARY"] = None
        self.assertEqual(runner.invoke([], env=env).stdout, "Lin\n")
        env["TEST_HUG_OTHER"] = "--loud"
        self.assertEqual(runner.invoke([], env=env).stdout, "--loud\n")
        env["TEST_HUG_OTHER"] = None
        self.assertEqual(runner.invoke([], env=env).stdout, "World\n")
        self.assertEqual(greet(), "World")

    def test_optional_positionals_and_explicit_option(self):
        app = hug.Group()

        @app.cli
        def quote(quantity: int = 1, /, price: int = 2):
            return quantity * price

        runner = hug.CliRunner(app)
        for args, total in [
            ([], 2),
            (["3"], 6),
            (["--price", "4", "3"], 12),
            (["3", "--price", "4"], 12),
        ]:
            result = runner.invoke(["quote", *args])
            self.assertEqual(result.stdout, f"{total}\n", result)
        for args in (["bad"], ["2", "3"], ["--quantity", "2"]):
            self.assertEqual(runner.invoke(["quote", *args]).exit_code, 2)

    def test_hidden_commands_omit_discovery_but_keep_checks(self):
        events = []
        app = hug.CLI()

        @app.cli
        def public():
            events.append("public")

        def deny(request):
            events.append("deny")
            return False

        @app.cli(hidden=True, aliases=("concealed",), requires=deny)
        def classified():
            """Private operation."""
            events.append("classified")

        child = hug.CLI(hidden=True, cli_help="Maintenance operations")

        @child.cli
        def inspect_logs():
            events.append("inspect")

        @child.cli(hidden=True)
        def erase():
            events.append("erase")

        app.include(child, name="admin")
        runner = hug.CliRunner(app)
        for argv in (
            [],
            ["--help"],
            ["classifie"],
            ["conceale"],
            ["admi"],
            ["--completion", "bash"],
        ):
            result = runner.invoke(argv, prog_name="example")
            self.assertEqual(
                result.exit_code,
                2 if argv and not argv[0].startswith("--") else 0,
                result,
            )
            output = result.stdout + result.stderr
            self.assertIn("public", output)
            for word in (
                "classified",
                "concealed",
                "admin",
                "inspect_logs",
                "erase",
                "Maintenance",
            ):
                self.assertNotIn(word, output)
        help_text = runner.invoke(["admin", "--help"]).stdout
        self.assertIn("inspect_logs", help_text)
        self.assertNotIn("erase", help_text)
        self.assertIn(
            "Private operation.", runner.invoke(["classified", "--help"]).stdout
        )
        self.assertEqual(events, [])
        self.assertEqual(runner.invoke(["concealed"]).exit_code, 1)
        self.assertEqual(events, ["deny"])
        self.assertEqual(runner.invoke(["admin", "inspect_logs"]).exit_code, 0)
        self.assertEqual(runner.invoke(["admin", "erase"]).exit_code, 0)
        self.assertEqual(events, ["deny", "inspect", "erase"])

    def test_usage_label_and_runner_name_follow_the_nearest_override(self):
        app = hug.CLI(options_metavar="[options]")

        @app.cli
        def inherited():
            self.fail("help must not dispatch")

        @app.cli(options_metavar="[OPTS]")
        def custom():
            self.fail("help must not dispatch")

        runner = hug.CliRunner(app, prog_name="tool")
        first = runner.invoke("inherited --help")
        self.assertIn("Usage: tool inherited [options]", first.stdout)
        override = runner.invoke("custom --help", prog_name="alternate")
        self.assertIn("Usage: alternate custom [OPTS]", override.stdout)
        self.assertIn(
            "Usage: tool custom [OPTS]", runner.invoke("custom --help").stdout
        )
        for label in (" ", "BAD\nLABEL", "\x1b[31m", 5):
            with self.assertRaises(ValueError):
                app.cli(options_metavar=label)

    def test_group_summary_and_usage_label(self):
        app = hug.CLI(options_metavar="[GLOBAL]")
        users = hug.CLI(
            "users",
            short_help="Manage accounts",
            cli_help="Longer explanation.",
            options_metavar="[OPTS]",
        )

        @users.cli
        def show():
            self.fail("help invoked the handler")

        app.include(users)
        top = hug.test.invoke(app, "--help")
        self.assertIn("[GLOBAL] COMMAND", top.stdout)
        self.assertIn("users  Manage accounts", top.stdout)
        self.assertNotIn("Longer explanation.", top.stdout)
        child = hug.test.invoke(app, "users", "--help")
        self.assertIn("users [OPTS] COMMAND", child.stdout)
        leaf = hug.test.invoke(app, "users", "show", "--help")
        self.assertIn("users show [OPTS]", leaf.stdout)
        self.assertIn("Longer explanation.", child.stdout)
        self.assertNotIn("Manage accounts", child.stdout)
        with self.assertRaises(ValueError):
            hug.CLI(short_help="unsafe\ntext")
        with self.assertRaises(ValueError):
            hug.CLI(options_metavar="\x1b[31m")
        with self.assertRaises(TypeError):
            hug.CLI(hidden="false")
        with self.assertRaises(TypeError):
            app.cli(hidden=1)

    def test_nested_group_help(self):
        calls = []
        app = hug.Group()
        team = hug.Group("team", cli_help="Manage team.\nSecond line.")
        people = hug.Group(
            cli_help="Find people.", callback=lambda: calls.append("setup")
        )

        @people.cli
        def find(name: str):
            """Look up by name."""
            calls.append(name)

        team.include(people, name="people")
        app.include(team)
        people.cli_help = "Changed after inclusion"
        runner = hug.CliRunner(app)
        top = runner.invoke(["--help"])
        self.assertIn("team  Manage team.", top.stdout)
        self.assertNotIn("Second line.", top.stdout)
        self.assertNotIn("Find people.", top.stdout)
        sub = runner.invoke(["team", "--help"])
        self.assertIn("Second line.", sub.stdout)
        self.assertIn("people  Find people.", sub.stdout)
        leaf = runner.invoke(["team", "people", "--help"])
        self.assertIn("Find people.", leaf.stdout)
        self.assertIn("find  Look up by name.", leaf.stdout)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["team", "people", "find", "Ada"]).exit_code, 0)
        self.assertEqual(calls, ["setup", "Ada"])

    def test_script_group_entry_and_output(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        from unittest.mock import patch

        events = []
        app = hug.CLI(callback=lambda: events.append("ready"))

        @app.cli
        def create(name: str):
            print(f"Creating {name}")

        @app.cli(output="json")
        def count():
            print("progress")
            return 42

        runner = hug.CliRunner(app)
        self.assertIn("create", runner.invoke(["--help"]).stdout)
        typo = runner.invoke(["crate", "Camila"])
        self.assertEqual(typo.exit_code, 2)
        self.assertIn("Did you mean 'create'?", typo.stderr)
        self.assertEqual(events, [])
        result = runner.invoke(["count"])
        self.assertEqual((result.stdout, result.stderr), ("42\n", "progress\n"))
        output = StringIO()
        with (
            patch.object(sys, "argv", ["tool", "create", "Ada"]),
            redirect_stdout(output),
            self.assertRaises(SystemExit) as exit_status,
        ):
            app()
        self.assertEqual(exit_status.exception.code, 0)
        self.assertEqual(output.getvalue(), "Creating Ada\n")
        self.assertEqual(events, ["ready", "ready"])
        with (
            patch.object(sys, "argv", ["tool", "create"]),
            redirect_stderr(StringIO()),
            self.assertRaises(SystemExit) as failed,
        ):
            app()
        self.assertEqual(failed.exception.code, 2)
        self.assertEqual(events, ["ready", "ready"])
