"""Check what remains when the Unix development supervisor returns."""

import os
import signal
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path

from test_runtime import HUG, server_process

APP = """import os
import subprocess
import sys
from pathlib import Path

import hug

marker = Path("starting")
marker.write_text(f"{os.getpid()} {os.environ['HUG_INTERNAL_PORT']}")
if Path("delay").exists():
    subprocess.run([sys.executable, "-I", "-c", '''
import fcntl, time
from pathlib import Path
with Path("starting").open("r+") as file:
    fcntl.flock(file, fcntl.LOCK_EX)
    Path("starting").rename("worker")
    for _ in range(600):
        if not Path("worker").exists():
            break
        time.sleep(0.02)
'''], check=True)
else:
    marker.rename("worker")


@hug.lifespan
def resource():
    try:
        yield
    finally:
        with Path("closed").open("a") as log:
            print("closed", file=log)


@hug.get("/")
def home():
    return "ready"
"""


@unittest.skipUnless(os.name == "posix", "Unix shared listener and signals")
class WorkerExit(unittest.TestCase):
    def check_exit(self, *, blocked):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "app.py").write_text(APP, encoding="utf-8")
        if blocked:
            (root / "delay").touch()
        output, errors = root / "output", root / "errors"
        worker = root / "worker"
        with server_process(
            [HUG, "dev", "app.py"],
            cwd=root,
            output=output,
            errors=errors,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
        ) as supervisor:
            deadline = time.monotonic() + 10
            while supervisor.poll() is None and time.monotonic() < deadline:
                if worker.exists() and (blocked or b"\n" in output.read_bytes()):
                    break
                time.sleep(0.02)
            else:
                self.fail(errors.read_text())
            pid, port = map(int, worker.read_text().split())
            self.assertNotEqual(supervisor.pid, pid)
            os.kill(pid, 0)
            supervisor.send_signal(signal.SIGINT)
            self.assertEqual(supervisor.wait(timeout=7), 0, errors.read_text())
            # Check before server_process can perform its fallback cleanup.
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)
            # No requests were sent, so there are no TIME_WAIT connections.
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", port))
                listener.listen()
            closed = root / "closed"
            if blocked:
                self.assertEqual(output.read_bytes(), b"")
                self.assertIn("did not drain", errors.read_text())
                self.assertFalse(closed.exists())
                self.check_helper_stopped(worker)
            else:
                self.assertIn(f"http://127.0.0.1:{port}", output.read_text())
                self.assertEqual(closed.read_text(), "closed\n")

    def check_helper_stopped(self, path):
        import fcntl

        # The helper is not our child. Check its resource rather than
        # relying on when the system reaps its process table entry.
        deadline = time.monotonic() + 2
        with path.open("r+") as file:
            while True:
                try:
                    fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        self.fail("Import helper still holds its file after shutdown")
                    time.sleep(0.02)

    def test_ctrl_c_reaps_active_worker_and_releases_listener(self):
        self.check_exit(blocked=False)

    def test_ctrl_c_reaps_worker_during_blocked_import_before_readiness(self):
        self.check_exit(blocked=True)
