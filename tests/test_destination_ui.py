"""Exercise a private operation from a separate installed Flutter bridge."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

from flutter_client import client as flutter_client
from flutter_client import native
from test_runtime import HUG, server_process


@contextmanager
def listening(folder, *arguments):
    out = folder / "stdout"
    err = folder / "stderr"
    with server_process(
        [HUG, *arguments],
        cwd=folder,
        env=dict(os.environ, HUG_PYTHON=sys.executable),
        output=out,
        errors=err,
    ) as process:
        deadline = time.monotonic() + 10
        while process.poll() is None and time.monotonic() < deadline:
            if b"\n" in out.read_bytes():
                yield out.read_text().splitlines()[0]
                return
            time.sleep(0.02)
        raise AssertionError(f"Startup failed: {err.read_text()}")


@contextmanager
def destination(operation):
    """Only the serving side may import and run the marked function."""
    # Keep AF_UNIX paths short even when the wheel test directory is long.
    parent = tempfile.gettempdir()
    if len(os.fsencode(parent)) > 70:
        parent = "/tmp"
    with tempfile.TemporaryDirectory(dir=parent) as directory:
        root = Path(directory)
        server, client = root / "server", root / "client"
        server.mkdir()
        client.mkdir()
        endpoint = root / "quote.sock"
        args = [operation, "--on", str(endpoint)]
        mark = (
            'from pathlib import Path\nPath(__file__).with_name("imported").touch()\n'
        )
        if operation == "greeting":
            script = 'def greeting(name: str):\n    return f"Hello {name}"\n'
            args.append("--remote-only")
        else:
            project = Path(__file__).resolve().parents[1]
            script = (project / "examples/invariants/file.py").read_text()
        source = mark + script.replace(
            "    return ",
            '    with Path(__file__).with_name("calls").open("a") as log: print("called", file=log)\n    return ',
        )
        (server / "file.py").write_text(source)
        if "--remote-only" not in args:
            (client / "file.py").write_text(source)
        with listening(server, "serve", operation, "--socket", str(endpoint)):
            assert endpoint.is_socket()
            calls = server / "calls"
            assert not calls.exists()
            yield client, args, calls
        assert not (client / "imported").exists()
        assert not (client / "calls").exists()


@native
class DesktopDestination(unittest.TestCase):
    def exercise(self, operation, expected):
        peer = """
form = send('open')['root']
assert 'result' not in form
def submit(**values):
    return send('submit', id=form['id'], values=values)
if form['id'] == 'greeting':
    assert submit(name='007') == {'result': 'Hello 007'}
else:
    assert form['id'] == 'quote_shipping'
    invalid = submit(weight='-1', international=False)
    assert 'weight' in invalid['errors'] and 'result' not in invalid
    assert submit(weight='0', international=False) == {'result': '0.0'}
    assert submit(weight='10', international=True) == {'result': '45.0'}
completed.touch()
"""
        with (
            destination(operation) as (client, args, calls),
            flutter_client(
                f"completed = Path({str(client / 'done')!r})\n" + peer
            ) as env,
        ):
            result = subprocess.run(
                [HUG, "ui", *args],
                cwd=client,
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((client / "done").exists())
            self.assertNotIn("http://", result.stdout + result.stderr)
            self.assertEqual(calls.read_text().splitlines(), ["called"] * expected)

    def test_greeting_without_source(self):
        self.exercise("greeting", 1)

    def test_quote_with_reviewed_source(self):
        self.exercise("quote_shipping", 2)
