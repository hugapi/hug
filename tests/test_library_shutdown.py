"""The installed library browser must be stoppable during a trusted import."""

import os
import re
import signal
import sys
import tempfile
import time
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import test_worker_exit
from test_runtime import HUG, request, server_process

BLOCKED = """
import subprocess
import sys

subprocess.run([sys.executable, "-I", "-c", '''
import fcntl, os, time
from pathlib import Path
with Path("starting").open("w") as file:
    fcntl.flock(file, fcntl.LOCK_EX)
    file.write(str(os.getppid()))
    file.flush()
    Path("starting").rename("blocked")
    time.sleep(15)
'''], check=True)

def quote(weight: int):
    return weight * 2
"""


@unittest.skipUnless(os.name == "posix", "Unix process groups and signals")
class LibraryShutdown(unittest.TestCase):
    check_helper_stopped = test_worker_exit.WorkerExit.check_helper_stopped

    def test_interrupt_and_termination_stop_a_pending_import_and_its_helper(self):
        for stop in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=stop), tempfile.TemporaryDirectory() as folder:
                self.check_stop(Path(folder), stop)

    def check_stop(self, root, stop):
        (root / "estimates.py").write_text(BLOCKED)
        output, errors = root / "url", root / "errors"
        blocked = root / "blocked"
        with server_process(
            [HUG, "web", "--no-open", "estimates.quote"],
            cwd=root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            output=output,
            errors=errors,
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
            with closing(HTTPConnection(host, timeout=5)) as pending:
                pending.request(
                    "POST",
                    "/open",
                    urlencode(first),
                    {
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Origin": origin,
                    },
                )
                wait(blocked.exists)
                pid = int(blocked.read_text())
                self.assertNotEqual(pid, browser.pid)
                os.kill(pid, 0)
                self.assertEqual(
                    request(host, first, path="/open", Origin=origin)[0], 403
                )
                self.assertEqual(
                    request(host, second, path="/open", Origin=origin)[0], 409
                )
                browser.send_signal(stop)
                # Leave headroom for slow CI but don't wait for the 10s import timeout.
                self.assertEqual(browser.wait(timeout=3), 0, errors.read_text())
                with self.assertRaises(ProcessLookupError):
                    os.kill(pid, 0)
                self.check_helper_stopped(blocked)
                self.assertEqual(pending.getresponse().status, 422)
