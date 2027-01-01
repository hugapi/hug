"""Spans from the installed HTTP router, with no network exporter."""

import asyncio
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

from hug.telemetry import instrument

import hug
from test_asgi import http
from test_capacity import CAPACITY
from test_runtime import api_request, server

try:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )
except ImportError:
    TracerProvider = None


class Default(unittest.TestCase):
    def test_default_dispatch_needs_no_opentelemetry(self):
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                """
import sys
import hug
app = hug.Group()
@app.get("/ready")
def ready():
    return True
with hug.TestClient(app) as client:
    assert client.get("/ready").json() is True
assert "opentelemetry" not in sys.modules
assert "hug.telemetry" not in sys.modules
sys.modules["opentelemetry"] = None
from hug.telemetry import instrument
try:
    instrument(app)
except ImportError as exc:
    assert "opentelemetry-sdk" in str(exc)
else:
    raise AssertionError("Missing optional dependency was ignored")
""",
            ],
            check=True,
            timeout=10,
        )


@unittest.skipIf(TracerProvider is None, "Install opentelemetry-sdk for trace checks")
class HTTPTraces(unittest.TestCase):
    def setUp(self):
        self.exporter = InMemorySpanExporter()
        self.provider = TracerProvider()
        self.addCleanup(self.provider.shutdown)
        self.provider.add_span_processor(SimpleSpanProcessor(self.exporter))
        self.app = hug.Group()
        instrument(self.app, tracer_provider=self.provider)

    def spans(self):
        spans = self.exporter.get_finished_spans()
        for span in spans:
            self.assertNotIn("private", span.to_json())
            self.assertFalse(span.events)
            self.assertIsNone(span.status.description)
        return spans

    def servers(self):
        return [span for span in self.spans() if span.kind == trace.SpanKind.SERVER]

    def children(self, parent):
        return [
            span.name
            for span in self.spans()
            if span.parent == parent.get_span_context()
        ]

    def test_stream_and_detached_work(self):
        from collections.abc import Iterator

        @self.app.stream("/feed")
        def feed() -> Iterator[int]:
            yield 1

        async def task():
            pass

        @self.app.post("/run")
        def run() -> int:
            return hug.Response(1, background=task)

        with hug.TestClient(self.app) as client:
            self.assertEqual(client.get("/feed").status_code, 200)
            self.assertEqual(client.post("/run").status_code, 200)
        names = {span.name for span in self.spans()}
        self.assertTrue({"hug.stream", "hug.background"} <= names, names)

    def test_explicit_traceparent(self):
        app = hug.Group()
        instrument(app, tracer_provider=self.provider, propagate=True)

        @app.get("/ping")
        def ping() -> int:
            return 1

        with hug.TestClient(app) as client:
            parent = "00-" + "1" * 32 + "-" + "2" * 16 + "-01"
            client.get("/ping", headers={"traceparent": parent})
        self.assertEqual(self.servers()[0].parent.span_id, int("2" * 16, 16))

    def test_route_and_fixed_labels_keep_values_and_errors_private(self):
        calls = []

        @contextmanager
        def identify(request):
            if request.authorization != "Bearer private-credential":
                raise PermissionError("private-denial")
            yield "private-identity"

        @self.app.post("/items/{item}", provide={"_actor": identify})
        def update(item: str, note: str, *, _actor) -> str:
            calls.append((item, note, _actor))
            if note == "private-failure":
                raise RuntimeError(note)
            if note == "private-busy":
                raise hug.Busy()
            return "private-response"

        headers = {
            "Authorization": "Bearer private-credential",
            "Cookie": "id=private-cookie",
            "baggage": "key=private-baggage",
            "traceparent": "00-" + "1" * 32 + "-" + "2" * 16 + "-01",
        }
        path = "/items/private-item"
        with hug.TestClient(self.app) as client:
            self.assertEqual(
                client.post(path, json={"note": "private"}).status_code, 403
            )
            self.assertEqual(
                client.post(path, json={}, headers=headers).status_code, 400
            )
            for note, status in (("note", 200), ("failure", 500), ("busy", 503)):
                result = client.post(
                    path, json={"note": "private-" + note}, headers=headers
                )
                self.assertEqual(result.status_code, status)
            self.assertEqual(client.get("/private-unknown").status_code, 404)
            self.assertEqual(client.request("PRIVATE", path).status_code, 405)
        self.assertEqual(len(calls), 3)
        by_status = {}
        for root in self.servers():
            self.assertIsNone(root.parent)
            self.assertEqual(root.attributes["http.route"], "/items/{item}")
            code = root.attributes["http.response.status_code"]
            self.assertNotIn(code, by_status)
            by_status[code] = root
            method = "_OTHER" if code == 405 else "POST"
            self.assertEqual(root.name, f"{method} /items/{{item}}")
            self.assertEqual(root.attributes["http.request.method"], method)
            self.assertEqual(
                root.status.status_code == trace.StatusCode.ERROR, code >= 500
            )
        self.assertEqual(
            {code: span.attributes["hug.outcome"] for code, span in by_status.items()},
            {
                200: "success",
                400: "rejected",
                403: "denied",
                405: "rejected",
                500: "error",
                503: "unavailable",
            },
        )
        self.assertFalse(self.children(by_status[400]))
        self.assertNotIn("hug.handler", self.children(by_status[403]))
        for code in (200, 500, 503):
            self.assertEqual(
                self.children(by_status[code]),
                ["hug.provider", "hug.handler", "hug.cleanup"],
            )

    def test_real_admission_wait_and_recovery_without_extra_calls(self):
        ready = threading.Barrier(CAPACITY + 1, timeout=10)
        release = threading.Event()
        calls = []

        @self.app.get("/hold")
        def hold():
            calls.append(1)
            if not release.is_set():
                ready.wait()
                release.wait(10)
            return True

        with hug.TestClient(self.app) as client, ThreadPoolExecutor(CAPACITY) as pool:
            running = [pool.submit(client.get, "/hold") for _ in range(CAPACITY)]
            try:
                ready.wait()
                self.assertEqual(client.get("/hold").status_code, 503)
            finally:
                release.set()
            self.assertTrue(all(task.result().status_code == 200 for task in running))
            self.assertEqual(client.get("/hold").status_code, 200)
        self.assertEqual(len(calls), CAPACITY + 1)
        (refused,) = [
            s
            for s in self.servers()
            if s.attributes["http.response.status_code"] == 503
        ]
        self.assertEqual(refused.attributes["hug.outcome"], "capacity_refused")
        self.assertGreater(refused.attributes["hug.queue_wait_ns"], 0)
        self.assertFalse(self.children(refused))

    def test_broken_tracer_does_not_hide_or_repeat_work(self):
        tracer = self.provider.get_tracer("hug.http")

        class Broken:
            def get_tracer(self, *args, **kwargs):
                return self

            def start_span(self, name, **kwargs):
                if name == "hug.handler":
                    raise RuntimeError("private-export")
                return tracer.start_span(name, **kwargs)

        app = hug.Group()
        instrument(app, tracer_provider=Broken())
        calls = []

        @app.post("/run")
        def run() -> int:
            calls.append(1)
            return len(calls)

        with hug.TestClient(app) as client:
            self.assertEqual(client.post("/run", json={}).json(), 1)
        self.assertEqual(calls, [1])
        (root,) = self.servers()
        self.assertEqual(root.attributes["hug.outcome"], "success")
        self.assertFalse(self.children(root))

    def test_deadline_does_not_wait_for_cleanup_or_replay(self):
        release = threading.Event()
        calls = []

        @contextmanager
        def resource(request):
            try:
                yield True
            finally:
                release.wait(10)
                calls.append("released")

        @self.app.get("/timed", timeout_ms=250, provide={"_db": resource})
        def timed(*, _db):
            calls.append("call")
            return True

        with hug.TestClient(self.app) as client:
            try:
                self.assertEqual(client.get("/timed").status_code, 504)
                self.assertEqual(calls, ["call"])
            finally:
                release.set()
        self.assertEqual(calls, ["call", "released"])
        (root,) = self.servers()
        self.assertEqual(root.attributes["http.response.status_code"], 504)
        self.assertEqual(root.attributes["hug.outcome"], "deadline")
        self.assertEqual(
            self.children(root), ["hug.provider", "hug.handler", "hug.cleanup"]
        )
        cleanup = next(s for s in self.spans() if s.name == "hug.cleanup")
        self.assertGreater(cleanup.end_time, root.end_time)

    def test_asgi_async_provider_handler_and_failed_cleanup(self):
        from hug.asgi import Application

        @asynccontextmanager
        async def resource(request):
            await asyncio.sleep(0)
            yield True
            raise RuntimeError("private-cleanup")

        @self.app.get("/read/{item}", provide={"_db": resource})
        async def read(item: str, *, _db) -> str:
            await asyncio.sleep(0)
            return item

        async def run():
            app = Application(self.app, host="testserver")
            async with app.lifespan():
                return await http(app, path="/read/private-item")

        self.assertEqual(asyncio.run(run())[0]["status"], 500)
        (root,) = self.servers()
        self.assertEqual(root.name, "GET /read/{item}")
        self.assertGreater(root.attributes["hug.asgi.queue_wait_ns"], 0)
        self.assertEqual(root.attributes["http.response.status_code"], 500)
        self.assertEqual(
            self.children(root), ["hug.provider", "hug.handler", "hug.cleanup"]
        )
        cleanup = next(s for s in self.spans() if s.name == "hug.cleanup")
        self.assertEqual(cleanup.status.status_code, trace.StatusCode.ERROR)

    def test_asgi_capacity_refuses_before_routing(self):
        from hug.asgi import Application

        started, release = threading.Event(), threading.Event()
        calls = []

        @self.app.get("/hold/{item}")
        def hold(item: str) -> bool:
            calls.append(item)
            started.set()
            return release.wait(10)

        async def run():
            app = Application(self.app, host="testserver")
            async with app.lifespan():
                tasks = [
                    asyncio.create_task(http(app, path=f"/hold/private-{index}"))
                    for index in range(8)
                ]
                try:
                    self.assertTrue(await asyncio.to_thread(started.wait, 5))
                    rejected = await http(
                        app, path="/hold/private-unrouted", method="PRIVATE"
                    )
                    self.assertEqual(rejected[0]["status"], 503)
                finally:
                    release.set()
                    await asyncio.gather(*tasks)

        asyncio.run(run())
        self.assertEqual(len(calls), 8)
        (refused,) = [
            s
            for s in self.servers()
            if s.attributes["http.response.status_code"] == 503
        ]
        self.assertEqual(refused.name, "_OTHER")
        self.assertNotIn("http.route", refused.attributes)
        self.assertEqual(refused.attributes["hug.outcome"], "asgi_capacity_refused")

    def test_native_entry_module(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "app.py").write_text("""
from threading import Event
import hug
from hug.telemetry import instrument
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

done = Event()
class Exporter(InMemorySpanExporter):
    def export(self, spans):
        result = super().export(spans)
        if any(span.name == "GET /items/{item}" for span in spans):
            done.set()
        return result

memory = Exporter()
provider = TracerProvider()
provider.add_span_processor(SimpleSpanProcessor(memory))
instrument(tracer_provider=provider)

@hug.get("/items/{item}")
def item(item: str, note: str):
    raise RuntimeError(note)

@hug.get("/report")
def report():
    done.wait(3)
    return [span.to_json() for span in memory.get_finished_spans()]
""")
        log = root / "errors.log"
        with server(root, "app.py", dev=True, stderr_path=log) as host:
            self.assertEqual(
                api_request(host, "/items/private-item?note=private-input")[0], 500
            )
            status, data = api_request(host, "/report")
        self.assertEqual(status, 200)
        self.assertNotIn(b"private", data)
        self.assertNotIn("private-input", log.read_text())
        self.assertEqual(
            [json.loads(s)["name"] for s in json.loads(data)],
            ["hug.handler", "GET /items/{item}"],
        )
