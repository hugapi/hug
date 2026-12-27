"""The installed library browser must be stoppable during a trusted import."""

import math
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from test_runtime import HUG, request, server_process

BLOCKED = """
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

# The worker and its helper each hold a separate port. Neither listens.
guard = socket.socket()
guard.bind(("127.0.0.1", 0))
port = str(guard.getsockname()[1])
if __name__ == "__main__":
    Path("starting").write_text(" ".join([*sys.argv[1:], port]))
    Path("starting").rename("blocked")
    time.sleep(20)
else:
    subprocess.run([sys.executable, "-I", __file__, str(os.getpid()), port], check=True)

def quote(weight: int):
    return weight * 2
"""


class LibraryShutdown(unittest.TestCase):
    def test_interrupt_and_termination_stop_a_pending_import_and_its_helper(self):
        signals = (
            (signal.CTRL_BREAK_EVENT,)
            if os.name == "nt"
            else (signal.SIGINT, signal.SIGTERM)
        )
        for stop in signals:
            with self.subTest(signal=stop), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root / "estimates.py").write_text(BLOCKED)
                self.check_stop(root, stop, "estimates.quote", "/open")

    @unittest.skipUnless(
        getattr(math, "__file__", None), "No file-backed math extension"
    )
    def test_stop_during_inspection_of_a_compiled_function(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            package = root / "estimates"
            package.mkdir()
            (package / "__init__.py").write_text(BLOCKED)
            shutil.copy(math.__file__, package)
            stop = signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT
            self.check_stop(root, stop, "estimates.math.sqrt", "/inspect")

    def check_stop(self, root, stop, target, path):
        output, errors = root / "url", root / "errors"
        blocked = root / "blocked"
        with server_process(
            [HUG, "web", "--html", "--no-open", target],
            cwd=root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            output=output,
            errors=errors,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
        ) as browser:

            def wait(check):
                deadline = time.monotonic() + 5
                while not check():
                    if browser.poll() is not None or time.monotonic() > deadline:
                        self.fail(errors.read_text() or "Startup marker missing")
                    time.sleep(0.01)

            wait(lambda: b"\n" in output.read_bytes())
            host = urlsplit(output.read_text().strip()).netloc
            origin = f"http://{host}"

            def fields():
                html = request(host)[2]
                return {
                    "review": re.search(r'name="review" value="([0-9a-f]+)"', html)[1]
                }

            first, second = fields(), fields()
            with closing(HTTPConnection(host, timeout=15)) as pending:
                pending.request(
                    "POST",
                    path,
                    urlencode(first),
                    {
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Origin": origin,
                    },
                )
                wait(blocked.exists)
                pid, worker, helper = map(int, blocked.read_text().split())
                self.assertNotEqual(pid, browser.pid)
                for port in (worker, helper):
                    with socket.socket() as probe, self.assertRaises(OSError):
                        probe.bind(("127.0.0.1", port))
                self.assertEqual(request(host, first, path=path, Origin=origin)[0], 403)
                self.assertEqual(
                    request(host, second, path=path, Origin=origin)[0], 409
                )
                try:
                    browser.send_signal(stop)
                except OSError as exc:
                    # On Windows without a console, exercise the 10s startup
                    # deadline and check both processes before test cleanup.
                    if os.name != "nt" or exc.winerror != 6:
                        raise
                else:
                    self.assertEqual(browser.wait(timeout=3), 0, errors.read_text())
                    if os.name == "posix":
                        with self.assertRaises(ProcessLookupError):
                            os.kill(pid, 0)
                self.assertEqual(pending.getresponse().status, 422)
                check_released(worker, helper)


def check_released(worker, helper):
    # A killed helper may still be releasing its resources. Check
    # its socket independently of PID reuse or zombie reaping.
    deadline = time.monotonic() + 2
    for port in (worker, helper):
        with socket.socket() as probe:
            while True:
                try:
                    probe.bind(("127.0.0.1", port))
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise AssertionError("Worker or helper still holds its socket")
                    time.sleep(0.01)
