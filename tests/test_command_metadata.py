"""Check public help and conversion contracts through an installed Hug wheel."""

import unittest
from enum import StrEnum
from typing import Annotated, Literal

import hug
from hug._registry import bindings


class CommandMetadata(unittest.TestCase):
    def test_help_option_requires_a_boolean_and_explicit_decorator(self):
        app = hug.CLI()
        for register in (hug.cli, app.cli):
            for value in (None, 0, 1, "false"):
                with (
                    self.subTest(register=register, value=value),
                    self.assertRaisesRegex(TypeError, "boolean help_option"),
                ):
                    register(help_option=value)

        def first():
            self.fail()

        def second():
            self.fail()

        with self.assertRaisesRegex(TypeError, "command-specific options"):
            app.cli(first, second, help_option=False)
        self.assertEqual(app.commands, {})

    def test_help_option_survives_reuse_and_nested_inclusion(self):
        @hug.cli(help_option=False)
        def disabled():
            self.fail()

        @hug.cli()
        def ordinary():
            self.fail()

        child = hug.CLI("child", commands=[disabled, ordinary])

        @child.cli(help_option=False)
        def local():
            self.fail()

        @child.cli
        def default():
            self.fail()

        root = hug.CLI()
        root.include(child)
        root.include(disabled, ordinary)
        root.cli("renamed")(disabled)
        root.cli("quiet", help_option=False)(ordinary)
        self.assertEqual(
            {entry.name: entry.command_help_option for entry in bindings(root)},
            {
                "child disabled": False,
                "child ordinary": True,
                "child local": False,
                "child default": True,
                "disabled": False,
                "ordinary": True,
                "renamed": False,
                "quiet": False,
            },
        )

    def test_help_after_input_checks_syntax_without_running_user_code(self):
        calls = []

        def main(name: str, team: str = "staff"):
            calls.append((name, team))

        runner = hug.CliRunner(main)
        help_text = runner.invoke(["--help"]).stdout
        self.assertIn("Show this help.", help_text)
        for words in (["main", "-h"], ["--team", "private", "--help"], ["-h", "main"]):
            result = runner.invoke(words)
            self.assertEqual(
                (result.exit_code, result.stdout, result.stderr),
                (0, help_text, ""),
                result,
            )
        for words in (
            ["--unknown=private", "-h"],
            ["--team", "--help"],
            ["-h", "--team"],
        ):
            result = runner.invoke(words)
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertNotIn("private", result.stderr)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["--", "--help"]).exit_code, 0)
        self.assertEqual(runner.invoke(["main", "--team=-h"]).exit_code, 0)
        self.assertEqual(calls, [("--help", "staff"), ("main", "-h")])

    def test_named_help_after_input_skips_setup_checks_and_prompts(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def show(
            amount: int,
            label: Annotated[
                str,
                hug.Option(prompt="Label", check=lambda value: events.append(value)),
            ],
        ):
            events.append("handler")

        runner = hug.CliRunner(app)
        result = runner.invoke(["show", "invalid", "--help"])
        self.assertEqual((result.exit_code, result.stderr), (0, ""), result)
        self.assertEqual(result.stdout, runner.invoke(["show", "-h"]).stdout)
        self.assertEqual(events, [])

    def test_missing_choices_use_public_declared_spellings_before_setup(self):
        calls = []

        class User(StrEnum):
            rick = "Rick"
            morty = "Morty"

        app = hug.CLI(callback=lambda: calls.append("setup"))

        @app.cli
        @hug.argument("name", case_sensitive=False)
        def greet(name: User, *, style: Literal["short", "long"]):
            calls.append((name, style))

        runner = hug.CliRunner(app)
        result = runner.invoke(["greet"])
        self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
        self.assertIn(
            "Missing argument 'name'. Choose from: Rick, Morty.", result.stderr
        )
        self.assertIn(
            "Missing option '--style'. Choose from: short, long.", result.stderr
        )
        self.assertEqual(calls, [])
        result = runner.invoke(["greet", "RICK", "--style", "short"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(calls, ["setup", (User.rick, "short")])

    def test_missing_inputs_keep_private_choices_out_of_diagnostics(self):
        def select(
            name: Annotated[Literal["private"], hug.Argument(show_choices=False)],
            *,
            level: Annotated[Literal["sensitive"], hug.Option(names=("--access-key",))],
            mode: Annotated[Literal["internal"], hug.Option(hidden=True)],
        ):
            self.fail()

        result = hug.CliRunner(select).invoke([])
        self.assertEqual(result.exit_code, 2, result)
        self.assertIn("Missing argument", result.stderr)
        for text in ("Choose from:", "private", "sensitive", "internal"):
            self.assertNotIn(text, result.stderr)

    def test_variadic_before_fixed_tuple_preserves_calls_and_checks_before_setup(self):
        calls = []
        app = hug.CLI(callback=lambda: calls.append("setup"))

        @app.cli
        @hug.argument("items")
        def split(items: list[str], pair: tuple[str, int], *, verbose: bool = False):
            calls.append((items, pair, verbose))

        split(items=["a"], pair=("x", 1))
        self.assertEqual(calls, [(["a"], ("x", 1), False)])
        calls.clear()
        runner = hug.CliRunner(app)
        for args, reason in (
            ([], "Missing argument"),
            (["private"], "takes 2 values"),
            (["x", "1"], "Missing argument 'items'"),
            (["a", "x", "private"], "pair"),
            (["a", "--pair", "x", "1"], "pair"),
        ):
            result = runner.invoke(["split", *args])
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertIn(reason, result.stderr)
            self.assertNotIn("private", result.stderr)
            self.assertEqual(calls, [])
        result = runner.invoke(["split", "a", "--verbose", "b", "--", "-x", "-2"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(calls, ["setup", (["a", "b"], ("-x", -2), True)])

    def test_binding_errors_list_public_fallback_names_only(self):
        calls = []

        def setup(*, level: Annotated[int, hug.Option(env="ROOT_LEVEL")] = 1):
            calls.append(level)

        app = hug.CLI(callback=setup)

        @app.cli(env_prefix="APP")
        @hug.option("age", "--years", "-y", env=("FIRST_AGE", "SECOND_AGE"))
        def add(age: int, depth: int = 1):
            calls.append((age, depth))

        runner = hug.CliRunner(app)
        env = {
            "ROOT_LEVEL": "1",
            "FIRST_AGE": None,
            "SECOND_AGE": "3",
            "APP_DEPTH": "2",
        }
        for args, overrides, hint in (
            (["--level", "private", "add"], {}, "(env var: 'ROOT_LEVEL')"),
            (["add", "-y", "private"], {}, "(env var: 'FIRST_AGE', 'SECOND_AGE')"),
            (
                ["add"],
                {"SECOND_AGE": "private"},
                "(env var: 'FIRST_AGE', 'SECOND_AGE')",
            ),
            (["add"], {"APP_DEPTH": "private"}, "(env var: 'APP_DEPTH')"),
        ):
            result = runner.invoke(args, env=env | overrides)
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertIn(hint, result.stderr)
            self.assertNotIn("private", result.stderr)
            self.assertEqual(result.stderr.count("env var:"), 1)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["add"], env=env).exit_code, 0)
        self.assertEqual(calls, [1, (3, 2)])

    def test_private_fallback_names_are_omitted_in_diagnostics(self):
        for settings in (
            {"hidden": True},
            {"show_env": False},
            {"names": ("--age", "--api-key")},
            {"aliases": ("--password",)},
            {"env": ("PUBLIC", "APP_TOKEN")},
        ):

            @hug.option(**({"env": "PUBLIC"} | settings))
            def add(age: int):
                self.fail("invalid argument reached the handler")

            result = hug.test.invoke(add, "--age", "private")
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("integer", result.stderr)
            for word in ("env var:", "PUBLIC", "APP_TOKEN", "private"):
                self.assertNotIn(word, result.stderr)

    def test_missing_choice_distinguishes_validation_from_dispatch(self):
        calls = []
        app = hug.CLI(callback=lambda: calls.append("setup"))

        def check(value):
            calls.append(value)
            if value == "unset":
                raise hug.MissingParameter("Select a stage")

        @app.cli
        @hug.option("--stage", "-s", check=check)
        def build(stage: Literal["unset", "dev", "test"] = "unset"):
            calls.append("build")

        runner = hug.CliRunner(app)
        self.assertEqual(runner.invoke(["build", "--help"]).exit_code, 0)
        invalid = runner.invoke(["build", "-s", "other"])
        self.assertEqual(invalid.exit_code, 2)
        self.assertNotIsInstance(invalid.exception, hug.MissingParameter)
        self.assertEqual(calls, [])
        for args in ([], ["--stage", "unset"], ["-s", "unset"]):
            result = runner.invoke(["build", *args])
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertIn("Missing parameter '--stage' / '-s'.", result.stderr)
            self.assertIn(
                "Select a stage. Choose from: unset, dev, test.", result.stderr
            )
            self.assertIsInstance(result.exception, hug.MissingParameter)
            self.assertEqual(str(result.exception), "Select a stage")
            self.assertIsNone(result.exception.__traceback__)
        self.assertEqual(calls, ["unset"] * 3)
        calls.clear()
        self.assertEqual(runner.invoke(["build", "-sdev"]).exit_code, 0)
        build()
        self.assertEqual(calls, ["dev", "setup", "build", "build"])

    def test_check_hints_are_public_and_hidden_choices_remain_private(self):
        def reject(value):
            if value == "first":
                raise hug.MissingParameter()
            raise hug.CommandError("Rejected", hint="public\nlabel")

        def main(
            mode: Annotated[
                Literal["first", "second"], hug.Option(check=reject, show_choices=False)
            ],
        ):
            self.fail("rejected command ran")

        result = hug.test.invoke(main, "--mode", "first")
        self.assertEqual(result.exit_code, 2, result)
        self.assertNotIn("first", result.stderr)
        self.assertNotIn("second", result.stderr)
        self.assertIsInstance(result.exception, hug.MissingParameter)
        self.assertEqual(str(result.exception), "Missing parameter: mode")
        result = hug.test.invoke(main, "--mode", "second")
        self.assertIn(r"Invalid value for public\x0alabel: Rejected", result.stderr)
        self.assertNotIn("second", result.stderr)
        with self.assertRaises(TypeError):
            hug.CommandError("Rejected", hint="")

    def test_input_decorators_preserve_python_and_validate_before_setup(self):
        from inspect import signature

        calls = []
        app = hug.CLI(callback=lambda: calls.append("setup"))

        def check(value):
            calls.append(value)
            if value == "denied":
                raise hug.CommandError("Denied")

        def send(user_name: str, verbose: int = 0):
            calls.append((user_name, verbose))

        original = signature(send)
        decorated = hug.option("user_name", "--name", "-n", check=check)(send)
        self.assertIs(hug.option("verbose", short="-v", count=True)(decorated), send)
        self.assertEqual(signature(send), original)
        app.cli(send)
        runner = hug.CliRunner(app)
        help_result = runner.invoke(["send", "--help"])
        self.assertEqual(help_result.exit_code, 0, help_result)
        self.assertIn("--name", help_result.stdout)
        self.assertNotIn("--user-name", help_result.stdout)
        for args in ([], ["--user-name", "Ada"], ["--name"]):
            self.assertEqual(runner.invoke(["send", *args]).exit_code, 2)
        self.assertEqual(calls, [])
        self.assertNotEqual(runner.invoke(["send", "-n", "denied"]).exit_code, 0)
        self.assertEqual(calls, ["denied"])
        result = runner.invoke(["send", "-vv", "-nAda"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(calls, ["denied", "Ada", "setup", ("Ada", 2)])
        send(user_name="direct")
        self.assertEqual(calls[-1], ("direct", 0))

    def test_sole_input_decorator_and_optional_positional(self):
        calls = []

        @hug.argument(env="VISITOR", metavar="GUEST")
        def greet(name: str = "World"):
            calls.append(name)

        runner = hug.CliRunner(greet)
        self.assertIn("GUEST", runner.invoke(["--help"]).stdout)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke([], env={"VISITOR": "Lin"}).exit_code, 0)
        self.assertEqual(runner.invoke(["Ada"], env={"VISITOR": "Lin"}).exit_code, 0)
        self.assertEqual(runner.invoke(["--name", "Ada"]).exit_code, 2)
        self.assertEqual(runner.invoke([], env={"VISITOR": None}).exit_code, 0)
        greet()
        greet(name="direct")
        self.assertEqual(calls, ["Lin", "Ada", "World", "World", "direct"])

        @hug.argument()
        def invalid(*, name: str = "World"):
            self.fail()

        self.assertEqual(hug.test.invoke(invalid, "--help").exit_code, 2)

        @hug.option(prompt="Who")
        def ask(name: str):
            calls.append(name)

        result = hug.test.invoke(ask, input="Kim\n")
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(calls[-1], "Kim")
        with self.assertRaises(TypeError):
            ask()

    def test_decorated_checks_survive_wraps_and_reject_conflicts(self):
        from functools import wraps

        for updated in ((), ("__dict__",)):

            @hug.option("value", check=lambda value: False)
            def original(value: str):
                self.fail("check bypassed")

            @wraps(original, updated=updated)
            def wrapped(*args, **kwargs):
                return original(*args, **kwargs)

            result = hug.test.invoke(wrapped, "--value", "no")
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("value", result.stderr)
            self.assertNotIn("only one", result.stderr)

        @hug.option("value")
        def duplicate(value: Annotated[str, hug.Argument()]):
            self.fail()

        @hug.option("unknown")
        def missing(value: str):
            self.fail()

        @hug.argument()
        def ambiguous(a: str, b: str):
            self.fail()

        @hug.option("name")
        @hug.argument("name")
        def repeated(name: str):
            self.fail()

        for fn, detail in (
            (duplicate, "only one"),
            (missing, "unknown"),
            (ambiguous, "exactly one"),
            (repeated, "only one"),
        ):
            result = hug.test.invoke(fn, "--help")
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn(detail, result.stderr)
        with self.assertRaises(ValueError):
            hug.option("_private")
        with self.assertRaises(TypeError):
            hug.option("name", "-n", names=["--name"])

    def test_public_prompt_and_abort(self):
        self.assertIs(hug.prompt, hug.console.prompt)
        self.assertIs(hug.confirm, hug.console.confirm)
        calls = []

        def publish():
            hug.confirm("Continue?", abort=True)
            calls.append(hug.prompt("Label"))

        runner = hug.CliRunner(publish)
        denied = runner.invoke([], input="n\n")
        self.assertEqual(denied.exit_code, 1, denied)
        self.assertIn("Aborted!", denied.stderr)
        self.assertIsInstance(denied.exception, hug.Abort)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke([], input="y\nOK\n").exit_code, 0)
        self.assertEqual(calls, ["OK"])

    def test_command_environment_prefix_and_precedence(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli(env_prefix="APP")
        def show(
            label: str,
            name: Annotated[str, hug.Option(env=("PRIMARY", "SECONDARY"))] = "Ada",
            retry_count: int = 1,
            mode: Annotated[str, hug.Option(env=())] = "local",
        ):
            events.append((label, name, retry_count, mode, hug.console.env_prefix()))

        env = {
            "APP_LABEL": "ignored",
            "APP_NAME": "ignored",
            "PRIMARY": None,
            "SECONDARY": "Jo",
            "APP_RETRY_COUNT": "3",
            "APP_MODE": "remote",
        }
        runner = hug.CliRunner(app)
        help_text = runner.invoke(["show", "--help"], env=env).stdout
        self.assertIn("PRIMARY, SECONDARY", help_text)
        self.assertIn("APP_RETRY_COUNT", help_text)
        for name in ("APP_NAME", "APP_LABEL", "APP_MODE", "Jo"):
            self.assertNotIn(name, help_text)
        self.assertEqual(runner.invoke(["show"], env=env).exit_code, 2)
        self.assertEqual(
            runner.invoke(
                ["show", "X"], env={**env, "APP_RETRY_COUNT": "bad"}
            ).exit_code,
            2,
        )
        self.assertEqual(events, [])
        for args, primary, expected in (
            ([], None, ("Jo", 3)),
            ([], "", ("", 3)),
            (["--name", "Sam", "--retry-count", "4"], "Pam", ("Sam", 4)),
        ):
            result = runner.invoke(
                ["show", "X", *args], env={**env, "PRIMARY": primary}
            )
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(events[-2:], ["setup", ("X", *expected, "local", "APP")])
            self.assertIsNone(hug.console.env_prefix())
        show("X")
        self.assertEqual(events[-1], ("X", "Ada", 1, "local", None))

    def test_mounted_prefix_uses_canonical_path_and_restores_context(self):
        events = []

        def start(verbose: bool = False):
            events.append(verbose)

        app = hug.CLI(callback=start, env_prefix="APP")
        child = hug.CLI()

        @child.cli("clone-repo", aliases=("copy",))
        def clone(branch: str = "main"):
            events.append((branch, hug.console.env_prefix()))
            raise RuntimeError("stop")

        app.include(child, name="repo")
        result = hug.test.invoke(
            app,
            "repo",
            "copy",
            env={
                "APP_VERBOSE": "true",
                "APP_REPO_CLONE_REPO_BRANCH": "next",
                "APP_REPO_COPY_BRANCH": "wrong",
            },
        )
        self.assertEqual(result.exit_code, 1, result)
        self.assertEqual(events, [True, ("next", "APP_REPO_CLONE_REPO")])
        self.assertIsNone(hug.console.env_prefix())

    def test_prefix_never_supplies_prompt_or_file(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        app = hug.CLI(env_prefix="APP")

        @app.cli
        def save(
            force: Annotated[bool, hug.Option(prompt="Save?")], *, dest: hug.TextOutput
        ):
            self.fail("environment selected a file or confirmed an action")

        with TemporaryDirectory() as root:
            path = Path(root) / "output"
            env = {"APP_SAVE_FORCE": "true", "APP_SAVE_DEST": str(path)}
            for args in (["--dest", str(path)], ["--force"]):
                result = hug.test.invoke(app, "--no-input", "save", *args, env=env)
                self.assertEqual(result.exit_code, 2, result)
                self.assertFalse(path.exists())
        for prefix in ("", "my-prefix", "A=B", "1BAD", True):
            with self.assertRaises(ValueError):
                hug.CLI(env_prefix=prefix)
            with self.assertRaises(ValueError):
                hug.cli(env_prefix=prefix)
        for names in (("GOOD", "invalid-name"), ["BAD"], ("X", 1)):
            with self.assertRaises(ValueError):
                hug.Option(env=names)

    def test_discovery_and_binding(self):
        calls = []

        def search(
            name: Annotated[
                str,
                hug.Argument(metavar="✨username✨", env="QUERY_NAME", show_env=False),
            ] = "private",
            /,
            scope: Annotated[
                str,
                hug.Option(
                    "-s",
                    aliases=("-x", "--where"),
                    metavar="Search area",
                    default_label="current folder",
                ),
            ] = "private",
            legacy: Annotated[
                str, hug.Option(hidden=True, suggest=("sensitive",))
            ] = "",
        ):
            calls.append((name, scope, legacy))

        runner = hug.CliRunner(search)
        help_result = runner.invoke(["--help"])
        self.assertEqual(help_result.exit_code, 0, help_result)
        self.assertIn("Usage: search [OPTIONS] [✨username✨]", help_result.stdout)
        self.assertIn("Search area", help_result.stdout)
        self.assertIn("current folder", help_result.stdout)
        self.assertIn(
            "Usage: lookup", runner.invoke(["--help"], prog_name="lookup").stdout
        )
        completion = runner.invoke(["--completion", "bash"])
        self.assertEqual(completion.exit_code, 0, completion)
        for result in (help_result, completion):
            for marker in ("private", "QUERY_NAME", "legacy", "sensitive"):
                self.assertNotIn(marker, result.stdout)
        self.assertEqual(calls, [])
        for flag in ("-sdata", "-xdata", "--where=data"):
            result = runner.invoke([flag, "--legacy=old"], env={"QUERY_NAME": "Ada"})
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(calls, [("Ada", "data", "old")] * 3)

    def test_hidden_positional_keeps_usage(self):
        def greet(name: Annotated[str, hug.Argument(hidden=True)] = "World", /):
            print(name)

        runner = hug.CliRunner(greet)
        result = runner.invoke(["--help"])
        self.assertIn("[name]", result.stdout)
        self.assertNotIn("Arguments:", result.stdout)
        self.assertEqual(runner.invoke(["Ada"]).stdout, "Ada\n")
        self.assertEqual(runner.invoke([]).stdout, "World\n")

    def test_canonical_choices_before_setup(self):
        class Mode(StrEnum):
            north = "North"
            south = "South"

        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def show(
            size: Annotated[
                Literal["Small", "Large"], hug.Argument(case_sensitive=False)
            ],
            mode: Annotated[
                Mode, hug.Option(env="MODE", case_sensitive=False)
            ] = Mode.north,
        ):
            events.append((size, mode))

        runner = hug.CliRunner(app)
        for args in (["other"], ["SMALL", "--mode=private"]):
            result = runner.invoke(["show", *args], env={"MODE": None})
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private", result.stderr)
        self.assertEqual(events, [])
        for args, env in ((["--mode=SoUTH"], "bad"), ([], "south")):
            result = runner.invoke(["show", "smALL", *args], env={"MODE": env})
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(events, ["setup", ("Small", Mode.south)] * 2)
        self.assertIs(events[1][1], Mode.south)
        show("Small")
        self.assertIs(events[-1][1], Mode.north)

    def test_ambiguous_or_unsafe_metadata(self):
        def invalid(
            item: Annotated[Literal["ß", "SS"], hug.Argument(case_sensitive=False)],
        ):
            self.fail("ambiguous")

        result = hug.CliRunner(invalid).invoke(["ss"])
        self.assertEqual(result.exit_code, 2)
        self.assertIn("ambiguous", result.stderr)
        for marker in (hug.Argument, hug.Option):
            with self.assertRaises(ValueError):
                marker(metavar="name\nnext")
            with self.assertRaises(ValueError):
                marker(default_label="\x1b[31m")
        with self.assertRaises(ValueError):
            hug.Option(aliases=["-h"])

    def test_marker_bounds_share_cli_validation_and_leave_python_calls_alone(self):
        seen = []
        app = hug.CLI(callback=lambda: seen.append("setup"))

        @app.cli
        @hug.option("score", bounds=(0.666, 3.42), env="SCORE")
        def rate(
            rank: Annotated[int, hug.Argument(bounds=(1, 10))], score: float = 1.0
        ):
            seen.append((rank, score))

        runner = hug.CliRunner(app)
        help_result = runner.invoke(["rate", "--help"])
        self.assertIn("<float range>", help_result.stdout)
        self.assertIn("1<=x<=10", help_result.stdout)
        for args in (["0"], ["11"], ["1", "--score", "0.665"]):
            result = runner.invoke(["rate", *args])
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("outside_bounds", result.stderr)
        self.assertEqual(runner.invoke(["rate", "10"], env={"SCORE": "4"}).exit_code, 2)
        self.assertFalse(seen)
        for rank, score in ((1, 0.666), (10, 3.42)):
            result = runner.invoke(["rate", str(rank)], env={"SCORE": str(score)})
            self.assertEqual(result.exit_code, 0, result)
        rate(0, 4.0)
        self.assertEqual(seen, ["setup", (1, 0.666), "setup", (10, 3.42), (0, 4.0)])

    def test_marker_bounds_reject_mixed_rules(self):
        for marker in (hug.Argument, hug.Option):
            for limits in ((None, None), (2, 1), (True, 4), (0, float("inf"))):
                with self.assertRaises(ValueError):
                    marker(bounds=limits)
            with self.assertRaisesRegex(ValueError, "clamp"):
                marker(bounds=(0, 1), clamp=(0, 1))

            def invalid(value: Annotated[int, marker(bounds=(0, 1)), hug.Range(ge=0)]):
                self.fail("conflicting declaration dispatched")

            result = hug.CliRunner(invalid).invoke(["--help"])
            self.assertEqual(result.exit_code, 2)
            self.assertIn("without another range", result.stderr)

    def test_clamp_before_checks_and_callbacks_only_for_cli(self):
        events = []

        def check(value):
            events.append(("check", value))
            return value != 4

        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def rate(
            rank: Annotated[int, hug.Argument(clamp=(None, 10), check=check)],
            score: Annotated[float, hug.Option(clamp=(0, 100), env="SCORE")] = 0.0,
        ):
            events.append((rank, score))

        runner = hug.CliRunner(app)
        result = runner.invoke(["rate", "--help"])
        self.assertIn("max 10", result.stdout)
        self.assertIn("min 0, max 100", result.stdout)
        for argv in (["bad"], ["1", "--score=nan"], ["1", "--score=1e400"]):
            result = runner.invoke(["rate", *argv], env={"SCORE": None})
            self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(events, [])
        result = runner.invoke(["rate", "4"], env={"SCORE": "1"})
        self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(events, [("check", 4)])
        for args, env, expected in (
            (["11", "--score=-3"], "bad", (10, 0.0)),
            (["5"], "101", (5, 100.0)),
            (["5"], "inf", (5, 100.0)),
            (["-1"], None, (-1, 33.5)),
        ):
            result = runner.invoke(
                ["rate", *args],
                env={"SCORE": env},
                default_map={"rate": {"score": 33.5}},
            )
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(events[-3:], [("check", expected[0]), "setup", expected])
            self.assertIs(type(events[-1][1]), float)
        rate(11, 101.0)
        self.assertEqual(events[-1], (11, 101.0))

    def test_repeated_clamp_before_setup(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        def check(numbers):
            events.append(numbers.copy())
            allowed = numbers != [0]
            numbers.clear()
            return allowed

        @app.cli
        def limit(
            value: Annotated[int, hug.Argument(clamp=(0, 10))],
            numbers: Annotated[list[int], hug.Option(clamp=(0, 10), check=check)],
        ):
            events.append((value, numbers))

        runner = hug.CliRunner(app)
        help_text = runner.invoke(["limit", "--help"]).stdout
        self.assertIn("repeatable", help_text)
        self.assertEqual(help_text.count("min 0, max 10"), 2)
        for args in ([], ["--numbers", "1", "--numbers", "bad"]):
            result = runner.invoke(["limit", "11", *args])
            self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(events, [])
        result = runner.invoke(["limit", "11", "--numbers", "-1"])
        self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(events, [[0]])
        events.clear()
        result = runner.invoke(["limit", "11", "--numbers", "-1", "--numbers", "11"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(events, [[0, 10], "setup", (10, [0, 10])])
        limit(11, [-1, 11])
        self.assertEqual(events[-1], (11, [-1, 11]))

    def test_float_list_clamp_sources(self):
        events = []

        def limit(
            values: Annotated[
                list[float] | None, hug.Option(clamp=(0, None), env="LIMIT_VALUES")
            ] = None,
        ):
            events.append(values)

        runner = hug.CliRunner(limit)
        defaults = [-1.0, 3.5]
        for args, env, expected in (
            ([], None, [0.0, 3.5]),
            ([], "-1.5 2.5", [0.0, 2.5]),
            (["--values=-4", "--values=1.5"], "bad", [0.0, 1.5]),
        ):
            result = runner.invoke(
                args, env={"LIMIT_VALUES": env}, default_map={"values": defaults}
            )
            self.assertEqual(result.exit_code, 0, result)
            actual = events.pop()
            self.assertEqual(actual, expected)
            self.assertIs(type(actual[0]), float)
        self.assertEqual(defaults, [-1.0, 3.5])
        self.assertEqual(runner.invoke(["--values=nan"]).exit_code, 2)
        self.assertEqual(events, [])

    def test_bad_clamp_contract(self):
        for limits in (
            (False, 10),
            (2, 1),
            (None, None),
            (None, float("inf")),
            (0, 1 << 63),
        ):
            with self.assertRaises(ValueError):
                hug.Option(clamp=limits)
        for annotation, default in (
            (Annotated[list[int] | None, hug.Option(clamp=(1.5, 10))], None),
            (Annotated[list[bool] | None, hug.Option(clamp=(1, 10))], None),
            (Annotated[int, hug.Option(clamp=(1.5, 10))], 2),
            (Annotated[int, hug.Option(clamp=(1, 10))], 0),
            (Annotated[str, hug.Option(clamp=(1, 10))], "x"),
            (Annotated[int, hug.Option(clamp=(1, 10), count=True)], 1),
        ):

            def bad(value: annotation = default):
                self.fail("Invalid command")

            result = hug.CliRunner(bad).invoke([])
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("clamp", result.stderr)

    def test_factory_precedence_and_isolation(self):
        events = []

        def value():
            events.append("made")
            return "generated"

        def greet(
            name: Annotated[str, hug.Argument(env="NAME", default_factory=value)],
        ):
            print(name)

        runner = hug.CliRunner(greet)
        help_result = runner.invoke(["--help"])
        self.assertIn("[name]", help_result.stdout)
        self.assertIn("[default: (dynamic)]", help_result.stdout)
        self.assertEqual(runner.invoke(["--completion", "bash"]).exit_code, 0)
        for argv, env, defaults, expected in (
            (["explicit"], "env", {"name": "settings"}, "explicit"),
            ([], "env", {"name": "settings"}, "env"),
            ([], None, {"name": "settings"}, "settings"),
        ):
            result = runner.invoke(argv, env={"NAME": env}, default_map=defaults)
            self.assertEqual(result.stdout, expected + "\n", result)
        self.assertEqual(events, [])
        for _ in range(2):
            result = runner.invoke([], env={"NAME": None})
            self.assertEqual(result.stdout, "generated\n", result)
        self.assertEqual(events, ["made", "made"])
        with self.assertRaises(TypeError):
            greet()

    def test_factory_before_setup_and_ambiguity(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def create(units: Annotated[int, hug.Option(default_factory=lambda: "bad")]):
            events.append(units)

        @app.cli
        def conflicting(
            units: Annotated[int, hug.Option(default_factory=lambda: 1)] = 1,
        ):
            events.append(units)

        runner = hug.CliRunner(app)
        for args in (["create"], ["conflicting"]):
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("bad", result.stderr)
        self.assertEqual(events, [])
        result = runner.invoke(["create", "--units=3"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(events, ["setup", 3])

    def test_parser_defaults_and_bad_result(self):
        class Item:
            def __init__(self, name):
                self.name = name

        events = []

        def parse(value):
            events.append(value)
            if value == "broken":
                raise ValueError("private data")
            if value == "wrong":
                return 42
            return Item(value.upper())

        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def show(item: Annotated[Item, hug.Option(parser=parse)] = "foo"):
            events.append(item.name)

        runner = hug.CliRunner(app)
        self.assertEqual(runner.invoke(["show", "--help"]).exit_code, 0)
        self.assertEqual(events, [])
        for value in ("wrong", "broken"):
            result = runner.invoke(["show", "--item", value])
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private", result.stderr)
        self.assertEqual(events, ["wrong", "broken"])
        result = runner.invoke(["show"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(events[-3:], ["foo", "setup", "FOO"])
        show(Item("unchanged"))
        self.assertEqual(events[-1], "unchanged")


class ExactOptionNames(unittest.TestCase):
    def test_public_flags_and_keyword_identity(self):
        seen = []

        def lookup(
            user_name: Annotated[
                str, hug.Option(names=("--name", "-n"), env="TEST_LOOKUP_NAME")
            ],
        ):
            seen.append(user_name)

        runner = hug.CliRunner(lookup)
        for args, expected in (
            (["--name", "Ada"], "Ada"),
            (["-nLin"], "Lin"),
            (["--name=--user-name"], "--user-name"),
            ([], "env"),
        ):
            result = runner.invoke(args, env={"TEST_LOOKUP_NAME": "env"})
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(seen.pop(), expected)
        for args in (["--help"], ["--completion", "bash"]):
            result = runner.invoke(args, prog_name="lookup")
            self.assertEqual(result.exit_code, 0, result)
            self.assertIn("--name", result.stdout)
            self.assertIn("-n", result.stdout.replace("--name", ""))
            self.assertNotIn("--user-name", result.stdout)
        for args in (
            ["--user-name=private"],
            ["--user-name", "private"],
            ["-nA", "--name=B"],
        ):
            result = runner.invoke(args, env={"TEST_LOOKUP_NAME": None})
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertNotIn("private", result.stderr)
        for args in ([], ["--name"], ["-n"], ["--name", "--other"]):
            result = runner.invoke(args, env={"TEST_LOOKUP_NAME": None})
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("'--name'", result.stderr)
            self.assertNotIn("--user-name", result.stderr)
        self.assertEqual(seen, [])
        lookup(user_name="Python")
        self.assertEqual(seen, ["Python"])

    def test_short_only_and_missing_fields(self):
        def greet(person: str, user_name: Annotated[int, hug.Option(names=["-n"])]):
            self.fail("invalid values invoked handler")

        runner = hug.CliRunner(greet)
        help_text = runner.invoke(["--help"]).stdout
        self.assertIn("[OPTIONS] {person}", help_text)
        self.assertIn("[required]", help_text)
        self.assertNotIn("--user-name", help_text)
        missing = runner.invoke([])
        self.assertEqual(missing.exit_code, 2, missing)
        self.assertIn("Missing argument 'person'.", missing.stderr)
        self.assertIn("Missing option '-n'.", missing.stderr)
        self.assertIn("Invalid value for '-n'", runner.invoke(["Ada", "-nx"]).stderr)
        self.assertEqual(runner.invoke(["Ada", "--user-name=1"]).exit_code, 2)

    def test_exact_names_conflict_before_setup(self):
        with self.assertRaises(ValueError):
            hug.Option(names=["-n", "-n"])
        with self.assertRaises(ValueError):
            hug.Option("-n", names=["--name"])
        app = hug.CLI(callback=lambda: self.fail("setup"))

        @app.cli
        def bad(one: Annotated[str, hug.Option(names=["--two"])], *, two: str):
            self.fail("handler")

        result = hug.CliRunner(app).invoke(["bad", "--two", "x"])
        self.assertEqual(result.exit_code, 2, result)
        self.assertIn("Conflicting", result.stderr)


class TypedChoices(unittest.TestCase):
    def test_fixed_and_repeated_choices(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def order(
            scoops: tuple[int, Literal["vanilla", "chocolate"]],
            toppings: Annotated[
                list[Literal["nuts", "fudge"]], hug.Option(names=["--topping"])
            ],
        ):
            events.append((scoops, toppings))

        runner = hug.CliRunner(app)
        help_text = runner.invoke(["order", "--help"]).stdout
        self.assertIn("scoops <int,vanilla|chocolate>", help_text)
        self.assertIn("--topping <list[nuts|fudge]>", help_text)
        self.assertNotIn("--toppings", help_text)
        for words, field in (
            ("2 private --topping nuts", "scoops"),
            ("2 vanilla --topping nuts --topping private", "--topping"),
            ("2 --topping nuts", "scoops"),
            ("2 vanilla", "--topping"),
            ("2 vanilla --toppings nuts", "--toppings"),
        ):
            result = runner.invoke(["order", *words.split()])
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertIn(field, result.stderr)
            self.assertNotIn("private", result.stderr)
        self.assertEqual(events, [])
        result = runner.invoke(
            ["order", "2", "--topping=nuts", "vanilla", "--topping", "fudge"]
        )
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(events, ["setup", ((2, "vanilla"), ["nuts", "fudge"])])
        events.clear()
        order(scoops=(1, "chocolate"), toppings=["nuts"])
        self.assertEqual(events, [((1, "chocolate"), ["nuts"])])

    def test_python_equal_literals_and_repeated_rows(self):
        seen = []

        def choose(
            value: Literal[1, True],
            rows: Annotated[
                list[tuple[Literal["A", "B"], int]], hug.Option(case_sensitive=False)
            ],
            *,
            items: list[Literal[1, True]],
        ):
            seen.append((value, rows, items))

        runner = hug.CliRunner(choose)
        for word, expected in (("True", True), ("1", 1)):
            result = runner.invoke(
                [
                    word,
                    "--rows",
                    "a",
                    "2",
                    "--rows",
                    "B",
                    "3",
                    "--items",
                    "1",
                    "--items",
                    "True",
                ]
            )
            self.assertEqual(result.exit_code, 0, result)
            value, rows, items = seen.pop()
            self.assertIs(type(value), type(expected))
            self.assertEqual(value, expected)
            self.assertEqual(rows, [("A", 2), ("B", 3)])
            self.assertEqual(list(map(type, items)), [int, bool])
        self.assertEqual(
            runner.invoke(["1", "--rows", "other", "2", "--items", "1"]).exit_code, 2
        )
        self.assertEqual(seen, [])

    def test_ambiguous_or_invalid_choice_defaults(self):
        def collision(items: list[Literal[1, "1"]]):
            self.fail("ambiguous")

        def folded(
            pair: Annotated[
                tuple[Literal["SS", "ß"], int], hug.Option(case_sensitive=False)
            ],
        ):
            self.fail("ambiguous")

        def wrong(pair: tuple[Literal[1, 2], str] = (True, "private")):
            self.fail("wrong type")

        for command in (collision, folded, wrong):
            result = hug.CliRunner(command).invoke(["--help"])
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private", result.stderr)


class NumericCommandInputs(unittest.TestCase):
    def test_repeated_range_and_defaults_before_setup(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def rate(values: list[Annotated[int, hug.Range(gt=0, le=10)]]):
            events.append(values)

        runner = hug.CliRunner(app)
        help_text = runner.invoke(["rate", "--help"])
        self.assertIn("0<x<=10", help_text.stdout)
        for args, defaults in (
            (["--values", "3", "--values", "0"], {}),
            (["--values", "11"], {}),
            ([], {"values": [1, -1]}),
        ):
            result = runner.invoke(["rate", *args], default_map=defaults)
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("Invalid value for '--values'", result.stderr)
        self.assertEqual(events, [])
        self.assertEqual(
            runner.invoke(["rate", "--values", "10", "--values", "1"]).exit_code, 0
        )
        self.assertEqual(events, ["setup", [10, 1]])
        rate([0])
        self.assertEqual(events[-1], [0])

    def test_row_labels_and_bounds(self):
        seen = []
        app = hug.CLI(callback=lambda: seen.append("setup"))

        @app.cli
        def collect(
            item: Annotated[
                list[tuple[str, Annotated[int, hug.Range(gt=0)]]],
                hug.Option(env="ITEMS"),
            ],
            verbose: bool = False,
        ):
            seen.append((item, verbose))

        runner = hug.CliRunner(app)
        for word in ("--help", "--verbose", "--no-verbose", "--item", "--traceback"):
            result = runner.invoke(
                ["collect", "--item", word, "1"], env={"ITEMS": None}
            )
            self.assertEqual(result.exit_code, 2, result)
        for env in ("apple 2 pear 0", "apple 2 pear"):
            result = runner.invoke(["collect"], env={"ITEMS": env})
            self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(seen, [])
        result = runner.invoke(
            ["collect", "--item", "--width", "2", "--item", "--height", "3"]
        )
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(seen, ["setup", ([("--width", 2), ("--height", 3)], False)])

    def test_optional_parser_and_custom_numeric_type(self):
        class Port(int):
            pass

        events = []

        def parse(word):
            events.append(word)
            return None if word == "auto" else int(word)

        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def serve(
            port: Annotated[Port, hug.Range(gt=0, le=65535), hug.Option(parser=Port)],
            jobs: Annotated[
                int | None,
                hug.Range(ge=1, le=8),
                hug.Option(parser=parse, clamp=(1, None)),
            ] = None,
        ):
            self.assertIs(type(port), Port)
            events.append((port, jobs))

        runner = hug.CliRunner(app)
        self.assertIn("<Port range>", runner.invoke(["serve", "--help"]).stdout)
        for word in ("0", "65536", str(2**80), "private"):
            result = runner.invoke(["serve", "--port", word])
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private", result.stderr)
        self.assertEqual(events, [])
        result = runner.invoke(["serve", "--port", "80", "--jobs", "9"])
        self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(events, ["9"])
        for word, expected in (("auto", None), ("0", 1), ("8", 8)):
            result = runner.invoke(["serve", "--port", "80", "--jobs", word])
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(events[-3:], [word, "setup", (80, expected)])


class TypedCommandHelp(unittest.TestCase):
    def test_text_placeholder_is_only_ignored_for_display(self):
        calls = []
        app = hug.CLI(callback=lambda: calls.append("setup"))

        @app.cli
        def number(value: Annotated[int, hug.Option()] = "private"):
            calls.append(value)

        @app.cli
        def positional(value: Annotated[int, hug.Argument()] = "private"):
            calls.append(value)

        @app.cli
        def read(value: Annotated[hug.TextInput, hug.Option()] = "private"):
            calls.append(value)

        runner = hug.CliRunner(app)
        for command, label in (
            ("number", "<int>"),
            ("positional", "<int>"),
            ("read", "<TextInput>"),
        ):
            result = runner.invoke([command, "--help"])
            self.assertEqual(result.exit_code, 0, result)
            self.assertIn(label, result.stdout)
            self.assertIn("Invalid command declaration", result.stderr)
            self.assertNotIn("private", result.stdout + result.stderr)
        for args in (
            ["number"],
            ["number", "--value", "1"],
            ["positional"],
            ["positional", "1"],
            ["--completion", "bash"],
        ):
            result = runner.invoke(args, prog_name="demo")
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private", result.stdout + result.stderr)
        self.assertEqual(calls, [])

    def test_conflicting_factory_still_rejected_on_help(self):
        def number(value: Annotated[int, hug.Option(default_factory=int)] = "private"):
            raise AssertionError

        result = hug.CliRunner(number).invoke(["--help"])
        self.assertEqual(result.exit_code, 2, result)
        self.assertIn("factory or a default", result.stderr)

    def test_hidden_choice_labels_keep_validation(self):
        class State(StrEnum):
            active = "running"
            done = "finished"

        calls = []

        def select(
            states: Annotated[list[State], hug.Option(show_choices=False)],
            mode: Annotated[State, hug.Option(show_choices=False)] = State.done,
        ):
            calls.append((states, mode))

        runner = hug.CliRunner(select)
        help_result = runner.invoke(["--help"])
        self.assertIn("<State>", help_result.stdout)
        self.assertIn("<list[State]>", help_result.stdout)
        for result in (help_result, runner.invoke(["--completion", "bash"])):
            self.assertEqual(result.exit_code, 0, result)
            for word in ("running", "finished"):
                self.assertNotIn(word, result.stdout)
        self.assertEqual(runner.invoke(["--states", "unknown"]).exit_code, 2)
        self.assertEqual(runner.invoke(["--states", "running"]).exit_code, 0)
        self.assertEqual(calls, [([State.active], State.done)])
        for marker in (hug.Argument, hug.Option):
            with self.assertRaises(TypeError):
                marker(show_choices=1)

    def test_collection_labels_and_custom_brackets(self):
        def choose(
            word: Annotated[str, hug.Argument(metavar="[WORD]")] = "x",
            /,
            *,
            pair: tuple[int, str],
            labels: list[str],
            numbers: set[int],
        ):
            raise AssertionError

        result = hug.CliRunner(choose).invoke(["--help"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertNotIn("[[WORD]]", result.stdout)
        for text in ("[WORD]", "<int,str>...", "<list[str]>", "<set[int]>"):
            self.assertIn(text, result.stdout)


class PublicDefaultHelp(unittest.TestCase):
    def test_publish_declared_default_only(self):
        def greet(
            name: Annotated[str, hug.Argument(env="GUEST")] = "World",
            /,
            private: str = "not public",
            value: Annotated[
                str, hug.Option(names=("--api-key",), help="{default}")
            ] = "private-alias",
            api_token: Annotated[
                str, hug.Option(help="Credential {default}")
            ] = "secret",
            masked: Annotated[
                str, hug.Option(prompt="Value", hide_input=True, help="{default}")
            ] = "hidden-input",
        ):
            """Say hello.

            Args:
                name: Who to greet {default}
            """
            print(name)

        runner = hug.CliRunner(greet)
        result = runner.invoke(
            ["--help"], env={"GUEST": "from-env"}, default_map={"name": "from-runner"}
        )
        self.assertEqual(result.exit_code, 0, result)
        self.assertIn("[default: World]", result.stdout)
        self.assertIn("Who to greet", result.stdout)
        for text in (
            "not public",
            "private-alias",
            "secret",
            "from-env",
            "from-runner",
            "hidden-input",
            "{default}",
        ):
            self.assertNotIn(text, result.stdout + result.stderr)
        completion = runner.invoke(["--completion", "bash"])
        self.assertEqual(completion.exit_code, 0, completion)
        self.assertNotIn("World", completion.stdout)

    def test_previews_do_not_evaluate_values_or_templates(self):
        calls = []

        def sample(
            *,
            message: Annotated[
                str, hug.Option(help="Literal {default.upper()} {default}")
            ] = "line\n\x1b[31m{key}",
            path: Annotated[
                str,
                hug.Option(
                    help="{default}", default_factory=lambda: calls.append("factory")
                ),
            ],
        ):
            calls.append(message)

        result = hug.CliRunner(sample).invoke(["--help"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertIn(r"line\n\x1b[31m{key}", result.stdout)
        self.assertNotIn("\x1b", result.stdout)
        self.assertIn("{default.upper()}", result.stdout)
        self.assertIn("[default: (dynamic)]", result.stdout)
        self.assertEqual(calls, [])

    def test_fixed_and_enum_collection_defaults(self):
        class Food(StrEnum):
            fruit = "fruit"
            cheese = "cheese"

        def order(
            pair: Annotated[tuple[str, str], hug.Argument(help="Pair {default}")] = (
                "one",
                "two",
            ),
            /,
            food: tuple[Food, ...] = (Food.cheese, Food.fruit),
        ):
            """Args:
            food: Items {default}
            """
            raise AssertionError

        result = hug.CliRunner(order).invoke(["--help"])
        self.assertEqual(result.exit_code, 0, result)
        for text in (
            "[pair]...",
            "exactly 2 values",
            "[default: one, two]",
            "[default: cheese, fruit]",
        ):
            self.assertIn(text, result.stdout)
