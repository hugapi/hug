"""Installed native listener with an optional real WebSocket client."""

import json
import os
import signal
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from hug.websockets import Session, serve

import hug
from test_runtime import request, server_process

try:
    from websockets.exceptions import ConnectionClosed, InvalidStatus
    from websockets.sync.client import connect
except ImportError:
    connect = None


class Selection(unittest.TestCase):
    def test_only_unambiguous_routes_on_an_explicit_group(self):
        async def deny(scope):
            raise AssertionError("No callback during planning")

        app = hug.Group()

        @app.get("/items/{sku}")
        def read(sku: int):
            raise AssertionError("No HTTP call during planning")

        async def session(socket, sku: int):
            raise AssertionError("No session during planning")

        with self.assertRaisesRegex(TypeError, "hug.Group"):
            serve(sys.modules[__name__], websockets={"/ping": deny})
        for mapping in (
            {},
            {"/": None},
            {"/{name}": deny},
            {"//other": deny},
            {"/docs": deny},
            {"/items/1": deny},
            {"/items/{sku}": Session(session)},
            {"/listen/{sku}": Session(session), "/listen/1": deny},
            {"/listen/{id}": Session(session)},
            {"/listen": Session(session)},
        ):
            with self.subTest(mapping=mapping), self.assertRaises(ValueError):
                serve(app, websockets=mapping)


APP = """
import asyncio
from dataclasses import dataclass
from pathlib import Path
import hug
from hug.websockets import Session, serve

api = hug.Group()
events = Path("events")

def log(event):
    with events.open("a") as out:
        print(event, file=out)

@api.lifespan
async def startup():
    log("start")
    yield
    log("stop")

@dataclass
class Record:
    name: str
    _secret: str

@api.get("/item")
def item() -> Record:
    return Record("apple", "private")

@hug.get("/hidden")
def hidden():
    raise AssertionError("module leaked")

async def authorize(scope):
    log("connect")
    tokens = [v for k, v in scope["headers"] if k == b"authorization"]
    if tokens != [b"Bearer demo"]:
        return None
    if scope["query_string"] == b"fail":
        raise ValueError("private")
    if scope["query_string"] == b"private-denial":
        raise PermissionError("private")
    async def reply(text):
        if text == "private-message":
            raise PermissionError("private")
        if text == "custom":
            raise type("private", (Exception,), {})("private")
        if text == "stop":
            return None
        if text == "invalid":
            return Record("pear", "private")
        if text == "oversized":
            return "é" * 2049
        if text == "error":
            raise ValueError("private")
        if text == "wait":
            log("wait")
            try:
                await asyncio.Event().wait()
            finally:
                log("cancelled")
        return text
    return reply

async def check(scope):
    log("check")
    room = scope["path_params"]["room"]
    tokens = [v for k, v in scope["headers"] if k == b"authorization"]
    return room > 0 and tokens == [b"Bearer demo"]

async def live(socket, room: int, *, topic: str):
    log("live")
    try:
        if topic == "burst":
            for _ in range(65):
                await socket.send(b"update")
            return
        async with asyncio.TaskGroup() as tasks:
            first = tasks.create_task(socket.receive())
            await asyncio.sleep(0)
            await socket.send(f"{room + 1} {topic}")
            await socket.send(b"ready")
        if first.result() == "oversized":
            await socket.send(b"x" * 4097)
        await socket.send(first.result())
    finally:
        await asyncio.sleep(0.01)
        log("finished")

serve(api, websockets={
    "/echo": authorize, "/second": authorize,
    "/live/{room}/{topic}": Session(live, check=check),
})
"""


@contextmanager
def listener():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        output, errors = root / "out", root / "err"
        with server_process(
            [sys.executable, "-IB", "-c", APP],
            cwd=root,
            output=output,
            errors=errors,
        ) as child:
            end = time.monotonic() + 10
            while child.poll() is None and time.monotonic() < end:
                url = output.read_text()
                if url.endswith("\n"):
                    yield urlsplit(url.strip()).netloc, root / "events", child
                    break
                time.sleep(0.01)
            else:
                raise RuntimeError(errors.read_text() or "No loopback listener")
        if "private" in errors.read_text():
            raise AssertionError("Leaked callback details")


@unittest.skipUnless(connect, "Install websockets==15.0.1 for native socket tests")
class WebSockets(unittest.TestCase):
    def setUp(self):
        self.host, self.events, self.child = self.enterContext(listener())

    def open(self, path="/echo", headers=(), token=True, **options):
        values = [("Authorization", "Bearer demo")] if token else []
        return connect(
            f"ws://{self.host}{path}",
            additional_headers=[*values, *headers],
            open_timeout=3,
            close_timeout=2,
            **options,
        )

    def refused(self, code, **options):
        with self.assertRaises(InvalidStatus) as caught:
            self.open(**options)
        self.assertEqual(caught.exception.response.status_code, code)
        self.assertNotIn(b"private", caught.exception.response.body)

    def test_guards_before_connect_and_denial_before_accept(self):
        self.refused(403, origin="http://other")
        self.refused(403, headers=[("Host", "other")])
        self.refused(403, headers=[("Origin", "http://" + self.host)] * 2)
        self.refused(400, headers=[("Authorization", "another")])
        self.refused(400, headers=[("Content-Length", "1")])
        self.refused(431, headers=[("X-Large", "X" * 16384)])
        self.refused(404, path="/hidden")
        self.refused(404, path="/echo/")
        self.assertNotEqual(request(self.host, path="/echo")[0], 200)
        self.assertEqual(self.events.read_text(), "start\n")
        self.refused(403, token=False)
        self.refused(500, path="/echo?fail")
        self.assertEqual(self.events.read_text(), "start\nconnect\nconnect\n")

    def test_callback_diagnostics_and_permission_denial(self):
        errors = self.events.with_name("err")
        before = errors.read_text()
        self.refused(403, token=False)
        self.refused(403, path="/second?private-denial")
        self.refused(500, path="/echo?fail")
        for message in ("error", "private-message", "custom"):
            with self.open("/echo?private-query") as client:
                client.send(message)
                self.closed(client, 1011)
                self.assertEqual(client.close_reason, "")
        self.assertEqual(
            errors.read_text()[len(before) :].splitlines(),
            [
                "WS /second connector failed (PermissionError)",
                "WS /echo connector failed (ValueError)",
                "WS /echo handler failed (ValueError)",
                "WS /echo handler failed (PermissionError)",
                "WS /echo handler failed (Exception)",
            ],
        )

    def test_text_and_projected_http_share_a_listener(self):
        with self.open(origin="http://" + self.host) as client:
            client.send("é" * 2048)
            self.assertEqual(client.recv(timeout=2), "é" * 2048)
            self.assertEqual(
                json.loads(request(self.host, path="/item")[2]), {"name": "apple"}
            )
            self.assertNotIn("/echo", request(self.host, path="/openapi.json")[2])
            client.send("stop")
            self.closed(client, 1000)

    def test_sessions_bind_then_check_and_push_during_a_read(self):
        for path in ("/live/bad/red", "/live/1/a%2Fb", "/live/1/%252f"):
            self.refused(403, path=path)
        self.assertEqual(self.events.read_text(), "start\n")
        self.refused(403, path="/live/1/red", token=False)
        self.refused(403, path="/live/0/red")
        self.assertEqual(self.events.read_text(), "start\ncheck\ncheck\n")
        with self.open("/live/4/caf%C3%A9") as client:
            self.assertEqual(client.recv(timeout=2), "5 café")
            self.assertEqual(client.recv(timeout=2), b"ready")
            client.send(b"\x00" * 4096)
            self.assertEqual(client.recv(timeout=2), b"\x00" * 4096)
            self.closed(client, 1000)
        self.assertTrue(self.events.read_text().endswith("check\nlive\nfinished\n"))

    def test_session_bounds_and_template_only_logging(self):
        with self.open("/live/1/burst") as client:
            for _ in range(64):
                self.assertEqual(client.recv(timeout=2), b"update")
            self.closed(client, 1000)
        for message, code in [(b"x" * 4097, 1009), ("oversized", 1011)]:
            with self.open("/live/2/private") as client:
                self.assertEqual(client.recv(timeout=2), "3 private")
                self.assertEqual(client.recv(timeout=2), b"ready")
                client.send(message)
                self.closed(client, code)
        self.assertIn(
            "WS /live/{room}/{topic} handler failed (ValueError)",
            self.events.with_name("err").read_text(),
        )

    def test_session_disconnect_cancels_waiting_handler(self):
        with self.open("/live/1/read") as client:
            self.assertEqual(client.recv(timeout=2), "2 read")
            self.assertEqual(client.recv(timeout=2), b"ready")
        end = time.monotonic() + 3
        while "finished" not in self.events.read_text():
            self.assertLess(time.monotonic(), end)
            time.sleep(0.01)
        self.assertNotIn("failed", self.events.with_name("err").read_text())

    def closed(self, client, code):
        with self.assertRaises(ConnectionClosed):
            client.recv(timeout=3)
        self.assertEqual(client.close_code, code)

    def test_closed_on_invalid_input_and_callback_errors(self):
        for message, code in (
            (b"bytes", 1003),
            ("é" * 2049, 1009),
            (["x" * 4096, "y"], 1009),
            ("invalid", 1011),
            ("oversized", 1011),
            ("error", 1011),
        ):
            with self.subTest(code=code), self.open() as client:
                try:
                    client.send(message)
                except ConnectionClosed:
                    # The peer can refuse a fragmented message before the
                    # client sends the final frame. Still require its code.
                    if code != 1009:
                        raise
                self.closed(client, code)

    def test_message_count_and_shared_capacity(self):
        with ExitStack() as stack:
            clients = [stack.enter_context(self.open()) for _ in range(16)]
            self.refused(503, path="/second")
            self.assertEqual(self.events.read_text().count("connect"), 16)
            for _ in range(64):
                clients[0].send("hi")
                self.assertEqual(clients[0].recv(timeout=2), "hi")
            self.closed(clients[0], 1000)
            with self.open(path="/second"):
                pass

    @unittest.skipIf(os.name == "nt", "POSIX interrupt")
    def test_session_shutdown_cancels_before_lifespan_cleanup(self):
        with self.open("/live/1/read") as client:
            self.assertEqual(client.recv(timeout=2), "2 read")
            self.assertEqual(client.recv(timeout=2), b"ready")
            self.child.send_signal(signal.SIGINT)
            self.assertEqual(self.child.wait(timeout=4), 0)
            self.assertTrue(self.events.read_text().endswith("finished\nstop\n"))

    @unittest.skipIf(os.name == "nt", "POSIX interrupt")
    def test_shutdown_cancels_before_lifespan_cleanup(self):
        with self.open() as client:
            client.send("wait")
            end = time.monotonic() + 3
            while "wait" not in self.events.read_text():
                self.assertLess(time.monotonic(), end)
                time.sleep(0.01)
            self.child.send_signal(signal.SIGINT)
            self.assertEqual(self.child.wait(timeout=4), 0)
            self.assertTrue(self.events.read_text().endswith("cancelled\nstop\n"))
