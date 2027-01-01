"""HTTP contracts shared across composed groups, transports and service clients."""

import asyncio
import io
import sys
import tempfile
import unittest
from collections.abc import Iterator
from contextlib import ExitStack, redirect_stderr
from datetime import date, datetime, time
from http.client import HTTPConnection
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import patch

from hug.asgi import Application

import hug
from hug import use
from test_asgi import http
from test_runtime import server


class NativeHTTP(unittest.IsolatedAsyncioTestCase):
    def module(self, source):
        module = ModuleType("native_http_fixture")
        sys.modules[module.__name__] = module
        self.addCleanup(sys.modules.pop, module.__name__)
        exec(source, vars(module))  # noqa: S102 - fixed fixture
        return module

    def test_service_discovery(self):
        app = hug.Group()

        @app.get()
        def plain(n: int) -> int:
            return n

        @app.get("/formatted", output=hug.output_format.text)
        def formatted() -> str:
            return "text"

        @app.post(status=201)
        def create(n: int) -> int:
            return n

        @app.delete("/items/{sku}")
        def remove(sku: int) -> int:
            return sku

        @app.put("/items/{sku}", inputs={"preview": "query", "count": "embedded"})
        def update(sku: int, count: int, preview: bool = False) -> int:
            return sku + count if preview else 0

        @app.delete("/empty/{sku}", status=204)
        def discard(sku: int) -> None:
            pass

        @app.post("/mixed", inputs={"tags": "query", "q": "query"})
        def mixed(n: int, tags: list[str], q: int | None = None) -> int:
            return n + len(tags) + (q or 0)

        service = use.Local(app)
        self.assertEqual(service.mixed(2, ["a", "b"]), 4)
        op = service.operation(app.openapi(), "post_mixed")
        self.assertEqual(op(n=2, tags=["a", "b"], q=4).data, 8)
        self.assertEqual(op(n=2, tags=["a"], q=None).data, 3)
        delete = service.operation(app.openapi(), "delete_empty_sku")
        with hug.TestClient(app) as client:
            self.assertEqual(delete(sku=5).data, client.delete("/empty/5").data)
        self.assertEqual(service.plain(4), 4)
        self.assertEqual(service.create(1), 1)
        self.assertEqual(service.remove(5), 5)
        self.assertIsNone(service.discard(5))
        self.assertEqual(service.update(3, 2, True), 5)
        update_by_name = service.operation(app.openapi(), "put_items_sku")
        self.assertEqual(update_by_name(sku=3, count=2, preview=True).data, 5)

    def test_optional_query_contract(self):
        app = hug.Group()

        @app.get("/lookup")
        def lookup(page: int | None = None) -> int:
            return page or 0

        client = use.Local(app, interface=app)
        with patch.object(client, "_send", wraps=client._send) as send:
            self.assertEqual(client.lookup(), 0)
            self.assertEqual(send.call_args.args[1], "/lookup")
            client.get("lookup", page=None)
            self.assertEqual(send.call_args.args[1], "/lookup")
        doc = app.openapi()
        doc["paths"]["/lookup"]["get"]["parameters"][0]["schema"]["minimum"] = 10
        with (
            patch.object(client, "_describe", return_value=doc),
            patch.object(client, "_send") as send,
        ):
            with self.assertRaisesRegex(ValueError, "incompatible field page"):
                client.lookup(3)
            send.assert_not_called()

    def test_optional_queries(self):
        g = hug.Group()
        calls = []

        @g.delete("/remove")
        def remove(page: int | None = None) -> int:
            return page or 0

        @g.post(
            "/filter",
            inputs={"tags": "query", "day": "query", "at": "query", "since": "query"},
        )
        def filtered(
            n: int,
            tags: list[str] | None = None,
            day: date | None = None,
            at: time | None = None,
            since: datetime | None = None,
        ) -> int:
            calls.append((tags, day, at, since))
            return n

        client = use.Local(g, interface=g)
        self.assertEqual(client.remove(), 0)
        self.assertEqual(client.remove(3), 3)
        with self.assertRaisesRegex(ValueError, "at least one"):
            client.filtered(1, [])
        self.assertEqual(calls, [])
        stamp = datetime(2026, 1, 2, 12, 30)
        args = (["a", "b"], stamp.date(), stamp.time(), stamp)
        self.assertEqual(client.filtered(2, *args), 2)
        self.assertEqual(calls, [args])

        @g.post("/bad", inputs={"q": "query"})
        def bad(n: int, q: int | None) -> int:
            return n

        with self.assertRaisesRegex(TypeError, "unsupported parameter q"):
            use.Local(g, interface=g)

    def test_native_stream_capacity(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "demo.py").write_text("""import hug
import time
from collections.abc import Iterator
@hug.stream("/feed")
def feed()->Iterator[int]:
    while True:
        yield 1
        time.sleep(.05)
@hug.route("get", None)
def ok()->int:return 1
""")
            with (
                server(root, "demo.py", api=True, api_options=["--explicit"]) as host,
                ExitStack() as stack,
            ):

                def status(path):
                    connection = HTTPConnection(host, timeout=5)
                    stack.callback(connection.close)
                    connection.request("GET", path)
                    return stack.enter_context(connection.getresponse()).status

                for _ in range(16):
                    self.assertEqual(status("/feed"), 200)
                self.assertEqual(status("/feed"), 503)
                self.assertEqual(status("/ok"), 200)

    def test_defaults_and_overrides(self):
        parent = hug.Group(validation_status=422, max_body_size=90000)
        middle = hug.Group()
        child = hug.Group()
        custom = hug.Group(validation_status=400, max_body_size=65536)

        @child.post("/inherited")
        @custom.post("/explicit")
        @child.post("/limited", max_body_size=12)
        def size(text: str) -> int:
            return len(text)

        middle.include(child)
        middle.include(custom)
        parent.include(middle)
        paths = parent.openapi()["paths"]
        self.assertIn("422", paths["/inherited"]["post"]["responses"])
        self.assertEqual(
            paths["/inherited"]["post"]["requestBody"]["x-hug-max-body-size"], 90000
        )
        with hug.TestClient(parent) as client:
            for route, invalid, large in [
                ("inherited", 422, 200),
                ("explicit", 400, 413),
                ("limited", 422, 413),
            ]:
                self.assertEqual(client.post("/" + route, json={}).status_code, invalid)
                self.assertEqual(
                    client.post("/" + route, json={"text": "a" * 70000}).status_code,
                    large,
                )

    def test_inputs(self):
        app = hug.Group()

        @app.post("/doc")
        @app.put("/doc")
        @app.patch("/doc")
        def document(body):
            return body

        @app.post("/one")
        def one(n: int) -> int:
            return n

        @app.post("/bytes")
        def raw(body: bytes | None = None) -> int:
            return -1 if body is None else len(body)

        @app.get()
        def flags(active: list[bool]) -> list[bool]:
            return active

        with hug.TestClient(app) as c:
            for method in ("POST", "PUT", "PATCH"):
                data = {"a.b": 1}
                self.assertEqual(c.request(method, "/doc", json=data).data, data)
                self.assertEqual(
                    c.request(
                        method,
                        "/doc",
                        content=b'{"x":1,"x":2}',
                        headers={"Content-Type": "application/json"},
                    ).status_code,
                    400,
                )
            issue = c.post("/one?_secret=1", json={"n": 1}).data["errors"][0]
            self.assertEqual((issue["field"], issue["source"]), ("", "query"))
            invalid = c.post(
                "/one",
                content=b'{"n":1e999}',
                headers={"Content-Type": "application/json"},
            )
            self.assertIn("range", invalid.data["errors"][0]["message"])
            duplicate = c.post("/one?n=1", json={"n": 1})
            self.assertEqual(duplicate.data["errors"][0]["source"], "query")
            self.assertEqual(c.post("/bytes").data, -1)
            self.assertEqual(
                c.post(
                    "/bytes",
                    content=b"",
                    headers={"Content-Type": "application/octet-stream"},
                ).data,
                0,
            )
            self.assertEqual(c.get("/flags?active=yes&active=no").data, [True, False])

    def test_private_query_errors(self):
        module = self.module("""import hug
events=[]
@hug.delete_context()
def end(context, errors=None): events.append(errors)
@hug.post("/one", requires=hug.auth.bearer(lambda token:token=="ok"))
def one(n:int)->int:return n
""")
        with hug.TestClient(module) as c:
            for name in ("_secret", "_secret.x", "a.b", "a[b]", "a._secret"):
                result = c.post(
                    "/one?" + name + "=1",
                    headers={"Authorization": "Bearer ok"},
                    json={"n": 1},
                )
                issue = result.data["errors"][0]
                self.assertEqual(issue["source"], "query")
                field = name.split("_secret")[0].rstrip(".")
                self.assertEqual(issue["field"], field)
                self.assertEqual(list(module.events[-1]), [field])

    def test_protected_sources(self):
        app = hug.Group(
            requires=hug.auth.bearer(lambda t: t == "ok"), validation_status=422
        )

        @app.post("/one")
        def one(n: int) -> int:
            self.fail()

        @app.stream("/many", method="POST")
        def many(n: int) -> Iterator[int]:
            self.fail()
            yield n

        with hug.TestClient(app) as c:
            for path in ["/one?extra=1", "/many?extra=1"]:
                denied = c.post(path, json={"n": 1})
                self.assertEqual(denied.status_code, 401)
                self.assertEqual(
                    denied.data["errors"][0]["code"], "missing_credentials"
                )
                err = c.post(
                    path, json={"n": 1}, headers={"Authorization": "Bearer ok"}
                )
                self.assertEqual(err.status_code, 422)
                self.assertEqual(err.data["errors"][0]["source"], "query")
        conflict = hug.Group(requires=hug.auth.bearer(lambda t: True))

        @conflict.get("/private", responses={401: str})
        def private() -> str:
            return ""

        with self.assertRaisesRegex(ValueError, "401"):
            conflict.openapi()

    def test_docs_fallback(self):
        module = self.module("""import hug
g=hug.Group()
@g.get("/ping")
def ping()->int:return 1
hug.mount(g)
@hug.not_found()
def missing():return {"missing":True}
""")
        with hug.TestClient(module, _docs_prefix="/tools") as c:
            headers = {"Accept": "text/html;q=0.9"}
            root = c.get("/", headers=headers)
            self.assertEqual(root.status_code, 200)
            self.assertLess(len(root.content), 50000)
            path = "/_hug/swagger-ui/5.36.0/bundle.js"
            self.assertIn("/tools" + path, root.text)
            self.assertIn("immutable", c.get(path).headers["cache-control"])
            self.assertEqual(c.get("/missing", headers=headers).data, {"missing": True})
            self.assertEqual(
                c.get("/", headers={"Accept": "text/html;q=0"}).status_code, 404
            )

    def test_mounted_post_stream(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "demo.py").write_text("""import hug
from collections.abc import Iterator
child=hug.Group()
@child.stream("/events",method="POST")
def events(n:int)->Iterator[int]: yield n
app=hug.Group()
app.include(child)
hug.mount(app)
""")
            with server(root, "demo.py", api=True, api_options=["--explicit"]) as host:
                response = use.HTTP("http://" + host).post("events", n=4)
                self.assertEqual(response.data, b"4\n")

    async def test_independent_stream_capacity(self):
        group = hug.Group()

        @group.stream("/feed")
        def feed() -> Iterator[int]:
            yield 1

        @group.get("/ok")
        def ok() -> int:
            return 1

        started = asyncio.Queue()
        release = asyncio.Event()
        app = Application(group, host="testserver", stream_concurrency=17)

        async def one():
            incoming = asyncio.Queue()
            incoming.put_nowait({"type": "http.request"})

            async def send(message):
                if message["type"] == "http.response.start":
                    started.put_nowait(message["status"])
                    await release.wait()

            await app(
                {
                    "type": "http",
                    "method": "GET",
                    "path": "/feed",
                    "headers": [(b"host", b"testserver")],
                },
                incoming.get,
                send,
            )

        async with app.lifespan():
            tasks = [asyncio.create_task(one()) for _ in range(17)]
            try:
                statuses = await asyncio.wait_for(
                    asyncio.gather(*(started.get() for _ in tasks)), 10
                )
                self.assertEqual(statuses, [200] * 17)
                self.assertEqual((await http(app, path="/ok"))[0]["status"], 200)
                self.assertEqual((await http(app, path="/feed"))[0]["status"], 503)
            finally:
                release.set()
                await asyncio.gather(*tasks)

    async def test_completed_write(self):
        module = self.module("""import hug
writes=[]
@hug.response_middleware()
def after(request,response):raise ValueError("internal")
@hug.post("/items")
def write()->int:
    writes.append(1)
    return 1
""")
        app = Application(module, host="testserver", stream_concurrency=4)
        async with app.lifespan():
            for bad in ((b"bad name", b"x"), (b"x-a", b"\x01")):
                rejected = await http(
                    app,
                    path="/items",
                    method="POST",
                    headers=((b"host", b"testserver"), bad),
                )
                self.assertEqual(rejected[0]["status"], 400)
            with redirect_stderr(io.StringIO()) as log:
                result = await http(app, path="/items", method="POST")
            self.assertIn("dispatch failed", log.getvalue())
            self.assertIn("ValueError", log.getvalue())
            self.assertIn("native_http_fixture.after", log.getvalue())
            self.assertNotIn("internal", log.getvalue())
        self.assertEqual(module.writes, [1])
        self.assertEqual(result[0]["status"], 500)

    def test_custom_decoder(self):
        module = self.module("""import hug
@hug.default_input_format("text/csv")
def decode(data):return {"n":len(data.read())}
@hug.post("/csv",max_body_size=80000)
def size(n:int)->int:return n
""")
        with hug.TestClient(module) as c:
            headers = {"content-type": "text/csv"}
            self.assertEqual(
                c.post("/csv", content=b"a" * 70000, headers=headers).data, 70000
            )
            self.assertEqual(
                c.post("/csv", content=b"a" * 80001, headers=headers).status_code, 413
            )

    def test_models(self):
        try:
            from pydantic import BaseModel
        except ImportError:
            self.skipTest("optional Pydantic")

        class Headers(BaseModel):
            model_config = {"extra": "forbid"}
            x_role: str

        class Item(BaseModel):
            n: Any

        class Child(BaseModel):
            n: int = 1

        class Parent(BaseModel):
            child: Child

        g = hug.Group()

        @g.post(
            "/strict",
            inputs={"h": "header"},
            requires=hug.auth.bearer(lambda t: t == "ok"),
        )
        def strict(h: Headers, item: Item) -> str:
            return str(item.n)

        @g.get("/nested", response_model=list[Parent], exclude_unset=True)
        def nested():
            return [Parent(child=Child()), Parent(child=Child(n=1))]

        with hug.TestClient(g) as c:
            headers = {
                "X-Role": "admin",
                "Authorization": "Bearer ok",
                "User-Agent": "example",
                "X-Forwarded-For": "192.0.2.1",
                "Via": "1.1 proxy",
                "Sec-GPC": "1",
                "Sec-Purpose": "prefetch",
                "CF-Ray": "example",
                "CF-Visitor": "example",
                "X-Amz-Cf-Id": "example",
                "X-Envoy-Attempt-Count": "1",
                "X-Amzn-Trace-Id": "example",
                "CF-Connecting-IP": "192.0.2.1",
                "traceparent": "trace",
                "If-None-Match": "*",
                "Accept": "application/json",
            }
            value = 2**70 + 1
            self.assertEqual(
                c.post("/strict", headers=headers, json={"n": value}).data, str(value)
            )
            self.assertEqual(
                c.post(
                    "/strict", headers={**headers, "X-Unknown": "1"}, json={"n": value}
                ).status_code,
                400,
            )
            self.assertEqual(
                c.get("/nested").data, [{"child": {}}, {"child": {"n": 1}}]
            )
