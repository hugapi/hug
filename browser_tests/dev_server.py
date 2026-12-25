"""Launch the installed dev server and an isolated browser per test."""

import os
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from hug._browser_fixture import launch_browser


class DevServerTests(unittest.TestCase):
    def start_dev(self, source):
        temp = tempfile.TemporaryDirectory(prefix="hug browser ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "app.py").write_text(source, encoding="utf-8")
        binary = shutil.which("hug")
        self.assertIsNotNone(
            binary, "Install the Hug wheel and activate its environment"
        )
        output = self.root / "url"
        self.log = self.root / "log"
        with output.open("wb") as out, self.log.open("wb") as err:
            self.process = subprocess.Popen(
                [binary, "dev", "app.py"],
                cwd=self.root,
                stdout=out,
                stderr=err,
                start_new_session=os.name != "nt",
            )
        self.addCleanup(self.stop)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and self.process.poll() is None:
            lines = output.read_text().splitlines()
            if lines and lines[0].startswith("http://127.0.0.1:"):
                self.url = lines[0]
                break
            time.sleep(0.05)
        else:
            self.fail(self.log.read_text())
        playwright = self.enterContext(sync_playwright())
        self.browser = launch_browser(playwright)
        self.addCleanup(self.browser.close)

    def stop(self):
        if self.process.poll() is None:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(self.process.pid)], check=True
                )
            else:
                self.process.send_signal(signal.SIGINT)
                try:
                    self.assertEqual(
                        self.process.wait(timeout=8), 0, self.log.read_text()
                    )
                except subprocess.TimeoutExpired:
                    os.killpg(self.process.pid, signal.SIGKILL)
                    self.process.wait()
                    raise
            self.process.wait(timeout=5)
        if hasattr(self, "url"):
            with socket.socket() as probe:
                probe.settimeout(1)
                self.assertNotEqual(
                    probe.connect_ex(("127.0.0.1", urlsplit(self.url).port)), 0
                )
