"""Read real NDJSON and SSE responses and observe cleanup from outside the worker."""

import json
import tempfile
import time
import unittest
from contextlib import contextmanager
from http.client import HTTPConnection, IncompleteRead
from pathlib import Path

from test_runtime import api_request, server

APP = """
import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from pathlib import Path

import hug


def log(message):
    with Path("lifecycle").open("a") as out:
        print(message, file=out)


@contextmanager
def identify(request):
    log("check")
    if request.authorization == "invalid":
        raise hug.InputError("mode", "sensitive")
    if request.authorization == "broken":
        raise RuntimeError("sensitive")
    if request.authorization not in ("test a", "test b", "exit"):
        raise PermissionError(request.authorization)
    log("open")
    try:
        yield {"test a": "Ada", "test b": "Lin", "exit": "Lin"}[request.authorization]
    finally:
        log("close")
        if request.authorization == "exit":
            raise hug.InputError("mode", "sensitive")


@dataclass
class Event:
    owner: str
    details: str
    _key: str


@hug.stream("/feed", format="sse", provide={"_actor": identify}, include=["owner"])
@hug.stream("/events", provide={"_actor": identify}, include=["owner"])
def events(mode: str = "normal", *, _actor) -> Iterator[Event]:
    log("start")
    try:
        if mode == "deny":
            raise PermissionError("sensitive")
        if mode == "fail":
            raise RuntimeError("sensitive")
        if mode == "invalid":
            raise hug.InputError("mode", "Choose a supported mode.")
        if mode == "private":
            raise hug.InputError("_actor", "sensitive")
        if mode == "empty":
            return
        yield Event(_actor, "sensitive", "private")
        if mode == "late":
            raise hug.InputError("mode", "Already started.")
        if mode == "follow":
            for _ in range(1024):
                yield Event("x" * 60000, "sensitive", "private")
            log("exhausted")
    finally:
        log("stop")


@asynccontextmanager
async def identity(request):
    with identify(request) as actor:
        try:
            yield actor
        finally:
            await asyncio.sleep(0)


@hug.stream("/messages", format="sse", provide={"_actor": identity})
@hug.stream("/live", provide={"_actor": identity})
async def live(fail: bool = False, mode: str = "normal", *, _actor) -> AsyncIterator[str]:
    log("start")
    try:
        if mode == "invalid":
            raise hug.InputError("mode", "Choose a supported mode.")
        yield _actor
        if mode == "late":
            raise hug.InputError("mode", "Already started.")
        if fail:
            while not Path("release").exists():
                await asyncio.sleep(0.01)
            raise RuntimeError("sensitive")
        await asyncio.sleep(10)
    finally:
        log("stop")


@hug.stream("/frame", format="sse")
@hug.stream("/bytes", format="ndjson")
def size(length: int) -> Iterator[str]:
    yield "x" * length
"""


class Streams(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def start(self, app=APP):
        (self.root / "events.py").write_text(app, encoding="utf-8")
        return self.enterContext(server(self.root, "events.py", dev=True))

    @contextmanager
    def stream(self, host, path, timeout=5, *, media="application/x-ndjson"):
        conn = HTTPConnection(host, timeout=timeout)
        try:
            conn.request("GET", path, headers={"Authorization": "test a"})
            with conn.getresponse() as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers.get_content_type(), media)
                yield response
        finally:
            conn.close()

    def log(self):
        path = self.root / "lifecycle"
        return path.read_text().splitlines() if path.exists() else []

    def assert_closed(self):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and self.log()[-1:] != ["close"]:
            time.sleep(0.02)
        self.assertEqual(self.log(), ["check", "open", "start", "stop", "close"])

    def test_tutorial(self):
        guide = Path(__file__).resolve().parents[1] / "docs/streams.md"
        blocks = guide.read_text(encoding="utf-8").split("```python\n")[1:]
        archive = b"\xff" * 65536 + b"\x00"
        (self.root / "public-archive.zip").write_bytes(archive)
        host = self.start("\n".join(block.split("```")[0] for block in blocks))
        with self.stream(host, "/events?start=4") as response:
            for step in (4, 5, 6):
                line = response.readline()
                self.assertTrue(line.endswith(b"\n"))
                self.assertEqual(json.loads(line), {"step": step, "label": "ready"})
            self.assertEqual(response.read(), b"")
        with self.stream(host, "/progress", media="text/event-stream") as response:
            self.assertEqual(
                response.read(),
                b"".join(
                    f'event: progress\nid: {step}\nretry: 3000\ndata: {{"label":"ready"}}\n\n'.encode()
                    for step in (1, 2, 3)
                ),
            )
        with self.stream(
            host, "/archive", media="application/octet-stream"
        ) as response:
            self.assertEqual(response.read(), archive)

    def test_binding_identity_and_projection_per_request(self):
        host = self.start()
        self.assertEqual(
            api_request(host, "/events?_actor=Lin", Authorization="test a")[0], 400
        )
        self.assertEqual(self.log(), [])
        self.assertEqual(api_request(host, "/events")[0], 403)
        self.assertEqual(self.log(), ["check"])
        for auth, owner in [("test a", "Ada"), ("test b", "Lin")]:
            status, body = api_request(host, "/events", Authorization=auth)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), {"owner": owner})
        self.assertEqual(
            self.log(), ["check"] + ["check", "open", "start", "stop", "close"] * 2
        )

    def assert_disallowed(self, host, method, allowed):
        conn = HTTPConnection(host, timeout=5)
        try:
            conn.request(method, "/events", headers={"Authorization": "test a"})
            with conn.getresponse() as response:
                self.assertEqual(response.status, 405)
                self.assertEqual(
                    {
                        verb.strip()
                        for value in response.headers.get_all("Allow", [])
                        for verb in value.split(",")
                    },
                    allowed,
                )
        finally:
            conn.close()
        self.assertEqual(self.log(), [])

    def test_only_get_starts_a_producer(self):
        host = self.start()
        for method in ("POST", "HEAD"):
            with self.subTest(method=method):
                self.assert_disallowed(host, method, {"GET"})

    def test_shared_path_negotiates_stream_and_post(self):
        host = self.start(
            APP
            + """
@hug.post("/events")
def publish(number: int):
    log("publish")
    return number
"""
        )
        for method in ("HEAD", "PUT"):
            with self.subTest(method=method):
                self.assert_disallowed(host, method, {"GET", "POST"})
        self.assertEqual(api_request(host, "/events", '{"number":7}'), (200, b"7"))
        self.assertEqual(self.log(), ["publish"])
        with self.stream(host, "/events") as response:
            self.assertEqual(json.loads(response.read()), {"owner": "Ada"})
        self.assertEqual(
            self.log(), ["publish", "check", "open", "start", "stop", "close"]
        )

    def test_order_with_slow_reader(self):
        host = self.start(
            APP
            + """
@hug.stream("/sync")
def numbers() -> Iterator[int]:
    yield from range(10000)

@hug.stream("/async")
async def async_numbers() -> AsyncIterator[int]:
    for i in range(10000):
        yield i
"""
        )
        for path in ("/sync", "/async"):
            with (
                self.subTest(path=path),
                self.stream(host, path, timeout=10) as response,
            ):
                deadline = time.monotonic() + 10
                for expected in range(10000):
                    if expected % 500 == 0:
                        time.sleep(0.01)
                    self.assertEqual(response.readline(), f"{expected}\n".encode())
                    self.assertLess(time.monotonic(), deadline)
                self.assertEqual(response.read(), b"")

    def test_disconnect_during_async_provider_exit(self):
        host = self.start(
            APP
            + """
@asynccontextmanager
async def resource(request):
    try:
        yield 42
    finally:
        log("cleanup_start")
        for _ in range(500):
            if Path("release").exists():
                await asyncio.sleep(0.1)
                log("close")
                break
            await asyncio.sleep(0.02)

@hug.stream("/cleanup", provide={"_value": resource})
async def cleanup(*, _value) -> AsyncIterator[int]:
    yield _value
"""
        )
        with self.stream(host, "/cleanup") as response:
            self.assertEqual(response.readline(), b"42\n")
            deadline = time.monotonic() + 5
            while not self.log() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(self.log(), ["cleanup_start"])
        (self.root / "release").touch()
        deadline = time.monotonic() + 5
        while self.log()[-1:] != ["close"] and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.log(), ["cleanup_start", "close"])

    def test_empty_stream_still_closes_resources(self):
        with self.stream(self.start(), "/events?mode=empty") as response:
            self.assertEqual(response.read(), b"")
        self.assert_closed()

    def test_stream_input_corrections(self):
        host = self.start()
        for route in ("/feed", "/events"):
            status, body = api_request(
                host, route + "?mode=invalid", Authorization="test a"
            )
            self.assertEqual(status, 400)
            (issue,) = json.loads(body)["errors"]
            self.assertEqual(issue["field"], "mode")
            self.assertEqual(issue["message"], "Choose a supported mode.")
            for auth, mode in [("invalid", "normal"), ("test a", "private")]:
                status, body = api_request(
                    host, route + "?mode=" + mode, Authorization=auth
                )
                self.assertEqual(status, 500)
                self.assertNotIn(b"sensitive", body)

    def test_immediate_failure_after_first_record_preserves_the_frame(self):
        host = self.start()
        # No handshake between yield and failure. The producer may already
        # have exited by the time the transport first polls the body.
        for route, media, prefix in (
            ("/events", "application/x-ndjson", b""),
            ("/feed", "text/event-stream", b"data: "),
        ):
            for attempt in range(12):
                with (
                    self.subTest(route=route, attempt=attempt),
                    self.stream(host, route + "?mode=late", media=media) as response,
                ):
                    line = response.readline()
                    self.assertTrue(line.startswith(prefix))
                    self.assertEqual(json.loads(line[len(prefix) :]), {"owner": "Ada"})
                    if prefix:
                        self.assertEqual(response.readline(), b"\n")
                    with self.assertRaises(IncompleteRead) as raised:
                        response.read()
                    self.assertEqual(raised.exception.partial, b"")

    def test_provider_cleanup_can_override_a_correction_without_disclosure(self):
        host = self.start()
        for route in ("/events", "/feed", "/live", "/messages"):
            for auth, expected in (("test a", 400), ("exit", 500)):
                with self.subTest(route=route, auth=auth):
                    before = len(self.log())
                    status, body = api_request(
                        host, route + "?mode=invalid", Authorization=auth
                    )
                    self.assertEqual(status, expected)
                    if expected == 400:
                        self.assertEqual(json.loads(body)["errors"][0]["field"], "mode")
                    else:
                        self.assertEqual(body, b"")
                    self.assertEqual(
                        self.log()[before:], ["check", "open", "start", "stop", "close"]
                    )

    def test_late_async_correction_interrupts_and_releases_provider(self):
        with self.stream(
            self.start(), "/messages?mode=late", media="text/event-stream"
        ) as response:
            self.assertEqual(response.readline(), b'data: "Ada"\n')
            self.assertEqual(response.readline(), b"\n")
            with self.assertRaises(IncompleteRead):
                response.read()
        self.assert_closed()

    def test_failures_before_first_item(self):
        host = self.start()
        for auth, mode, expected in [
            ("sensitive", "normal", 403),
            ("broken", "normal", 500),
            ("test a", "deny", 403),
            ("test a", "fail", 500),
        ]:
            with self.subTest(auth=auth, mode=mode):
                status, body = api_request(
                    host, "/events?mode=" + mode, Authorization=auth
                )
                self.assertEqual(status, expected)
                self.assertNotIn(b"sensitive", body)
        self.assertEqual(
            self.log(),
            ["check", "check"] + ["check", "open", "start", "stop", "close"] * 2,
        )

    def test_line_limit_includes_quotes_and_newline(self):
        host = self.start()
        limit = 64 * 1024
        with self.stream(host, f"/bytes?length={limit - 3}") as response:
            self.assertEqual(response.read(), b'"' + b"x" * (limit - 3) + b'"\n')
        status, body = api_request(host, f"/bytes?length={limit - 2}")
        self.assertEqual(status, 500)
        self.assertNotIn(b"x" * 100, body)

    def test_async_disconnect_while_awaiting(self):
        with self.stream(self.start(), "/live") as response:
            self.assertEqual(response.readline(), b'"Ada"\n')
            self.assertEqual(self.log(), ["check", "open", "start"])
        self.assert_closed()

    def test_sync_disconnect_with_slow_reader(self):
        with self.stream(self.start(), "/events?mode=follow") as response:
            self.assertEqual(json.loads(response.readline()), {"owner": "Ada"})
            # Let the producer fill the socket without reading the remaining 60 MB.
            # Transport buffering prevents counting the internal queue over HTTP.
            time.sleep(0.2)
            self.assertEqual(self.log(), ["check", "open", "start"])
        self.assert_closed()

    def test_late_error_interrupts_body(self):
        with self.stream(self.start(), "/live?fail=true") as response:
            self.assertEqual(response.readline(), b'"Ada"\n')
            (self.root / "release").touch()
            with self.assertRaises(IncompleteRead) as raised:
                response.read()
            self.assertEqual(raised.exception.partial, b"")
        self.assert_closed()

    def test_sse_projection_and_denial(self):
        host = self.start()
        self.assertEqual(api_request(host, "/feed?_actor=Lin")[0], 400)
        self.assertEqual(self.log(), [])
        self.assertEqual(api_request(host, "/feed")[0], 403)
        self.assertEqual(self.log(), ["check"])
        for mode, status in [("deny", 403), ("fail", 500)]:
            code, body = api_request(host, f"/feed?mode={mode}", Authorization="test a")
            self.assertEqual(code, status)
            self.assertNotIn(b"sensitive", body)
        with self.stream(host, "/feed", media="text/event-stream") as response:
            self.assertEqual(response.read(), b'data: {"owner":"Ada"}\n\n')
        self.assertEqual(
            self.log(), ["check"] + ["check", "open", "start", "stop", "close"] * 3
        )

    def test_sse_limit_includes_framing(self):
        host = self.start()
        length = 65536 - len(b'data: ""\n\n')
        with self.stream(
            host, f"/frame?length={length}", media="text/event-stream"
        ) as response:
            self.assertEqual(response.read(), b'data: "' + b"x" * length + b'"\n\n')
        status, body = api_request(host, f"/frame?length={length + 1}")
        self.assertEqual(status, 500)
        self.assertNotIn(b"x" * 100, body)

    def test_metadata_idle_comments_and_delayed_denial(self):
        host = self.start(
            APP
            + """
@hug.stream("/changes", format="sse", heartbeat=0.02,
            provide={"_actor": identity}, include=["owner"])
async def changes(deny: bool = False, *, _actor) -> AsyncIterator[hug.ServerSentEvent[Event]]:
    log("start")
    try:
        if deny:
            await asyncio.sleep(0.08)
            raise PermissionError("sensitive")
        yield hug.ServerSentEvent(Event(_actor, "secret", "private"),
                                  event="update", id="42", retry=0)
        await asyncio.sleep(10)
    finally:
        log("stop")
"""
        )
        with self.stream(host, "/changes", media="text/event-stream") as response:
            self.assertEqual(
                [response.readline() for _ in range(5)],
                [
                    b"event: update\n",
                    b"id: 42\n",
                    b"retry: 0\n",
                    b'data: {"owner":"Ada"}\n',
                    b"\n",
                ],
            )
            self.assertEqual(response.readline(), b": keep-alive\n")
            self.assertEqual(response.readline(), b"\n")
        self.assert_closed()
        status, body = api_request(host, "/changes?deny=true", Authorization="test a")
        self.assertEqual((status, body), (403, b""))

    def test_binary_no_framing_and_interrupted_failure(self):
        host = self.start(
            APP
            + r"""
@hug.stream("/media", format="binary", provide={"_actor": identify})
def media(fail: bool = False, *, _actor) -> Iterator[bytes]:
    yield b"\x00\xff"
    if fail:
        raise RuntimeError("private")
    yield b"tail\n"
"""
        )
        self.assertEqual(api_request(host, "/media")[0], 403)
        with self.stream(host, "/media", media="application/octet-stream") as response:
            self.assertEqual(response.read(), b"\x00\xfftail\n")
        with self.stream(
            host, "/media?fail=true", media="application/octet-stream"
        ) as response:
            with self.assertRaises(IncompleteRead) as raised:
                response.read()
            self.assertEqual(raised.exception.partial, b"\x00\xff")

    def test_sse_disconnect_cancels_async_generator(self):
        with self.stream(
            self.start(), "/messages", media="text/event-stream"
        ) as response:
            self.assertEqual(response.readline(), b'data: "Ada"\n')
            self.assertEqual(response.readline(), b"\n")
            self.assertEqual(self.log(), ["check", "open", "start"])
        self.assert_closed()

    def test_sse_late_error_interrupts_after_complete_event(self):
        with self.stream(
            self.start(), "/messages?fail=true", media="text/event-stream"
        ) as response:
            self.assertEqual(response.readline(), b'data: "Ada"\n')
            self.assertEqual(response.readline(), b"\n")
            (self.root / "release").touch()
            with self.assertRaises(IncompleteRead) as raised:
                response.read()
            self.assertEqual(raised.exception.partial, b"")
        self.assert_closed()
