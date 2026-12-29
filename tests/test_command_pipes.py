"""Only early closure of the command result pipe is a successful stop."""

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

app = hug.Group()
app.cli("rows")(rows)

def plain() -> str:
    return rows()
"""


class CommandPipes(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "POSIX pipe semantics")
    def test_result_write_and_flush(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text(SOURCE)
            (root / "inventory").write_text(
                "from app import app\nraise SystemExit(app.main())\n"
            )
            calls = root / "calls"
            for command in (
                [HUG, "run", "app.py", "rows"],
                [HUG, "run", "app.py:plain"],
                [sys.executable, "inventory", "rows"],
            ):
                for count in (1, 500000):
                    with self.subTest(command=command, count=count):
                        (root / "count").write_text(str(count))
                        calls.write_text("")
                        reader, writer = os.pipe()
                        os.close(reader)
                        with os.fdopen(writer, "wb") as output:
                            result = subprocess.run(
                                command,
                                check=False,
                                cwd=root,
                                stdout=output,
                                stderr=subprocess.PIPE,
                                timeout=15,
                            )
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(result.stderr, b"")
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
