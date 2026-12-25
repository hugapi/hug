"""Callback exceptions belong to one request. Real interrupts still stop the worker."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from test_runtime import HUG, api_request, server

APP = """
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import hug

events = []


@hug.lifespan
async def session():
    events.append("open")
    try:
        yield
    finally:
        Path("closed").write_text("done")


@asynccontextmanager
async def borrow(request):
    events.append("borrow")
    try:
        yield True
    finally:
        await asyncio.sleep(0)
        events.append("release")


@hug.get("/state")
async def state():
    return list(events)


@hug.get("/sync")
def sync():
    raise SystemExit("synthetic-private-detail")


async def interrupt():
    raise KeyboardInterrupt("synthetic-private-detail")


@hug.get("/failure", provide={"_resource": borrow})
async def failure(nested: bool, *, _resource):
    if nested:
        await asyncio.create_task(interrupt())
    raise SystemExit("synthetic-private-detail")


async def quit_command():
    raise SystemExit(17)
"""


class CallbackInterrupts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "app.py").write_text(APP, encoding="utf-8")
        self.env = dict(os.environ, HUG_PYTHON=sys.executable)

    def exercise(self, host):
        events = ["open"]
        for route in ("/sync", "/failure?nested=true", "/failure?nested=false"):
            with self.subTest(route=route):
                self.assertEqual(api_request(host, route), (500, b""))
                if route != "/sync":
                    events += ["borrow", "release"]
                status, result = api_request(host, "/state")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(result), events)
                self.assertFalse((self.root / "closed").exists())

    def test_development_error_reporting_cannot_exit_the_worker(self):
        with server(self.root, "app.py", dev=True) as host:
            self.exercise(host)

    @unittest.skipUnless(os.name == "posix", "Use a real POSIX interrupt")
    def test_profile_stays_quiet_then_closes_on_sigint(self):
        child = subprocess.Popen(
            [HUG, "profile", "app.py"],
            cwd=self.root,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        lines = []
        reader = Thread(
            target=lambda: lines.append(child.stdout.readline()), daemon=True
        )
        reader.start()
        try:
            reader.join(10)
            self.assertTrue(lines)
            self.exercise(urlsplit(lines[0].strip()).netloc)
            child.send_signal(signal.SIGINT)
            _, log = child.communicate(timeout=7)
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate()
        self.assertEqual(child.returncode, 0, log)
        self.assertNotIn("synthetic-private-detail", log)
        self.assertNotIn("Exception in thread", log)
        self.assertEqual((self.root / "closed").read_text(), "done")

    def test_cli_exit_codes_are_preserved(self):
        for name, status in (("quit_command", 17), ("interrupt", 130)):
            with self.subTest(name=name):
                result = subprocess.run(
                    [HUG, "run", "app.py:" + name],
                    cwd=self.root,
                    env=self.env,
                    timeout=8,
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(result.returncode, status, result)
                self.assertNotIn("Event loop is closed", result.stderr)
                self.assertNotIn("Exception in thread", result.stderr)
