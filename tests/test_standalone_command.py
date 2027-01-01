"""Installed script behavior for ordinary synchronous functions."""

import io
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Annotated, Literal, NotRequired, Required, TypedDict, Unpack

import hug


class StandaloneCommand(unittest.TestCase):
    def setUp(self):
        self.calls = []

        def run(
            files: Annotated[list[str], hug.Argument(help="Sources")],
            *,
            jobs: Annotated[
                int, hug.Option(names=("-j", "-w", "--jobs"), implicit=-1)
            ] = 1,
            quiet: bool = False,
            verbose: bool = False,
            tag: list[str] | None = None,
        ):
            self.calls.append((files, jobs, quiet, verbose, tag))
            return 7

        self.run_command = run
        self.command = hug.Command(
            run,
            options={
                "quiet": hug.Option(
                    names=("-q", "--quiet"), group="Output", exclusive="log"
                ),
                "verbose": hug.Option(
                    names=("-v", "--verbose"), group="Output", exclusive="log"
                ),
            },
            version="2.0",
            error_format="invalid: {message}",
        )

    def test_aliases_clusters_and_variadic(self):
        result = self.command.main(
            ["-qw3", "--tag=a", "--tag", "b", "one", "--", "-two"]
        )
        self.assertEqual(result, 7)
        self.assertEqual(self.calls, [(["one", "-two"], 3, True, False, ["a", "b"])])
        self.assertEqual(
            self.command.parse_args(["one", "-j"]), {"files": ["one"], "jobs": -1}
        )
        self.assertEqual(len(self.calls), 1)

    def test_no_invocation_on_error(self):
        for args in (
            [],
            ["-vq", "a"],
            ["a", "--jobs", "bad"],
            ["a", "-j2", "-w4"],
            ["--jo=3", "a"],
        ):
            with self.subTest(args=args), redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as caught:
                    self.command.main(args)
                self.assertEqual(caught.exception.code, 2)
                self.assertIn("invalid: ", err.getvalue())
        self.assertFalse(self.calls)

    def test_help_and_version(self):
        for arg, expected in [
            ("--help", "Output:"),
            ("-h", "-w [JOBS]"),
            ("--version", "2.0"),
        ]:
            with redirect_stdout(io.StringIO()) as output:
                with self.assertRaises(SystemExit) as caught:
                    self.command.main([arg])
                self.assertEqual(caught.exception.code, 0)
                self.assertIn(expected, output.getvalue())
        self.assertFalse(self.calls)

    def test_repeat_and_abbreviate_are_opt_in(self):
        command = hug.Command(self.run_command, repeat="last", abbreviate=True)
        command.main(["--jo=2", "-w4", "a"])
        self.assertEqual(self.calls, [(["a"], 4, False, False, None)])

    def test_rejects_conflicting_or_unused_metadata(self):
        for options in [
            {"unknown": hug.Option()},
            {"quiet": hug.Option(names=("-h",))},
            {"quiet": hug.Option(names=("-w",))},
            {"jobs": hug.Option()},
        ]:
            with self.assertRaises((TypeError, ValueError)):
                hug.Command(self.run_command, options=options)

    def test_group_only_decorators_name_the_full_runner(self):
        @hug.option("count", "-c")
        def decorated(count: int = 1):
            return count

        with self.assertRaisesRegex(TypeError, "hug.run|hug.CLI"):
            hug.Command(decorated)

    def test_rechecks_policy_before_call(self):
        self.run_command.__hug_protected__ = True
        with self.assertRaises(TypeError):
            self.command.main(["a"])
        self.assertFalse(self.calls)

    def test_no_worker_or_web_imports(self):
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                """
import sys
from hug import Command, Option, Argument
def run(count: int = 1): pass
Command(run, options={"count":Option("-c")}).parse_args(["-c2"])
assert not {"hug._worker", "hug._registry", "hug._native", "hug._components", "hug.extensions"}.intersection(sys.modules)
""",
            ],
            check=True,
        )

    def test_decorated_policy_never_disappears(self):
        for policy in ({"defaults": {"dry_run": True}}, {"result": "silent"}):

            def deploy(dry_run: bool = False):
                self.calls.append(dry_run)

            bound = hug.Command(deploy)
            hug.cli("deploy-" + next(iter(policy)), **policy)(deploy)
            with self.assertRaisesRegex(TypeError, "CLI policy"):
                hug.Command(deploy)
            with self.assertRaisesRegex(TypeError, "CLI policy"):
                bound.main([])
        self.assertEqual(self.calls, [])

    def test_group_policy_before_and_after_binding(self):
        for policy in (
            {"defaults": {"dry_run": True}},
            {"result": "data"},
            {"output": "json"},
            {"options": {"dry_run": hug.Option(default=True)}},
        ):
            app = hug.Group()

            def deploy(dry_run: bool = False):
                self.calls.append(dry_run)

            command = hug.Command(deploy)
            app.cli(**policy)(deploy)
            with self.assertRaisesRegex(TypeError, "CLI policy"):
                hug.Command(deploy)
            with self.assertRaisesRegex(TypeError, "CLI policy"):
                command.main([])
            self.assertFalse(self.calls)
            if "defaults" in policy:
                self.assertEqual(hug.CliRunner(app).invoke(["deploy"]).exit_code, 0)
                self.assertEqual(self.calls, [True])
                self.calls.clear()

    def test_a_group_entry_leaves_the_function_to_others(self):
        """The same answer as without hug-dev: the entry has the settings."""
        app = hug.Group(requires=lambda: False)

        def deploy(dry_run: bool = False):
            self.calls.append(dry_run)

        app.cli(result="silent")(deploy)
        self.assertEqual(hug.Command(deploy).main(["--dry-run"]), 0)
        self.assertEqual(self.calls, [True])
        self.calls.clear()
        with redirect_stderr(io.StringIO()):
            self.assertEqual(app.main(["deploy"]), 1)
        self.assertFalse(self.calls)

    def test_terminal_controls_are_quoted_on_error(self):
        stream = io.StringIO()
        with self.assertRaises(SystemExit), redirect_stderr(stream):
            self.command.main(["source.py", "--invalid\x1b[31m"])
        self.assertNotIn("\x1b", stream.getvalue())
        self.assertIn(r"\x1b", stream.getvalue())
        self.assertFalse(self.calls)

    def test_group_rejects_standalone_constraints(self):
        def report(
            count: Annotated[int, hug.Option(names=("-n",), choices=(1, 2))] = 1,
        ):
            self.calls.append(count)

        with self.assertRaisesRegex(ValueError, "count.*standalone"):
            hug.Group().cli(report)
        self.assertEqual(self.calls, [])

    def test_same_function_standalone_and_grouped(self):
        def copy(
            source: Annotated[Path, hug.Argument()],
            dest: Annotated[Path, hug.Argument()],
            *,
            mode: Annotated[
                Literal["safe", "fast"], hug.Option("-m", aliases=("--style",))
            ] = "safe",
            verify: Annotated[bool, hug.Option(negative="--skip-check")] = True,
        ):
            self.calls.append((source, dest, mode, verify))

        command = hug.Command(copy)
        group = hug.Group()
        group.cli(copy)
        runner = hug.CliRunner(group)
        for options in (["-m", "fast"], ["--mode", "fast"], ["--style", "fast"]):
            args = ["a", "b", *options, "--skip-check"]
            self.assertEqual(command.main(args), 0)
            result = runner.invoke(["copy", *args])
            self.assertEqual(result.exit_code, 0, result.stderr)
            self.assertEqual(self.calls, [(Path("a"), Path("b"), "fast", False)] * 2)
            self.calls.clear()
        for args in (["a"], ["a", "b", "-m", "missing"]):
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                command.main(args)
            self.assertEqual(runner.invoke(["copy", *args]).exit_code, 2)
        self.assertEqual(self.calls, [])

    def test_explicit_values_in_declaration_order_and_cleanup(self):
        def run(limit: int = 0, verify: bool = True):
            self.calls.append(command.supplied())
            if not verify:
                raise RuntimeError

        command = hug.Command(run)
        command.main([])
        with self.assertRaises(RuntimeError):
            command.main(["--no-verify", "--limit=0"])
        self.assertEqual(self.calls, [{}, {"limit": 0, "verify": False}])
        self.assertEqual(list(self.calls[1]), ["limit", "verify"])
        self.assertIsNone(command.supplied())

    def test_unsupported_metadata(self):
        def run(count: int):
            return count

        for option in (
            hug.Option(env="COUNT"),
            hug.Option(prompt="Value"),
            hug.Option(default=0),
            hug.Option(check=lambda value: False),
            hug.Option(parser=int),
            hug.Option(hidden=True),
            hug.Option(count=True),
            hug.Option(clamp=(1, 4)),
            hug.Argument(env="COUNT"),
            hug.Argument(exists=True),
            hug.Argument(check=lambda value: False),
        ):
            with self.assertRaisesRegex(TypeError, "Group"):
                hug.Command(run, options={"count": option})

    def test_shared_help_panel(self):
        def copy(
            source: Annotated[str, hug.Argument(panel="Paths")],
            target: Annotated[str, hug.Option(panel="Paths")],
        ):
            self.fail("Help ran the command")

        help_text = hug.Command(copy).format_help()
        self.assertEqual(help_text.count("Paths:"), 1)
        self.assertIn("--target", help_text.split("Paths:")[1])
        self.assertIn("source", help_text.split("Paths:")[1])

    def test_typed_variadic_and_integer_literal(self):
        def archive(
            level: Annotated[Literal[1, 2], hug.Argument()],
            paths: Annotated[list[Path], hug.Argument()],
            *,
            include: list[Path] | None = None,
        ):
            self.calls.append((level, paths, include))

        command = hug.Command(archive)
        command.main(["--include=a", "--include", "b", "2", "c", "--", "-d"])
        self.assertEqual(
            self.calls, [(2, [Path("c"), Path("-d")], [Path("a"), Path("b")])]
        )
        for args in (["3", "a"], ["1"]):
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                command.main(args)
        self.assertEqual(len(self.calls), 1)

    def test_nested_invocations_restore_supplied_values(self):
        def run(count: int = 0):
            self.calls.append(command.supplied())
            if count:
                command.main([])
                self.calls.append(command.supplied())

        command = hug.Command(run)
        command.main(["--count=3"])
        self.assertEqual(self.calls, [{"count": 3}, {}, {"count": 3}])
        self.assertIsNone(command.supplied())

    def test_unpack_binds_explicit_overrides_only(self):
        class Inputs(TypedDict, total=False):
            files: Required[Annotated[list[str], hug.Argument()]]
            limit: Annotated[int, hug.Option("-l")]
            verify: NotRequired[Annotated[bool, hug.Option(negative="--skip-verify")]]

        def run(**values: Unpack[Inputs]):
            self.calls.append(values)

        command = hug.Command(run, help={"Settings": {"limit": "Maximum count"}})
        self.assertEqual(command.parse_as(Inputs, ["a"]), {"files": ["a"]})
        with self.assertRaisesRegex(TypeError, "TypedDict"):
            command.parse_as(dict, ["a"])
        self.assertEqual(self.calls, [])
        self.assertIn("Settings:", command.format_help())
        self.assertIn("Maximum count", command.format_help())
        self.assertEqual(command.main(["a"]), 0)
        command.main(["--skip-verify", "-l0", "b"])
        self.assertEqual(
            self.calls,
            [{"files": ["a"]}, {"files": ["b"], "limit": 0, "verify": False}],
        )
        self.assertEqual(list(self.calls[1]), ["files", "limit", "verify"])
        for args in ([], ["a", "--unknown"], ["a", "-lbad"]):
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                command.main(args)
        self.assertEqual(len(self.calls), 2)

    def test_unpack_requires_explicit_schema_and_valid_help(self):
        class Inputs(TypedDict):
            name: Annotated[str, hug.Option(help="Name")]
            limit: NotRequired[int]

        def run(**values: Unpack[Inputs]):
            self.calls.append(values)

        def unbounded(**kwargs):
            pass

        def mixed(name: str, **kwargs: Unpack[Inputs]):
            pass

        def invalid(**kwargs: Unpack[tuple[str, ...]]):
            pass

        for handler in (unbounded, mixed, invalid):
            with self.assertRaisesRegex(TypeError, "Unpack"):
                hug.Command(handler)
        for help_sections in (
            {"One": {"missing": "x"}},
            {"One": {"name": "again"}},
            {"One": {"limit": "x"}, "Two": {"limit": "y"}},
        ):
            with self.assertRaisesRegex(TypeError, "help"):
                hug.Command(run, help=help_sections)
        self.assertEqual(
            hug.Command(run).parse_args(["--name", "Ada"]), {"name": "Ada"}
        )
        self.assertEqual(self.calls, [])

    def test_inline_help_and_section_starts(self):
        def run(
            src: Annotated[str, hug.Argument(), "Source file"],
            jobs: Annotated[int, hug.Option("-j", implicit=-1), "Workers"] = 0,
            debug: Annotated[bool, "Verbose logging"] = False,
        ):
            self.calls.append((src, jobs, debug))

        command = hug.Command(run, section_starts={"jobs": "Execution"})
        self.assertEqual(
            [i["name"] for i in command.plan["items"] if i["section"] == "Execution"],
            ["jobs", "debug"],
        )
        for description in ("Source file", "Workers", "Verbose logging"):
            self.assertIn(description, command.format_help())
        command.main(["input", "-j"])
        self.assertEqual(self.calls, [("input", -1, False)])
        for starts in ({"typo": "Other"}, {"jobs": ""}):
            with self.assertRaisesRegex(TypeError, "section"):
                hug.Command(run, section_starts=starts)

        def invalid(x: Annotated[int, hug.Option(help="old"), "new"]):
            pass

        with self.assertRaisesRegex(TypeError, "help"):
            hug.Command(invalid)
