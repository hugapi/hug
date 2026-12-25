"""The private inbox demo runs from the installed wheel and three copied files."""

import os
import re
import runpy
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import urlsplit

from hug._browser_fixture import browser_name

SOURCE = Path(__file__).resolve().parents[1] / "examples/issues"


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        files = self.root / "local examples"
        files.mkdir()
        for name in ("issues.py", "tracker.py", "demo.py"):
            shutil.copy(SOURCE / name, files)
        self.script = files / "demo.py"

    def launch(self, **env):
        result = subprocess.run(
            [
                sys.executable,
                "-IB",
                self.script,
                "--check",
                "--browser",
                browser_name(),
            ],
            cwd=self.root,
            env={**os.environ, **env},
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
        if re.search(r"[a-f0-9]{64}|Bearer ", result.stdout + result.stderr):
            self.fail("The demo wrote credential material to a log.")
        return result

    def test_two_accounts_outside_checkout(self):
        trial = self.launch(DEBUG="pw:api")
        self.assertEqual(trial.returncode, 0, trial.stderr)
        self.assertEqual(
            trial.stdout.strip(), "Ada saved one issue. Lin's list is empty."
        )

    def test_missing_browser_reports_install_command_without_downloading(self):
        browsers = self.root / "missing"
        trial = self.launch(PLAYWRIGHT_BROWSERS_PATH=str(browsers))
        self.assertNotEqual(trial.returncode, 0)
        self.assertIn(f"python -m playwright install {browser_name()}", trial.stderr)
        self.assertFalse(browsers.exists())

    def test_failed_trial_closes_listener(self):
        tracker = runpy.run_path(str(self.script))["_tracker"]
        with (
            self.assertRaisesRegex(RuntimeError, "browser failed"),
            tracker(secrets.token_hex(32), secrets.token_hex(32)) as url,
        ):
            address = urlsplit(url)
            self.assertEqual(address.hostname, "127.0.0.1")
            raise RuntimeError("browser failed")
        with socket.socket() as probe:
            probe.settimeout(1)
            self.assertNotEqual(probe.connect_ex((address.hostname, address.port)), 0)

    def test_other_origin_and_redirect_never_receive_authorization(self):
        open_page = runpy.run_path(str(self.script))["_open"]
        browser = Mock()
        url = "http://127.0.0.1:8200/"
        open_page(browser, url, secrets.token_hex(32))
        context = browser.new_context.return_value
        authorize = context.route.call_args.args[1]
        route = Mock()
        route.request.url = "http://127.0.0.1:8201/"
        authorize(route)
        route.abort.assert_called_once()
        route.fetch.assert_not_called()

        route.reset_mock()
        route.request.url = url
        route.request.headers = {}
        route.fetch.return_value.status = 303
        route.fetch.return_value.headers = {"location": "//other.invalid/"}
        authorize(route)
        self.assertEqual(route.fetch.call_args.kwargs["max_redirects"], 0)
        route.abort.assert_called_once()
        context.request.get.assert_not_called()
        route.fulfill.assert_not_called()
