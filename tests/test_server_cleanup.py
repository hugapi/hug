"""Bound server shutdown even when the test or worker fails."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from test_runtime import _stop_server, server_process

# The child keeps a file locked to prove it is live. The lock is released at
# exit even when a killed grandchild briefly remains visible as a zombie.
WORKER = """
import os, signal, time
from pathlib import Path
signal.signal(signal.SIGTERM, signal.SIG_IGN)
with open('lock', 'r+b') as lock:
    if os.name == 'nt':
        import msvcrt
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(lock, fcntl.LOCK_EX)
    Path('ready').touch()
    time.sleep(20)
"""


class ServerCleanup(unittest.TestCase):
    def test_stuck_launcher_and_worker_are_stopped_after_primary_failure(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "lock"
        path.write_bytes(b"x")
        launcher = (
            "import signal, subprocess, sys\n"
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            f"subprocess.run([sys.executable, '-I', '-c', {WORKER!r}])"
        )
        with (
            self.assertRaisesRegex(RuntimeError, "original failure") as raised,
            server_process(
                [sys.executable, "-I", "-c", launcher],
                cwd=root,
                output=root / "out",
                errors=root / "err",
                timeout=5 if os.name == "nt" else 0.1,
            ) as child,
        ):
            deadline = time.monotonic() + 5
            while not (root / "ready").exists():
                if child.poll() is not None or time.monotonic() > deadline:
                    self.fail((root / "err").read_text())
                time.sleep(0.01)
            if os.name != "nt":
                self.assertEqual(os.getpgid(child.pid), child.pid)
            raise RuntimeError("original failure")
        self.assertIsNotNone(child.returncode)
        if os.name != "nt":
            self.assertIn("Server cleanup also failed", raised.exception.__notes__[0])
        with path.open("r+b") as lock:
            deadline = time.monotonic() + 2
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt

                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        self.fail("Test worker still holds its lock")
                    time.sleep(0.01)

    def test_windows_taskkill_timeout_retries_the_tree_before_reaping(self):
        child = Mock(pid=765)
        child.poll.side_effect = [None, None, 1]
        with patch("test_runtime.os.name", "nt"), patch("subprocess.run") as run:
            run.side_effect = [subprocess.TimeoutExpired("taskkill", 5), None]
            _stop_server(child, 5)
        self.assertEqual(run.call_count, 2)
        for call in run.call_args_list:
            self.assertEqual(call.args[0], ["taskkill", "/F", "/T", "/PID", "765"])
            self.assertEqual(call.kwargs, {"check": True, "timeout": 5})
        child.wait.assert_called_once_with(timeout=5)
        child.kill.assert_not_called()

    def test_windows_launcher_exits_after_its_worker_on_either_attempt(self):
        for retry in (False, True):
            child = Mock(pid=765)
            child.poll.side_effect = [None] + ([None] if retry else []) + [1, 1]
            errors = [subprocess.TimeoutExpired("taskkill", 5)] if retry else []
            errors.append(subprocess.CalledProcessError(255, "taskkill"))
            with (
                self.subTest(retry=retry),
                patch("test_runtime.os.name", "nt"),
                patch("subprocess.run", side_effect=errors) as run,
            ):
                _stop_server(child, 5)
                self.assertEqual(run.call_count, len(errors))
                child.wait.assert_called_once_with(timeout=5)
                child.kill.assert_not_called()

    def test_windows_status_255_cannot_hide_a_live_launcher(self):
        child = Mock(pid=765)
        child.poll.return_value = None
        with (
            patch("test_runtime.os.name", "nt"),
            patch(
                "subprocess.run",
                side_effect=subprocess.CalledProcessError(255, "taskkill"),
            ) as run,
            self.assertRaises(subprocess.CalledProcessError) as failed,
        ):
            _stop_server(child, 5)
        self.assertEqual(failed.exception.returncode, 255)
        self.assertEqual(run.call_count, 2)
        child.kill.assert_called_once_with()
        child.wait.assert_called_once_with(timeout=5)

    def test_windows_exit_does_not_mask_other_cleanup_failures(self):
        for error in (
            subprocess.CalledProcessError(5, "taskkill"),
            subprocess.TimeoutExpired("taskkill", 5),
        ):
            child = Mock(pid=765)
            child.poll.side_effect = [None, 1, 1]
            with (
                self.subTest(error=error),
                patch("test_runtime.os.name", "nt"),
                patch("subprocess.run", side_effect=error) as run,
                self.assertRaises(type(error)) as failed,
            ):
                _stop_server(child, 5)
            self.assertIs(failed.exception, error)
            run.assert_called_once()
            child.kill.assert_not_called()

    def test_cleanup_error_fails_an_otherwise_successful_test(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with (
            patch("subprocess.Popen") as launch,
            patch("test_runtime.os.name", "nt"),
            patch(
                "subprocess.run", side_effect=subprocess.TimeoutExpired("taskkill", 5)
            ),
            self.assertRaises(subprocess.TimeoutExpired),
            server_process(["hug"], cwd=root, output=root / "out", errors=root / "err"),
        ):
            launch.return_value.poll.return_value = None
        launch.return_value.kill.assert_called_once_with()
        launch.return_value.wait.assert_called_once_with(timeout=5)
