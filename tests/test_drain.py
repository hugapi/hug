"""Black-box shutdown checks while the peer deliberately keeps HTTP unfinished."""

import os
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from test_runtime import HUG

APP = """
import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import hug

def event(name):
    with open("events", "a") as out:
        print(name, file=out)

@hug.lifespan
def application():
    event("startup")
    try:
        yield
    finally:
        event("teardown")

@hug.post("/write")
def write():
    event("entered")
    for _ in range(1000):
        if Path("release").exists():
            event("committed")
            return True
        time.sleep(0.01)
    raise TimeoutError()

@asynccontextmanager
async def outer(request):
    event("outer entered")
    try:
        yield "outer"
    finally:
        await asyncio.sleep(0)
        event("outer closed")

@asynccontextmanager
async def inner(request):
    event("inner entered")
    try:
        yield "inner"
    finally:
        event("inner cleaning")
        if Path("pause").exists():
            for _ in range(1000):
                if Path("release").exists():
                    break
                await asyncio.sleep(0.01)
            else:
                raise TimeoutError()
        await asyncio.sleep(0)
        event("inner closed")

@hug.stream("/events", provide={"_first": outer, "_second": inner})
async def events(*, _first, _second) -> AsyncIterator[str]:
    event("stream")
    try:
        loop = asyncio.get_running_loop()
        while True:
            # If Hug can still accept a row, the generator resumes and
            # cancels the marker. Wait for pressure, not a fixed row count.
            pending = loop.call_later(0.1, event, "pending")
            try:
                yield "x" * 60000
            finally:
                pending.cancel()
    finally:
        await asyncio.sleep(0)
        event("generator closed")
"""

STREAM = [
    "startup",
    "outer entered",
    "inner entered",
    "stream",
    "pending",
    "generator closed",
    "inner cleaning",
    "inner closed",
    "outer closed",
    "teardown",
]


@unittest.skipUnless(os.name == "posix", "Unix signals and local Unix sockets")
class Drain(unittest.TestCase):
    @contextmanager
    def worker(self, mode):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.root = Path(tmp).resolve()
            (root / "app.py").write_text(APP)
            self.path = root / "app.sock"
            command = [HUG, mode, "app.py"]
            if mode == "start":
                command += ["--origin", "https://localhost:8443", "--socket", self.path]
            with (root / "log").open("w") as log:
                child = self.child = subprocess.Popen(
                    command,
                    cwd=root,
                    stdout=subprocess.PIPE,
                    stderr=log,
                    start_new_session=True,
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                )
                try:
                    self.assertTrue(
                        select.select([child.stdout], [], [], 10)[0], self.log()
                    )
                    url = child.stdout.readline().decode().strip()
                    if mode == "start":
                        self.assertEqual(
                            url, "Ready for https://localhost:8443", self.log()
                        )
                        self.host = "localhost:8443"
                        self.address = str(self.path)
                        self.family = socket.AF_UNIX
                    else:
                        parsed = urlsplit(url)
                        self.assertEqual(parsed.hostname, "127.0.0.1", self.log())
                        self.host = parsed.netloc
                        self.address = ("127.0.0.1", parsed.port)
                        self.family = socket.AF_INET
                    yield
                finally:
                    if child.poll() is None:
                        os.killpg(child.pid, signal.SIGKILL)
                    child.communicate(timeout=5)

    def log(self):
        return (self.root / "log").read_text()

    def events(self):
        path = self.root / "events"
        return path.read_text().splitlines() if path.exists() else []

    def wait_for(self, value, *, log=False):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if value in (self.log() if log else self.events()):
                return
            time.sleep(0.01)
        self.fail(f"Missing {value!r}. Events {self.events()!r}. Log {self.log()}")

    @contextmanager
    def request(self, stream=False):
        with socket.socket(self.family, socket.SOCK_STREAM) as client:
            client.settimeout(5)
            client.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            client.connect(self.address)
            if stream:
                request = f"GET /events HTTP/1.1\r\nHost: {self.host}\r\n\r\n"
            else:
                request = (
                    f"POST /write HTTP/1.1\r\nHost: {self.host}\r\n"
                    "Content-Type: application/json\r\nContent-Length: 2\r\n"
                    "Expect: 100-continue\r\n\r\n"
                )
            client.sendall(request.encode())
            # Wait for the server to acknowledge the headers. TCP connect
            # alone cannot prove that the worker started reading this body.
            with client.makefile("rb") as response:
                self.assertIn(b" 200 " if stream else b" 100 ", response.readline())
                if stream:
                    self.wait_for("pending")
                else:
                    client.sendall(b"{")
                yield client

    def stopped(self, expected):
        self.assertEqual(self.child.wait(timeout=6), 0, self.log())
        self.assertNotIn("worker did not drain", self.log())
        self.assertNotIn("Traceback", self.log())
        self.assertEqual(self.events(), expected, self.log())
        self.assertFalse(self.path.exists())

    def test_stalled_upload_does_not_invoke_write_or_block_shutdown(self):
        for mode in ("start", "dev"):
            with self.subTest(mode=mode), self.worker(mode), self.request():
                self.child.terminate()
                self.stopped(["startup", "teardown"])
                self.assertIn("closing outstanding HTTP connections", self.log())

    def test_stalled_reader_does_not_hold_worker_resources(self):
        for mode in ("start", "dev"):
            with self.subTest(mode=mode), self.worker(mode), self.request(stream=True):
                self.child.terminate()
                self.stopped(STREAM)
                self.assertIn("closing outstanding HTTP connections", self.log())

    def test_disconnect_then_shutdown_does_not_interrupt_nested_cleanup(self):
        # Keep another connection open to observe shutdown while the inner
        # provider is still cleaning up the disconnected stream.
        with self.worker("start"), self.request():
            (self.root / "pause").touch()
            with self.request(stream=True):
                pass
            self.wait_for("inner cleaning")
            self.child.terminate()
            self.wait_for("closing outstanding HTTP connections", log=True)
            self.assertEqual(self.events(), STREAM[:-3])
            (self.root / "release").touch()
            self.stopped(STREAM)

    def test_admitted_write_can_commit_after_http_grace_before_teardown(self):
        with self.worker("start"), self.request() as client:
            client.sendall(b"}")
            self.wait_for("entered")
            self.child.terminate()
            self.wait_for("closing outstanding HTTP connections", log=True)
            self.assertEqual(self.events(), ["startup", "entered"])
            self.assertIsNone(self.child.poll())
            (self.root / "release").touch()
            self.stopped(["startup", "entered", "committed", "teardown"])
