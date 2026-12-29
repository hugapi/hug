"""Installed wheel tests for managed Python and the same registered operation."""

import asyncio
import inspect
import socket
import sys
import threading
import unittest
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Annotated
from unittest.mock import patch
from uuid import UUID

import hug


class Managed(unittest.TestCase):
    def test_binding(self):
        def add(a: int, b: int):
            """Add two values."""
            return a + b

        managed = hug.local()(add)
        self.assertEqual(add("1", "2"), "12")
        self.assertEqual(hug.call(add, "1", "2"), 3)
        self.assertEqual(managed("1", "2"), 3)
        self.assertEqual(hug.call(managed, "1", b="2"), 3)
        self.assertIs(managed.raw, add)
        self.assertEqual(inspect.signature(add), inspect.signature(managed))
        self.assertEqual(managed.__doc__, add.__doc__)
        self.assertEqual(
            managed("x", "2"),
            {"errors": {"a": "invalid literal for int() with base 10: 'x'"}},
        )
        self.assertEqual(
            managed("1"), {"errors": {"b": "Required parameter 'b' not supplied"}}
        )
        with self.assertRaises(TypeError):
            managed("1", a=1, b=1)
        with self.assertRaises(ValueError):
            hug.local(raise_on_invalid=True)(add)("a", 1)
        self.assertEqual(hug.local(validate=False)(add)("1", "2"), "12")

    def test_hooks(self):
        events = []

        class Resource:
            def cleanup(self, exception):
                events.append(type(exception).__name__)

        @hug.directive()
        def resource(api_version):
            events.append(api_version)
            return Resource()

        @hug.local(
            version=4,
            transform=lambda x: x * 2,
            on_invalid=False,
            output=str,
            output_invalid=lambda x: list(x["errors"]),
            map_params={"n": "value"},
        )
        def result(value: int, db: resource):
            if value < 0:
                raise RuntimeError
            return value

        self.assertEqual(result(n="3"), "6")
        self.assertEqual(result("bad"), ["value"])
        with self.assertRaises(RuntimeError):
            result("-1")
        self.assertEqual(events, [4, "NoneType", 4, "NoneType", 4, "RuntimeError"])

        @hug.local(requires=lambda: {"denied": True})
        def forbidden():
            self.fail()

        self.assertEqual(forbidden(), {"denied": True})

    def test_async_method(self):
        class Account:
            @hug.local()
            async def add(self, value: int, /, *, extra: int = 1):
                return value + extra

        account = Account()
        self.assertTrue(inspect.iscoroutinefunction(account.add))
        self.assertEqual(asyncio.run(hug.call(account.add, "3", extra="4")), 7)

    def test_codecs(self):
        @hug.local()
        def sample(
            d: Decimal,
            when: date,
            path: Path,
            nums: list[int],
            n: Annotated[int, hug.Range(ge=0)],
        ):
            return d, when, path, nums, n

        self.assertEqual(
            sample("1.2", "2000-01-02", "a", ["2"], "0"),
            (Decimal("1.2"), date(2000, 1, 2), Path("a"), [2], 0),
        )
        self.assertIn("n", sample("1.2", "2000-01-02", "a", ["2"], "-1")["errors"])
        t = hug.types
        self.assertEqual(t.InlineDictionary[str, int]()("a:1|b:2"), {"a": 1, "b": 2})
        self.assertEqual(t.DelimitedList[int]()("2,3"), [2, 3])
        self.assertFalse(t.smart_boolean("false"))
        self.assertEqual(t.Chain(t.Mapping({"a": "2"}), t.InRange(0, 3))("a"), 2)
        self.assertIsNone(t.Nullable(int)(None))
        with self.assertRaises(ValueError):
            t.in_range(0, 2)("2")

    def test_stacking(self):
        for inside in (True, False):
            app = hug.Group()
            calls = []

            @hug.type()
            def plus(value):
                calls.append(value)  # noqa: B023 - exercised within this iteration
                return int(value) + 1

            def echo(value: plus):
                return value

            if inside:
                echo = hug.local()(echo)
            echo = app.cli("echo")(app.get("/echo")(echo))
            if not inside:
                echo = hug.local()(echo)
            alias = echo
            self.assertEqual(alias("2"), 3)
            with hug.TestClient(app) as c:
                self.assertEqual(c.get("/echo", params={"value": "2"}).json(), 3)
            command = hug.CliRunner(app).invoke(["echo", "2"])
            self.assertEqual(command.stdout.strip(), "3", command.stderr)
            self.assertEqual(calls, ["2", "2", "2"])

    def test_local_policy(self):
        app = hug.Group()

        @hug.local()
        @app.get(
            "/who", requires=hug.auth.bearer(lambda v: "user" if v == "demo" else None)
        )
        def who(actor: hug.directives.user):
            return actor

        with self.assertRaises(PermissionError):
            who("forged")
        with hug.use.Local(app) as client:
            self.assertEqual(client.get("/who").status_code, 403)
            self.assertEqual(client.get("/who", actor="forged").status_code, 400)
            self.assertEqual(
                client.get("/who", headers={"Authorization": "Bearer demo"}).data,
                "user",
            )

    def test_auth_schemes(self):
        app = hug.Group()

        @app.get("/basic", requires=hug.auth.basic(hug.auth.verify("a", "b")))
        def basic(user: hug.directives.user):
            return user

        @app.get(
            "/key",
            requires=hug.auth.api_key(lambda key: "ok" if key == "demo" else None),
        )
        def key(user: hug.directives.user):
            return user

        with hug.TestClient(app) as c:
            self.assertEqual(
                c.get("/basic", headers={"Authorization": "Basic YTpi"}).json(), "a"
            )
            self.assertEqual(
                c.get("/basic", headers={"Authorization": "Basic %%%"}).status_code, 403
            )
            self.assertEqual(c.get("/key", headers={"X-Api-Key": "demo"}).json(), "ok")
            self.assertEqual(
                c.get("/key", headers={"Authorization": "demo"}).status_code, 400
            )
            self.assertEqual(
                c.get("/key", headers=[("X-Api-Key", "demo")] * 2).status_code, 400
            )

    def test_http_codec(self):
        app = hug.Group()

        @app.get("/id")
        def identifier(value: UUID) -> UUID:
            return value

        @app.get("/money")
        def money(value: Decimal) -> Decimal:
            return value

        @app.get("/total")
        def total(values: list[int]) -> int:
            return sum(values)

        with hug.TestClient(app) as client:
            value = str(UUID(int=1))
            self.assertEqual(client.get("/id", params={"value": value}).json(), value)
            self.assertEqual(client.get("/money?value=1.20").json(), "1.20")
            self.assertEqual(client.get("/money?value=NaN").status_code, 400)
            self.assertEqual(client.get("/total?values=1&values=2").json(), 3)

    def test_version_and_description(self):
        app = hug.Group()

        @app.get("/add", versions=range(1, 3), deprecated=True)
        def add(n: int, version: hug.directives.api_version) -> int:
            return n + version

        with hug.TestClient(app, default_version=1) as c:
            self.assertEqual(c.get("/add?n=1").json(), 2)
            self.assertEqual(c.get("/add?n=1&api_version=2").json(), 3)
            self.assertEqual(
                c.get("/add?n=1", headers={"x-api-version": "2"}).json(), 3
            )
            self.assertEqual(c.get("/v1/add?n=1&api_version=2").status_code, 400)
        description = hug.openapi(app)
        self.assertTrue(description["paths"]["/v1/add"]["get"]["deprecated"])
        typed = hug.use.Local(app).operation(description, "get_v2_add")
        self.assertEqual(typed(n=2).data, 4)
        with self.assertRaises(TypeError):
            typed(n="2")

    def test_file(self):
        app = hug.Group()

        @app.post("/upload")
        def upload(body: hug.input_format.upload):
            return len(body["data"])

        h = {"content-type": "multipart/form-data; boundary=test"}
        data = b'--test\r\nContent-Disposition: form-data; name="data"; filename="a"\r\n\r\nabc\r\n--test--\r\n'
        with hug.TestClient(app) as c:
            self.assertEqual(c.post("/upload", content=data, headers=h).json(), 3)
            self.assertEqual(
                c.post("/upload", content=data[:-10], headers=h).status_code, 400
            )

    def test_fallback(self):
        mod = ModuleType("example_fallback")
        with patch.dict(sys.modules, {mod.__name__: mod}):
            exec(  # noqa: S102 - fixed fixture
                """import hug
@hug.get("/existing")
def existing():return hug.Response(status=404)
@hug.not_found()
def missing():return {"missing":True}
@hug.sink("/other")
def other(request):return request.path
""",
                vars(mod),
            )
            with hug.TestClient(mod) as client:
                self.assertEqual(client.get("/other/a").json(), "/other/a")
                self.assertEqual(client.get("/none").json(), {"missing": True})
                self.assertNotEqual(
                    client.get("/existing").content, b'{"missing": true}'
                )

    def test_socket(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            listener.settimeout(5)

            def echo():
                with listener.accept()[0] as conn:
                    conn.sendall(conn.recv(100))

            thread = threading.Thread(target=echo)
            thread.start()
            result = hug.use.Socket(listener.getsockname()).request("hello")
            thread.join(5)
            self.assertEqual(result.data.read(), b"hello")

    @unittest.skipUnless(
        __import__("importlib.util").util.find_spec("uvicorn"), "Install uvicorn"
    )
    def test_loopback(self):
        import time
        from collections.abc import Iterator
        from http.client import HTTPConnection

        import uvicorn

        from hug.asgi import Application

        app = hug.Group()
        opened = []
        release = threading.Event()

        @app.lifespan
        def resources():
            opened.append("start")
            yield
            opened.append("stop")

        @app.get("/echo")
        def echo(n: int) -> int:
            return n

        @app.stream("/feed")
        def feed() -> Iterator[int]:
            yield 1
            if not release.wait(5):
                raise RuntimeError
            yield 2

        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            host, port = listener.getsockname()
            endpoint = f"{host}:{port}"
            server = uvicorn.Server(
                uvicorn.Config(
                    Application(app, host=endpoint, prefix="/api"),
                    root_path="/api",
                    lifespan="on",
                    ws="none",
                    log_level="error",
                )
            )
            thread = threading.Thread(
                target=server.run, kwargs={"sockets": [listener]}, daemon=True
            )
            thread.start()
            try:
                deadline = time.monotonic() + 5
                while (
                    not server.started
                    and thread.is_alive()
                    and time.monotonic() < deadline
                ):
                    time.sleep(0.02)
                self.assertTrue(server.started)
                for client in (hug.use.Local(app), hug.use.HTTP("http://" + endpoint)):
                    self.assertEqual(client.get("echo", n=4).data, 4)
                    self.assertEqual(client.get("echo", n="bad").status_code, 400)
                connection = HTTPConnection(host, port, timeout=3)
                self.addCleanup(connection.close)
                connection.request("GET", "/feed")
                r = connection.getresponse()
                self.assertEqual(r.status, 200)
                self.assertEqual(r.readline(), b"1\n")
                release.set()
                self.assertEqual(r.read(), b"2\n")
            finally:
                release.set()
                server.should_exit = True
                thread.join(8)
            self.assertFalse(thread.is_alive())
            self.assertEqual(opened[0], "start")
            self.assertEqual(opened[-1], "stop")

    def test_output_is_public(self):
        @dataclass
        class Row:
            count: int
            other: str
            _hidden: str

        app = hug.Group()

        @app.get("/row", include=["count"], output=lambda data: str(sorted(data)))
        def row() -> Row:
            return Row(2, "omit", "private")

        with hug.TestClient(app) as c:
            self.assertEqual(c.get("/row").text, "['count']")
