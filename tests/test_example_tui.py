"""Drive the installed example editor through a real terminal."""

import importlib.util
import json
import os
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

from test_runtime import HUG

TARGET = "parcel.py:quote"


@unittest.skipUnless(
    os.name == "posix" and importlib.util.find_spec("curses"), "PTY and curses"
)
class ExampleTerminal(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.marker = self.root / "calls"
        self.script = self.root / "parcel.py"
        self.script.write_text(
            f"from pathlib import Path\nprint('CANARY')\n"
            f"def quote(weight: int):\n    with Path({str(self.marker)!r}).open('a') as f: f.write('x')\n"
            "    return weight * 2\n"
        )
        self.scalar = self.root / "parcel.quote.examples.json"
        self.suite = self.root / "parcel.quote.hug.json"
        self.env = dict(os.environ, HUG_PYTHON=sys.executable, TERM="xterm-256color")

    @contextmanager
    def launch(self, status=0):
        import termios

        master, slave = os.openpty()
        self.master = master
        self.pending = b""
        try:
            before = termios.tcgetattr(slave)
            termios.tcsetwinsize(slave, (24, 80))
            with subprocess.Popen(
                [HUG, "example", TARGET, "--tui"],
                cwd=self.root,
                env=self.env,
                stdin=slave,
                stdout=slave,
                stderr=slave,
                start_new_session=True,
            ) as process:
                try:
                    yield process, slave
                    self.assertEqual(process.wait(timeout=8), status)
                    self.assertEqual(termios.tcgetattr(slave), before)
                finally:
                    if process.poll() is None:
                        process.kill()
        finally:
            os.close(master)
            os.close(slave)

    def send(self, keys):
        os.write(self.master, keys.encode())

    def expect(self, text):
        deadline = time.monotonic() + 8
        while text.encode() not in self.pending:
            delay = deadline - time.monotonic()
            if delay <= 0 or not select.select([self.master], [], [], delay)[0]:
                self.fail(f"Missing {text!r} in {self.pending[-800:]!r}")
            self.pending += os.read(self.master, 65536)
            self.assertNotIn(b"CANARY", self.pending)
        self.pending = self.pending.partition(text.encode())[2]

    def draft(self, value="2", expected="5"):
        self.expect("New example")
        self.send(f"\r\rPair\r\r{value}\r\r{expected}\r\t\r")
        self.expect("Run trusted copy")

    def confirm(self, tabs, word):
        self.send("\t" * tabs + "\r")
        self.expect("Type " + word)
        self.send(word + "\r")

    def save(self, tabs=1):
        self.confirm(tabs, "APPROVE")
        self.expect("Save assertion")
        self.confirm(1, "SAVE")
        self.expect("Replay trusted code")

    def test_mismatch_then_reopen_scalar(self):
        with self.launch():
            self.draft()
            self.assertFalse(self.marker.exists())
            self.confirm(1, "RUN")
            self.expect("FAIL Observed")
            self.expect('"value": 4')
            self.save()
            self.expect("--example Pair")
        self.assertEqual(self.marker.read_text(), "x")
        self.assertEqual(
            json.loads(self.scalar.read_bytes())["cases"][0]["expectation"]["value"], 5
        )
        with self.launch():
            self.expect("Scalar / Pair")
            self.send("\t\r\t\t\r\x154\r\r")
            self.expect("Run trusted copy")
            self.save(2)
        self.assertEqual(self.marker.read_text(), "x")
        cases = json.loads(self.scalar.read_bytes())["cases"]
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0]["expectation"]["value"], 4)

    def test_structured_stub_reopen_and_replay(self):
        self.script.write_text("def quote(labels): return {'count':len(labels)}\n")
        self.script.with_suffix(".pyi").write_text(
            "def quote(labels: list[str]): ...\n"
        )
        with self.launch():
            self.draft('["a","b"]', '{"count":2}')
            self.confirm(1, "RUN")
            self.expect("PASS Observed")
            self.save()
            self.expect("--interfaces")
        before = self.suite.read_bytes()
        with self.launch(1):
            self.expect("Interfaces / Pair")
            self.send("\t\r")
            self.expect("Editing Pair")
            self.expect("count")
            self.send("q")
        self.assertEqual(before, self.suite.read_bytes())
        result = subprocess.run(
            [HUG, "test", TARGET, "--interfaces"],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            timeout=30,
            check=True,
        )
        self.assertIn(b"3 passed", result.stdout)

    def test_resize_and_cancel_after_approval(self):
        import termios

        with self.launch(1) as (process, slave):
            self.expect("New example")
            self.send("\r\r")
            self.expect("Clear")
            self.send("P")
            self.expect("P")
            for size, text in [((6, 20), "Resize terminal"), ((14, 42), "Clear")]:
                termios.tcsetwinsize(slave, size)
                process.send_signal(signal.SIGWINCH)
                self.expect(text)
            self.send("air\r\r2\r\r4\r\t\r")
            self.expect("Pair")
            self.confirm(2, "APPROVE")
            self.expect("Save assertion")
            self.send("\t\r")
            self.expect("Type SAVE")
            self.send("yes\r")
            self.expect("No change")
            self.send("q")
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.scalar.exists())

    def test_denied_and_cancelled(self):
        with self.launch(1):
            self.draft()
            self.send("\t\r")
            self.expect("Type RUN")
            self.send("yes\r")
            self.expect("No change")
            self.send("\t\r")
            self.expect("Type APPROVE")
            self.send("SAVE\r")
            self.expect("No change")
            self.send("q")
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.scalar.exists())
        self.script.write_text("def quote(password: str): pass\n")
        with self.launch(2):
            self.expect("Check public scalar fields")

    def test_edit_after_withheld_result_and_stale_save(self):
        self.script.write_text('def quote(weight: int): return "CANARY"\n')
        with self.launch(2):
            self.draft()
            self.confirm(1, "RUN")
            self.expect("withheld")
            self.send("\t\t\r")
            self.expect("Review draft")
            self.send("\t\t\r\x154\r\t\r")
            self.expect("Expected 4")
            self.confirm(2, "APPROVE")
            self.expect("Save assertion")
            self.script.write_text("def quote(weight: int): return 4\n")
            self.confirm(1, "SAVE")
            self.expect("changed")
        self.assertFalse(self.scalar.exists())

    def test_invalid_json_stays_in_draft(self):
        with self.launch(1):
            self.expect("New example")
            self.send("\r\rPair\r\r2\r\rNaN\r\t\r")
            self.expect("Check draft")
            self.send("\r")
            self.expect("Pair")
            self.send("q")
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.scalar.exists())

    def test_no_redirected_terminal(self):
        result = subprocess.run(
            [HUG, "example", TARGET, "--tui"],
            cwd=self.root,
            env=self.env,
            check=False,
            input=b"RUN\nAPPROVE\nSAVE\n",
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"interactive terminal", result.stderr)
        self.assertFalse(self.marker.exists())
