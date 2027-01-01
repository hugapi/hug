"""hug.progress says how far a call is. Each interface shows it in its own way."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import CancelledError
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace

import hug
from hug._progress import Progress, execution

ALONE = hug._dev is None
COMMAND = """
import hug
def load(count: int = 2) -> str:
    for _ in hug.progress(range(count), "Load\\x1b[2J"):
        pass
    return "ready"
raise SystemExit(hug.Command(load, result="print").main())
"""
SERVER = """
import hug
app = hug.MCP("slow")
@app.tool()
def load(steps: int) -> int:
    print("noise")
    for _ in hug.progress(range(steps), "private"):
        pass
    hug.progress(0.1)
    return steps
app.run()
"""


class Reports(unittest.TestCase):
    def reports(self, call):
        found = []
        with execution(found.append):
            call()
        return found

    def test_what_is_reported(self):
        self.assertEqual(
            self.reports(lambda: hug.progress(0.5, "Half")), [Progress(0.5, "Half")]
        )
        self.assertEqual(
            self.reports(lambda: list(hug.progress("ab"))),
            [Progress(0.5, ""), Progress(1.0, "")],
        )
        # Without a length only the end is known, and an empty one ends too.
        for items in (iter("ab"), []):
            found = self.reports(lambda items=items: list(hug.progress(items)))
            self.assertEqual(found, [Progress(1.0, "")])

    def test_nobody_listens(self):
        self.assertIsNone(hug.progress(1))
        self.assertEqual(list(hug.progress([1, 2])), [1, 2])

    def test_mistakes(self):
        for given in ((2,), (-0.1,), (float("nan"),), (0.5, 3)):
            with self.assertRaises(ValueError):
                hug.progress(*given)

    def test_a_caller_that_left(self):
        taken, left = [], []
        with (
            self.assertRaises(CancelledError),
            execution(lambda found: None, lambda: bool(left)),
        ):
            for item in hug.progress(iter(range(5))):
                taken.append(item)
                left.append(True)
        self.assertEqual(taken, [0])
        self.assertEqual(list(hug.progress([1])), [1])

    def test_importing_it_stays_light(self):
        source = (
            "import sys; old = set(sys.modules); import hug; hug.progress(1); "
            "print({'asyncio', 'concurrent', 'typing'} & (set(sys.modules) - old))"
        )
        done = subprocess.run(
            [sys.executable, "-I", "-c", source],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(done.stdout, "set()\n")


@unittest.skipUnless(find_spec("_hug_cli"), "needs hug-cli")
class Terminal(unittest.TestCase):
    def test_a_pipe_gets_only_the_result(self):
        done = subprocess.run(
            [sys.executable, "-I", "-c", COMMAND],
            capture_output=True,
            text=True,
            check=False,
        )
        found = done.returncode, done.stdout, done.stderr
        self.assertEqual(found, (0, "ready\n", ""))

    @unittest.skipUnless(hasattr(os, "openpty"), "needs a terminal")
    def test_a_person_sees_one_line(self):
        parent, child = os.openpty()
        try:
            done = subprocess.run(
                [sys.executable, "-I", "-c", COMMAND],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=child,
                env=os.environ | {"COLUMNS": "40"},
                check=False,
            )
            shown = os.read(parent, 65536).decode()
        finally:
            os.close(parent)
            os.close(child)
        self.assertEqual((done.returncode, done.stdout.split()), (0, [b"ready"]))
        self.assertIn("\r50% Load\\x1b[2J", shown)
        self.assertNotIn("\x1b", shown)
        self.assertTrue(shown.endswith(" \r"), repr(shown))


@unittest.skipUnless(ALONE and find_spec("_hug_mcp"), "needs hug-mcp alone")
class Server(unittest.TestCase):
    def test_only_a_client_that_asked_hears_it(self):
        begin = {"id": 1, "method": "initialize", "params": {}}
        messages = [begin]
        for number, meta in ((2, {"progressToken": "t"}), (3, {}), (4, 5)):
            given = {"name": "load", "arguments": {"steps": 2}, "_meta": meta}
            messages.append({"id": number, "method": "tools/call", "params": given})
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "slow.py")
            path.write_text(SERVER, "utf-8")
            done = subprocess.run(
                [sys.executable, "-I", path],
                input="".join(
                    json.dumps({"jsonrpc": "2.0"} | message) + "\n"
                    for message in messages
                ),
                capture_output=True,
                text=True,
                check=True,
            )
        found = [json.loads(line) for line in done.stdout.splitlines()]
        self.assertEqual(
            [message.get("id") for message in found], [1, None, None, 2, 3, 4]
        )
        self.assertEqual(
            [message["params"] for message in found[1:3]],
            [
                {"progressToken": "t", "progress": fraction, "total": 1.0}
                for fraction in (0.5, 1.0)
            ],
        )
        self.assertNotIn("private", done.stdout)


@unittest.skipUnless(find_spec("_hug_tui") and find_spec("curses"), "needs hug-tui")
class Form(unittest.TestCase):
    def test_it_is_drawn_while_the_function_runs(self):
        from threading import Thread

        from hug._tui_form import Form

        def load() -> int:
            hug.progress(0.25, "Half\n")
            hug.progress(0.25, "Half\n")
            Thread(target=hug.progress, args=(0.5,)).start()
            hug.progress(1)
            return 3

        drawn = []
        screen = SimpleNamespace(message="")
        screen.draw = lambda form: drawn.append(screen.message)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            Form(load).submit(screen)
        self.assertEqual(drawn, ["25% Half", "100%"])
        self.assertEqual(screen.message, "3")


if __name__ == "__main__":
    unittest.main()
