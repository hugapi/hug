"""Bound Windows test-server teardown without requiring a live taskkill."""

import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import _stop_server, server


class ServerCleanup(unittest.TestCase):
    def test_retry_only_while_launcher_is_live(self):
        command = ["taskkill", "/F", "/T", "/PID", "123"]
        for failure in (
            subprocess.CalledProcessError(255, command),
            subprocess.TimeoutExpired(command, 5),
        ):
            for live in (True, False):
                child = Mock(pid=123)
                child.poll.side_effect = [None, None if live else 1, 1]
                with (
                    self.subTest(failure=type(failure).__name__, live=live),
                    patch("test_runtime.os.name", "nt"),
                    patch("subprocess.run", side_effect=[failure, None]) as run,
                ):
                    _stop_server(child)
                self.assertEqual(
                    run.call_args_list,
                    [call(command, check=True, timeout=5)] * (2 if live else 1),
                )
                child.wait.assert_called_once_with(timeout=5)
                child.kill.assert_not_called()

    def test_failed_cleanup_stops_launcher_and_preserves_primary_failure(self):
        with (
            patch("subprocess.Popen") as launch,
            patch("test_runtime.os.name", "nt"),
            patch(
                "subprocess.run", side_effect=subprocess.TimeoutExpired("taskkill", 5)
            ),
        ):
            child = launch.return_value.__enter__.return_value
            child.stdout.readline.return_value = "http://127.0.0.1:9100/"
            child.poll.return_value = None
            with (
                self.assertRaisesRegex(ValueError, "test failure") as caught,
                server(".", "hug"),
            ):
                raise ValueError("test failure")
            self.assertIn("Server cleanup also failed", caught.exception.__notes__[0])
            child.kill.assert_called_once_with()
            child.wait.assert_called_once_with(timeout=5)
            with self.assertRaises(subprocess.TimeoutExpired), server(".", "hug"):
                pass


if __name__ == "__main__":
    unittest.main()
