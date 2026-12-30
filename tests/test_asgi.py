"""Installed-wheel ASGI contracts, with optional third-party clients."""

import asyncio
import threading
import unittest
from dataclasses import dataclass
from importlib.util import find_spec
from types import ModuleType

import hug
from hug.asgi import Application
from hug.websockets import Session, WebSocket

HOST = (b"host", b"testserver")


@dataclass
class Item:
    sku: int
    _secret: str


def api(events):
    app = hug.Group()

    def identify(request):
        if request.authorization != "Bearer demo":
            raise PermissionError
        return "private"

    @app.post("/items/{sku}", status=201, provide={"_actor": identify})
    async def stock(sku: int, count: int, *, _actor) -> Item:
        events.append((sku, count))
        return hug.Response(
            Item(sku, _actor), status=201, headers={"Location": f"/items/{sku}"}
        )

    @app.get("/hello")
    def hello(name: str = "World"):
        events.append(name)
        return name

    @app.cli("hidden")
    def hidden():
        raise AssertionError("CLI invoked")

    return app


async def exchange(app, scope, *messages, sent=None):
    messages = iter(messages)
    output = [] if sent is None else sent

    async def receive():
        return next(messages)

    async def send(message):
        output.append(message)

    try:
        await app(scope, receive, send)
    except RuntimeError as error:
        if (
            scope["type"] != "lifespan"
            or not output
            or not output[-1]["type"].endswith(".failed")
            or str(error) != output[-1]["message"]
        ):
            raise
    return output


def http(app, *messages, path="/hello", headers=(HOST,), **extra):
    scope = {"type": "http", "method": "GET", "path": path, "headers": headers, **extra}
    return exchange(app, scope, *messages or ({"type": "http.request"},))


class Bridge(unittest.IsolatedAsyncioTestCase):
    async def start(self, app):
        incoming, outgoing = asyncio.Queue(), asyncio.Queue()
        task = asyncio.create_task(
            app({"type": "lifespan"}, incoming.get, outgoing.put)
        )
        await incoming.put({"type": "lifespan.startup"})
        self.assertEqual(
            await asyncio.wait_for(outgoing.get(), 5),
            {"type": "lifespan.startup.complete"},
        )

        async def stop():
            await incoming.put({"type": "lifespan.shutdown"})
            await asyncio.wait_for(task, 5)
            self.assertEqual(
                outgoing.get_nowait(), {"type": "lifespan.shutdown.complete"}
            )

        self.addAsyncCleanup(stop)

    async def test_mount_home(self):
        app = Application(api([]), host="testserver", prefix="/tools")
        await self.start(app)
        for path in ("/tools", "/tools/"):
            start, body = await http(
                app,
                path=path,
                root_path="/tools",
                headers=(HOST, (b"accept", b"text/html")),
            )
            self.assertEqual(start["status"], 200)
            self.assertIn(b"SwaggerUIBundle", body["body"])
        start, _ = await http(app, path="/toolshed", root_path="/tools")
        self.assertEqual(start["status"], 400)

    async def test_concurrent_middleware(self):
        import sys

        mod = ModuleType("concurrent_middleware")
        sys.modules[mod.__name__] = mod
        self.addCleanup(sys.modules.pop, mod.__name__)
        exec(  # noqa: S102 - fixed fixture
            """import hug,threading
barrier=threading.Barrier(2)
closed=[]
@hug.request_middleware()
def start(req,resp):
    resp.set_header("X-Request",req.path)
@hug.reqresp_middleware()
def around(req):
    try:
        path=req.path
        resp,resource=yield
        assert resp.get_header("X-Request")==path
        resp.set_header("X-Template",resource.path)
    finally:
        closed.append(req.path)
@hug.get("/items/{sku}")
def lookup(sku:int):
    barrier.wait(5)
    return sku
""",
            vars(mod),
        )
        for invalid in (0, 9, True, "2", 2.0):
            with self.assertRaisesRegex(ValueError, "concurrency"):
                Application(mod, host="testserver", concurrency=invalid)
        server = Application(mod, host="testserver", concurrency=2)
        await self.start(server)
        paths = ("/items/1", "/items/2")
        replies = await asyncio.gather(*(http(server, path=p) for p in paths))
        for path, reply in zip(paths, replies, strict=True):
            self.assertEqual(reply[0]["status"], 200)
            headers = dict(reply[0]["headers"])
            self.assertEqual(headers[b"x-request"], path.encode())
            self.assertEqual(headers[b"x-template"], b"/items/{sku}")
        self.assertCountEqual(mod.closed, paths)

    async def test_versioned_missing_routes(self):
        import json
        import sys

        mod = ModuleType("mounted_missing_fixture")
        sys.modules[mod.__name__] = mod
        self.addCleanup(sys.modules.pop, mod.__name__)
        exec(  # noqa: S102 - fixed fixture
            """import hug
events=[]
shop=hug.Group(prefix="/api")
@shop.get("/item",versions=(1,2))
def item():
    events.append("live")
    raise KeyError("private")
hug.mount(shop)
@hug.get("/api/unversioned", versions=False)
def bare():
    events.append("bare")
    return "bare"
@hug.get("/api/item")
def sibling():
    events.append("unversioned")
    return "unversioned"
@hug.exception(KeyError,versions=2,status=410)
def retired():
    return "retired"
@hug.exception(KeyError,versions=1,status=409)
def absent(*,exception):
    return type(exception).__name__
@hug.not_found(versions=range(1,4))
def missing(api_version):
    events.append(api_version)
    return {"missing":api_version}
@hug.sink("/api/item")
def sink():
    events.append("sink")
    return "not a version"
""",
            vars(mod),
        )
        server = Application(mod, host="testserver", default_version=1)
        await self.start(server)
        for path, query, version, status, body in [
            ("/api/unversioned", b"", None, 200, "bare"),
            ("/api/unversioned", b"api_version=3", None, 404, {"missing": 3}),
            ("/api/unversioned", b"", b"2", 404, {"missing": 2}),
            ("/api/v3/item", b"", None, 404, {"missing": 3}),
            ("/api/v2/none", b"", None, 404, {"missing": 2}),
            ("/api/item", b"", b"3", 404, {"missing": 3}),
            ("/api/item", b"api_version=3", None, 404, {"missing": 3}),
            ("/api/v2/none", b"", b"1", 400, None),
            ("/api/none", b"api_version=beta", None, 400, None),
            ("/api/v2/item", b"", None, 410, "retired"),
            ("/api/item", b"", None, 409, "KeyError"),
        ]:
            headers = (
                (HOST,) if version is None else (HOST, (b"x-api-version", version))
            )
            with self.subTest(path=path, query=query, version=version):
                reply = await http(
                    server, path=path, query_string=query, headers=headers
                )
                self.assertEqual(reply[0]["status"], status)
                if body is not None:
                    self.assertEqual(json.loads(reply[1]["body"]), body)
        self.assertEqual(mod.events, ["bare", 3, 2, 3, 2, 3, 3, "live", "live"])

    async def test_legacy_auth_field_rejections(self):
        app = hug.Group()
        seen = []

        def identify(key):
            seen.append(key)
            return "buyer" if key == "ok" else None

        @app.get("/quote", requires=hug.auth.bearer(identify))
        def quote(n: int, user: hug.directives.user) -> int:
            seen.append(n)
            return n

        server = Application(app, host="testserver", legacy_http=True)
        await self.start(server)
        self.assertFalse(seen)
        for key, query, status in [
            (None, b"", 401),
            ("bad", b"n=x", 401),
            ("ok", b"n=x", 400),
            ("ok", b"n=3", 200),
        ]:
            headers = (
                (HOST,)
                if key is None
                else (HOST, (b"authorization", b"Bearer " + key.encode()))
            )
            result = await http(
                server, path="/quote", query_string=query, headers=headers
            )
            self.assertEqual(result[0]["status"], status)
            self.assertEqual(
                b"www-authenticate" in dict(result[0]["headers"]), status == 401
            )
        self.assertEqual(seen, ["bad", "ok", "ok", 3])

    async def test_reserved_route_challenges(self):
        app = hug.Group(docs=False)
        events = []

        def verify(token):
            events.append("verify")
            return True

        @app.post("/signup", versions=2, requires=hug.auth.bearer(verify))
        def signup(password: str):
            events.append("signup")

        server = Application(app, host="testserver", legacy_http=True)
        with self.assertWarnsRegex(RuntimeWarning, "/v2/signup unavailable"):
            await self.start(server)
        for auth, status in [
            (None, 401),
            (b"Basic invalid", 401),
            (b"Bearer fixture", 501),
        ]:
            headers = (
                HOST,
                (b"x-api-version", b"2"),
                (b"user-agent", b"demo\tclient"),
                (b"content-type", b"application/json"),
            )
            if auth:
                headers += ((b"authorization", auth),)
            result = await http(
                server,
                {"type": "http.request", "body": b'{"password":"private"}'},
                path="/signup",
                method="POST",
                headers=headers,
            )
            self.assertEqual(result[0]["status"], status)
            fields = dict(result[0]["headers"])
            self.assertEqual(fields[b"cache-control"], b"no-store")
            self.assertEqual(b"www-authenticate" in fields, status == 401)
            self.assertNotIn(b"private", result[-1]["body"])
        self.assertFalse(events)

    async def test_cors_preflight(self):
        import sys

        mod = ModuleType("cors_asgi")
        sys.modules[mod.__name__] = mod
        self.addCleanup(sys.modules.pop, mod.__name__)
        exec(  # noqa: S102 - isolated registration fixture
            """import hug
events=[]
api=hug.API(__name__)
api.http.add_middleware(hug.middleware.CORSMiddleware(api,allow_origins="https://app.example"))
@hug.request_middleware()
def observe(request,response):
    events.append(request.method)
@hug.post("/reserved",versions=2)
def signup(password:str):
    events.append("signup")
@hug.options("/reserved",versions=2)
def options()->str:
    events.append("custom")
    return "custom"
@hug.post("/items/{sku}",versions=2)
def update(sku:int)->int:
    events.append(sku)
    return sku
""",
            vars(mod),
        )
        server = Application(mod, host="testserver", legacy_http=True)
        with self.assertWarns(RuntimeWarning):
            await self.start(server)
        origin = (b"origin", b"https://app.example")
        options = {"path": "/v2/items/1", "method": "POST", "headers": (HOST, origin)}
        stalled = {"type": "http.request", "more_body": True}
        for result, expected in (
            (await http(server, *([stalled] * 1024), **options), 408),
            (await http(Application(mod, host="testserver"), **options), 503),
            (
                await http(
                    server, {"type": "http.request", "body": bytes(65537)}, **options
                ),
                413,
            ),
        ):
            self.assertEqual(result[0]["status"], expected)
            self.assertEqual(
                dict(result[0]["headers"])[b"access-control-allow-origin"], origin[1]
            )
        self.assertEqual(mod.events, [])
        preflight = (b"access-control-request-method", b"POST")
        for host, site, status in [
            (HOST, origin, 200),
            ((b"host", b"wrong"), origin, 403),
            (HOST, (b"origin", b"https://wrong"), 403),
        ]:
            result = await http(
                server,
                method="OPTIONS",
                path="/v2/reserved",
                headers=(host, site, preflight),
            )
            self.assertEqual(result[0]["status"], status)
            fields = dict(result[0]["headers"])
            self.assertNotIn(b"access-control-allow-credentials", fields)
            if status == 200:
                self.assertEqual(fields[b"access-control-allow-origin"], origin[1])
                self.assertEqual(
                    fields[b"access-control-allow-methods"], b"OPTIONS, POST"
                )
        self.assertEqual(mod.events, [])
        result = await http(
            server,
            method="OPTIONS",
            path="/v2/items/9",
            headers=(HOST, origin, preflight),
        )
        self.assertEqual(result[0]["status"], 200)
        self.assertEqual(mod.events, ["OPTIONS"])
        mod.events.clear()
        result = await http(
            server,
            method="OPTIONS",
            path="/v2/reserved",
            headers=(HOST, preflight),
        )
        self.assertEqual(result[0]["status"], 200)
        self.assertEqual(mod.events, ["OPTIONS", "custom"])
        self.assertNotIn(b"access-control-allow-origin", dict(result[0]["headers"]))

    async def test_patch_omission_keeps_provider_and_validation(self):
        events = []
        routes = hug.Group()

        def actor(request):
            events.append("check")
            if request.authorization != "Bearer fixture":
                raise PermissionError
            return 7

        @routes.patch("/items/{sku}", versions=2, provide={"_actor": actor})
        async def update(sku: int, count: int = hug.UNSET, *, _actor) -> str:
            events.append((_actor, sku, count))
            return "keep" if count is hug.UNSET else str(count)

        server = Application(routes, host="testserver")
        await self.start(server)
        for auth, body, status in [
            (False, b"{}", 403),
            (True, b'{"count":null}', 400),
            (True, b"{}", 200),
            (True, b'{"count":0}', 200),
        ]:
            headers = (HOST, (b"content-type", b"application/json"))
            if auth:
                headers += ((b"authorization", b"Bearer fixture"),)
            response = await http(
                server,
                {"type": "http.request", "body": body},
                method="PATCH",
                path="/v2/items/9",
                headers=headers,
            )
            self.assertEqual(response[0]["status"], status, response)
        self.assertEqual(
            events, ["check", "check", (7, 9, hug.UNSET), "check", (7, 9, 0)]
        )

    async def test_http_args_use_route_signature(self):
        routes = hug.Group()
        calls = []

        @routes.get("/text", args={"value": str})
        @routes.get("/number", args={"value": int})
        async def read(value) -> str:
            calls.append(value)
            return type(value).__name__

        app = Application(routes, host="testserver")
        await self.start(app)
        self.assertEqual(calls, [])
        for path, expected in (("/number", b'"int"'), ("/text", b'"str"')):
            result = await http(app, path=path, query_string=b"value=3")
            self.assertEqual(result[0]["status"], 200)
            self.assertEqual(result[-1]["body"], expected)
        invalid = await http(app, path="/number", query_string=b"value=private-input")
        self.assertEqual(invalid[0]["status"], 400)
        self.assertNotIn(b"private-input", invalid[-1]["body"])
        self.assertEqual(calls, [3, "3"])

        tests = hug.Group()

        @tests.get("/test-only", args={"n": hug.types.number}, raise_on_invalid=True)
        def test_only(n):
            raise AssertionError

        messages = await exchange(
            Application(tests, host="testserver", legacy_http=True),
            {"type": "lifespan"},
            {"type": "lifespan.startup"},
        )
        self.assertEqual(messages[0]["type"], "lifespan.startup.failed")
        self.assertIn("/test-only: raise_on_invalid", messages[0]["message"])

    async def test_module_context_denies_before_plain_http(self):
        import sys
        from unittest.mock import patch

        mod = ModuleType("context_denial")
        with patch.dict(sys.modules, {mod.__name__: mod}):
            exec(  # noqa: S102 - test module
                """import hug
events=[]
@hug.context_factory()
def context():
    events.append("check")
    raise PermissionError
@hug.get("/sealed")
def sealed():
    events.append("run")
    return "private"
""",
                vars(mod),
            )
            for legacy in (False, True):
                with hug.TestClient(mod, legacy_http=legacy) as c:
                    self.assertEqual(c.get("/sealed").status_code, 403)
            app = Application(mod, host="testserver")
            await self.start(app)
            self.assertEqual((await http(app, path="/sealed"))[0]["status"], 403)
            self.assertEqual(mod.events, ["check"] * 3)

    async def test_legacy_public_cors(self):
        routes = hug.Group()
        calls = []

        @routes.get("/shared")
        def shared(cors: hug.directives.cors = "*"):
            calls.append(cors)
            return "ok"

        @routes.get("/private")
        def private():
            calls.append("private")
            return "private"

        with self.assertRaisesRegex(ValueError, "allowlist"), hug.TestClient(routes):
            self.fail()
        app = Application(routes, host="testserver", legacy_http=True)
        await self.start(app)
        origin = (HOST, (b"origin", b"https://example.org"))
        success = await http(app, path="/shared", headers=origin)
        self.assertEqual(success[0]["status"], 200)
        self.assertEqual(
            dict(success[0]["headers"])[b"access-control-allow-origin"], b"*"
        )
        for key in (b"authorization", b"cookie", b"x-api-key"):
            result = await http(
                app, path="/shared", headers=(*origin, (key, b"example"))
            )
            self.assertEqual(result[0]["status"], 403)
        for path in ("/private", "/unknown"):
            result = await http(app, path=path, headers=origin)
            self.assertEqual(result[0]["status"], 403)
        self.assertEqual(calls, ["*"])
        protected = hug.Group()

        @protected.get("/bad", requires=lambda: True)
        def bad(cors: hug.directives.cors = "*"):
            return cors

        with (
            self.assertRaisesRegex(ValueError, "allowlist"),
            hug.TestClient(protected, legacy_http=True),
        ):
            self.fail()

    async def test_encoded_literal_cannot_be_handled_as_a_capture(self):
        routes = hug.Group()
        seen = []

        @routes.get("/{name}")
        def show(name: str) -> str:
            seen.append(name)
            return name

        @routes.get("/fixed")
        def fixed() -> str:
            return "specific"

        app = Application(routes, host="testserver")
        await self.start(app)
        with hug.TestClient(routes) as client:
            for path, raw in [
                ("/fixed", "/f%69xed"),
                ("/openapi.json", "/openapi%2Ejson"),
            ]:
                self.assertEqual(client.get(raw).status_code, 400)
                result = await http(app, path=path, raw_path=raw.encode())
                self.assertEqual(result[0]["status"], 400)
            self.assertEqual(seen, [])
            self.assertEqual(client.get("/caf%C3%A9").json(), "café")

    async def test_limits_and_disconnect_precede_dispatch(self):
        events = []
        app = Application(api(events), host="testserver")
        self.assertEqual((await http(app))[0]["status"], 503)
        await self.start(app)
        for fields, expected in [
            ({"headers": []}, 403),
            ({"headers": [HOST, HOST]}, 403),
            ({"headers": [HOST, (b"origin", b"http://elsewhere")]}, 403),
            ({"headers": [HOST, (b"x-data", b"x" * 16384)]}, 400),
            ({"scheme": "https"}, 403),
            ({"path": "//hello"}, 400),
            ({"raw_path": b"/other"}, 400),
            ({"root_path": "/prefix"}, 400),
            ({"query_string": b"a" * 8192}, 414),
            ({"path": "/hidden"}, 404),
            ({"method": "HEAD"}, 405),
        ]:
            with self.subTest(expected=expected):
                self.assertEqual((await http(app, **fields))[0]["status"], expected)
        chunk = {"type": "http.request", "body": b"x" * 32769, "more_body": True}
        self.assertEqual((await http(app, chunk, chunk))[0]["status"], 413)
        self.assertEqual(await http(app, chunk, {"type": "http.disconnect"}), [])
        self.assertEqual(events, [])

    async def test_body_limit_counts_bytes_independently_of_asgi_chunking(self):
        group = hug.Group()

        @group.post("/payload", max_body_size=131072)
        def payload(body: bytes) -> int:
            return len(body)

        app = Application(group, host="testserver")
        await self.start(app)
        part = {"type": "http.request", "more_body": True, "body": b"x" * 64}
        options = {"path": "/payload", "method": "POST"}
        parts = [part] * 2048
        result = await http(app, *parts, {"type": "http.request"}, **options)
        self.assertEqual((result[0]["status"], result[1]["body"]), (200, b"131072"))
        too_large = await http(
            app, *parts, {"type": "http.request", "body": b"x"}, **options
        )
        self.assertEqual(too_large[0]["status"], 413)
        empty = {"type": "http.request", "more_body": True}
        stalled = await http(app, *([empty] * 1024), **options)
        self.assertEqual(stalled[0]["status"], 408)

    async def test_configured_body_timeout(self):
        group = hug.Group()

        @group.post("/payload")
        def payload(body: bytes) -> int:
            raise AssertionError

        for invalid in (0, -1, float("nan"), float("inf"), True):
            with self.assertRaises(ValueError):
                Application(group, host="testserver", body_timeout=invalid)
        app = Application(group, host="testserver", body_timeout=0.01)
        await self.start(app)
        scope = {
            "type": "http",
            "path": "/payload",
            "method": "POST",
            "headers": [HOST],
        }
        incoming, outgoing = asyncio.Queue(), asyncio.Queue()
        await asyncio.wait_for(app(scope, incoming.get, outgoing.put), 2)
        self.assertEqual(outgoing.get_nowait()["status"], 408)

    async def test_sse_heartbeat_binary_chunks_and_download_ranges(self):
        import tempfile
        from collections.abc import AsyncIterator
        from pathlib import Path

        routes = hug.Group()
        release = threading.Event()
        file = Path(self.enterContext(tempfile.TemporaryDirectory())) / "report"
        file.write_bytes(b"abcde")

        @routes.stream("/feed", format="sse", heartbeat=0.02)
        async def feed() -> AsyncIterator[hug.ServerSentEvent[int]]:
            yield hug.ServerSentEvent(1, event="progress", id="7", retry=123)
            while not release.is_set():
                await asyncio.sleep(0.01)

        @routes.stream("/media", format="binary")
        async def media() -> AsyncIterator[bytes]:
            yield b"\xff"
            yield b"\x00"

        @routes.get("/file")
        def download() -> hug.FileResponse:
            return hug.FileResponse(file)

        server = Application(routes, host="testserver")
        await self.start(server)

        async def chunks(path):
            incoming = asyncio.Queue()
            await incoming.put({"type": "http.request"})
            messages = []

            async def send(message):
                messages.append(message)
                if message.get("body") == b": keep-alive\n\n":
                    release.set()

            scope = {"type": "http", "method": "GET", "path": path, "headers": [HOST]}
            await asyncio.wait_for(server(scope, incoming.get, send), 5)
            self.assertEqual(messages[0]["status"], 200)
            self.assertEqual(messages[-1], {"type": "http.response.body", "body": b""})
            return [message["body"] for message in messages[1:-1]]

        try:
            events = await chunks("/feed")
        finally:
            release.set()
        self.assertEqual(events[0], b"event: progress\nid: 7\nretry: 123\ndata: 1\n\n")
        self.assertIn(b": keep-alive\n\n", events)
        self.assertEqual(await chunks("/media"), [b"\xff", b"\x00"])
        for value, code, content, spec in (
            (b"bytes=-2", 206, b"de", b"bytes 3-4/5"),
            (b"bytes=7-", 416, b"", b"bytes */5"),
        ):
            response = await http(
                server, path="/file", headers=[HOST, (b"range", value)]
            )
            self.assertEqual(response[0]["status"], code)
            self.assertEqual(dict(response[0]["headers"])[b"content-range"], spec)
            self.assertEqual(response[1]["body"], content)

    async def test_timed_sibling_preserves_disconnected_stream_capacity(self):
        from collections.abc import Iterator

        routes = hug.Group()
        release = threading.Event()
        running = threading.Semaphore(0)
        exits = []

        @routes.get("/number", timeout_ms=2000)
        def number() -> int:
            return 7

        @routes.stream("/values")
        def values() -> Iterator[int]:
            try:
                yield 1
                running.release()
                release.wait(10)
                yield 2
            finally:
                exits.append(1)

        server = Application(routes, host="testserver")
        await self.start(server)

        async def disconnect():
            queue = asyncio.Queue()
            await queue.put({"type": "http.request"})

            async def send(message):
                if message["type"] == "http.response.body":
                    await queue.put({"type": "http.disconnect"})

            await server(
                {"type": "http", "method": "GET", "path": "/values", "headers": [HOST]},
                queue.get,
                send,
            )

        tasks = [asyncio.create_task(disconnect()) for _ in range(2)]
        try:
            for _ in tasks:
                self.assertTrue(await asyncio.to_thread(running.acquire, True, 4))
            # A stopped send is polled every 200 ms. Even after that poll,
            # each synchronous producer still holds a slot until it unwinds.
            done, _ = await asyncio.wait(tasks, timeout=0.5)
            self.assertFalse(done)
            self.assertEqual((await http(server, path="/values"))[0]["status"], 503)
            self.assertEqual((await http(server, path="/number"))[0]["status"], 200)
        finally:
            release.set()
            await asyncio.wait_for(asyncio.gather(*tasks), 5)
        self.assertEqual(exits, [1, 1])

    async def test_callback_deadline_and_lifespan_drain(self):
        routes = hug.Group()
        release = threading.Event()
        checking = threading.Event()
        events = []

        @routes.lifespan
        def resource():
            events.append("open")
            yield
            events.append("close")

        def check():
            checking.set()
            release.wait(10)
            events.append("checked")

        @routes.get("/slow", requires=check, timeout_ms=500)
        def slow(n: int) -> int:
            events.append("called")
            return n

        server = Application(routes, host="testserver")
        messages, replies = asyncio.Queue(), asyncio.Queue()
        lifespan = asyncio.create_task(
            server({"type": "lifespan"}, messages.get, replies.put)
        )
        await messages.put({"type": "lifespan.startup"})
        self.assertEqual(
            (await asyncio.wait_for(replies.get(), 5))["type"],
            "lifespan.startup.complete",
        )
        try:
            result = await asyncio.wait_for(
                http(server, path="/slow", query_string=b"n=1"), 4
            )
            self.assertTrue(checking.is_set())
            self.assertEqual(result[0]["status"], 504)
            self.assertEqual(events, ["open"])
        finally:
            await messages.put({"type": "lifespan.shutdown"})
            try:
                done, _ = await asyncio.wait([lifespan], timeout=0.05)
                self.assertFalse(done)
            finally:
                release.set()
                await asyncio.wait_for(lifespan, 5)
        self.assertEqual((await replies.get())["type"], "lifespan.shutdown.complete")
        self.assertEqual(events, ["open", "checked", "close"])

    @unittest.skipUnless(find_spec("anyio"), "requires AnyIO")
    async def test_cancel_scope_during_close(self):
        import time
        from unittest.mock import patch

        import anyio

        loop = asyncio.get_running_loop()
        events = []
        routes = hug.Group()

        @routes.get("/")
        def hello():
            return True

        @routes.lifespan
        def lifetime():
            yield
            loop.call_soon_threadsafe(scope.cancel)
            time.sleep(0.1)
            events.append("closed")

        app = Application(routes, host="testserver")
        # Count waits rather than timing CPU use on a loaded machine.
        with (
            patch.object(asyncio, "wait", wraps=asyncio.wait) as wait,
            anyio.CancelScope() as scope,
        ):
            await exchange(
                app,
                {"type": "lifespan"},
                {"type": "lifespan.startup"},
                {"type": "lifespan.shutdown"},
            )
        self.assertTrue(scope.cancelled_caught)
        self.assertEqual(events, ["closed"])
        self.assertLess(wait.await_count, 10)

    async def test_concurrent_drain(self):
        for cancel in (False, "shutdown", "receive"):
            with self.subTest(cancel_shutdown=cancel):
                await self._concurrent_drain(cancel)

        # Runner cancels all live tasks together. A new cleanup task
        # created during shutdown would also be cancelled.
        events = []
        routes = hug.Group()
        entered = threading.Event()
        release = threading.Event()

        @routes.lifespan
        def lifetime():
            yield
            events.append("closed")

        @routes.get("/hello")
        def hold():
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test did not release handler")
            events.append("finished")
            return True

        async def shutdown():
            app = Application(routes, host="testserver", concurrency=2)
            incoming, outgoing = asyncio.Queue(), asyncio.Queue()
            task = asyncio.create_task(
                app({"type": "lifespan"}, incoming.get, outgoing.put)
            )
            await incoming.put({"type": "lifespan.startup"})
            self.assertEqual(
                (await asyncio.wait_for(outgoing.get(), 5))["type"],
                "lifespan.startup.complete",
            )
            request = asyncio.create_task(http(app))
            self.assertTrue(await asyncio.to_thread(entered.wait, 5))
            await incoming.put({"type": "lifespan.shutdown"})
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            self.assertFalse(request.done())
            asyncio.get_running_loop().call_later(0.05, release.set)

        await asyncio.to_thread(asyncio.run, shutdown())
        self.assertEqual(events, ["finished", "closed"])

    async def _concurrent_drain(self, cancel):
        events = []
        routes = hug.Group()
        release = threading.Event()
        both = threading.Barrier(3)

        @routes.lifespan
        def lifetime():
            events.append(("open", threading.get_ident()))
            yield
            events.append(("closed", threading.get_ident()))

        @routes.get("/wait")
        def hold():
            both.wait(5)
            if not release.wait(5):
                raise RuntimeError("test did not release handler")
            events.append("finished")
            return True

        app = Application(routes, host="testserver", concurrency=2)
        incoming, outgoing = asyncio.Queue(), asyncio.Queue()
        lifespan = asyncio.create_task(
            app({"type": "lifespan"}, incoming.get, outgoing.put)
        )
        await incoming.put({"type": "lifespan.startup"})
        self.assertEqual(
            (await asyncio.wait_for(outgoing.get(), 5))["type"],
            "lifespan.startup.complete",
        )
        running = [asyncio.create_task(http(app, path="/wait")) for _ in range(2)]
        try:
            await asyncio.to_thread(both.wait, 5)
            running[0].cancel()
            with self.assertRaises(asyncio.CancelledError):
                await running[0]
            if cancel == "receive":
                lifespan.cancel("shutdown timeout")
            else:
                await incoming.put({"type": "lifespan.shutdown"})
            done, _ = await asyncio.wait([lifespan], timeout=0.05)
            self.assertFalse(done)
            self.assertEqual(len(events), 1)
            if cancel:
                lifespan.cancel("second" if cancel == "receive" else "shutdown timeout")
                await asyncio.wait([lifespan], timeout=0.05)
        finally:
            release.set()
        self.assertEqual((await running[1])[0]["status"], 200)
        if cancel:
            with self.assertRaisesRegex(asyncio.CancelledError, "shutdown timeout"):
                await asyncio.wait_for(lifespan, 5)
            self.assertTrue(outgoing.empty())
        else:
            await asyncio.wait_for(lifespan, 5)
            self.assertEqual(
                (await outgoing.get())["type"], "lifespan.shutdown.complete"
            )
        self.assertEqual(
            events,
            [("open", events[0][1]), "finished", "finished", ("closed", events[0][1])],
        )

    async def test_cancel_queued_request_and_drain_running_call(self):
        events = []
        group = api(events)
        started, release = threading.Event(), threading.Event()

        @group.get("/slow")
        def slow():
            started.set()
            release.wait(5)
            events.append("finished")
            return "ok"

        app = Application(group, host="testserver")
        await self.start(app)
        running = asyncio.create_task(http(app, path="/slow"))
        try:
            self.assertTrue(await asyncio.to_thread(started.wait, 3))
            queued = [asyncio.create_task(http(app)) for _ in range(7)]
            await asyncio.sleep(0)
            self.assertEqual((await http(app))[0]["status"], 503)
            for task in [running, *queued]:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
        finally:
            release.set()
        self.assertEqual((await http(app))[0]["status"], 200)
        self.assertEqual(events, ["finished", "World"])

    async def test_chunked_body_and_repeated_authorization(self):
        events = []
        app = Application(api(events), host="testserver")
        await self.start(app)
        auth = (b"authorization", b"Bearer demo")
        fields = [HOST, (b"content-type", b"application/json"), auth]
        for headers, expected in [(fields + [auth], 400), (fields, 201)]:
            result = await http(
                app,
                {"type": "http.request", "body": b'{"count":', "more_body": True},
                {"type": "http.request", "body": b"42}"},
                method="POST",
                path="/items/7",
                headers=headers,
            )
            self.assertEqual(result[0]["status"], expected)
        self.assertEqual(events, [(7, 42)])

    async def test_post_response_failure_is_observable_without_replay(self):
        sent = []

        async def after(scope, status):
            self.assertEqual(scope["path"], "/hello")
            self.assertEqual(status, 200)
            self.assertEqual(sent[-1]["type"], "http.response.body")
            raise RuntimeError("outbox offline")

        events = []
        app = Application(api(events), host="testserver", after_response=after)
        await self.start(app)
        scope = {"type": "http", "method": "GET", "path": "/hello", "headers": [HOST]}
        with self.assertRaisesRegex(RuntimeError, "outbox offline"):
            await exchange(app, scope, {"type": "http.request"}, sent=sent)
        self.assertEqual(len(sent), 2)
        self.assertEqual(events, ["World"])
        self.assertEqual((await http(app, path="/other"))[0]["status"], 404)

    async def test_lifespan_failure_and_unsupported_registrations(self):
        group = hug.Group()

        @group.stream("/events")
        def events():
            yield "no"

        reserved = hug.Group()

        @reserved.get("/host", inputs={"host": ("header", "Host")})
        def host(host: str):
            return host

        async def fail():
            raise ValueError("private")
            yield

        async def cleanup():
            yield
            raise ValueError("private")

        for target, phase in [
            (group, "startup"),
            (reserved, "startup"),
            (api([]), "startup"),
            (api([]), "shutdown"),
        ]:
            target.__hug_lifespans__ = (
                [fail if phase == "startup" else cleanup]
                if target not in (group, reserved)
                else []
            )
            output = await exchange(
                Application(target, host="testserver"),
                {"type": "lifespan"},
                {"type": "lifespan.startup"},
                {"type": "lifespan.shutdown"},
            )
            self.assertEqual(output[-1]["type"], f"lifespan.{phase}.failed")
            self.assertNotIn("private", str(output))

    async def test_session_path_and_connection_checks_before_acceptance(self):
        checked = []

        async def check(scope):
            params = scope["path_params"]
            checked.append(params)
            if params["room"] == 1:
                raise PermissionError("private")
            return False

        async def session(socket, room: int, active: bool):
            self.fail("Ran a denied session")

        routes = {
            "/listen/{room}/{active}": Session(session, check=check),
            "/post/{room}/{active}": Session(session, check=check),
        }
        with self.assertRaisesRegex(ValueError, "conflicts"):
            Application(
                api([]),
                host="testserver",
                websockets={**routes, "/listen/1/true": check},
            )
        app = Application(
            api([]), host="testserver", prefix="/tools", websockets=routes
        )
        await self.start(app)
        for path in (
            "/listen/1/true",
            "/post/2/false",
            "/post/2/bad",
            "/listen/1_2/true",
            "/listen/9223372036854775808/true",
        ):
            output = await exchange(
                app,
                {
                    "type": "websocket",
                    "path": "/tools" + path,
                    "root_path": "/tools",
                    "headers": [HOST],
                },
                {"type": "websocket.connect"},
            )
            self.assertEqual(output, [{"type": "websocket.close", "code": 1008}])
        self.assertEqual(
            checked, [{"room": 1, "active": True}, {"room": 2, "active": False}]
        )

    async def test_session_cancels_push_on_disconnect_and_bad_messages(self):
        cleaned = []

        async def push(socket: WebSocket):
            try:
                await socket.send(b"ready")
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0)
                cleaned.append(socket)

        app = Application(
            api([]), host="testserver", websockets={"/push": Session(push)}
        )
        await self.start(app)
        for event, code in [
            ({"type": "websocket.disconnect"}, None),
            ({"type": "websocket.receive", "text": "é" * 2049}, 1009),
            ({"type": "websocket.receive", "bytes": b"x" * 4097}, 1009),
            ({"type": "websocket.receive", "bytes": b"", "text": ""}, 1003),
        ]:
            incoming, outgoing = asyncio.Queue(), asyncio.Queue()
            await incoming.put({"type": "websocket.connect"})
            async with asyncio.timeout(3):
                task = asyncio.create_task(
                    app(
                        {"type": "websocket", "path": "/push", "headers": [HOST]},
                        incoming.get,
                        outgoing.put,
                    )
                )
                self.assertEqual(await outgoing.get(), {"type": "websocket.accept"})
                self.assertEqual(
                    await outgoing.get(), {"type": "websocket.send", "bytes": b"ready"}
                )
                await incoming.put(event)
                await task
            if code:
                self.assertEqual(
                    outgoing.get_nowait(), {"type": "websocket.close", "code": code}
                )
            self.assertTrue(outgoing.empty())
            with self.assertRaises(ConnectionError):
                await cleaned.pop().send("late")

    async def test_session_shutdown_finishes_before_the_application_closes(self):
        routes = api([])
        events = []

        @routes.lifespan
        async def application():
            yield
            events.append("released")

        async def wait(socket):
            try:
                await socket.send("started")
                await socket.receive()
            finally:
                await asyncio.sleep(0.01)
                events.append("cleaned")

        app = Application(
            routes, host="testserver", websockets={"/wait": Session(wait)}
        )
        incoming, outgoing = asyncio.Queue(), asyncio.Queue()
        start, status = asyncio.Queue(), asyncio.Queue()
        async with asyncio.timeout(3):
            lifecycle = asyncio.create_task(
                app({"type": "lifespan"}, start.get, status.put)
            )
            await start.put({"type": "lifespan.startup"})
            self.assertEqual((await status.get())["type"], "lifespan.startup.complete")
            await incoming.put({"type": "websocket.connect"})
            session = asyncio.create_task(
                app(
                    {"type": "websocket", "path": "/wait", "headers": [HOST]},
                    incoming.get,
                    outgoing.put,
                )
            )
            self.assertEqual((await outgoing.get())["type"], "websocket.accept")
            self.assertEqual((await outgoing.get())["text"], "started")
            await start.put({"type": "lifespan.shutdown"})
            await lifecycle
            with self.assertRaises(asyncio.CancelledError):
                await session
        self.assertEqual(events, ["cleaned", "released"])

    async def test_session_refuses_invalid_replies_and_bounds_server_push(self):
        async def push(socket, count: int):
            async def ticks():
                for _ in range(count):
                    await socket.send("tick")

            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(ticks())
            await socket.send("é" * 2049)

        app = Application(
            api([]), host="testserver", websockets={"/push/{count}": Session(push)}
        )
        await self.start(app)
        incoming, outgoing = asyncio.Queue(), []

        async def send(event):
            outgoing.append(event)

        async def run(count):
            await incoming.put({"type": "websocket.connect"})
            await app(
                {"type": "websocket", "path": f"/push/{count}", "headers": [HOST]},
                incoming.get,
                send,
            )

        with self.assertRaisesRegex(ValueError, "4096"):
            await run(0)
        self.assertEqual(outgoing[-1], {"type": "websocket.close", "code": 1011})
        outgoing.clear()
        await run(65)
        self.assertEqual(
            outgoing[1:-1], [{"type": "websocket.send", "text": "tick"}] * 64
        )
        self.assertEqual(outgoing[-1], {"type": "websocket.close", "code": 1000})

    async def test_websocket_limits_and_denial(self):
        events = []

        async def connect(scope):
            async def handle(text):
                events.append(text)
                return text

            return handle

        app = Application(api([]), host="testserver", websockets={"/echo": connect})
        await self.start(app)
        for path, data, code in [
            ("/hello", {"text": "skip"}, 1008),
            ("/echo", {"bytes": b"bytes"}, 1003),
            ("/echo", {"text": "é" * 2049}, 1009),
        ]:
            output = await exchange(
                app,
                {"type": "websocket", "path": path, "headers": [HOST]},
                {"type": "websocket.connect"},
                {"type": "websocket.receive", **data},
            )
            self.assertEqual(output[-1], {"type": "websocket.close", "code": code})
        self.assertEqual(events, [])
        output = await exchange(
            app,
            {"type": "websocket", "path": "/echo", "headers": [HOST]},
            {"type": "websocket.connect"},
            *[{"type": "websocket.receive", "text": "ping"}] * 65,
        )
        self.assertEqual(events, ["ping"] * 64)
        self.assertEqual(output[-1], {"type": "websocket.close", "code": 1000})

    @unittest.skipUnless(
        find_spec("httpx") and find_spec("asgi_lifespan"),
        "requires HTTPX and asgi-lifespan",
    )
    async def test_httpx_lifespan_middleware_and_projection(self):
        import httpx
        from asgi_lifespan import LifespanManager

        events = []
        target = ModuleType("stock")
        target.__file__ = "stock.py"
        target.routes = api(events)
        target.events = events
        exec(  # noqa: S102 - fixed application
            """import hug
hug.mount(routes)
@hug.lifespan
async def live():
    events.append("open")
    yield
    events.append("close")
""",
            vars(target),
        )

        async def after(scope, status):
            events.append((scope["path"], status))

        app = Application(target, host="testserver", after_response=after)

        async def middleware(scope, receive, send):
            async def marked(message):
                if message["type"] == "http.response.start":
                    message["headers"] = [*message["headers"], (b"x-mark", b"ok")]
                await send(message)

            await app(scope, receive, marked)

        async with (
            LifespanManager(middleware),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=middleware),
                base_url="http://testserver",
            ) as client,
        ):
            path = "/items/5"
            denied = await client.post(path, json={"count": 3})
            self.assertEqual(denied.status_code, 403)
            client.headers.update(
                {"authorization": "Bearer demo", "origin": "http://testserver"}
            )
            invalid = await client.post(path, json={"count": "bad"})
            self.assertEqual(invalid.status_code, 400)
            saved = await client.post(path, json={"count": 3})
            self.assertEqual(saved.status_code, 201)
            self.assertEqual(saved.headers["location"], path)
            self.assertEqual(saved.headers["x-mark"], "ok")
            self.assertEqual(saved.json(), {"sku": 5})
            self.assertEqual(
                (await client.get("/hello", params={"name": "Zoë"})).json(), "Zoë"
            )
        self.assertEqual(
            events, ["open", (5, 3), (path, 201), "Zoë", ("/hello", 200), "close"]
        )


@unittest.skipUnless(
    find_spec("starlette") and find_spec("httpx"), "requires starlette and HTTPX"
)
class SocketClient(unittest.TestCase):
    def test_full_duplex_session(self):
        from starlette.testclient import TestClient
        from starlette.websockets import WebSocketDisconnect

        async def live(socket: WebSocket, room: int):
            async with asyncio.TaskGroup() as tasks:
                waiting = tasks.create_task(socket.receive())
                await asyncio.sleep(0)
                await socket.send(f"room {room + 1}")
                await socket.send(b"ready")
            await socket.send(waiting.result())
            await socket.send(await socket.receive())

        app = Application(
            api([]),
            host="testserver",
            scheme="https",
            prefix="/tools",
            websockets={"/live/{room}": Session(live)},
        )
        with (
            TestClient(app, root_path="/tools") as client,
            client.websocket_connect(
                "wss://testserver/tools/live/7",
                headers={"Origin": "https://testserver"},
            ) as peer,
        ):
            self.assertEqual(peer.receive_text(), "room 8")
            self.assertEqual(peer.receive_bytes(), b"ready")
            peer.send_bytes(b"\x00" * 4096)
            self.assertEqual(peer.receive_bytes(), b"\x00" * 4096)
            peer.send_text("")
            self.assertEqual(peer.receive_text(), "")
            with self.assertRaises(WebSocketDisconnect) as closed:
                peer.receive_text()
            self.assertEqual(closed.exception.code, 1000)

    def test_websocket_handshake(self):
        from starlette.testclient import TestClient
        from starlette.websockets import WebSocketDisconnect

        async def connect(scope):
            if (b"authorization", b"Bearer demo") not in scope["headers"]:
                return None

            async def echo(text):
                return text.upper()

            return echo

        with TestClient(
            Application(api([]), host="testserver", websockets={"/echo": connect})
        ) as client:
            with (
                self.assertRaises(WebSocketDisconnect),
                client.websocket_connect("/echo"),
            ):
                self.fail("accepted without permission")
            with client.websocket_connect(
                "/echo", headers={"Authorization": "Bearer demo"}
            ) as socket:
                socket.send_text("hello")
                self.assertEqual(socket.receive_text(), "HELLO")
