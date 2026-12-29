"""Early closure of command output is a successful stop."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import hug
from test_runtime import HUG

SOURCE = """
import hug
from pathlib import Path

@hug.cli("rows")
def rows() -> str:
    with Path("calls").open("a") as log:
        log.write("called\\n")
    return "line" * int(Path("count").read_text())

app = hug.Group(version="1.2")
app.cli("rows")(rows)

@app.cli("write")
def write() -> None:
    rows()

def plain() -> str:
    return rows()

def buffered() -> str:
    print("before")
    return rows()

@hug.cli("reg")
def registered(limit: int = 1) -> str:
    return rows()

def fail() -> str:
    raise BrokenPipeError("application pipe")
"""


class CommandPipes(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "app.py").write_text(SOURCE)
        (self.root / "inventory").write_text(
            "from app import app\nraise SystemExit(app.main())\n"
        )

    def assert_closed_pipe(self, command):
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as output:
            result = subprocess.run(
                command,
                check=False,
                cwd=self.root,
                stdout=output,
                stderr=subprocess.PIPE,
                timeout=15,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")

    @unittest.skipUnless(os.name == "posix", "POSIX file descriptors")
    def test_absent_stderr_keeps_diagnostics_out_of_stdout(self):
        for arg, code in (("bad", 2), ("rows", 1)):
            with self.subTest(arg=arg):
                # No count file, so the rows handler raises after writing its log.
                result = subprocess.run(
                    [
                        "/bin/sh",
                        "-c",
                        'exec "$@" 2>&-',
                        "sh",
                        sys.executable,
                        "inventory",
                        arg,
                    ],
                    check=False,
                    cwd=self.root,
                    capture_output=True,
                    timeout=15,
                )
                self.assertEqual(result.returncode, code)
                self.assertEqual(result.stdout, b"")

    @unittest.skipUnless(os.name == "posix", "POSIX file descriptors")
    def test_absent_stdout_does_not_turn_a_write_into_failure(self):
        (self.root / "count").write_text("1")
        calls = self.root / "calls"
        for arg in ("rows", "write", "--help", "--version"):
            with self.subTest(arg=arg):
                calls.write_text("")
                result = subprocess.run(
                    [
                        "/bin/sh",
                        "-c",
                        'exec "$@" >&-',
                        "sh",
                        sys.executable,
                        "inventory",
                        arg,
                    ],
                    check=False,
                    cwd=self.root,
                    capture_output=True,
                    timeout=15,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, b"")
                self.assertEqual(
                    calls.read_text(), "" if arg.startswith("-") else "called\n"
                )

    @unittest.skipUnless(os.name == "posix", "POSIX pipe semantics")
    def test_information_and_buffered_handler_output(self):
        root = self.root
        (root / "count").write_text("1")
        for command in (
            [HUG, "run", "app.py", "reg", "--help"],
            [HUG, "run", "app.py:plain", "--help"],
            [sys.executable, "inventory", "--help"],
            [sys.executable, "inventory", "rows", "--help"],
            [sys.executable, "inventory", "--version"],
            [sys.executable, "inventory", "--completion", "bash"],
        ):
            with self.subTest(command=command):
                self.assert_closed_pipe(command)
                self.assertFalse((root / "calls").exists())
        command = [HUG, "run", "app.py:buffered"]
        self.assert_closed_pipe(command)
        self.assertEqual((root / "calls").read_text(), "called\n")
        result = subprocess.run(
            command, check=False, cwd=root, capture_output=True, timeout=15
        )
        self.assertEqual(result.stdout, b"before\nline\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = subprocess.run(
            [HUG, "run", "app.py:fail"],
            check=False,
            cwd=root,
            capture_output=True,
            timeout=15,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"application pipe", result.stderr)

    @unittest.skipUnless(os.name == "posix", "POSIX pipe semantics")
    def test_result_write_and_flush(self):
        root = self.root
        calls = root / "calls"
        for command in (
            [HUG, "run", "app.py", "rows"],
            [HUG, "run", "app.py", "reg"],
            [HUG, "run", "app.py:plain"],
            [sys.executable, "inventory", "rows"],
        ):
            for count in (1, 500000):
                with self.subTest(command=command, count=count):
                    (root / "count").write_text(str(count))
                    calls.write_text("")
                    self.assert_closed_pipe(command)
                    self.assertEqual(calls.read_text(), "called\n")
            (root / "count").write_text("2")
            result = subprocess.run(
                command, check=False, cwd=root, capture_output=True, timeout=15
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, b"lineline\n")
            self.assertEqual(result.stderr, b"")

    def test_application_pipe_error_remains_a_failure(self):
        app = hug.Group()

        @app.cli("send")
        def send() -> str:
            raise BrokenPipeError("application pipe")

        result = hug.CliRunner(app).invoke(["send"])
        self.assertEqual(result.exit_code, 1)
        self.assertIsInstance(result.exception, BrokenPipeError)
        self.assertEqual(result.stdout, "")
        self.assertIn("Command failed", result.stderr)
