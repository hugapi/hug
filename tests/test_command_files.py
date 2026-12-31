"""Installed command stream lifecycle, authority and binary runner checks."""

import io
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated
from unittest.mock import patch

import hug


class CommandFiles(unittest.TestCase):
    def test_output_metadata_leaves_unopened_destinations_untouched(self):
        with TemporaryDirectory() as directory:
            target = Path(directory, "original.txt")
            target.write_bytes(b"original")
            seen = []
            for stream in (hug.TextOutput, hug.BinaryOutput):

                def inspect_output(*, output: stream):
                    seen.append((output.name, output.writable(), output))
                    self.assertNotIn(output.name, repr(output))

                for name in ("./original.txt", "missing/dest", "-"):
                    result = hug.test.invoke(
                        inspect_output, "--output", name, cwd=directory
                    )
                    self.assertEqual(result.exit_code, 0, result)
                    self.assertEqual(seen[-1][:2], (name, True))
                    self.assertTrue(seen[-1][2].closed)
                    with self.assertRaises(ValueError):
                        seen[-1][2].writable()
                self.assertEqual(target.read_bytes(), b"original")
                self.assertEqual(list(target.parent.iterdir()), [target])

    def test_owned_streams_and_direct_calls(self):
        seen = []

        def copy(*, source: hug.TextInput, dest: hug.TextOutput):
            seen.extend((source, dest))
            dest.writelines(source)

        source, dest = io.StringIO("direct"), io.StringIO()
        copy(source=source, dest=dest)
        self.assertEqual(dest.getvalue(), "direct")
        self.assertFalse(source.closed)
        with TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "input").write_text("café\n")
            result = hug.CliRunner(copy).invoke(
                ["--source=input", "--dest=output"], cwd=path
            )
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual((path / "output").read_text(), "café\n")
            self.assertTrue(all(file.closed for file in seen[-2:]))

    def test_no_access_on_help_or_denial(self):
        app = hug.CLI()

        def deny(request):
            raise PermissionError("private")

        @app.cli("copy", provide={"_actor": deny})
        def copy(*, source: hug.TextInput, dest: hug.TextOutput, _actor):
            self.fail("unauthorized operation")

        runner = hug.CliRunner(app)
        with patch(
            "builtins.open", side_effect=AssertionError("file access")
        ) as opened:
            for argv, status in [
                (["copy", "--help"], 0),
                (["--completion", "bash"], 0),
                (["copy", "--dest=x"], 2),
                (["copy", "--source=private", "--dest=x"], 1),
            ]:
                result = runner.invoke(argv, prog_name="app")
                self.assertEqual(result.exit_code, status, result)
                self.assertNotIn("private", result.stderr)
            opened.assert_not_called()

    def test_failure_and_unused_output(self):
        seen = []

        def fail(*, dest: hug.TextOutput, source: hug.TextInput):
            seen.extend((dest, source))
            raise RuntimeError("private")

        with TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "old").write_text("keep")
            runner = hug.CliRunner(fail)
            for source, status in (("missing", 2), ("old", 1)):
                result = runner.invoke(["--dest=old", f"--source={source}"], cwd=path)
                self.assertEqual(result.exit_code, status, result)
                self.assertNotIn("private", result.stderr)
                self.assertEqual((path / "old").read_text(), "keep")
            self.assertEqual(len(seen), 2)
            self.assertTrue(all(file.closed for file in seen))

    def test_binary_dash_and_runner(self):
        async def copy(source: hug.BinaryInput, *, dest: hug.BinaryOutput):
            with source:
                dest.write(source.read())
            self.assertFalse(sys.stdin.closed)
            sys.stderr.buffer.write(b"\xff")

        for capture in (False, True):
            runner = hug.CliRunner(copy, capture_fds=capture)
            result = runner.invoke(["-", "--dest=-"], input=b"\x00\xff\n")
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(result.stdout_bytes, b"\x00\xff\n")
            self.assertEqual(result.stderr_bytes, b"\xff")
            self.assertEqual(result.stdout, "\x00\ufffd\n")

    def test_append_and_private_errors(self):
        def log(dest: hug.TextAppend):
            dest.write("entry\n")

        with TemporaryDirectory() as directory:
            path = Path(directory)
            runner = hug.CliRunner(log)
            for _ in range(2):
                self.assertEqual(runner.invoke(["log"], cwd=path).exit_code, 0)
            self.assertEqual((path / "log").read_text(), "entry\nentry\n")
            result = runner.invoke(["private/missing"], cwd=path)
            self.assertEqual(result.exit_code, 1, result)
            self.assertNotIn("private", result.stderr)
            self.assertIn("Could not open", result.stderr)

    def test_provider_and_async_failure_cleanup(self):
        events = []
        app = hug.CLI()

        def identify(request):
            events.append("provider")
            return "allowed"

        @app.cli("write", provide={"_actor": identify})
        async def write(*, target: hug.TextOutput, _actor):
            events.append(_actor)
            events.append(target)
            target.write("started")
            raise RuntimeError("failed")

        with TemporaryDirectory() as directory:
            result = hug.CliRunner(app).invoke(["write", "--target=x"], cwd=directory)
            self.assertEqual(result.exit_code, 1, result)
            self.assertEqual(events[:2], ["provider", "allowed"])
            self.assertTrue(events[2].closed)
            self.assertEqual((Path(directory) / "x").read_text(), "started")

    def test_file_help_and_default_rejection(self):
        def show(source: hug.TextInput, *, dest: hug.TextOutput):
            self.fail("help must not call show")

        help_result = hug.CliRunner(show).invoke(["--help"])
        self.assertIn("Use - for stdin.", help_result.stdout)
        self.assertIn("Use - for stdout.", help_result.stdout)

        def invalid(source: hug.TextInput = "secret"):
            self.fail("invalid default")

        result = hug.CliRunner(invalid).invoke([])
        self.assertEqual(result.exit_code, 2)
        self.assertNotIn("secret", result.stderr)

    def test_unsupported_async_provider_does_not_open_streams(self):
        app = hug.CLI()

        async def identify(request):
            return "actor"

        @app.cli("read", provide={"_actor": identify})
        def read(*, source: hug.TextInput, _actor):
            self.fail("invalid provider")

        with patch("builtins.open") as opened:
            result = hug.CliRunner(app).invoke(["read", "--source=private"])
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("async request provider", result.stderr)
            opened.assert_not_called()


class AtomicOutputs(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.target = self.root / "output"
        self.target.write_text("original")

    def assert_preserved(self):
        self.assertEqual(self.target.read_text(), "original")
        self.assertEqual(list(self.root.iterdir()), [self.target])

    def test_prompt_rechecks_only_the_staged_output(self):
        calls = []
        streams = []
        stages = []
        app = hug.CLI()

        def allow(request):
            self.assert_preserved()
            calls.append("authorize")
            return True

        def identify(request):
            self.assert_preserved()
            calls.append("provider")
            return "actor"

        def check_output(out):
            calls.append("check")
            self.assertTrue(all(stream.closed for stream in streams))
            self.assertTrue(all(not path.exists() for path in stages))
            (stage,) = set(self.root.iterdir()) - {self.target}
            stages.append(stage)
            streams.append(out)
            self.assertEqual(out.name, "output")
            out.write(f"attempt {len(streams)}")
            out.flush()
            self.assertEqual(stage.read_text(), f"attempt {len(streams)}")
            self.assertEqual(self.target.read_text(), "original")
            if len(streams) == 1:
                return False
            if len(streams) == 2:
                raise hug.CommandError("Choose another output")
            return None

        @app.cli(requires=allow, provide={"_actor": identify})
        @hug.option("out", prompt="Output", atomic=True, check=check_output)
        def save(out: hug.TextOutput, *, _actor):
            calls.append(_actor)
            self.assertIs(out, streams[-1])
            out.write(" saved")
            out.flush()
            self.assertEqual(self.target.read_text(), "original")

        result = hug.CliRunner(app).invoke(
            ["save"], cwd=self.root, input="output\n" * 3, env={"CI": None}
        )
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(result.stderr.count("Output: "), 3)
        self.assertIn("Choose another output", result.stderr)
        self.assertEqual(
            calls, ["authorize", "provider", "check", "check", "check", "actor"]
        )
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertEqual(self.target.read_text(), "attempt 3 saved")
        self.assertEqual(list(self.root.iterdir()), [self.target])

    def test_checked_binary_output_does_not_retry_argv_or_environment(self):
        streams = []
        saved = []

        def check_output(out):
            streams.append(out)
            out.write(b"\xff")
            if len(streams) == 1:
                return False
            if len(streams) == 2:
                raise hug.CommandError("Output rejected")
            return True

        @hug.option(prompt="Output", env="SAVE_TARGET", atomic=True, check=check_output)
        def save(out: hug.BinaryOutput):
            saved.append(out)
            out.write(b"\x00")

        runner = hug.CliRunner(save)
        for count, (argv, source) in enumerate(
            [(["--out=output"], None), ([], "output")], start=1
        ):
            result = runner.invoke(
                argv,
                cwd=self.root,
                input="unexpected\n",
                env={"CI": None, "SAVE_TARGET": source},
            )
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("Output: ", result.stderr)
            self.assertEqual(len(streams), count)
            self.assertTrue(streams[-1].closed)
            self.assertFalse(saved)
            self.assert_preserved()
        result = runner.invoke(["--out=output"], cwd=self.root)
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(saved, [streams[2]])
        self.assertTrue(saved[0].closed)
        self.assertEqual(self.target.read_bytes(), b"\xff\x00")
        self.assertEqual(list(self.root.iterdir()), [self.target])

    def test_checked_output_rolls_back_on_failure_or_abandoned_prompt(self):
        def check_output(out):
            streams.append(out)
            out.write("partial")
            if action == "eof":
                return False
            if action == "crash":
                raise RuntimeError("private")
            if action == "abort":
                raise hug.Abort()
            if action == "interrupt":
                raise KeyboardInterrupt
            return True

        @hug.option(prompt="Output", atomic=True, check=check_output)
        def save(out: hug.TextOutput):
            saved.append(out)
            raise RuntimeError("private")

        runner = hug.CliRunner(save)
        for action, status in (
            ("eof", 2),
            ("crash", 2),
            ("abort", 1),
            ("interrupt", 130),
            ("handler", 1),
        ):
            with self.subTest(action=action):
                streams, saved = [], []
                result = runner.invoke(
                    [], cwd=self.root, input="output\n", env={"CI": None}
                )
                self.assertEqual(result.exit_code, status, result)
                self.assertNotIn("private", result.stderr)
                self.assertEqual(
                    result.stderr.count("Output: "), 2 if action == "eof" else 1
                )
                self.assertEqual(len(streams), 1)
                self.assertTrue(streams[0].closed)
                self.assertEqual(saved, streams if action == "handler" else [])
                self.assert_preserved()

    def test_checked_output_requires_authorization_before_staging(self):
        app = hug.CLI()
        calls = []

        def deny(request):
            calls.append("deny")
            raise PermissionError

        def check_output(out):
            calls.append("check")

        @app.cli(requires=deny)
        @hug.option(prompt="Output", atomic=True, check=check_output)
        def save(out: hug.TextOutput):
            calls.append("handler")

        with patch("hug._command_files.mkstemp", side_effect=AssertionError) as stage:
            result = hug.CliRunner(app).invoke(
                ["save"], cwd=self.root, input="output\n", env={"CI": None}
            )
            self.assertEqual(result.exit_code, 1, result)
            self.assertEqual(calls, ["deny"])
            stage.assert_not_called()
        self.assert_preserved()

    def test_commit_after_async_return_and_direct_stream(self):
        seen = []

        async def save(out: Annotated[hug.TextOutput, hug.Option(atomic=True)]):
            seen.append(out)
            with out as entered:
                self.assertIs(entered, out)
                self.assertEqual(out.name, "output")
                out.write("héllo")
                out.flush()
                self.assertEqual(self.target.read_text(), "original")
            self.assertEqual(self.target.read_text(), "original")

        result = hug.CliRunner(save).invoke(["--out=output"], cwd=self.root)
        self.assertEqual(result.exit_code, 0, result)
        self.assertTrue(seen[0].closed)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "héllo")
        self.assertEqual(list(self.root.iterdir()), [self.target])

        def binary(out: Annotated[hug.BinaryOutput, hug.Argument(atomic=True)]):
            out.write(b"\x00\xff")

        direct = io.BytesIO()
        binary(direct)
        self.assertEqual(direct.getvalue(), b"\x00\xff")
        result = hug.CliRunner(binary).invoke(["output"], cwd=self.root)
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(self.target.read_bytes(), direct.getvalue())

    def test_successful_early_exit(self):
        def save(out: Annotated[hug.TextOutput, hug.Option(atomic=True)]):
            with out:
                out.write("saved")
                raise hug.Exit()

        result = hug.CliRunner(save).invoke(["--out=output"], cwd=self.root)
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(self.target.read_text(), "saved")
        self.assertEqual(list(self.root.iterdir()), [self.target])

    def test_no_staging_before_validation_or_authorization(self):
        app = hug.CLI()

        def deny(request):
            raise PermissionError

        @app.cli(provide={"_actor": deny})
        def save(
            out: Annotated[hug.TextOutput, hug.Option(atomic=True)],
            _actor,
            count: int = 1,
        ):
            self.fail("denied")

        runner = hug.CliRunner(app)
        with patch("hug._command_files.mkstemp", side_effect=AssertionError) as stage:
            for args, code in (
                (["save", "--help"], 0),
                (["--completion", "bash"], 0),
                (["save", "--out=output", "--count=invalid"], 2),
                (["save", "--out=-"], 2),
                (["save", "--out=output"], 1),
            ):
                result = runner.invoke(args, cwd=self.root, prog_name="app")
                self.assertEqual(result.exit_code, code, result)
                if "--help" in args:
                    self.assertIn("atomically", result.stdout)
                    self.assertNotIn("Use - for stdout", result.stdout)
            stage.assert_not_called()
        self.assert_preserved()

    def test_rollback_on_exceptions_interruption_and_false_status(self):
        app = hug.CLI()

        @app.cli(result="status")
        def save(
            out: Annotated[hug.TextOutput, hug.Option(atomic=True)], action: str
        ) -> bool:
            out.write("partial")
            if action == "interrupt":
                raise KeyboardInterrupt
            if action == "exception":
                raise RuntimeError("private")
            if action == "exit":
                raise hug.Exit(7)
            return False

        for action, code in (
            ("exception", 1),
            ("interrupt", 130),
            ("exit", 7),
            ("false", 1),
        ):
            result = hug.CliRunner(app).invoke(
                ["save", "--out=output", action], cwd=self.root
            )
            self.assertEqual(result.exit_code, code, result)
            self.assertNotIn("private", result.stderr)
            self.assert_preserved()

    def test_replacement_failure_and_borrowed_defaults(self):
        def save(out: Annotated[hug.TextOutput, hug.Option(atomic=True)]):
            out.write("replacement")

        runner = hug.CliRunner(save)
        with patch("os.replace", side_effect=OSError("private")):
            result = runner.invoke(["--out=output"], cwd=self.root)
        self.assertEqual(result.exit_code, 1, result)
        self.assertNotIn("private", result.stderr)
        stream = io.StringIO()
        result = runner.invoke([], default_map={"out": stream}, cwd=self.root)
        self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(stream.getvalue(), "")
        self.assert_preserved()

    def test_reject_special_targets_and_exclusive_overwrite(self):
        def save(out: Annotated[hug.TextOutput, hug.Option(atomic=True)]):
            out.write("new")

        def create(out: hug.TextExclusive):
            out.write("created")

        result = hug.CliRunner(create).invoke(["output"], cwd=self.root)
        self.assertEqual(result.exit_code, 1, result)
        self.assert_preserved()
        result = hug.CliRunner(create).invoke(["new"], cwd=self.root)
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual((self.root / "new").read_text(), "created")
        for name in (".", "missing/target"):
            result = hug.CliRunner(save).invoke(["--out", name], cwd=self.root)
            self.assertEqual(result.exit_code, 1, result)
        self.assertEqual(self.target.read_text(), "original")

    def test_invalid_declarations(self):
        for kind in (
            str,
            hug.TextAppend,
            hug.TextInput,
            hug.TextExclusive,
            hug.BinaryInput,
        ):

            def invalid(out: Annotated[kind, hug.Option(atomic=True)]):
                self.fail("invalid")

            result = hug.CliRunner(invalid).invoke(["--out=output"], cwd=self.root)
            self.assertEqual(result.exit_code, 2, result)
        self.assert_preserved()


class EagerAppend(unittest.TestCase):
    def test_open_after_access_checks_before_handler(self):
        calls = []
        app = hug.CLI()

        def allow(request):
            calls.append("authorized")
            return True

        def deny(request):
            raise PermissionError

        @app.cli(requires=allow)
        @hug.option(lazy=False)
        def record(target: hug.TextAppend):
            calls.append(target)

        @app.cli(provide={"_actor": deny})
        @hug.argument("target", lazy=False)
        def denied(target: hug.TextAppend, *, _actor):
            self.fail("provider denied")

        runner = hug.CliRunner(app)
        with TemporaryDirectory() as folder:
            path = Path(folder, "new")
            for args, code in [
                (["record", "--help"], 0),
                (["record", "--target", str(path), "--invalid"], 2),
                (["denied", str(path)], 1),
            ]:
                result = runner.invoke(args)
                self.assertEqual(result.exit_code, code, result)
                self.assertFalse(path.exists())
                self.assertFalse(calls)
            result = runner.invoke(["record", "--target", str(path / "private")])
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private", result.stderr)
            self.assertEqual(calls, ["authorized"])
            result = runner.invoke(["record", "--target", str(path)])
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(path.read_bytes(), b"")
            self.assertTrue(calls[-1].closed)

    def test_append_never_truncates_and_borrows_stdout(self):
        @hug.argument(lazy=False)
        def record(target: hug.TextAppend):
            target.write("new")

        runner = hug.CliRunner(record)
        with TemporaryDirectory() as folder:
            path = Path(folder, "out")
            path.write_bytes(b"old")
            self.assertEqual(runner.invoke([str(path)]).exit_code, 0)
            self.assertEqual(path.read_bytes(), b"oldnew")
        self.assertEqual(runner.invoke(["-"]).stdout, "new")
        stream = io.StringIO()
        record(stream)
        self.assertEqual(stream.getvalue(), "new")

    def test_no_creation_on_bad_input_and_no_early_truncation(self):
        @hug.option("target", lazy=False)
        def copy(target: hug.TextAppend, source: hug.TextInput):
            self.fail("source cannot be opened")

        with TemporaryDirectory() as folder:
            path = Path(folder, "out")
            result = hug.CliRunner(copy).invoke(["--target", str(path), str(path)])
            self.assertEqual(result.exit_code, 2, result)
            self.assertFalse(path.exists())

        with self.assertRaises(TypeError):
            hug.Argument(lazy=0)

        @hug.option(lazy=False)
        def save(target: hug.TextOutput):
            self.fail("eager truncate must be rejected")

        result = hug.CliRunner(save).invoke(["--help"])
        self.assertEqual(result.exit_code, 2, result)
        self.assertIn("TextAppend", result.stderr)
