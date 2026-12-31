"""Exercise the public console entry point and the runner through the same plan."""

import json
import os
import sys
import unittest
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Annotated, Literal

import hug


@dataclass
class User:
    name: str
    _internal: str


class Mode(Enum):
    short = "brief"
    full = "full"


class NamedCommands(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.app = hug.Group(callback=lambda: self.events.append("app"))
        users = hug.Group("users", callback=lambda: self.events.append("users"))

        @users.cli("list", aliases=("ls",), callback=lambda: self.events.append("list"))
        def people(
            status: Annotated[
                Literal["active", "all"], hug.Option("-s", env="TEST_STATUS")
            ] = "all",
            *,
            mode: Mode = Mode.short,
            show: bool = True,
        ) -> list[User]:
            """List people.

            Example: inventory users list -s active
            """
            self.events.append((status, mode, show))
            print("progress")
            return [User("Ada", "private")]

        self.app.include(users)
        self.runner = hug.CliRunner(self.app)

    def test_help_and_group_selection_are_inert(self):
        for args, expected in [
            ([], "users"),
            (["users", "--help"], "list"),
            (["users", "ls", "-h"], "-s, --status"),
            (["users", "list", "--help"], "inventory users list -s active"),
        ]:
            result = self.runner.invoke(args)
            self.assertEqual(result.exit_code, 0, result.stderr)
            self.assertIn(expected, result.output)
        for args in (
            ["other"],
            ["users", "list", "-x"],
            ["users", "ls", "-s", "bad"],
            ["users", "list", "--mode", "unknown"],
        ):
            result = self.runner.invoke(args)
            self.assertEqual(result.exit_code, 2, result)
            self.assertEqual(result.stdout, "")
        self.assertEqual(self.events, [])

    def test_callbacks_projection_and_explicit_precedence(self):
        result = self.runner.invoke(
            ["users", "ls", "-s", "active", "--mode=full", "--no-show"],
            env={"TEST_STATUS": "all"},
        )
        self.assertEqual(result.exit_code, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [{"name": "Ada"}])
        self.assertEqual(result.stderr, "progress\n")
        self.assertEqual(
            self.events, ["app", "users", "list", ("active", Mode.full, False)]
        )
        self.runner.invoke(["users", "list"], env={"TEST_STATUS": "active"})
        self.assertEqual(self.events[-1], ("active", Mode.short, True))
        self.runner.invoke(["users", "list"], env={"TEST_STATUS": None})
        self.assertEqual(self.events[-1], ("all", Mode.short, True))

    def test_native_rules_defaults_repetition_and_terminator(self):
        @self.app.cli("copy", defaults={"count": 2})
        def copy(
            source: str,
            count: Annotated[int, hug.Range(ge=1)],
            *,
            tag: Annotated[list[str], hug.Option("-t")],
        ):
            return [source, count, tag]

        result = self.runner.invoke(["copy", "-t", "a", "--tag=b", "--", "-t"])
        self.assertEqual(result.stdout, '["-t",2,["a","b"]]\n', result)
        self.events.clear()
        result = self.runner.invoke(["copy", "in", "--count", "0", "-t", "ok"])
        self.assertEqual(result.exit_code, 2)
        self.assertIn("count", result.stderr)
        self.assertEqual(self.events, [])

    def test_masking_confirmation_and_ci(self):
        @self.app.cli("login")
        def login(
            password: Annotated[
                str,
                hug.Option(
                    prompt="Password",
                    hide_input=True,
                    confirmation=True,
                    env="TEST_LOGIN",
                ),
            ],
        ):
            return len(password)

        for data, ci, code in (
            ("hidden\nhidden\n", None, 0),
            ("hidden\nother\n", None, 2),
            ("hidden\nhidden\n", "1", 2),
            (None, None, 2),
        ):
            result = self.runner.invoke(
                ["login"], input=data, env={"CI": ci, "TEST_LOGIN": None}
            )
            self.assertEqual(result.exit_code, code, result)
            self.assertNotIn("hidden", result.stdout + result.stderr)
            if ci or not data:
                self.assertNotIn("Password:", result.stderr)
        self.assertEqual(
            self.runner.invoke(["login"], env={"TEST_LOGIN": "--help"}).stdout, "6\n"
        )

    def test_failure_restores_process_state(self):
        before = (
            Path.cwd(),
            sys.stdin,
            sys.stdout,
            sys.stderr,
            sys.argv,
            dict(os.environ),
        )

        @self.app.cli("fail")
        def fail():
            Path("result").write_text(input())
            os.environ["CLI_TEST_LEAK"] = "never"
            raise RuntimeError("private")

        with self.runner.isolated_filesystem() as directory:
            result = self.runner.invoke(["fail"], input="hello\n")
            self.assertEqual((directory / "result").read_text(), "hello")
        self.assertFalse(directory.exists())
        self.assertEqual(result.exit_code, 1)
        self.assertIsInstance(result.exception, RuntimeError)
        self.assertNotIn("private", result.stderr)
        self.assertEqual(
            before,
            (Path.cwd(), sys.stdin, sys.stdout, sys.stderr, sys.argv, dict(os.environ)),
        )

    def test_traceback_is_explicit_and_does_not_replay(self):
        @self.app.cli("fail")
        def fail():
            self.events.append("write")
            raise RuntimeError("private details")

        self.assertIn("--traceback", self.runner.invoke(["--help"]).stdout)
        for args in (["fail"], ["--no-input", "--traceback", "fail"], ["fail"]):
            result = self.runner.invoke(args)
            self.assertEqual(result.exit_code, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn("RuntimeError", repr(result))
            if "--traceback" in args:
                self.assertIn('raise RuntimeError("private details")', result.stderr)
                self.assertIn("Traceback", result.stderr)
            else:
                self.assertNotIn("private details", repr(result))
                self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.events.count("write"), 3)

    def test_none_is_silent_except_for_explicit_output(self):
        @self.app.cli("save")
        def save() -> None:
            print("progress")

        @self.app.cli("json", output="json")
        def as_json():
            return None

        @self.app.cli("format", output=lambda value: "done" if value is None else "bad")
        def formatted():
            return None

        @self.app.cli("text")
        def text(value: str):
            return value

        result = self.runner.invoke(["save"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "progress\n")
        self.assertEqual(self.runner.invoke(["json"]).stdout, "null\n")
        self.assertEqual(self.runner.invoke(["format"]).stdout, "done\n")
        for value in ("null", "", "--traceback"):
            self.assertEqual(
                self.runner.invoke(["text", "--", value]).stdout, value + "\n"
            )

    def test_invalid_completion_names_command_and_explains_repair(self):
        reports = hug.Group("reports")

        @reports.cli("export")
        def export(tag: list[str] = []):  # noqa: B006 - invalid declaration under test
            self.fail("invalid command ran")

        self.app.include(reports)
        for args in (["--completion", "bash"], ["reports", "export", "--help"]):
            result = self.runner.invoke(args, prog_name="inventory")
            self.assertEqual(result.exit_code, 2, result)
            self.assertEqual(result.stdout, "")
            self.assertIn("reports export", result.stderr)
            self.assertIn("tag: list[str] | None = None", result.stderr)
        self.assertEqual(self.events, [])
        self.assertEqual(self.runner.invoke(["users", "ls"]).exit_code, 0)

        fixed = hug.Group("reports")

        @fixed.cli("export")
        def repaired(tag: list[str] | None = None):
            return tag

        runner = hug.CliRunner(fixed)
        script = runner.invoke(["--completion", "bash"], prog_name="inventory")
        self.assertIn("--tag", script.stdout, script)
        self.assertEqual(runner.invoke(["reports", "export"]).stdout, "")
        result = runner.invoke(["reports", "export", "--tag", "red", "--tag", "blue"])
        self.assertEqual(result.stdout, '["red","blue"]\n', result)

    def test_denial_scoped_override_and_cleanup(self):
        def deny(request):
            raise PermissionError("private")

        @contextmanager
        def allow(request):
            try:
                yield "reader"
            finally:
                self.events.append("cleanup")

        @self.app.cli("read", provide={"_actor": deny})
        def read(*, _actor):
            return _actor

        allowed = hug.CliRunner(self.app, overrides={deny: allow})
        self.assertEqual(allowed.invoke(["read"]).stdout, "reader\n")
        self.assertEqual(self.events[-1], "cleanup")
        for args in (["read"], ["--traceback", "read"]):
            denied = self.runner.invoke(args)
            self.assertEqual(denied.exit_code, 1)
            self.assertNotIn("private", denied.stderr)
            self.assertEqual(denied.stdout, "")

    def test_json_formatter_and_failure(self):
        @self.app.cli("json", output="json")
        async def as_json():
            return "ok"

        @self.app.cli("format", output=lambda value: value["name"])
        def formatted() -> User:
            return User("Grace", "hidden")

        @self.app.cli("bad", output=lambda _: 1 / 0)
        def changed():
            self.events.append("write")
            return 1

        self.assertEqual(self.runner.invoke(["json"]).stdout, '"ok"\n')
        self.assertEqual(self.runner.invoke(["format"]).stdout, "Grace\n")
        self.assertEqual(self.runner.invoke(["bad"]).exit_code, 1)
        self.assertEqual(self.events.count("write"), 1)

    def test_application_provider_runs_only_after_valid_input(self):
        @hug.provider(scope="application")
        @contextmanager
        def acquire():
            self.events.append("open")
            try:
                yield "db"
            finally:
                self.events.append("close")

        @self.app.cli("save", provide={"_db": acquire})
        def save(count: int, *, _db):
            return [_db, count]

        self.assertEqual(self.runner.invoke(["save", "--help"]).exit_code, 0)
        self.assertEqual(self.runner.invoke(["save", "bad"]).exit_code, 2)
        self.assertEqual(self.events, [])
        self.assertEqual(self.runner.invoke(["save", "4"]).stdout, '["db",4]\n')
        self.assertEqual(self.events, ["open", "app", "close"])
        override = hug.CliRunner(self.app, overrides={acquire: lambda: "demo"})
        self.assertEqual(override.invoke(["save", "2"]).stdout, '["demo",2]\n')

    def test_colliding_shorts_and_bad_spellings(self):
        @self.app.cli("collision")
        def collide(
            a: Annotated[str, hug.Option("-s")], b: Annotated[str, hug.Option("-s")]
        ):
            self.fail("invalid declarations must not run")

        result = self.runner.invoke(["collision", "-s", "x"])
        self.assertEqual(result.exit_code, 2)
        self.assertIn("Conflicting", result.stderr)
        for short in ("-h", "--name", "-x=1", "x"):
            with self.assertRaises(ValueError):
                hug.Option(short)

    def test_export_is_inert_and_excludes_values(self):
        @self.app.cli("search")
        def search(
            *,
            entry: Literal["ok", "$(echo danger)"],
            label: str = "hidden",
            _private="internal",
        ):
            self.fail("completion invoked a handler")

        for shell in ("bash", "zsh", "fish", "powershell"):
            result = self.runner.invoke(["--completion", shell], prog_name="inventory")
            self.assertEqual(result.exit_code, 0, result)
            for wanted in (
                "inventory",
                "users list",
                "users ls",
                "brief",
                "active",
                "--status",
                "--no-show",
                "--entry",
            ):
                self.assertIn(wanted, result.stdout)
            for private in ("hidden", "internal", "danger", "TEAM_STATUS", "_private"):
                self.assertNotIn(private, result.stdout)
        self.assertEqual(
            self.runner.invoke(["--completion", "bash"], prog_name="bad;id").exit_code,
            2,
        )
        self.assertEqual(self.events, [])


class FileCommands(unittest.TestCase):
    def setUp(self):
        self.events = []

        async def setup(
            verbose: Annotated[bool, hug.Option("-v", help="Show progress")] = False,
            region: Annotated[
                Literal["west", "east"], hug.Option("-r", env="TEST_REGION")
            ] = "east",
        ) -> None:
            self.events.append(("setup", verbose, region))
            if verbose:
                print("preparing")

        self.app = hug.Group(version="2.4", callback=setup, docs=False)
        files = hug.Group("files", callback=lambda: self.events.append("files"))

        @files.cli("convert", aliases=("cv",))
        def convert(
            source: Annotated[Path, hug.Argument(help="Input file")],
            /,
            role: Annotated[str, hug.Option("-r")] = "writer",
            dest: Path | None = None,
        ):
            self.events.append((source, role, dest))
            return source.name

        self.app.include(files)
        self.runner = hug.CliRunner(self.app)

    def test_version_help_and_completion_are_inert(self):
        version = self.runner.invoke(["--version"], prog_name="tool")
        self.assertEqual(version.stdout, "tool 2.4\n", version)
        root = self.runner.invoke(["--help"])
        for text in ("--version", "-v, --verbose / --no-verbose", "Show progress"):
            self.assertIn(text, root.stdout, root)
        help_text = self.runner.invoke(["--verbose", "files", "cv", "--help"])
        self.assertIn("source PATH [required]  Input file", help_text.stdout, help_text)
        self.assertNotIn("--source", help_text.stdout)
        self.assertIn("--dest PATH", help_text.stdout)
        script = self.runner.invoke(["--completion", "bash"], prog_name="tool")
        self.assertIn('"positional": [["/"]]', script.stdout, script)
        self.assertEqual(self.events, [])

    def test_root_and_command_options_have_independent_namespaces(self):
        result = self.runner.invoke(
            ["-v", "-rwest", "files", "cv", "-rreader", "--dest=out", "--", "-in"],
            env={"TEST_REGION": "east"},
        )
        self.assertEqual(result.stdout, "-in\n", result)
        self.assertEqual(result.stderr, "preparing\n")
        self.assertEqual(
            self.events,
            [("setup", True, "west"), "files", (Path("-in"), "reader", Path("out"))],
        )
        for args in (["--region", "west"], ["-r=west"], []):
            self.events.clear()
            result = self.runner.invoke(
                [*args, "files", "convert", "missing/file", "-r=a=b"],
                env={"TEST_REGION": "west"},
            )
            self.assertEqual(result.stdout, "file\n", result)
            self.assertEqual(
                self.events,
                [
                    ("setup", False, "west"),
                    "files",
                    (Path("missing/file"), "a=b", None),
                ],
            )

    def test_invalid_root_or_leaf_never_runs_callbacks(self):
        for args in (
            ["-rbad", "files", "cv", "in"],
            ["-v", "--no-verbose", "files", "cv", "in"],
            ["--region", "--verbose", "files", "cv", "in"],
            ["--verbose", "files", "cv"],
            ["--verbose", "files", "cv", "in", "-rreader", "--role=writer"],
            ["--verbose", "files", "cv", "in", "-xsecret"],
            ["-vextra", "files", "cv", "in"],
        ):
            result = self.runner.invoke(args)
            self.assertEqual(result.exit_code, 2, (args, result))
            self.assertNotIn("secret", result.stderr)
            self.assertEqual(result.stdout, "")
        self.assertEqual(self.events, [])

    def test_argument_preserves_validation_and_path_defaults(self):
        @self.app.cli("repeat")
        def repeat(
            count: Annotated[int, hug.Argument(help="Times"), hug.Range(ge=1)],
            target: Path = Path("local/file"),
        ):
            return [count, target.name]

        self.assertEqual(self.runner.invoke(["repeat", "0"]).exit_code, 2)
        self.assertEqual(self.events, [])
        result = self.runner.invoke(["repeat", "1"])
        self.assertEqual(result.stdout, '[1,"file"]\n', result)

    def test_explicit_argument_keeps_python_keyword_calls(self):
        calls = []

        @self.app.cli("default")
        def default(value: Annotated[str, hug.Argument()] = "text"):
            calls.append(value)

        result = self.runner.invoke(["default", "--help"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertNotIn("--value", result.stdout)
        result = self.runner.invoke(["default", "--value", "blocked"])
        self.assertEqual(result.exit_code, 2, result)
        self.assertFalse(calls)
        for args in ([], ["cli"]):
            self.assertEqual(self.runner.invoke(["default", *args]).exit_code, 0)
        default(value="python")
        self.assertEqual(calls, ["text", "cli", "python"])

    def test_ambiguous_metadata_and_reserved_options_are_usage_errors(self):
        @self.app.cli("bad")
        def bad(value: Annotated[str, hug.Argument(), hug.Option()]):
            self.fail("Conflicting declarations")

        @self.app.cli("default")
        def default(*, value: Annotated[str, hug.Argument()] = "text"):
            self.fail("Keyword-only positional")

        for name in ("bad", "default"):
            result = self.runner.invoke([name, "--help"])
            self.assertEqual(result.exit_code, 2)
            self.assertIn("Argument", result.stderr)

        def reserved(version: bool = False):
            self.fail("Reserved option")

        app = hug.Group(callback=reserved)
        result = hug.CliRunner(app).invoke(["--help"])
        self.assertEqual(result.exit_code, 2)
        self.assertIn("Reserved root option --version", result.stderr)

    def test_optional_root_argument_precedes_commands_without_stealing_names(self):
        @hug.argument("path_or_module")
        def setup(path_or_module: str | None = None, verbose: bool = False):
            self.events.append((path_or_module, verbose))

        app = hug.commands(callback=setup, case_sensitive=False)

        @app.cli("run", aliases=("go",))
        def run(name: str):
            self.events.append(name)

        for argv, expected in (
            (["run", "Ada"], (None, False)),
            (["GO", "Ada"], (None, False)),
            (["--verbose", "file.py", "run", "Ada"], ("file.py", True)),
            (["--", "run", "go", "Ada"], ("run", False)),
            (["--", "--help", "go", "Ada"], ("--help", False)),
        ):
            result = hug.test.invoke(app, *argv)
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(self.events, [expected, "Ada"])
            self.events.clear()
        setup(path_or_module="direct")
        self.assertEqual(self.events, [("direct", False)])

    def test_root_argument_preserves_hidden_alias_checks(self):
        @hug.argument()
        def setup(source: str | None = None):
            self.events.append(source)

        app = hug.commands(callback=setup)

        @app.cli
        def run():
            self.events.append("run")

        def deny(request):
            self.events.append("deny")
            return False

        @app.cli(hidden=True, aliases=("concealed",), requires=deny)
        def internal(name: str):
            self.events.append(name)

        for argv in (["--help"], ["--completion", "bash"]):
            result = hug.test.invoke(app, *argv, prog_name="tool")
            self.assertEqual(result.exit_code, 0, result)
            self.assertNotIn("concealed", result.stdout)
            self.assertNotIn("internal", result.stdout)
        result = hug.test.invoke(app, "concealed", "run")
        self.assertNotEqual(result.exit_code, 0, result)
        self.assertEqual(self.events, [None, "deny"])
        result = hug.test.invoke(app, "--", "concealed", "run")
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(self.events, [None, "deny", "concealed", "run"])

    def test_root_argument_is_data_and_help_never_runs_setup(self):
        @hug.argument()
        def setup(path_or_module: str | None = None):
            self.events.append(path_or_module)

        app = hug.commands(callback=setup)

        @app.cli
        def run(name: str):
            self.events.append(name)

        runner = hug.CliRunner(app)
        usage = "Usage: tool [path_or_module] run [OPTIONS] {name}"
        missing = runner.invoke(["private.py", "run"], prog_name="tool")
        self.assertEqual((missing.exit_code, missing.stdout), (2, ""), missing)
        self.assertEqual(missing.stderr.splitlines()[0], usage)
        self.assertIn(
            "Try 'tool [path_or_module] run --help' for help.", missing.stderr
        )
        self.assertIn("Missing argument 'name'", missing.stderr)
        self.assertNotIn("private.py", missing.stderr)
        for argv, expected in (
            (["--help"], "Usage: tool [OPTIONS] [path_or_module] COMMAND"),
            (["private.py", "run", "--help"], usage),
            (["--completion", "bash"], "run"),
        ):
            result = runner.invoke(argv, prog_name="tool")
            self.assertEqual(result.exit_code, 0, result)
            self.assertIn(expected, result.stdout)
            self.assertNotIn("private.py", result.stdout + result.stderr)
            self.assertNotIn("--path-or-module", result.stdout)
        for args in (
            ["--", "run"],
            ["private.py", "unknown"],
            ["--path-or-module", "private.py", "run", "Ada"],
            ["private.py", "run", "--bad"],
        ):
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private.py", result.stdout + result.stderr)
        self.assertFalse(self.events)

    def test_unsupported_root_arguments_stop_before_dispatch(self):
        @hug.argument("left")
        @hug.argument("right")
        def two(left: str | None = None, right: str | None = None):
            self.events.append((left, right))

        @hug.argument()
        def required(value: str):
            self.events.append(value)

        @hug.argument()
        def untyped(value=None):
            self.events.append(value)

        @hug.argument(env="MODULE")
        def env(value: str | None = None):
            self.events.append(value)

        @hug.argument()
        def optional(value: str | None = None):
            self.events.append(value)

        for setup in (two, required, untyped, env, optional):
            default = (
                (lambda: self.events.append("default")) if setup is optional else None
            )
            app = hug.commands(callback=setup, default=default)

            @app.cli
            def run():
                self.events.append("ran")

            result = hug.test.invoke(app, "run")
            self.assertEqual(result.exit_code, 2, (setup, result))
        self.assertFalse(self.events)

    def test_root_options_leave_closure_and_private_defaults_alone(self):
        def configure(_internal="hidden", verbose: bool = False, /, service="internal"):
            self.events.append((_internal, verbose, service))

        app = hug.Group(callback=configure)

        @app.cli("read")
        def read():
            return "ok"

        runner = hug.CliRunner(app)
        help_text = runner.invoke(["--help"])
        self.assertNotIn("internal", help_text.stdout)
        self.assertNotIn("service", help_text.stdout)
        self.assertEqual(runner.invoke(["--service=other", "read"]).exit_code, 2)
        self.assertEqual(runner.invoke(["--verbose", "read"]).stdout, "ok\n")
        self.assertEqual(self.events, [("hidden", True, "internal")])

    def test_module_launcher_preserves_decorated_validation(self):
        import subprocess

        from test_runtime import HUG

        with self.runner.isolated_filesystem() as directory:
            (directory / "team.py").write_text("""
from pathlib import Path
import hug

def allowed(value):
    return value == "Ada"

@hug.cli()
@hug.option("user_name", "--name", "-n", check=allowed)
def greet(user_name: str):
    Path("called").write_text(user_name)
    return user_name
""")

            def invoke(*args):
                return subprocess.run(
                    [HUG, "run", "team.py", "greet", *args],
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )

            result = invoke("--help")
            self.assertEqual(result.returncode, 0, result)
            self.assertIn("--name", result.stdout)
            for args in (["--user-name", "Ada"], ["-n", "denied"], ["Ada"]):
                self.assertEqual(invoke(*args).returncode, 2)
            self.assertFalse(Path("called").exists())
            accepted = invoke("-nAda")
            self.assertEqual(accepted.returncode, 0, accepted)
            self.assertEqual(Path("called").read_text(), "Ada")

    def test_mounted_path_matches_the_named_entry_point(self):
        import subprocess

        from test_runtime import HUG

        with self.runner.isolated_filesystem() as directory:
            (directory / "files.py").write_text("""
from pathlib import Path
from typing import Annotated
import hug

app = hug.Group()
@app.cli("read")
def read(source: Annotated[Path, hug.Argument(help="Input file")],
         size: Annotated[int, hug.Option("-s")] = 1):
    Path("called").touch()
    return [source.name, size]
hug.mount(app)
""")

            def run(*args):
                return subprocess.run(
                    [HUG, *args],
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=True,
                ).stdout

            self.assertIn("source   Path", run("inspect", "--runtime", "files.py"))
            help_text = run("run", "files.py", "read", "--help")
            self.assertIn("hug run files.py read", help_text)
            self.assertIn("Input file", help_text)
            self.assertFalse(Path("called").exists())
            result = run("run", "files.py", "read", "-s3", "dir/file")
            self.assertEqual(result, '["file",3]\n')

    def test_mounted_required_root_option_points_to_installed_command(self):
        import subprocess

        from test_runtime import HUG

        with self.runner.isolated_filesystem() as directory:
            (directory / "team.py").write_text("""
from pathlib import Path
from typing import Annotated
import hug

def prepare(target_env: Annotated[str, hug.Option("-e")]):
    Path("prepared").write_text(target_env)

app = hug.Group(callback=prepare)
users = hug.Group("users")

@users.cli("list")
def people():
    Path("called").touch()

app.include(users)

@app.cli("read")
def read(source: Path):
    return source.read_text()

hug.mount(app)

@hug.cli("ordinary")
def ordinary():
    return None

if __name__ == "__main__":
    raise SystemExit(app.main())
""")

            def run(*args):
                return subprocess.run(
                    args,
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )

            command = [HUG, "run", "team.py", "users", "list"]
            self.assertEqual(run(*command, "--help").returncode, 0)
            result = run(*command)
            self.assertEqual(result.returncode, 2, result)
            self.assertIn("--target-env", result.stderr)
            self.assertIn("installed command", result.stderr)
            self.assertIn("users list", result.stderr)
            self.assertFalse(Path("prepared").exists())
            self.assertFalse(Path("called").exists())
            ordinary = run(HUG, "run", "team.py", "ordinary")
            self.assertEqual(ordinary.stdout, "null\n", ordinary)
            installed = run(
                sys.executable, "-I", "team.py", "-e", "dev", "users", "list"
            )
            self.assertEqual(installed.returncode, 0, installed)
            self.assertEqual(installed.stdout, "")
            self.assertEqual(Path("prepared").read_text(), "dev")
            self.assertTrue(Path("called").exists())

            for flags in ([], ["--traceback", "--no-input"]):
                failed = run(
                    sys.executable,
                    "-I",
                    "team.py",
                    *flags,
                    "-e",
                    "dev",
                    "read",
                    "missing.csv",
                )
                self.assertEqual(failed.returncode, 1, failed)
                self.assertEqual(failed.stdout, "")
                if flags:
                    self.assertIn("return source.read_text()", failed.stderr)
                    self.assertIn("FileNotFoundError", failed.stderr)
                else:
                    self.assertNotIn("missing.csv", failed.stderr)
                    self.assertNotIn("Traceback", failed.stderr)

    def test_callback_denial_never_calls_command(self):
        def gate(deny: bool = False):
            if deny:
                raise PermissionError("private")

        app = hug.Group(callback=gate)

        @app.cli("read")
        def read():
            self.events.append("read")

        result = hug.CliRunner(app).invoke(["--deny", "read"])
        self.assertEqual(result.exit_code, 1)
        self.assertNotIn("private", result.stderr)
        self.assertEqual(self.events, [])


class TerminalPrompts(unittest.TestCase):
    program = """
from typing import Annotated
import hug

app = hug.Group()
@app.cli("register")
def register(answer: Annotated[str, hug.Option(prompt="Answer", hide_input=True, confirmation=True)]):
    return len(answer)
raise SystemExit(app.main())
"""

    def launch(self, *args):
        return [sys.executable, "-I", "-c", self.program, *args, "register"]

    def test_redirected_input_never_prompts(self):
        import subprocess

        result = subprocess.run(
            self.launch(),
            input="fictional\nfictional\n",
            text=True,
            env={k: v for k, v in os.environ.items() if k != "CI"},
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 2, result)
        self.assertNotIn("Answer:", result.stderr)
        self.assertEqual(result.stdout, "")

    @unittest.skipUnless(hasattr(os, "openpty"), "requires a terminal")
    def test_masked_confirmation_and_noninteractive_mode(self):
        import select
        import subprocess

        for args in ([], ["--no-input"]):
            master, slave = os.openpty()
            self.addCleanup(os.close, master)
            self.addCleanup(os.close, slave)
            with subprocess.Popen(
                self.launch(*args),
                start_new_session=True,
                stdin=slave,
                stderr=slave,
                stdout=subprocess.PIPE,
                env={k: v for k, v in os.environ.items() if k != "CI"},
            ) as child:
                transcript = b""
                try:
                    if not args:
                        for label in (b"Answer: ", b"Repeat for confirmation: "):
                            while label not in transcript:
                                self.assertTrue(
                                    select.select([master], [], [], 5)[0], transcript
                                )
                                transcript += os.read(master, 4096)
                            os.write(master, b"fictional\n")
                    output, _ = child.communicate(timeout=10)
                    while select.select([master], [], [], 0)[0]:
                        transcript += os.read(master, 4096)
                    self.assertNotIn(b"fictional", transcript)
                    self.assertEqual(child.returncode, 2 if args else 0, transcript)
                    self.assertEqual(output, b"" if args else b"9\n")
                finally:
                    if child.poll() is None:
                        child.kill()
