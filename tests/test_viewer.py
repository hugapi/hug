"""Check viewer selection without opening anything on the host."""

import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import hug


class ViewerTests(unittest.TestCase):
    def test_url_dispatch_wait_and_failure(self):
        url = "https://example.org/?a=b&c=d"
        with (
            patch("platform.system", return_value="Linux"),
            patch("shutil.which", return_value="/usr/bin/xdg-open"),
            patch("subprocess.Popen") as start,
        ):
            with patch("threading.Thread") as thread:
                self.assertEqual(hug.launch(url), 0)
                thread.assert_called_once_with(
                    target=start.return_value.wait, daemon=True
                )
                thread.return_value.start.assert_called_once_with()
            start.assert_called_once_with(
                ["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT
            )
            start.return_value.wait.assert_not_called()
            start.return_value.wait.return_value = 42
            self.assertEqual(hug.launch(url, wait=True), 42)
            start.return_value.wait.assert_called_once_with()
            start.side_effect = FileNotFoundError
            self.assertEqual(hug.launch(url), 127)

    def test_background_wait_does_not_block_the_caller(self):
        from threading import Event, current_thread

        caller = current_thread()
        entered, release, finished = Event(), Event(), Event()

        def wait():
            self.assertIsNot(current_thread(), caller)
            entered.set()
            release.wait(5)
            finished.set()

        with (
            patch("platform.system", return_value="Linux"),
            patch("subprocess.Popen") as start,
        ):
            start.return_value.wait.side_effect = wait
            try:
                self.assertEqual(hug.launch(Path("file")), 0)
                self.assertTrue(entered.wait(2))
                self.assertFalse(finished.is_set())
            finally:
                release.set()
            self.assertTrue(finished.wait(2))

    def test_browser_fallback_and_rejection(self):
        with (
            patch("shutil.which", return_value=None),
            patch("platform.system", return_value="Linux"),
            patch("webbrowser.open", return_value=False) as browser,
            patch("subprocess.Popen") as start,
        ):
            for bad in (
                "",
                "http://",
                "https://a:b@example.org",
                "https://example.org/\n",
                "file:///tmp/a",
                "custom:action",
                "-x",
            ):
                with self.assertRaises(ValueError):
                    hug.launch(bad)
            with self.assertRaises(ValueError):
                hug.launch("https://example.org", locate=True)
            with self.assertRaises(TypeError):
                hug.launch("https://example.org", wait="no")
            browser.assert_not_called()
            self.assertEqual(hug.launch("https://example.org"), 1)
            browser.assert_called_once_with("https://example.org")
            start.assert_not_called()

    def test_local_target_is_one_absolute_argument(self):
        path = Path("-folder with spaces") / "config.json"
        with patch("subprocess.Popen") as start:
            with patch("platform.system", return_value="Linux"):
                self.assertEqual(hug.launch(path, locate=True), 0)
                self.assertEqual(
                    start.call_args.args[0], ["xdg-open", str(path.absolute().parent)]
                )
            with patch("platform.system", return_value="Darwin"):
                start.return_value.wait.return_value = 7
                self.assertEqual(hug.launch(path, wait=True, locate=True), 7)
                self.assertEqual(
                    start.call_args.args[0], ["open", "-W", "-R", str(path.absolute())]
                )

    def test_help_and_import_do_not_open_a_viewer(self):
        def docs():
            hug.launch("https://example.org")

        with patch("hug.launch") as launch:
            self.assertEqual(hug.test.invoke(docs, "--help").exit_code, 0)
            launch.assert_not_called()
            self.assertEqual(hug.test.invoke(docs).exit_code, 0)
            launch.assert_called_once_with("https://example.org")
