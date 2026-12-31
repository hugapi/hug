"""Exercise per-invocation defaults through an installed command runner."""

import io
import sys
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated, Literal
from unittest.mock import patch
from uuid import UUID

import hug


class RunnerDefaults(unittest.TestCase):
    def test_conflict_details_precede_setup_and_keep_private_values_out(self):
        calls = []
        app = hug.CLI(callback=lambda: calls.append("setup"))

        def default():
            calls.append("factory")
            return "private"

        @app.cli
        def duplicate(value: Annotated[str, hug.Argument(), hug.Option()]):
            calls.append(value)

        @app.cli
        def mixed(value: Annotated[str, hug.Option()] = hug.Argument(help="private")):
            calls.append(value)

        @app.cli
        def both(
            value: Annotated[str, hug.Option(default_factory=default)] = "private",
        ):
            calls.append(value)

        @app.cli
        @hug.argument(default_factory=default)
        def decorated(value: str = "private"):
            calls.append(value)

        @app.cli
        def misplaced(value: Annotated[str, hug.Argument(default="private")]):
            calls.append(value)

        runner = hug.CliRunner(app)
        for name, code, markers in (
            ("duplicate", "duplicate_marker", (hug.Argument, hug.Option)),
            ("mixed", "marker_default", (hug.Option, hug.Argument)),
            ("both", "factory_default", (hug.Option,)),
            ("decorated", "factory_default", (hug.Argument,)),
            ("misplaced", "argument_default", (hug.Argument,)),
        ):
            for tail in ([], ["--help"], ["explicit"]):
                with self.subTest(name=name, tail=tail):
                    result = runner.invoke([name, *tail])
                    self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
                    self.assertIn(f"{name}: value:", result.stderr)
                    error = result.exception
                    self.assertIsInstance(error, hug.ParameterConflict)
                    self.assertEqual(
                        (error.parameter, error.code, error.markers),
                        ("value", code, markers),
                    )
                    self.assertIsNone(error.__traceback__)
                    self.assertNotIn(
                        "private", result.stderr + repr(error) + repr(vars(error))
                    )
        self.assertEqual(calls, [])
        both()
        self.assertEqual(calls, ["private"])

    def test_argument_default_is_discarded_before_annotation_caching(self):
        class Private:
            def __repr__(self):
                raise AssertionError("read a private default")

            __hash__ = __repr__

        marker = hug.Argument(default=Private())
        self.assertNotEqual(marker, hug.Argument())
        self.assertNotIn("Private", repr(marker))

        def standalone(value: Annotated[str, marker]):
            self.fail()

        with self.assertRaisesRegex(TypeError, "value: Argument cannot declare"):
            hug.Command(standalone)

        def prepare(value: Annotated[str | None, marker] = None):
            self.fail()

        app = hug.CLI(callback=prepare)

        @app.cli
        def launch():
            self.fail()

        result = hug.test.invoke(app, "launch")
        self.assertEqual(result.exit_code, 2, result)
        self.assertIsInstance(result.exception, hug.ParameterConflict)
        self.assertEqual(result.exception.code, "argument_default")

    def test_root_conflict_and_ordinary_usage_errors_are_distinct(self):
        def prepare(*, count: Annotated[int, hug.Option(), hug.Option()] = 2):
            self.fail()

        app = hug.CLI(callback=prepare)

        @app.cli
        def launch():
            self.fail()

        result = hug.test.invoke(app, "launch")
        self.assertEqual(result.exit_code, 2, result)
        self.assertIsInstance(result.exception, hug.ParameterConflict)
        self.assertEqual(result.exception.parameter, "count")
        self.assertEqual(result.exception.code, "duplicate_marker")

        def show(count: int):
            self.fail()

        result = hug.test.invoke(show, "wrong")
        self.assertEqual(result.exit_code, 2, result)
        self.assertNotIsInstance(result.exception, hug.ParameterConflict)

    def test_one_numeric_list_item_uses_the_normal_validators(self):
        events = []

        @hug.option("nums", default_factory=list)
        def main(nums: list[int]):
            events.append(nums)

        runner = hug.CliRunner(main)
        for value in (7, 0, [8, 9]):
            result = runner.invoke([], default_map={"nums": value})
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(runner.invoke([]).exit_code, 0)
        self.assertEqual(events, [[7], [0], [8, 9], []])
        for value in (None, 1.5, "7", b"7", {"x": 1}):
            result = runner.invoke([], default_map={"nums": value})
            self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(len(events), 4)

        @hug.option(default_factory=lambda: 7)
        def invalid(nums: list[int]):
            events.append(nums)

        def pair(nums: tuple[int, int]):
            events.append(nums)

        def series(nums: tuple[int, ...]):
            events.append(nums)

        def rows(*, nums: list[tuple[int, int]]):
            events.append(nums)

        self.assertEqual(hug.test.invoke(invalid).exit_code, 2)
        for command in (pair, series, rows):
            result = hug.test.invoke(command, default_map={"nums": 7})
            self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(len(events), 4)

    def test_bad_list_declaration_identifies_parameter_before_setup(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def collect(items: list[str, int]):
            events.append(items)

        for args in (["collect", "hello", "342"], ["collect", "--help"]):
            result = hug.CliRunner(app).invoke(args)
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("items: expected one list item type", result.stderr)
        self.assertFalse(events)

    @unittest.skipIf(sys.platform == "win32", "Windows uses the locale")
    def test_byte_defaults_follow_input_then_filesystem_then_utf8(self):
        events = []

        def show(*, name: str, tags: list[str]):
            events.append((name, tags, sys.stdin.encoding))

        runner = hug.CliRunner(show)
        for encoding, filesystem, value, expected in (
            ("latin-1", "utf-8", b"\xc3\xa9", "Ã©"),
            ("ascii", "latin-1", b"\xff", "ÿ"),
            (None, "latin-1", b"\xff", "ÿ"),
            ("ascii", "ascii", b"\xc3\xa9\xff", "é�"),
            ("ascii", "utf-16", b"\xff", "�"),
        ):
            with (
                patch("sys.stdin", SimpleNamespace(encoding=encoding)),
                patch("sys.getfilesystemencoding", return_value=filesystem),
            ):
                result = runner.invoke(
                    [], default_map={"name": value, "tags": [value, b"--help"]}
                )
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(events.pop(), (expected, [expected, "--help"], "utf-8"))

        with patch("sys.stdin", SimpleNamespace(encoding="private-unknown-codec")):
            defaults = {"name": b"private-data", "tags": ["ok"]}
            result = runner.invoke([], default_map=defaults)
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private", result.output)
            self.assertEqual(events, [])
            result = runner.invoke(["--name", "public"], default_map=defaults)
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(events, [("public", ["ok"], "utf-8")])

    def test_prompt_hints_use_declared_defaults_only_on_empty_answers(self):
        calls = []

        @hug.option("city", prompt="City {default}", env="DESTINATION")
        @hug.prompts(
            send="Send {default}", count="Count {default}", flavor="Flavor {choices}"
        )
        def main(
            *,
            city: str = "Paris",
            send: bool = False,
            count: int = 0,
            flavor: Literal["a", "b"],
        ):
            calls.append((city, send, count, flavor))

        runner = hug.CliRunner(main)
        env = {"CI": None, "DESTINATION": None}
        for answer in ("", "\nmaybe\n", "\n\n\nc\n"):
            self.assertEqual(runner.invoke([], env=env, input=answer).exit_code, 2)
        self.assertEqual(calls, [])
        result = runner.invoke([], input="\n\n\na\n", env=env)
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(
            result.stderr, "City [Paris]: Send [y/N]: Count [0]: Flavor (a, b): "
        )
        for argv, source, defaults, expected in (
            (["--city", "Oslo"], "Rome", {"city": "Lyon"}, "Oslo"),
            ([], "Rome", {"city": "Lyon"}, "Rome"),
            ([], None, {"city": "Lyon"}, "Lyon"),
        ):
            result = runner.invoke(
                argv,
                env={**env, "DESTINATION": source},
                default_map=defaults,
                input="y\n2\nb\n",
            )
            self.assertEqual(result.exit_code, 0, result)
            self.assertNotIn("City", result.stderr)
            self.assertEqual(calls[-1], (expected, True, 2, "b"))
        main(flavor="a")
        self.assertEqual(calls[0], calls[-1])
        self.assertEqual(calls[0], ("Paris", False, 0, "a"))

    def test_prompt_hints_reject_private_and_dynamic_values_before_reading(self):
        calls = []
        for settings in (
            {"hide_input": True},
            {"confirmation": True},
            {"hidden": True},
            {"names": ("--password",)},
            {"env": "SECRET"},
            {"default_label": "local"},
            {"default": "override"},
            {"show_choices": False},
        ):
            with self.subTest(settings=settings):

                @hug.option(prompt="Value {default}", **settings)
                def main(value: str = "private"):
                    calls.append(value)

                result = hug.test.invoke(main, input="\n", env={"CI": None})
                self.assertEqual(result.exit_code, 2, result)
                self.assertNotIn("private", result.output)
                self.assertNotIn("override", result.output)

        @hug.option(
            prompt="Value {default}", default_factory=lambda: calls.append("factory")
        )
        def dynamic(value: str):
            calls.append(value)

        @hug.option(prompt="Secret {choices}")
        def secret(value_secret: Literal["private", "other"]):
            calls.append(value_secret)

        for command in (dynamic, secret):
            result = hug.test.invoke(command, input="\n", env={"CI": None})
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private", result.output)
        self.assertEqual(calls, [])

    def test_single_prompt_settings_are_explicit(self):
        calls = []

        @hug.prompts(confirmation="Receipt")
        @hug.prompts("password", "Password", hide_input=True, confirmation=True)
        def join(confirmation: str, password: str):
            calls.append((confirmation, password))

        for answer in ("", "yes\nprivate\n", "yes\nprivate\nother\n"):
            result = hug.test.invoke(join, input=answer, env={"CI": None})
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private", result.output)
        self.assertEqual(calls, [])
        result = hug.test.invoke(
            join, input="yes\nprivate\nprivate\n", env={"CI": None}
        )
        self.assertEqual(result.exit_code, 0, result)
        self.assertNotIn("private", result.output)
        self.assertEqual(calls, [("yes", "private")])
        join("no", "direct")
        self.assertEqual(calls[-1], ("no", "direct"))
        for args, settings in (
            (("password", "Password"), {}),
            (("password", "Password"), {"hide_input": 1}),
            (("city", "City"), {"confirmation": "true"}),
            (("city", "City"), {"extra": True}),
            (("city", ""), {}),
            (("city",), {}),
        ):
            with self.assertRaises(ValueError):
                hug.prompts(*args, **settings)

    def test_public_prompt_declarations(self):
        for labels in (
            {},
            {"password": "Enter"},
            {"email": " "},
            {"city": "City\n"},
            {"name": True},
        ):
            with self.assertRaises(ValueError):
                hug.prompts(**labels)

        def greet(*, name: str):
            print(name)

        self.assertIs(hug.prompts(name="Name")(greet), greet)
        result = hug.test.invoke(greet, input="Ada\n", env={"CI": None})
        self.assertEqual((result.stdout, result.stderr), ("Ada\n", "Name: "))
        hug.option("name", prompt="Again")(greet)
        result = hug.test.invoke(greet, input="Ada\n", env={"CI": None})
        self.assertEqual(result.exit_code, 2)
        self.assertIn("only one CLI input marker", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_positional_environment_words_are_data_and_only_fill_missing_inputs(self):
        calls = []

        @hug.argument(env=("FIRST_NAMES", "OTHER_NAMES"))
        def greet(names: list[str] | None = None):
            calls.append(names)

        runner = hug.CliRunner(greet)
        defaults = {"names": ["default"]}
        env = {"FIRST_NAMES": None, "OTHER_NAMES": "--help  Ada\tLovelace"}
        for args, override, expected in (
            ([], {}, ["--help", "Ada", "Lovelace"]),
            ([], {"FIRST_NAMES": "Grace"}, ["Grace"]),
            ([], {"OTHER_NAMES": None}, ["default"]),
            (["Ada Lovelace"], {}, ["Ada Lovelace"]),
        ):
            result = runner.invoke(args, default_map=defaults, env=env | override)
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(calls[-1], expected)
        self.assertEqual(defaults, {"names": ["default"]})
        greet(names=["direct"])
        self.assertEqual(calls[-1], ["direct"])

    def test_positional_environment_validation_and_explicit_words(self):
        calls = []

        @hug.argument(env="COUNTS")
        def total(counts: list[int]):
            calls.append(counts)

        runner = hug.CliRunner(total)
        for raw in ("private", " ", None):
            result = runner.invoke([], env={"COUNTS": raw})
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private", result.stderr)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke([], env={"COUNTS": "2 3"}).exit_code, 0)
        self.assertEqual(runner.invoke("4 5", env={"COUNTS": "private"}).exit_code, 0)
        self.assertEqual(calls, [[2, 3], [4, 5]])

    def test_runner_string_quotes_words_without_shell_expansion(self):
        calls = []

        @hug.argument()
        def show(words: list[str]):
            calls.append(words)

        invoke = hug.CliRunner(show).invoke
        words = ["Ada Lovelace", "$HOME", "*", "#", "&&", ""]
        self.assertEqual(invoke("'Ada Lovelace' $HOME * # && ''").exit_code, 0)
        self.assertEqual(invoke(words).exit_code, 0)
        with self.assertRaises(ValueError):
            invoke("'unclosed")
        self.assertEqual(calls, [words, words])

    def test_precedence_and_isolation(self):
        def greet(
            name: Annotated[str, hug.Argument(env="GREETER")] = "Python",
            /,
            team: Annotated[
                str, hug.Option("-t", env="TEAM", prompt="Team")
            ] = "Python",
        ):
            print(name, team)

        runner = hug.CliRunner(greet)
        defaults = {"name": "--help", "team": "--version"}
        for argv, env, expected in (
            (["Ada", "-tCLI"], {"TEAM": "ignored", "GREETER": "ignored"}, "Ada CLI"),
            ([], {"TEAM": "team", "GREETER": "person"}, "person team"),
            ([], {"TEAM": None, "GREETER": None}, "--help --version"),
        ):
            result = runner.invoke(
                argv, default_map=defaults, env=env, input="unexpected\n"
            )
            self.assertEqual(
                (result.exit_code, result.stdout, result.stderr),
                (0, expected + "\n", ""),
                result,
            )
        self.assertEqual(
            runner.invoke([], env={"TEAM": None, "GREETER": None}).stdout,
            "Python Python\n",
        )

    def test_typed_defaults_and_explicit_values(self):
        values = []

        def main(
            when: Annotated[datetime, hug.Argument(formats=("%Y-%m-%d",))],
            *,
            user: UUID,
            path: Path,
            pair: tuple[int, int],
            flag: bool = False,
        ):
            values.append((when, user, path, pair, flag))

        runner = hug.CliRunner(main)
        day = datetime(2020, 2, 29, 8, 23)
        uid = UUID(int=1)
        defaults = {
            "when": day,
            "user": uid,
            "path": Path("target"),
            "pair": (2, 3),
            "flag": "yes",
        }
        result = runner.invoke([], default_map=defaults)
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(values, [(day, uid, Path("target"), (2, 3), True)])
        result = runner.invoke(
            ["2025-01-01", "--pair=9", "--pair=10", "--no-flag"], default_map=defaults
        )
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(
            values[-1], (datetime(2025, 1, 1), uid, Path("target"), (9, 10), False)
        )

    def test_only_missing_values_are_resolved(self):
        class BadPath:
            def __fspath__(self):
                raise AssertionError("unused fallback executed")

        def show(*, path: Path):
            print(path)

        runner = hug.CliRunner(show)
        for args in (["--help"], ["--path=ok"]):
            result = runner.invoke(args, default_map={"path": BadPath()})
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(result.stdout, "ok\n")

    def test_conversion_before_group_setup(self):
        events = []

        def setup(*, region: str):
            events.append(region)

        app = hug.CLI(callback=setup)
        child = hug.CLI()

        @child.cli
        def ship(
            *,
            level: Annotated[int, hug.Range(ge=1)],
            mode: Literal["small", "large"],
            tags: list[str],
        ):
            events.append((level, mode, tags))

        app.include(child, name="orders")
        runner = hug.CliRunner(app)
        for settings in (
            {"level": 0},
            {"mode": "secret"},
            {"tags": "wrong"},
            {"level": float("inf")},
        ):
            defaults = {
                "region": "here",
                "orders": {
                    "ship": {"level": 1, "mode": "small", "tags": ["ok"], **settings}
                },
            }
            result = runner.invoke(["orders", "ship"], default_map=defaults)
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("secret", result.stderr)
            self.assertEqual(events, [])
        defaults = {
            "region": "here",
            "orders": {"ship": {"level": "1", "mode": "small", "tags": ["ok"]}},
        }
        result = runner.invoke(["orders", "ship"], default_map=defaults)
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(events, ["here", (1, "small", ["ok"])])

    def test_borrowed_streams_and_authority(self):
        def deny(request):
            raise PermissionError

        app = hug.CLI()

        @app.cli("copy", provide={"_actor": deny})
        def copy(*, source: hug.TextInput, dest: hug.TextOutput, _actor):
            with source:
                dest.write(source.read())

        source = io.StringIO("value")
        dest = io.StringIO()
        defaults = {"copy": {"source": source, "dest": dest, "_actor": "override"}}
        refused = hug.CliRunner(app).invoke(["copy"], default_map=defaults)
        self.assertEqual(refused.exit_code, 1, refused)
        self.assertEqual((source.tell(), dest.getvalue()), (0, ""))
        runner = hug.CliRunner(app, overrides={deny: lambda request: "allowed"})
        result = runner.invoke(
            ["copy", "--source=-", "--dest=-"], input="stdin", default_map=defaults
        )
        self.assertEqual(result.stdout, "stdin", result)
        self.assertEqual((source.tell(), dest.getvalue()), (0, ""))
        result = runner.invoke(["copy"], default_map=defaults)
        self.assertEqual(result.exit_code, 0, result)
        self.assertFalse(source.closed)
        self.assertEqual(dest.getvalue(), "value")
        result = runner.invoke(
            ["copy"], default_map={"copy": {"source": io.BytesIO(), "dest": dest}}
        )
        self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(dest.getvalue(), "value")


class CommandCollections(unittest.TestCase):
    def test_missing_fixed_tuple_item_only_fails_when_selected(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        @hug.option(help="{default}")
        def show(pair: tuple[int, str] = (1, None)):
            events.append(pair)

        runner = hug.CliRunner(app)
        help_result = runner.invoke(["show", "--help"])
        self.assertEqual(help_result.exit_code, 0, help_result)
        self.assertIn("[default: 1, None]", help_result.stdout)
        self.assertFalse(help_result.stderr)
        result = runner.invoke(["show"])
        self.assertEqual(result.exit_code, 2, result)
        self.assertFalse(result.stdout)
        self.assertIn("Invalid value for '--pair'", result.stderr)
        self.assertIn("None is not a valid string at position 2", result.stderr)
        self.assertEqual(events, [])
        result = runner.invoke(["show", "--pair", "3", "yes"])
        self.assertEqual(result.exit_code, 0, result)
        result = runner.invoke(["show"], default_map={"show": {"pair": (2, "ok")}})
        self.assertEqual(result.exit_code, 0, result)
        show()
        self.assertEqual(events, ["setup", (3, "yes"), "setup", (2, "ok"), (1, None)])

    def test_missing_fixed_tuple_item_keeps_other_defaults_private(self):
        def show(pair: tuple[str, str] = ("private", None)):
            self.fail("invalid tuple reached the handler")

        runner = hug.CliRunner(show)
        for args, status in ((["--help"], 0), ([], 2)):
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, status, result)
            self.assertNotIn("private", result.stdout + result.stderr)

        def wrong_width(pair: tuple[str, int] = (None,)):
            self.fail("invalid width")

        def wrong_type(pair: tuple[str, int] = (None, "private")):
            self.fail("invalid type")

        def rows(pairs: tuple[tuple[str, int], ...] = ((None, 1),)):
            self.fail("invalid row")

        for command in (wrong_width, wrong_type, rows):
            result = hug.CliRunner(command).invoke(["--help"])
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("expected a matching tuple default", result.stderr)
            self.assertNotIn("private", result.stdout + result.stderr)

    def test_mixed_option(self):
        users = []

        def main(
            user: Annotated[tuple[str, int, bool] | None, hug.Option("-u")] = None,
        ):
            users.append(user)

        runner = hug.CliRunner(main)
        self.assertIn("<str,int,bool>", runner.invoke(["--help"]).stdout)
        for args, defaults in (
            ([], {}),
            (["-uAda", "-2", "yes"], {}),
            ([], {"user": ("Ada", 2, False)}),
        ):
            result = runner.invoke(args, default_map=defaults)
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(users, [None, ("Ada", -2, True), ("Ada", 2, False)])
        for args in (
            ["Ada"],
            ["Ada", "x", "yes"],
            ["Ada", "1", "maybe"],
            ["Ada", "2", "--admin"],
        ):
            result = runner.invoke(["--user", *args])
            self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(len(users), 3)

    def test_fixed_mixed_option_reports_duplicate_before_setup(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def ship(item: Annotated[tuple[int, str], hug.Option("-i")]):
            events.append(item)

        runner = hug.CliRunner(app)
        for args in (
            ["--item", "2", "private-first", "--item", "3", "private-last"],
            ["-i2", "private-first", "--item=3", "private-last"],
        ):
            result = runner.invoke(["ship", *args])
            self.assertEqual(result.exit_code, 2, result)
            self.assertEqual(result.stdout, "")
            self.assertIn("--item", result.stderr)
            self.assertIn("supplied twice", result.stderr)
            self.assertNotIn("private", result.stderr)
        short = runner.invoke(["ship", "--item", "2"])
        self.assertEqual(short.exit_code, 2, short)
        self.assertIn("requires 2 arguments", short.stderr)
        self.assertEqual(events, [])
        valid = runner.invoke(["ship", "-i2", "pear"])
        self.assertEqual(valid.exit_code, 0, valid)
        self.assertEqual(events, ["setup", (2, "pear")])

    def test_repeated_rows_before_setup(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def ship(item: Annotated[list[tuple[str, int]], hug.Option(env="ITEMS")]):
            events.append(item)

        runner = hug.CliRunner(app)
        for args, env, defaults in (
            (["--item", "apple", "2", "--item", "pear"], None, {}),
            ([], "apple 2 pear", {}),
            ([], None, {"item": [("apple", 2), ("pear",)]}),
            ([], None, {"item": [(None, 2)]}),
        ):
            result = runner.invoke(
                ["ship", *args], env={"ITEMS": env}, default_map={"ship": defaults}
            )
            self.assertEqual(result.exit_code, 2, result)
            self.assertEqual(events, [])
        rows = [("apple", 2), ("pear", 3)]
        for args, env, defaults in (
            (["--item", "apple", "2", "--item", "pear", "3"], "bad", {}),
            ([], "apple 2 pear 3", {}),
            ([], None, {"item": rows}),
        ):
            result = runner.invoke(
                ["ship", *args], env={"ITEMS": env}, default_map={"ship": defaults}
            )
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(events, ["setup", rows] * 3)

    def test_unique_collections(self):
        calls = []

        def main(*, tags: set[str], ids: frozenset[int] = frozenset()):
            calls.append((tags, ids))

        runner = hug.CliRunner(main)
        result = runner.invoke(["--tags=a", "--tags=a", "--ids=1", "--ids=1"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(calls, [({"a"}, frozenset({1}))])
        self.assertIs(type(calls[0][1]), frozenset)


class CommandDuration(unittest.TestCase):
    def test_duration(self):
        from datetime import timedelta

        events = []

        def delay(wait_time: timedelta = timedelta(hours=1)):
            events.append(wait_time)

        runner = hug.CliRunner(delay)
        self.assertIn("--wait-time HH:MM:SS", runner.invoke(["--help"]).stdout)
        for value in ("bad", "01:60:00", "01:00:60", "01:00", "999999999999:00:00"):
            result = runner.invoke(["--wait-time", value])
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("Invalid value for '--wait-time'", result.stderr)
        self.assertFalse(events)
        for args, defaults in (
            ([], {}),
            (["--wait-time", "25:30:00"], {}),
            (["--wait-time=-00:00:00.1"], {}),
            ([], {"wait_time": timedelta(days=-2)}),
        ):
            result = runner.invoke(args, default_map=defaults)
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(
            events,
            [
                timedelta(hours=1),
                timedelta(hours=25, minutes=30),
                timedelta(milliseconds=-100),
                timedelta(days=-2),
            ],
        )


class TypedCommandValues(unittest.TestCase):
    def test_opaque_python_default_is_never_formatted_or_constructed_from_text(self):
        calls = []

        class Widget:
            def __init__(self, value):
                calls.append("constructor")
                self.value = value

            def __repr__(self):
                raise AssertionError("private object")

            __str__ = __repr__

        original = Widget(42)
        app = hug.CLI(callback=lambda: calls.append("setup"))

        @app.cli
        def view(val=original):
            calls.append(val is original)

        runner = hug.CliRunner(app)
        help_result = runner.invoke(["view", "--help"])
        self.assertEqual(help_result.exit_code, 0, help_result)
        self.assertIn("--val Widget (Python default only)", help_result.stdout)
        completion = runner.invoke(["--completion", "bash"], prog_name="demo")
        self.assertEqual(completion.exit_code, 0, completion)
        self.assertNotIn("private object", completion.stdout)
        for args in (["--val", "private"], ["--val="], ["--val=private"]):
            result = runner.invoke(["view", *args])
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertIn("is not a valid Widget", result.stderr)
            self.assertIn("declare a parser", result.stderr)
            self.assertNotIn("private", result.stderr)
        self.assertEqual(runner.invoke(["view", "--null-val"]).exit_code, 2)
        self.assertEqual(calls, ["constructor"])
        self.assertEqual(runner.invoke(["view"]).exit_code, 0)
        view()
        self.assertEqual(calls, ["constructor", "setup", True, True])

    def test_custom_default_has_no_implicit_parser_for_alternate_sources(self):
        class Widget:
            pass

        original = Widget()

        @hug.option("val", "-v", env="WIDGET")
        def view(val: Widget = original):
            self.fail("invalid override reached handler")

        runner = hug.CliRunner(view)
        for result in (
            runner.invoke(["-v", "private"]),
            runner.invoke([], env={"WIDGET": "private"}),
            runner.invoke([], default_map={"val": "private"}),
        ):
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("is not a valid Widget", result.stderr)
            self.assertNotIn("private", result.stderr)

        @hug.option(prompt="New value")
        def ask(val=original):
            self.fail("unsupported prompt reached handler")

        result = hug.CliRunner(ask).invoke([], input="private\n")
        self.assertEqual(result.exit_code, 2, result)
        self.assertNotIn("New value", result.stderr)
        self.assertIn("declare a parser", result.stderr)

    def test_explicit_parser_takes_precedence_over_object_default(self):
        seen = []

        class Widget:
            def __init__(self, value):
                self.value = value

        original = Widget(42)

        @hug.option(parser=lambda word: Widget(int(word)))
        def view(val: Widget = original):
            seen.append(val)

        runner = hug.CliRunner(view)
        self.assertEqual(runner.invoke([]).exit_code, 0)
        self.assertEqual(runner.invoke(["--val", "7"]).exit_code, 0)
        self.assertIs(seen[0], original)
        self.assertEqual(seen[1].value, 7)

        def wrong(val: Widget = "private"):
            self.fail("bad default")

        result = hug.CliRunner(wrong).invoke([])
        self.assertEqual(result.exit_code, 2)
        self.assertNotIn("private", result.stderr)

    def test_explicit_boolean_words_share_conversion(self):
        seen = []

        def collect(
            enabled: bool,
            *,
            publish: Annotated[bool, hug.Option(env="HUG_TEST_PUBLISH")] = False,
            pair: tuple[str, bool],
            history: list[bool],
        ):
            seen.append((enabled, publish, pair, history))

        runner = hug.CliRunner(collect)
        for expected, words in (
            (True, ("true", " YES ", "On", "1", "T", "y")),
            (False, ("false", " NO ", "Off", "0", "F", "n")),
        ):
            for word in words:
                with self.subTest(word=word):
                    argv = [word, "--pair", "draft", word, "--history", word]
                    result = runner.invoke(argv, env={"HUG_TEST_PUBLISH": word})
                    self.assertEqual(result.exit_code, 0, result)
                    self.assertEqual(
                        seen.pop(),
                        (expected, expected, ("draft", expected), [expected]),
                    )
                    result = runner.invoke(
                        [],
                        default_map={
                            "enabled": word,
                            "pair": ("draft", word),
                            "history": [word],
                            "publish": word,
                        },
                        env={"HUG_TEST_PUBLISH": None},
                    )
                    self.assertEqual(result.exit_code, 0, result)
                    self.assertEqual(
                        seen.pop(),
                        (expected, expected, ("draft", expected), [expected]),
                    )

    def test_empty_boolean_and_empty_environment_are_independent_opt_ins(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        @hug.argument("ready", empty_is_false=True)
        @hug.option("verbose", env=("PRIMARY", "FALLBACK"), ignore_empty_env=True)
        def show(ready: bool, verbose: bool = True):
            events.append((ready, verbose))

        runner = hug.CliRunner(app)
        env = {"PRIMARY": "", "FALLBACK": None}
        for args, source in (
            ([], env),
            ([" "], env),
            (["maybe"], env),
            ([""], {**env, "FALLBACK": " "}),
        ):
            result = runner.invoke(["show", *args], env=source)
            self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(events, [])
        for args, source, defaults, expected in (
            ([""], env, {}, (False, True)),
            (["yes"], {**env, "FALLBACK": "no"}, {}, (True, False)),
            (["--no-verbose", "true"], {**env, "PRIMARY": "yes"}, {}, (True, False)),
            (["--verbose", "off"], {**env, "PRIMARY": "bad"}, {}, (False, True)),
            ([], env, {"ready": False, "verbose": False}, (False, False)),
        ):
            result = runner.invoke(
                ["show", *args], env=source, default_map={"show": defaults}
            )
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(events, ["setup", expected])
            events.clear()
        show(False)
        self.assertEqual(events, [(False, True)])
        help_text = runner.invoke(["show", "--help"]).stdout
        self.assertIn("empty means false", help_text)
        self.assertIn("ignore empty values", help_text)

    def test_invalid_empty_value_policies(self):
        with self.assertRaises(ValueError):
            hug.Option(ignore_empty_env=True)
        with self.assertRaises(TypeError):
            hug.Argument(empty_is_false=1)
        with self.assertRaises(ValueError):
            hug.Argument(empty_is_false=True, parser=bool)

        @hug.argument(empty_is_false=True)
        def wrong(value: str):
            self.fail("Invalid declaration ran")

        self.assertEqual(hug.test.invoke(wrong, "").exit_code, 2)

    def test_invalid_boolean_never_reaches_setup(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def publish(
            ready: bool, force: Annotated[bool, hug.Option(env="HUG_TEST_FORCE")] = True
        ):
            events.append((ready, force))

        runner = hug.CliRunner(app)
        for text in ("", "  ", "private-value", "2"):
            for argv, env in (([text], "yes"), (["yes"], text)):
                result = runner.invoke(["publish", *argv], env={"HUG_TEST_FORCE": env})
                self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
                self.assertIn("valid boolean", result.stderr)
                self.assertNotIn("private-value", result.stderr)
        self.assertEqual(events, [])
        result = runner.invoke(
            ["publish", "Y", "--no-force"], env={"HUG_TEST_FORCE": "invalid"}
        )
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(events, ["setup", (True, False)])

    def test_range_labels_and_exact_boundary_corrections(self):
        values = []

        def rate(
            item_id: Annotated[int, hug.Range(ge=1, lt=10)],
            max_rate: Annotated[float, hug.Range(gt=0, le=1)] = 1.0,
        ):
            values.append((item_id, max_rate))

        runner = hug.CliRunner(rate)
        help_text = runner.invoke(["--help"]).stdout
        self.assertIn("<int range> 1<=x<10", help_text)
        self.assertIn("<float range> 0<x<=1", help_text)
        for argv, label, correction in (
            (["0"], "item_id", "greater than or equal to 1"),
            (["10"], "item_id", "less than 10"),
            (["1", "--max-rate", "0"], "--max-rate", "greater than 0"),
            (["1", "--max-rate", "2"], "--max-rate", "less than or equal to 1"),
        ):
            result = runner.invoke(argv)
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertIn("outside_bounds", result.stderr)
            self.assertIn(f"Invalid value for '{label}'", result.stderr)
            self.assertIn(correction, result.stderr)
        self.assertEqual(values, [])
        self.assertEqual(runner.invoke(["1", "--max-rate", "1"]).exit_code, 0)
        self.assertEqual(values, [(1, 1.0)])

    def test_negative_spelling_is_exact_across_entry_points(self):
        seen = []

        def deploy(
            force: Annotated[bool, hug.Option("-f", negative=False)] = False,
            in_prod: Annotated[bool, hug.Option(negative=("--demo", "-d"))] = True,
        ):
            seen.append((force, in_prod))

        command = hug.Command(deploy)
        runner = hug.CliRunner(deploy)
        for args, expected in (
            ([], (False, True)),
            (["--demo"], (False, False)),
            (["-df"], (True, False)),
            (["-fd"], (True, False)),
        ):
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(command.main(args), 0)
            self.assertEqual(seen, [expected, expected])
            seen.clear()
        for args in (
            ["--no-force"],
            ["--no-in-prod"],
            ["--no-force=private"],
            ["--demo", "-d"],
            ["-d=true"],
        ):
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private", result.stderr)
        for args in (["--help"], ["--completion", "bash"]):
            result = runner.invoke(args, prog_name="deploy")
            self.assertEqual(result.exit_code, 0, result)
            self.assertIn("--demo", result.stdout)
            self.assertIn("-d", result.stdout.replace("--demo", ""))
            self.assertNotIn("--no-in-prod", result.stdout)
            self.assertNotIn("--no-force", result.stdout)
        self.assertEqual(seen, [])

        def configured(
            prod: Annotated[
                bool, hug.Option(negative="--demo", env="TEST_DEPLOY_PROD")
            ] = True,
        ):
            seen.append(prod)

        configured_runner = hug.CliRunner(configured)
        self.assertEqual(
            configured_runner.invoke([], env={"TEST_DEPLOY_PROD": "no"}).exit_code, 0
        )
        self.assertEqual(seen, [False])

    def test_negative_collisions_and_invalid_names(self):
        for invalid in (
            True,
            ("-d", "-s"),
            ("--demo", "--test"),
            ("--demo", "-h"),
            ("-d",),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                hug.Option(negative=invalid)

        def deploy(
            prod: Annotated[bool, hug.Option("-d", negative=("--demo", "-d"))] = True,
        ):
            self.fail("conflict reached handler")

        self.assertEqual(hug.CliRunner(deploy).invoke(["-d"]).exit_code, 2)
        with self.assertRaises(ValueError):
            hug.Command(deploy)


class NegativeOnlySwitches(unittest.TestCase):
    def test_explicit_generated_inverse_with_short_alias(self):
        events = []

        @hug.option("force", "--force", "-f", negative=("--no-force", "-F"))
        def execute(force: bool = True):
            events.append(force)

        runner = hug.CliRunner(execute)
        for flag in ("--force", "-f", "--no-force", "-F"):
            self.assertEqual(runner.invoke([flag]).exit_code, 0)
        self.assertEqual(events, [True, True, False, False])

        @hug.option("force", negative="--no-force")
        def conflict(force: bool = True, no_force: bool = False):
            self.fail()

        self.assertEqual(hug.test.invoke(conflict, "--help").exit_code, 2)

    def test_negative_decorator_flags_are_exact(self):
        events = []

        @hug.option("in_prod", "--demo", "-d", positive=False)
        @hug.option("verbose", short="-v")
        def deploy(in_prod: bool = True, verbose: bool = False):
            events.append((in_prod, verbose))

        runner = hug.CliRunner(deploy)
        for args in (["--help"], ["--completion", "bash"]):
            result = runner.invoke(args, prog_name="deploy")
            self.assertEqual(result.exit_code, 0, result)
            self.assertIn("--demo", result.stdout)
            self.assertIn("-d", result.stdout.replace("--demo", ""))
            self.assertNotIn("--in-prod", result.stdout)
            self.assertNotIn("--no-in-prod", result.stdout)
        for flag in ("--in-prod", "--no-in-prod", "--demo=yes", "--null-in-prod"):
            self.assertEqual(runner.invoke([flag]).exit_code, 2)
        self.assertEqual(events, [])
        for args in ([], ["--demo"], ["-dv"], ["-vd"]):
            self.assertEqual(runner.invoke(args).exit_code, 0)
        deploy()
        deploy(in_prod=False)
        self.assertEqual(
            events,
            [
                (True, False),
                (False, False),
                (False, True),
                (False, True),
                (True, False),
                (False, False),
            ],
        )

        @hug.option(None, "-s", positive=False)
        def show(enabled: bool = True):
            print(enabled)

        self.assertEqual(hug.test.invoke(show, "-s").stdout, "False\n")
        self.assertEqual(hug.test.invoke(show, "--enabled").exit_code, 2)
        with self.assertRaises(TypeError):
            hug.option("in_prod", "-d", positive=False, negative="--demo")
        with self.assertRaises(TypeError):
            hug.option("in_prod", ("-d", "--demo"), positive=False)
        for flags in (("-d", "-v"), ("--demo", "--dev"), ("--demo", "-d", "-v")):
            with self.assertRaises(ValueError):
                hug.option("in_prod", *flags, positive=False)

    def test_disable_positive_spellings(self):
        events = []

        def deploy(
            in_prod: Annotated[
                bool, hug.Option(positive=False, negative=("--demo", "-d"))
            ] = True,
            verbose: Annotated[bool, hug.Option("-v")] = False,
        ):
            events.append((in_prod, verbose))

        runner = hug.CliRunner(deploy)
        command = hug.Command(deploy)
        for args, expected in (
            ([], (True, False)),
            (["--demo"], (False, False)),
            (["-dv"], (False, True)),
            (["-vd"], (False, True)),
        ):
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(command.main(args), 0)
            self.assertEqual(events, [expected, expected])
            events.clear()
        for args in (["--help"], ["--completion", "bash"]):
            result = runner.invoke(args, prog_name="deploy")
            self.assertEqual(result.exit_code, 0, result)
            self.assertIn("--demo", result.stdout)
            self.assertIn("-d", result.stdout.replace("--demo", ""))
            for private in ("--in-prod", "--no-in-prod", "--null-in-prod"):
                self.assertNotIn(private, result.stdout)
        for flag in (
            "--in-prod",
            "--no-in-prod",
            "--null-in-prod",
            "--in-prod=secret",
            "--demo=yes",
        ):
            result = runner.invoke([flag])
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("secret", result.stderr)
        self.assertEqual(events, [])
        deploy(False)
        self.assertEqual(events, [(False, False)])

    def test_negative_only_requires_an_unambiguous_flag(self):
        for settings in (
            {},
            {"negative": False},
            {"negative": "-d", "short": "-p"},
            {"negative": "--demo", "names": ["--prod"]},
        ):
            with self.assertRaises(ValueError):
                hug.Option(positive=False, **settings)
        with self.assertRaises(TypeError):
            hug.Option(positive=0, negative="-d")

        def operation(
            prod: Annotated[bool, hug.Option(positive=False, negative="-d")] = True,
        ):
            print(prod)

        runner = hug.CliRunner(operation)
        self.assertEqual(runner.invoke(["-d"]).stdout, "False\n")
        self.assertEqual(runner.invoke(["--no-prod"]).exit_code, 2)
        self.assertNotIn("--no-prod", runner.invoke(["--help"]).stdout)


class CompactSwitches(unittest.TestCase):
    def test_nullable_pair_has_only_the_declared_switches(self):
        seen = []

        @hug.option("--accept/--reject")
        def run(accept: bool | None = None):
            seen.append(accept)

        runner = hug.CliRunner(run)
        for args in (["--help"], ["--completion", "bash"]):
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, 0, result)
            self.assertIn("--accept", result.stdout)
            self.assertIn("--reject", result.stdout)
            self.assertNotIn("--null-accept", result.stdout)
        for flag in ("--null-accept", "--null-accept=true", "--no-accept"):
            self.assertEqual(runner.invoke([flag]).exit_code, 2)
        self.assertEqual(seen, [])
        for args in ([], ["--accept"], ["--reject"]):
            self.assertEqual(runner.invoke(args).exit_code, 0)
        self.assertEqual(seen, [None, True, False])

        def automatic(accept: bool | None = True):
            seen.append(accept)

        result = hug.CliRunner(automatic).invoke(["--null-accept"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertIsNone(seen[-1])

    def test_exact_spellings_and_direct_defaults(self):
        seen = []
        for flags, default, positives, negatives in (
            (("--force",), False, ("--force",), ()),
            (("--accept/--reject",), True, ("--accept",), ("--reject",)),
            (
                ("--force/--no-force", "-f/-F"),
                True,
                ("--force", "-f"),
                ("--no-force", "-F"),
            ),
            (("/--demo", "/-d"), True, (), ("--demo", "-d")),
            (("-f/-F",), True, ("-f",), ("-F",)),
        ):
            with self.subTest(flags=flags):
                seen.clear()

                @hug.option(*flags)
                def run(force: bool = default):
                    seen.append(force)

                run()
                run(force=not default)
                self.assertEqual(seen, [default, not default])
                seen.clear()
                runner = hug.CliRunner(run)
                for args in (["--help"], ["--completion", "bash"]):
                    result = runner.invoke(args)
                    self.assertEqual(result.exit_code, 0, result)
                    for flag in positives + negatives:
                        self.assertIn(flag, result.stdout)
                    for flag in {"--force", "--no-force"} - set(positives + negatives):
                        self.assertNotIn(flag, result.stdout)
                for flag in {"--force", "--no-force"} - set(positives + negatives):
                    self.assertEqual(runner.invoke([flag]).exit_code, 2)
                self.assertEqual(seen, [])
                self.assertEqual(runner.invoke([]).exit_code, 0)
                for flag in positives + negatives:
                    self.assertEqual(runner.invoke([flag]).exit_code, 0)
                self.assertEqual(
                    seen, [default] + [True] * len(positives) + [False] * len(negatives)
                )

    def test_named_pairs_bind_distinct_parameters_and_clusters(self):
        @hug.option("force", "--force/--no-force", "-f/-F")
        @hug.option("in_prod", "/--demo", "/-d")
        def deploy(force: bool = False, in_prod: bool = True):
            print(force, in_prod)

        runner = hug.CliRunner(deploy)
        for args, expected in (
            ([], "False True"),
            (["--force", "--demo"], "True False"),
            (["-df"], "True False"),
            (["-Fd"], "False False"),
            (["--no-force"], "False True"),
        ):
            self.assertEqual(runner.invoke(args).stdout, expected + "\n")
        for args in (["-fF"], ["--in-prod"], ["--no-in-prod"], ["--demo=private"]):
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private", result.stderr)
            self.assertEqual(result.stdout, "")

    def test_exact_slash_spelling_with_hidden_and_negative_options(self):
        seen = []

        @hug.cli(env_prefix="TEST")
        @hug.option("name", hidden=True)
        @hug.option("/last-name", default_label="Mr. Doe")
        @hug.option("in_prod", "/--demo")
        def hello(name: str = "John", last_name: str = "Doe", in_prod: bool = True):
            seen.append((name, last_name, in_prod))

        runner = hug.CliRunner(hello)
        help_text = runner.invoke(["--help"]).stdout
        for text in ("/last-name", "Mr. Doe", "TEST_LAST_NAME", "--demo"):
            self.assertIn(text, help_text)
        for text in ("--last-name", "--name", "TEST_NAME", "John"):
            self.assertNotIn(text, help_text)
        for argv in (["--last-name", "Roe"], ["/last-name"], ["/last-name/child"]):
            result = runner.invoke(argv)
            self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(seen, [])
        hello()
        for argv, expected in (
            ([], ("Jane", "Smith", True)),
            (["/last-name", "Roe", "--demo"], ("Jane", "Roe", False)),
            (["/last-name=Roe"], ("Jane", "Roe", True)),
        ):
            result = runner.invoke(
                argv, env={"TEST_NAME": "Jane", "TEST_LAST_NAME": "Smith"}
            )
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(seen.pop(), expected)
        self.assertEqual(seen, [("John", "Doe", True)])

    def test_slash_options_do_not_consume_paths_or_terminated_words(self):
        seen = []

        def show(
            path: Annotated[str, hug.Argument()],
            value: Annotated[str, hug.Option(names=("/a",))] = "default",
        ):
            seen.append((path, value))

        runner = hug.CliRunner(show)
        command = hug.Command(show)
        for args, expected in (
            (["/absolute"], ("/absolute", "default")),
            (["/a/child"], ("/a/child", "default")),
            (["/a", "/tmp/value", "/absolute"], ("/absolute", "/tmp/value")),
            (["/a=/tmp/value", "/a/child"], ("/a/child", "/tmp/value")),
            (["--", "/a"], ("/a", "default")),
            (["--", "/a=value"], ("/a=value", "default")),
        ):
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(command.main(args), 0)
            self.assertEqual(seen, [expected, expected])
            seen.clear()

    def test_only_declared_slash_options_select_a_root_flag(self):
        seen = []

        @hug.option("/profile")
        def setup(profile: str = "default"):
            seen.append(profile)

        app = hug.commands(callback=setup)

        @app.cli
        def read(path: str):
            seen.append(path)

        runner = hug.CliRunner(app)
        for args in (["/profile", "work"], ["/profile=work"]):
            result = runner.invoke([*args, "read", "/profile/child"])
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(seen, ["work", "/profile/child"])
            seen.clear()
        result = runner.invoke(["read", "--", "/profile"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(seen, ["default", "/profile"])

    def test_private_flag_names_protect_neutrally_named_parameters(self):
        for flag in ("/key", "--key"):
            with self.subTest(flag=flag):

                @hug.option("value", flag, help="Access {default}")
                def number(value: int = 24680):
                    self.fail("help must not call the handler")

                result = hug.test.invoke(number, "--help")
                self.assertEqual(result.exit_code, 0, result)
                self.assertIn(flag, result.stdout)
                self.assertNotIn("24680", result.stdout)

                @hug.option("value", flag)
                def choose(value: Literal["red", "blue"] = "red"):
                    self.fail("completion must not call the handler")

                result = hug.test.invoke(choose, "--completion", "bash")
                self.assertEqual(result.exit_code, 0, result)
                self.assertIn(flag, result.stdout)
                self.assertNotIn('"blue"', result.stdout)

                @hug.option("value", flag, show_in_errors=True)
                def invalid(value: Literal["red", "blue"]):
                    self.fail("invalid declaration must stop dispatch")

                result = hug.test.invoke(invalid, flag, "private-canary")
                self.assertEqual(result.exit_code, 2, result)
                self.assertIn("public command-line input", result.stderr)
                self.assertNotIn("private-canary", result.stderr)

    def test_invalid_spellings(self):
        for flags in (
            ("--force/",),
            ("--force//--disable",),
            ("--force/--disable/",),
            ("/",),
            ("/path/to",),
            ("/path=value",),
            ("//path",),
            ("--force/--disable", "-f"),
            ("/--demo", "-f/-F"),
            ("--force/--force",),
            ("--force", "--force"),
            ("--force/-f", "-f/--off"),
            ("--force/--off", "-f/--other"),
            ("--force/-h",),
            ("--help",),
            ("--version/--off",),
            ("/--completion",),
            ("--traceback",),
            ("--no-input",),
        ):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                hug.option(*flags)
        for flags in (("--force",), ("--force/--off",), ("force", "/--demo")):
            for kw in (
                {"names": ()},
                {"short": "-f"},
                {"aliases": ()},
                {"positive": True},
                {"negative": False},
            ):
                with self.subTest(flags=flags, kw=kw), self.assertRaises(TypeError):
                    hug.option(*flags, **kw)

    def test_target_and_type_checks_precede_dispatch(self):
        @hug.option("--accept/--reject")
        def ambiguous(force: bool = True, quiet: bool = False):
            self.fail()

        @hug.option("--accept/--reject")
        def number(count: int = 1):
            self.fail()

        @hug.option("--accept/--reject")
        def required(force: bool):
            self.fail()

        for command in (ambiguous, number, required):
            with self.subTest(command=command):
                self.assertEqual(hug.test.invoke(command, "--accept").exit_code, 2)


class OrderedBooleanSwitches(unittest.TestCase):
    def test_pairs_preserve_order_and_create_fresh_defaults(self):
        seen = []

        @hug.option("--accept/--reject", "-a/-r", default_factory=list)
        def main(choices: list[bool]):
            seen.append(choices)

        for words in (
            ("--accept", "--reject", "--accept"),
            ("-ara",),
            ("-rr",),
            (),
            (),
        ):
            result = hug.test.invoke(main, *words)
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(
            seen, [[True, False, True], [True, False, True], [False, False], [], []]
        )
        self.assertIsNot(seen[-1], seen[-2])
        direct = [False]
        main(direct)
        self.assertIs(seen[-1], direct)
        help_text = hug.test.invoke(main, "--help").stdout
        self.assertIn("--accept, -a / --reject, -r (repeatable)", help_text)
        self.assertNotIn("--no-choices", help_text)

    def test_invalid_switches_and_omission_do_not_run_setup(self):
        calls = []
        app = hug.commands(callback=lambda: calls.append("setup"))

        @app.cli
        @hug.option("--accept/--reject", "-a/-r")
        def choose(choices: list[bool]):
            calls.append(choices)

        for words in (
            (),
            ("--choices=true",),
            ("--no-choices",),
            ("--accept=false",),
            ("--reject=yes",),
            ("-ra=no",),
        ):
            result = hug.test.invoke(app, "choose", *words)
            self.assertEqual(result.exit_code, 2, result)
            if words == ("--reject=yes",):
                self.assertIn("--reject takes no value", result.stderr)
        self.assertEqual(calls, [])
        result = hug.test.invoke(app, "choose", "-ra")
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(calls, ["setup", [False, True]])

    def test_inverse_cannot_shadow_another_field(self):
        @hug.option("choices", "--accept/--reject")
        def main(choices: list[bool], no_choices: bool = False):
            self.fail("conflict should prevent dispatch")

        result = hug.test.invoke(main, "--accept")
        self.assertEqual(result.exit_code, 2, result)
        self.assertIn("Conflicting option --no-choices", result.stderr)

    def test_explicit_boolean_values_remain_supported(self):
        def main(*, choices: list[bool]):
            print(choices)

        result = hug.test.invoke(main, "--choices", "true", "--choices=false")
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(result.stdout, "[True, False]\n")
