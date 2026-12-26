"""Test a private worker as seen by its local HTTPS reverse proxy."""

import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode

from test_runtime import HUG

APP = """
import hug
from pathlib import Path

def record(event):
    with Path("events").open("a") as log:
        print(event,file=log)

@hug.lifespan
def setup():
    record("start")
    try:
        yield
    finally:
        record("stop")

@hug.ui("/timer")
@hug.get("/seconds")
def seconds(minutes:int):
    record("called")
    return minutes*60

@hug.page("/")
def home():
    return hug.heading("Timer")

def convert(minutes:int):
    return minutes*60

@hug.page("/form")
def timer_form():
    return hug.form(convert)

@hug.get("/failure")
def failure():
    raise ValueError("private-detail")

hug.assets("/assets",directory="assets")
"""
HOST = "localhost:8443"
ORIGIN = "https://" + HOST


@unittest.skipUnless(os.name == "posix", "Unix deployment trial")
class Start(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.sock = self.root / "a.sock"
        (self.root / "assets").mkdir()
        (self.root / "assets/site.css").write_text("body{}")
        (self.root / "app.py").write_text(APP)
        self.events = self.root / "events"
        self.env = dict(os.environ, HUG_PYTHON=sys.executable)

    def command(self, origin=ORIGIN, path=None):
        return [
            HUG,
            "start",
            "app.py",
            "--origin",
            origin,
            "--socket",
            str(path or self.sock),
        ]

    def start(self, expected=0):
        child = subprocess.Popen(
            self.command(),
            cwd=self.root,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(self.stop, child, expected)
        lines = []
        reader = Thread(
            target=lambda: lines.append(child.stdout.readline()), daemon=True
        )
        reader.start()
        reader.join(10)
        if not lines or not lines[0].startswith("Ready for " + ORIGIN):
            self.fail(
                child.stderr.read() if child.poll() is not None else "No ready signal"
            )
        return child

    def stop(self, child, expected=0):
        if child.stdout.closed:
            return
        if child.poll() is None:
            child.terminate()
        try:
            _, log = child.communicate(timeout=8)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise
        self.assertEqual(child.returncode, expected, log)
        self.assertNotIn("private-detail", log)
        self.assertFalse(self.sock.exists())

    def fetch(self, path, values=None, **extra):
        headers = {"Host": HOST, "Origin": ORIGIN} | extra
        conn = HTTPConnection(HOST, timeout=5)
        try:
            conn.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            conn.sock.settimeout(5)
            conn.sock.connect(str(self.sock))
            if values is None:
                conn.request("GET", path, headers=headers)
            else:
                headers["Content-Type"] = "application/x-www-form-urlencoded"
                conn.request("POST", path, urlencode(values), headers)
            with conn.getresponse() as result:
                return (
                    result.status,
                    result.getheader("Set-Cookie"),
                    result.read().decode(),
                )
        finally:
            conn.close()

    def test_proxy_boundary_and_restart(self):
        child = self.start()
        for path in ("/seconds?minutes=2", "/", "/form", "/timer", "/assets/site.css"):
            self.assertEqual(self.fetch(path, Origin="http://" + HOST)[0], 403)
            self.assertEqual(
                self.fetch(path, Host="wrong", **{"X-Forwarded-Host": HOST})[0], 403
            )
        self.assertEqual(self.events.read_text().splitlines(), ["start"])
        self.assertEqual(self.fetch("/failure"), (500, None, ""))
        self.assertEqual(self.fetch("/assets/site.css"), (200, None, "body{}"))
        self.assertEqual(self.fetch("/seconds?minutes=2"), (200, None, "120"))
        status, cookie, html = self.fetch("/")
        self.assertEqual(status, 200)
        self.assertIsNone(cookie)
        self.assertNotIn("<script", html)
        for path in ("/form", "/timer"):
            status, cookie, html = self.fetch(path)
            self.assertEqual(status, 200)
            self.assertTrue(cookie.startswith("__Host-"))
            for flag in ("Secure", "HttpOnly", "SameSite=Strict", "Path=/"):
                self.assertIn(flag, cookie)
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
        form = {"_hug_csrf": token, "minutes": "2"}
        session = cookie.split(";")[0]
        self.assertEqual(self.fetch("/timer", form, Cookie=session)[0], 200)
        self.stop(child)
        self.assertEqual(
            self.events.read_text().splitlines(), ["start", "called", "called", "stop"]
        )
        self.start()
        self.assertEqual(self.fetch("/timer", form, Cookie=session)[0], 403)
        self.assertEqual(self.events.read_text().splitlines()[-1], "start")

    def test_reservation_refuses_requests_until_lifespans_are_ready(self):
        # A proxy may already be running during a restart. A completed connect
        # would let it enqueue a write, even after its caller has disconnected.
        (self.root / "app.py").write_text(
            APP
            + """
import socket

def check_reservation():
    if not Path("a.sock").is_socket():
        record("missing")
        return
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(2)
        try:
            client.connect("a.sock")
        except ConnectionRefusedError:
            record("reserved")
        else:
            record("listening")

check_reservation()

@hug.lifespan
def startup():
    check_reservation()
    yield
"""
        )
        child = self.start()
        self.assertEqual(
            self.events.read_text().splitlines(), ["reserved", "start", "reserved"]
        )
        self.assertEqual(self.fetch("/seconds?minutes=2"), (200, None, "120"))
        self.stop(child)
        self.assertEqual(self.events.read_text().splitlines()[-2:], ["called", "stop"])

    def test_occupied_path_prevents_startup_and_preserves_file(self):
        self.sock.write_text("keep")
        p = subprocess.run(
            self.command(),
            check=False,
            env=self.env,
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=5,
        )
        self.assertEqual(p.returncode, 2, p)
        self.assertIn("--socket", p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertFalse(self.events.exists())
        self.assertEqual(self.sock.read_text(), "keep")

    def test_private_worker_hides_failures_and_releases_reservation(self):
        for source in (
            'raise ValueError("private-detail")',
            'import asyncio; raise asyncio.CancelledError("private-detail")',
            "import asyncio\n"
            + APP.replace(
                'record("start")', 'raise asyncio.CancelledError("private-detail")'
            ),
            APP.replace('record("start")', 'raise RuntimeError("private-detail")'),
        ):
            (self.root / "app.py").write_text(source)
            p = subprocess.run(
                self.command(),
                env=self.env,
                cwd=self.root,
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
            self.assertEqual(p.returncode, 1, p)
            self.assertNotIn("private-detail", p.stderr)
            self.assertIn("hug dev", p.stderr)
            self.assertFalse(self.sock.exists())
        (self.root / "app.py").write_text(
            APP.replace('record("stop")', 'raise RuntimeError("private-detail")')
        )
        self.stop(self.start(expected=1), expected=1)

    def test_interrupted_import_releases_the_socket_without_logging_details(self):
        (self.root / "app.py").write_text('raise KeyboardInterrupt("private-detail")')
        result = subprocess.run(
            self.command(),
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        self.assertEqual(result.returncode, 130, result)
        self.assertNotIn("private-detail", result.stderr)
        self.assertFalse(self.sock.exists())

    def test_disconnected_write_drains_before_resource_cleanup(self):
        (self.root / "app.py").write_text(
            APP
            + """
import time

@hug.post("/write")
def write():
    record("entered")
    for _ in range(500):
        if Path("release").exists():
            record("committed")
            return True
        time.sleep(.02)
    raise TimeoutError
"""
        )
        child = self.start()
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(5)
            client.connect(str(self.sock))
            client.sendall(
                (
                    f"POST /write HTTP/1.1\r\nHost: {HOST}\r\n"
                    "Content-Type: application/json\r\nContent-Length: 2\r\n\r\n{}"
                ).encode()
            )
            for _ in range(250):
                if "entered" in self.events.read_text():
                    break
                time.sleep(0.02)
            else:
                self.fail("write did not start")
        try:
            child.terminate()
            with self.assertRaises(subprocess.TimeoutExpired):
                child.wait(timeout=0.2)
            self.assertTrue(self.sock.is_socket())
            self.assertNotIn("stop", self.events.read_text())
        finally:
            (self.root / "release").touch()
        child.wait(timeout=5)
        self.stop(child)
        self.assertEqual(
            self.events.read_text().splitlines(),
            ["start", "entered", "committed", "stop"],
        )

    def test_reservation_held_until_teardown_finishes(self):
        (self.root / "app.py").write_text(
            APP.replace(
                'record("stop")',
                'record("reserved" if Path("a.sock").is_socket() else "lost")',
            )
        )
        self.stop(self.start())
        self.assertEqual(self.events.read_text().splitlines(), ["start", "reserved"])

    def test_invalid_settings_before_import(self):
        (self.root / "app.py").write_text("open('events','w').close()")
        for command in [
            self.command(origin)
            for origin in (
                "http://localhost",
                "https://user@host",
                ORIGIN + "/path",
                "https://foo:0",
                "https://foo:99999",
            )
        ] + [
            self.command(path="relative.sock"),
            self.command(path=str(self.sock) + "/."),
            self.command()[:-2],
        ]:
            p = subprocess.run(
                command,
                env=self.env,
                cwd=self.root,
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            self.assertEqual(p.returncode, 2, p)
            self.assertFalse(self.events.exists())
