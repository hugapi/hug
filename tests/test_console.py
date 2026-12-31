"""Console contracts for existing Python functions and interactive programs."""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Annotated, Any

import hug


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.app = hug.Group(
            cli_help="Manage templates",
            cli_stdout="inherit",
            callback=lambda: self.events.append("start"),
        )
        self.runner = hug.CliRunner(self.app)

        def update(context: dict[str, Any] | None = None, strict: bool = True) -> bool:
            self.events.append((context, strict))
            print("patch", end="")
            hug.console.echo("notice", err=True, fg="red")
            return strict

        self.app.cli(
            options={
                "context": hug.Option("-c", aliases=["--variables"], format="json"),
                "strict": hug.Option(negative="--not-strict"),
            },
            result="status",
        )(update)

    def test_status_and_alias(self):
        result = self.runner.invoke(
            ["update", '--variables={"x":"a=b"}', "--not-strict"]
        )
        self.assertEqual(self.events, ["start", ({"x": "a=b"}, False)])
        self.assertEqual(
            (result.exit_code, result.stdout, result.stderr), (1, "patch", "notice\n")
        )
        self.assertIsNone(result.exception)
        self.assertEqual(self.runner.invoke(["update"]).exit_code, 0)
        self.assertEqual(self.events[-1], (None, True))

    def test_metadata_and_help_are_local(self):
        self.assertIn("Manage templates", self.runner.invoke([]).stdout)
        for args in (["update", "--help"], ["--completion", "bash"]):
            result = self.runner.invoke(args, prog_name="shop")
            self.assertIn("--variables", result.stdout)
            self.assertIn("--not-strict", result.stdout)
            self.assertNotIn("--no-strict", result.stdout)
        self.assertEqual(self.events, [])

    def test_validation_precedes_callbacks(self):
        for args in (
            ["--context", "[]"],
            ["-c", "{secret"],
            ["--context", '{"bad":NaN}'],
            ["--context={}", "--variables={}"],
        ):
            result = self.runner.invoke(["update", *args])
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("secret", result.stderr)
        self.assertEqual(self.events, [])

    def test_path_types_and_missing_output_directory(self):
        @self.app.cli()
        def copy(
            source: Annotated[Path, hug.Option(path="file", exists=True)],
            target: Annotated[Path, hug.Option(path="directory")],
        ):
            self.events.append((source, target))

        with self.runner.isolated_filesystem():
            Path("in").touch()
            for source, target in [("missing", "."), (".", "."), ("in", "in")]:
                result = self.runner.invoke(
                    ["copy", "--source", source, "--target", target]
                )
                self.assertEqual(result.exit_code, 2, result)
            self.assertEqual(self.events, [])
            result = self.runner.invoke(["copy", "--source", "in", "--target", "new"])
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(self.events[-1], (Path("in"), Path("new")))

    def test_omitted_path_checks_the_actual_default(self):
        @self.app.cli(options={"source": hug.Option(path="file", exists=True)})
        def load(source: Path = Path("example")):
            self.events.append(source)

        with self.runner.isolated_filesystem():
            self.assertEqual(self.runner.invoke(["load"]).exit_code, 2)
            self.assertEqual(self.events, [])
            Path("example").touch()
            self.assertEqual(self.runner.invoke(["load"]).exit_code, 0)
            self.assertEqual(self.events, ["start", Path("example")])

    def test_cli_default_does_not_change_python_or_second_registration(self):
        def enabled(active: bool = True) -> bool:
            return active

        app = hug.Group()
        runner = hug.CliRunner(app)
        app.cli("off", defaults={"active": False}, result="status")(enabled)
        app.cli("on", result="status")(enabled)
        result = runner.invoke(["off"])
        self.assertEqual(result.exit_code, 1, result)
        self.assertEqual(runner.invoke(["on"]).exit_code, 0)
        self.assertTrue(enabled())

    def test_ambiguous_flags_fail_closed(self):
        for alias in ["--help", "--no-ready", "--name", "--ready"]:
            app = hug.Group()

            @app.cli(options={"name": hug.Option(aliases=[alias])})
            def show(name: str = "", ready: bool = False):
                self.fail("Ambiguous options")

            result = hug.CliRunner(app).invoke(["show", "--help"])
            self.assertEqual(result.exit_code, 2, result)

    def test_explicit_exit_and_public_error(self):
        @self.app.cli()
        def stop():
            raise hug.Exit(7)

        @self.app.cli()
        def reject():
            raise hug.CommandError("choose a template")

        result = self.runner.invoke(["stop"])
        self.assertEqual(
            (result.exit_code, result.stderr, result.exception), (7, "", None)
        )
        result = self.runner.invoke(["reject"])
        self.assertEqual(
            (result.exit_code, result.stderr), (1, "Error: choose a template\n")
        )

    def test_prompts(self):
        @self.app.cli(result="silent")
        def ask():
            answer = hug.console.prompt("Pick", choices=("x", "y"))
            self.events.append((answer, hug.console.confirm("Apply?")))
            return "internal"

        for args in (["--no-input", "ask"], ["ask"]):
            result = self.runner.invoke(args)
            self.assertEqual(result.exit_code, 1)
        result = self.runner.invoke(["ask"], input="z\nx\nmaybe\nyes\n")
        self.assertEqual(self.events[-1], ("x", True))
        self.assertEqual((result.exit_code, result.stdout), (0, ""))
        self.assertIn(
            "That is not one of the listed choices. Try again.", result.stderr
        )

    def test_prompt_keeps_custom_default_without_constructing_or_displaying_it(self):
        class Widget:
            def __init__(self):
                self.created = True

            def __str__(self):
                raise AssertionError("private default")

            __repr__ = __str__

        default = Widget()

        def ask():
            self.events.append(hug.prompt("Item", default, err=False))

        runner = hug.CliRunner(ask)
        result = runner.invoke([], input="private answer\n\n")
        self.assertEqual((result.exit_code, result.stderr), (0, ""))
        self.assertIn("is not a valid Widget", result.stdout)
        self.assertNotIn("private", result.stdout)
        self.assertEqual(result.stdout.count("Item"), 2)
        self.assertIs(self.events.pop(), default)
        for args in ([], ["--no-input"]):
            result = runner.invoke(args, input="private answer\n")
            self.assertNotEqual(result.exit_code, 0)
            self.assertFalse(self.events)

    def test_prompt_uses_only_builtin_scalar_conversions(self):
        def ask():
            self.events.append(hug.prompt("Value", default))

        for default, reply, expected in (
            (1, "42", 42),
            (0.0, "0.25", 0.25),
            (True, "no", False),
        ):
            result = hug.CliRunner(ask).invoke([], input=f"nan\n{reply}\n")
            self.assertEqual(result.exit_code, 0, result)
            self.assertIn("Try again", result.stderr)
            self.assertNotIn("nan", result.stderr)
            value = self.events.pop()
            self.assertIs(type(value), type(expected))
            self.assertEqual(value, expected)

        with self.assertRaises(TypeError):
            hug.prompt("Item", 1, choices=("1", "2"))

    def test_prompt_retries_follow_the_selected_stream(self):
        def ask():
            self.events.append(hug.prompt("Pick", choices=choices, err=err))

        runner = hug.CliRunner(ask)
        for err in (False, True):
            for choices, label, rejected, message in (
                (
                    ("a", "b"),
                    "Pick (a, b): ",
                    "private",
                    "That is not one of the listed choices. Try again.",
                ),
                ((), "Pick: ", "", "Enter a value."),
            ):
                with self.subTest(err=err, choices=choices):
                    self.events.clear()
                    result = runner.invoke([], input=f"{rejected}\n{rejected}\na\n")
                    transcript = (label + message + "\n") * 2 + label
                    self.assertEqual(result.exit_code, 0, result)
                    self.assertEqual(self.events, ["a"])
                    self.assertEqual(
                        (result.stdout, result.stderr),
                        ("", transcript) if err else (transcript, ""),
                    )
                    ended = runner.invoke([], input=rejected + "\n")
                    self.assertEqual(ended.exit_code, 1, ended)
                    self.assertIn("Input ended", ended.stderr)
                    self.assertNotIn("private", ended.stdout + ended.stderr)
                    self.assertEqual(self.events, ["a"])

    def test_progress_is_lazy_even_for_star_import_and_help(self):
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                """
import sys

class NoClick:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "click":
            raise AssertionError("unexpected Click import")

sys.meta_path.insert(0, NoClick())
from hug import *
assert progressbar is console.progressbar

def process():
    with progressbar(length=1) as bar:
        bar.update(1)

for args in (["--help"], ["--completion", "bash"]):
    result = CliRunner(process).invoke(args)
    assert result.exit_code == 0, result
assert "click" not in sys.modules
""",
            ],
            check=True,
            timeout=15,
        )

    def test_progress_missing_click_gives_install_hint_before_iteration(self):
        from unittest.mock import patch

        def process():
            with hug.progressbar(range(2)) as bar:
                self.events.extend(bar)

        with patch.dict(sys.modules, {"click": None}):
            with self.assertRaisesRegex(hug.CommandError, "Install Click"):
                process()
            result = hug.CliRunner(process).invoke([])
        self.assertEqual(self.events, [])
        self.assertEqual((result.exit_code, result.stdout), (1, ""))
        self.assertIn('python -m pip install "click>=8,<9"', result.stderr)

    def test_progress_forwards_options_and_preserves_provider_errors(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        provider = Mock()
        items = iter(["one", "two"])
        with patch.dict(sys.modules, {"click": SimpleNamespace(progressbar=provider)}):
            bar = hug.progressbar(items, length=2, label="Work", show_eta=False)
            self.assertIs(bar, provider.return_value)
            provider.assert_called_once_with(
                items, length=2, label="Work", show_eta=False
            )
            self.assertEqual(next(items), "one")
            provider.side_effect = ModuleNotFoundError(
                "missing renderer", name="renderer"
            )
            with self.assertRaisesRegex(ModuleNotFoundError, "missing renderer"):
                hug.progressbar(length=1)

    def test_child_streams_and_restoration(self):
        @self.app.cli()
        def spawn():
            print("first", flush=True)
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import sys; print('child'); print('err', file=sys.stderr)",
                ],
                check=True,
            )
            raise hug.Exit(3)

        # Flush writes from previous tests before comparing descriptor metadata.
        sys.stdout.flush()
        sys.stderr.flush()
        before = [os.fstat(fd) for fd in (1, 2)]
        result = hug.CliRunner(self.app, capture_fds=True).invoke(["spawn"])
        self.assertEqual([os.fstat(fd) for fd in (1, 2)], before)
        self.assertEqual(
            (result.exit_code, result.stdout, result.stderr),
            (3, "first\nchild\n", "err\n"),
        )

    def test_clusters_and_attached_values(self):
        app = hug.Group()
        seen = []

        @app.cli()
        def run(
            x: Annotated[bool, hug.Option("-x")] = False,
            y: Annotated[bool, hug.Option("-y")] = False,
            path: Annotated[str, hug.Option("-p")] = "",
        ):
            seen.append((x, y, path))

        runner = hug.CliRunner(app)
        for arg in ("-xy", "-xpVALUE", "-pVALUE"):
            result = runner.invoke(["run", arg])
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(
            seen, [(True, True, ""), (True, False, "VALUE"), (False, False, "VALUE")]
        )
        for args in (["-xx"], ["--x", "--x"], ["-xz"]):
            self.assertEqual(runner.invoke(["run", *args]).exit_code, 2)
        self.assertEqual(len(seen), 3)
        self.assertEqual(runner.invoke([]).exit_code, 0)


class ConfigDirectoryTests(unittest.TestCase):
    def test_one_component(self):
        for name in ("", " ", ".", "..", "/usr", "dir/name", "C:app", "a\\b", "bad\0"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                hug.config_dir(name)

    @unittest.skipUnless(sys.platform.startswith("linux"), "XDG defaults")
    def test_location_without_creation(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        with TemporaryDirectory() as folder, patch.dict(os.environ, {"HOME": folder}):
            home = Path(folder)
            os.environ["XDG_CONFIG_HOME"] = "relative"
            self.assertEqual(hug.config_dir("My App"), str(home / ".config/my-app"))
            os.environ["XDG_CONFIG_HOME"] = str(home / "xdg")
            self.assertEqual(hug.config_dir("My App"), str(home / "xdg/my-app"))
            self.assertEqual(
                hug.config_dir("My App", force_posix=True), str(home / ".my-app")
            )
            self.assertFalse(list(home.iterdir()))


class OutputTests(unittest.TestCase):
    def test_style_returns_ansi_without_writing(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO

        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(hug.style("plain"), "plain\033[0m")
            self.assertEqual(hug.style("plain", reset=False), "plain")
            self.assertEqual(
                hug.style("café", fg="red", bg="green", bold=True),
                "\033[31m\033[42m\033[1mcafé\033[0m",
            )
            self.assertEqual(
                hug.style("x", fg=0, bg=255, reset=False),
                "\033[38;5;0m\033[48;5;255mx",
            )
            self.assertEqual(
                hug.style("x", fg=(1, 2, 3), bg=[254, 0, 255]),
                "\033[38;2;1;2;3m\033[48;2;254;0;255mx\033[0m",
            )
        self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))

    def test_style_flags_require_explicit_booleans_or_none(self):
        for flag, on, off in (
            ("bold", 1, 22),
            ("dim", 2, 22),
            ("italic", 3, 23),
            ("underline", 4, 24),
            ("blink", 5, 25),
            ("reverse", 7, 27),
            ("strikethrough", 9, 29),
            ("overline", 53, 55),
        ):
            with self.subTest(flag=flag):
                self.assertEqual(hug.style("x", **{flag: None}), "x\033[0m")
                self.assertEqual(hug.style("x", **{flag: True}), f"\033[{on}mx\033[0m")
                self.assertEqual(
                    hug.style(666, **{flag: False}), f"\033[{off}m666\033[0m"
                )
                with self.assertRaises(TypeError):
                    hug.style("x", **{flag: 1})
        for reset in (None, 0, "yes"):
            with self.assertRaises(TypeError):
                hug.style("x", reset=reset)

    def test_style_rejects_invalid_color_names_indexes_and_channels(self):
        for key in ("fg", "bg"):
            for color in (
                "not-a-color",
                -1,
                256,
                True,
                1.5,
                (0, 1),
                [0, 1, 2, 3],
                (0, 1, -1),
                [256, 1, 2],
                (0, True, 2),
                [0, 1, "2"],
            ):
                with (
                    self.subTest(key=key, color=color),
                    self.assertRaisesRegex(TypeError, "Unknown color"),
                ):
                    hug.style("x", **{key: color})

    def test_indexed_and_rgb_echo_respect_terminal_policy(self):
        def show():
            hug.echo("ready", fg=0, bg=(1, 2, 3))

        env = {"TERM": "xterm", "NO_COLOR": None}
        styled = hug.test.invoke(show, color=True, env=env)
        self.assertEqual(styled.stdout, "\033[38;5;0;48;2;1;2;3mready\033[0m\n")
        self.assertEqual(hug.test.invoke(show, env=env).stdout, "ready\n")

    def test_color_capture_is_scoped_to_the_selected_streams(self):
        import io

        file = io.StringIO()

        def show():
            self.assertFalse(sys.stdout.isatty())
            hug.echo("status ", nl=False)
            hug.echo("good", fg="green", bold=True)
            hug.echo("bad", fg="white", bg="red", err=True)
            hug.echo("plain", fg="blue", file=file)

        env = {"TERM": "xterm", "NO_COLOR": None}
        for capture in (False, True):
            styled = hug.test.invoke(show, env=env, color=True, capture_fds=capture)
            self.assertEqual(styled.exit_code, 0, styled)
            self.assertEqual(styled.stdout, "status \033[1;32mgood\033[0m\n")
            self.assertEqual(styled.stderr, "\033[37;41mbad\033[0m\n")
        self.assertEqual(file.getvalue(), "plain\nplain\n")
        for options in (
            {},
            {"color": True, "env": {"NO_COLOR": "1"}},
            {"color": True, "env": {"TERM": "dumb"}},
        ):
            plain = hug.test.invoke(show, **options)
            self.assertEqual(plain.stdout, "status good\n")
            self.assertEqual(plain.stderr, "bad\n")
        with self.assertRaises(TypeError):
            hug.test.invoke(show, color=1)
        with self.assertRaises(ValueError):
            hug.echo("text", bg="invalid", file=file)
        with self.assertRaises(ValueError):
            hug.echo(b"bytes", bold=True, file=file)
        with self.assertRaises(TypeError):
            hug.echo("text", bold=1, file=file)

    def test_echo_color_override_is_per_write(self):
        from io import BytesIO, StringIO

        def show():
            hug.echo("yes", fg="green", color=True)
            hug.echo("auto", fg="green")
            hug.echo("no", fg="red", color=False, err=True)

        for capture in (False, True):
            for env, auto in (
                ({"TERM": "xterm", "NO_COLOR": None}, "\033[32mauto\033[0m"),
                ({"TERM": "dumb"}, "auto"),
                ({"NO_COLOR": "1"}, "auto"),
            ):
                result = hug.test.invoke(show, env=env, color=True, capture_fds=capture)
                self.assertEqual(result.exit_code, 0, result)
                self.assertEqual(result.stdout, f"\033[32myes\033[0m\n{auto}\n")
                self.assertEqual(result.stderr, "no\n")

        for stream in (StringIO(), BytesIO()):
            hug.echo("café", fg="green", color=True, file=stream, nl=False)
            hug.echo(" plain", fg="green", color=None, file=stream)
            expected = "\033[32mcafé\033[0m plain\n"
            if isinstance(stream, BytesIO):
                expected = expected.encode()
            self.assertEqual(stream.getvalue(), expected)

    def test_echo_color_off_removes_styles_only(self):
        from io import BytesIO, StringIO

        output = StringIO()
        decorated = hug.style("café", fg=(1, 2, 3), bold=True) + "\033[2K"
        hug.echo(decorated, file=output, color=False)
        self.assertEqual(output.getvalue(), "café\033[2K\n")
        raw = BytesIO()
        hug.echo(b"\033[31m", color=False, file=raw)
        self.assertEqual(raw.getvalue(), b"\033[31m\n")
        with self.assertRaises(TypeError):
            hug.echo("bad", color=1, file=output)
        with self.assertRaises(ValueError):
            hug.echo("bad", fg="invalid", color=False, file=output)
        with self.assertRaises(ValueError):
            hug.echo(b"raw", fg="green", color=True, file=output)
        self.assertEqual(output.getvalue(), "café\033[2K\n")

    def test_echo_text_to_buffered_binary_stream(self):
        from contextlib import redirect_stdout
        from io import BufferedWriter, BytesIO

        buffer = BytesIO()
        with BufferedWriter(buffer) as stream:
            stream.write(b"before ")
            with redirect_stdout(stream):
                hug.echo("café", fg="green", nl=False)
            self.assertEqual(buffer.getvalue(), "before café".encode())
            hug.echo(42, file=stream)
            self.assertEqual(buffer.getvalue(), "before café42\n".encode())
            with self.assertRaises(UnicodeEncodeError):
                hug.echo("\ud800", file=stream)
            with self.assertRaises(ValueError):
                hug.echo(b"bytes", fg="red", file=stream)
            hug.echo(b"\xff", file=stream)
            self.assertEqual(buffer.getvalue(), "before café42\n".encode() + b"\xff\n")

    def test_echo_notebook_color_is_local_to_active_streams(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import BytesIO, StringIO
        from unittest.mock import patch

        class Notebook(StringIO):
            __module__ = "ipykernel.iostream"

        class BinaryNotebook(BytesIO):
            __module__ = "ipykernel.iostream"

        with patch.dict(os.environ, TERM="xterm"):
            os.environ.pop("NO_COLOR", None)
            out, err, other = Notebook(), BinaryNotebook(), Notebook()
            with redirect_stdout(out), redirect_stderr(err):
                hug.echo("ok", fg="green")
                hug.echo("warn", fg="red", err=True)
                hug.echo("plain", fg="green", file=other)
                with patch.dict(os.environ, NO_COLOR=""):
                    hug.echo("off", fg="green")
                with patch.dict(os.environ, TERM="dumb"):
                    hug.echo("off", fg="red", err=True)
            hug.echo("after", fg="green", file=out)
            self.assertEqual(out.getvalue(), "\033[32mok\033[0m\noff\nafter\n")
            self.assertEqual(err.getvalue(), b"\033[31mwarn\033[0m\noff\n")
            self.assertEqual(other.getvalue(), "plain\n")

    def test_flush_in_order(self):
        import io

        buffer = io.BytesIO()
        with io.TextIOWrapper(buffer, encoding="utf-8") as stream:
            stream.write("before")
            hug.echo(b"\x00\xff", file=stream)
            hug.echo(42, nl=False, file=stream)
            self.assertEqual(buffer.getvalue(), b"before\x00\xff\n42")
            with self.assertRaises(ValueError):
                hug.echo(b"raw", fg="green", file=stream)

    def test_successful_exit_and_private_failure(self):
        def leave(code: int = 0):
            raise SystemExit("private" if code else None)

        runner = hug.CliRunner(leave)
        result = runner.invoke([])
        self.assertEqual((result.exit_code, result.exception), (0, None))
        result = runner.invoke(["--code=1"])
        self.assertEqual((result.exit_code, result.stdout), (1, ""))
        self.assertEqual(result.stderr, "Command failed. Exit message withheld.\n")
        self.assertNotIn("private", repr(result))
        self.assertIsInstance(result.exception, SystemExit)

    def test_script_exit_diagnostics_do_not_replay_the_handler(self):
        for statement, status, diagnostic in (
            (
                'sys.exit("secret\\x1b[31m")',
                1,
                "Command failed. Exit message withheld.\n",
            ),
            (
                'raise hug.CommandError("Try another file.")',
                1,
                "Error: Try another file.\n",
            ),
            ('sys.stderr = None\n    sys.exit("private")', 1, ""),
            ("sys.exit(7)", 7, ""),
            ("sys.exit()", 0, ""),
        ):
            with self.subTest(statement=statement):
                script = f"""import hug
import sys

def main():
    print("entered")
    {statement}

hug.run(main)
"""
                result = subprocess.run(
                    [sys.executable, "-I", "-c", script],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                self.assertEqual(result.returncode, status, result)
                self.assertEqual(result.stdout, "entered\n")
                self.assertEqual(result.stderr, diagnostic)

    def test_public_exit_message_is_per_invocation_and_never_replays(self):
        calls = []

        def leave():
            calls.append(1)
            print("result")
            print("notice", file=sys.stderr)
            raise SystemExit("bad-exit") from ValueError("private")

        runner = hug.CliRunner(leave)
        for stream in (True, "output"):
            with self.assertRaisesRegex(ValueError, "exit_message"):
                runner.invoke([], exit_message=stream)
        result = runner.invoke([], exit_message="stderr")
        self.assertEqual((result.exit_code, result.stdout), (1, "result\n"))
        self.assertEqual(result.stderr, "notice\nbad-exit\n")
        self.assertEqual(result.stderr_bytes, result.stderr.encode())
        self.assertIsInstance(result.exception, SystemExit)
        self.assertEqual(result.exception.code, "bad-exit")
        self.assertIsNone(result.exception.__cause__)
        self.assertIsNone(result.exception.__context__)
        self.assertIsNone(result.exception.__traceback__)
        self.assertNotIn("private", repr(result))
        self.assertEqual(
            runner.invoke([]).stderr, "notice\nCommand failed. Exit message withheld.\n"
        )
        result = hug.test.invoke(leave, exit_message="stdout")
        self.assertEqual(
            (result.stdout, result.stderr), ("result\nbad-exit\n", "notice\n")
        )
        self.assertEqual(result.stdout_bytes, result.stdout.encode())
        self.assertEqual(calls, [1, 1, 1])

    def test_exit_message_only_displays_plain_text(self):
        class Private:
            def __str__(self):
                raise AssertionError("formatted private object")

            __repr__ = __str__

        class Secret(str):
            pass

        def leave():
            raise SystemExit(value)

        for value, code in ((None, 0), (7, 7), (Private(), 1), (Secret("private"), 1)):
            result = hug.test.invoke(leave, exit_message="stdout")
            self.assertEqual(
                (result.exit_code, result.stdout, result.stderr), (code, "", "")
            )
            self.assertEqual(result.exception is None, value is None)
        value = "café\n\x1b"
        result = hug.test.invoke(leave, exit_message="stderr", capture_fds=True)
        self.assertEqual(result.stderr, "café\\x0a\\x1b\n")
        self.assertEqual(result.stderr_bytes, result.stderr.encode())


class OneShotTests(unittest.TestCase):
    def test_arguments_and_failure_do_not_leak_into_the_next_invocation(self):
        from hug.test import invoke

        seen = []

        def greet(name: str):
            seen.append(name)
            print(f"Hello {name}")

        help_result = invoke(greet, "--help", prog_name="welcome")
        self.assertIn("welcome", help_result.stdout)
        missing = invoke(greet)
        self.assertEqual(missing.exit_code, 2)
        self.assertTrue(missing.stderr)
        self.assertEqual(missing.stdout, "")
        with self.assertRaisesRegex(TypeError, "argv"):
            invoke(greet, ["Ada"])
        self.assertEqual(seen, [])
        result = invoke(greet, "Ada Lovelace")
        self.assertEqual(result.exit_code, 0, result.stderr)
        self.assertEqual(result.stdout_bytes, b"Hello Ada Lovelace\n")
        self.assertEqual(result.stderr, "")
        self.assertEqual(seen, ["Ada Lovelace"])

    def test_group_prompt_and_process_state(self):
        from tempfile import TemporaryDirectory

        app = hug.Group(cli_stdout="inherit")
        seen = []

        @app.cli
        def update():
            if hug.console.confirm("Proceed?", abort=True):
                seen.append((Path.cwd(), os.environ["HUG_TEST_TEAM"]))

        original = Path.cwd(), os.getenv("HUG_TEST_TEAM"), sys.stdin
        with TemporaryDirectory() as folder:
            settings = {"cwd": folder, "env": {"HUG_TEST_TEAM": "ops"}}
            refused = hug.test.invoke(app, "update", input="n\n", **settings)
            self.assertEqual(refused.exit_code, 1)
            self.assertIn("Aborted", refused.stderr)
            self.assertEqual(seen, [])
            result = hug.test.invoke(
                app, "update", input="y\n", echo_prompts=True, **settings
            )
            self.assertEqual(result.exit_code, 0, result.stderr)
            self.assertIn("[y/N]: y", result.stderr)
            self.assertEqual(seen, [(Path(folder).resolve(), "ops")])
        self.assertEqual((Path.cwd(), os.getenv("HUG_TEST_TEAM"), sys.stdin), original)


class ConfirmationTests(unittest.TestCase):
    def test_abort_prevents_effects_and_preserves_default(self):
        calls = []

        def remove():
            hug.console.confirm("Remove?", abort=True)
            calls.append("removed")

        runner = hug.CliRunner(remove)
        for text in ("n\n", "\n", "maybe\nno\n", ""):
            result = runner.invoke([], input=text)
            self.assertEqual(result.exit_code, 1, result)
            self.assertEqual(result.stdout, "")
            self.assertIn("Remove? [y/N]:", result.stderr)
            self.assertIn("Aborted!" if text else "Input ended", result.stderr)
        self.assertEqual(runner.invoke(["--no-input"], input="yes\n").exit_code, 1)
        self.assertEqual(calls, [])
        result = runner.invoke([], input="maybe\nyes\n")
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(result.stderr.count("Remove? [y/N]:"), 2)
        self.assertEqual(calls, ["removed"])

        def save():
            print(hug.console.confirm("Save?", default=True))

        result = hug.CliRunner(save).invoke([], input="\n")
        self.assertIn("Save? [Y/n]:", result.stderr)
        self.assertEqual(result.stdout, "True\n")

    def test_prompt_echo_is_scoped_and_never_includes_masked_input(self):
        calls = []
        app = hug.CLI(callback=lambda: calls.append("setup"))

        @app.cli
        def login(
            email: Annotated[str, hug.Option(prompt="Email", confirmation=True)],
            password: Annotated[
                str, hug.Option(prompt="Password", confirmation=True, hide_input=True)
            ],
        ):
            calls.append((email, len(password)))
            hug.console.confirm("Remember?")

        runner = hug.CliRunner(app)
        for echo in (True, False):
            result = runner.invoke(
                ["login"],
                input="public\npublic\nprivate\nother\nsecret\nsecret\ny\n",
                echo_prompts=echo,
                env={"CI": None},
            )
            self.assertEqual(result.exit_code, 0, result)
            self.assertIn("do not match", result.stderr)
            self.assertEqual(result.stdout, "")
            self.assertEqual("Email: public" in result.stderr, echo)
            self.assertEqual("Remember? [y/N]: y" in result.stderr, echo)
            for value in ("private", "other", "secret"):
                self.assertNotIn(value, result.stderr)
            self.assertEqual(calls, ["setup", ("public", 6)])
            calls.clear()
        for text in ("a\nb\n", "a\na\nx\ny\nx\n", "a\na\n\n\n"):
            result = runner.invoke(["login"], input=text, env={"CI": None})
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("Input ended", result.stderr)
            self.assertEqual(calls, [])
        with self.assertRaises(TypeError):
            runner.invoke(["login"], echo_prompts="yes")
