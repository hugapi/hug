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
        denied = self.runner.invoke(["read"])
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
