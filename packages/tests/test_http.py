"""hug.Group over HTTP. hug-dev and hug-http alone must pass the same tests."""

import asyncio
import json
import subprocess
import sys
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from io import StringIO
from pathlib import Path

import hug

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import http_contract

ALONE = hug._dev is None
# hug-dev accepts null for these and does not say so in its description.
NULL = ("/orders/{n}/put", "/types/post")


def client(group):
    with redirect_stdout(StringIO()):  # hug-dev lists the routes when it starts.
        return hug.TestClient(group).__enter__()


class Contract(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.wanted = json.loads(http_contract.ANSWERS.read_text("utf-8"))
        cls.found = json.loads(json.dumps(http_contract.record()))

    def test_every_answer(self):
        """Status, headers and body, as recorded from the full package."""
        self.assertEqual(self.found["answers"].keys(), self.wanted["answers"].keys())
        for request, answer in self.wanted["answers"].items():
            with self.subTest(request=request):
                self.assertEqual(self.found["answers"][request], answer)

    def test_the_description(self):
        found, wanted = self.found["openapi"], self.wanted["openapi"]
        if ALONE:
            for name in NULL:
                path, _, method = name.rpartition("/")
                body = found["paths"][path][method]["requestBody"]["content"]
                moment = body["application/json"]["schema"]["properties"]["d"]
                self.assertEqual(moment["type"], ["string", "null"])
                moment["type"] = "string"
        self.assertEqual(found, wanted)

    def test_it_is_served(self):
        served = client(http_contract.app).get("/openapi.json").json()
        self.assertEqual(served, json.loads(json.dumps(http_contract.app.openapi())))


class Routes(unittest.TestCase):
    def test_mistakes_name_the_route(self):
        def one(a: int) -> int:
            return a

        async def later(a: int) -> int:
            return a

        def secret(token: str) -> str:
            return token

        def odd() -> object: ...

        for path, function in (
            ("/x/{b}", one),
            ("/x", secret),
            ("/x", odd),
            *((("/x", later),) if ALONE else ()),
        ):
            group = hug.Group()
            group.get(path)(function)
            with (
                self.subTest(path=path, function=function),
                self.assertRaises((TypeError, ValueError)) as caught,
            ):
                client(group)
            if ALONE:
                self.assertIn(
                    f"GET {path}, {function.__name__}:", str(caught.exception)
                )
        for path in ("x", "/x-{a}", "/{a}/{a}", "/x//y", "/a b", "/x?y"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                group = hug.Group()
                group.get(path)(one)
                client(group)

    @unittest.skipUnless(find_spec("_hug_cli"), "needs hug-cli")
    def test_a_command_shares_the_function(self):
        """What hug.Option says is for the command line."""
        from typing import Annotated

        group = hug.Group()

        @group.cli("show")
        @group.get("/show")
        def show(a: Annotated[int, hug.Option("-a", help="Much.")] = 1) -> int:
            return a

        self.assertEqual(client(group).get("/show?a=3").data, 3)

    def test_overlap(self):
        def one(a: int) -> int:
            return a

        def two(b: int) -> int:
            return b

        with self.assertRaises(ValueError):
            group = hug.Group()
            group.get("/x/{a}")(one)
            group.get("/x/{b}")(two)
            client(group)
        with self.assertRaises(ValueError):
            outer, inner = hug.Group(), hug.Group()
            outer.get("/x")(one)
            inner.get("/x")(two)
            outer.include(inner)
            client(outer)

    def test_settings(self):
        for wrong in ({"status": 99}, {"max_body_size": 0}, {"summary": 1}):
            with self.subTest(wrong=wrong), self.assertRaises((TypeError, ValueError)):
                hug.Group().get("/x", **wrong)(lambda: None)
        for wrong in ({"prefix": "x"}, {"prefix": "/x/"}, {"validation_status": 401}):
            with self.subTest(wrong=wrong), self.assertRaises((TypeError, ValueError)):
                hug.Group(**wrong)

    @unittest.skipUnless(ALONE, "hug-dev has these")
    def test_what_needs_hug_dev(self):
        """It is never left out in silence."""
        for use in (
            lambda: hug.Group().get("/x", provide={}),
            lambda: hug.Group().get("/x", include=["a"]),
            lambda: hug.Group(provide={}),
            lambda: hug.Group().stream,
            lambda: hug.get,
            lambda: hug.auth,
            lambda: client(hug.Group()).post("/", files={}),
        ):
            with self.assertRaisesRegex(ImportError, "hug-dev"):
                use()

    def test_the_order_of_checks(self):
        asked = []

        def outer(request):
            asked.append(("outer", request.path))
            return True

        def inner():
            asked.append("inner")
            return False

        group, part = hug.Group(requires=outer), hug.Group(requires=inner)

        @part.get("/x")
        def show(a: int) -> int:
            self.fail("called without permission")

        group.include(part)
        self.assertEqual(client(group).get("/x?a=x").status_code, 403)
        self.assertEqual(asked, [("outer", "/x"), "inner"])
        for answer in (None, 1, "yes", object()):
            group = hug.Group()
            group.get("/x", requires=lambda answer=answer: answer)(show)
            self.assertEqual(client(group).get("/x").status_code, 403)

    def test_requests(self):
        group = hug.Group()

        @group.post("/x")
        def show(a: list[int], b: bool = False) -> list[int]:
            return [*a, int(b)]

        ready = client(group)
        self.assertEqual(ready.post("/x", json={"a": [1]}).data, [1, 0])
        self.assertEqual(
            ready.post("/x", data={"a": [1, 2], "b": "on"}).data, [1, 2, 1]
        )
        self.assertEqual(ready.post("/x", params={"a": [3]}).json(), [3, 0])
        for path in ("x", "//x", "/x#y"):
            with self.assertRaises(ValueError):
                ready.get(path)
        with self.assertRaises(ValueError):
            ready.get("/x", json={}, content=b"")


class Server(unittest.TestCase):
    """hug.asgi.Application, without a server package."""

    def setUp(self):
        group = hug.Group()
        self.threads = set()

        @group.post("/double")
        def double(a: int) -> int:
            self.threads.add(threading.get_ident())
            return 2 * a

        self.group = group

    def exchange(self, *scopes, **settings):
        from hug.asgi import Application

        app = Application(self.group, host="shop.test", **settings)

        async def call(scope, body):
            sent, parts = [], list(body)

            async def receive():
                if not parts:
                    return {"type": "http.disconnect"}
                part = parts.pop(0)
                return {"type": "http.request", "body": part, "more_body": bool(parts)}

            async def send(event):
                sent.append(event)

            await app(scope, receive, send)
            return sent[0]["status"], sent[1]["body"]

        async def main():
            mount = settings.get("prefix", "")
            outside = self.scope(mount + "/double", root_path=mount)
            early = await call(outside, [b""])
            async with app.lifespan():
                found = [await call(scope, body) for scope, body in scopes]
            return early, found, await call(outside, [b""])

        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            early, found, late = asyncio.run(main())
        self.assertEqual((early[0], late[0]), (503, 503))
        return found

    @staticmethod
    def scope(path="/double", host=b"shop.test", headers=(), **more):
        return {
            "type": "http",
            "method": "POST",
            "scheme": "http",
            "path": path,
            "query_string": b"",
            "root_path": "",
            "headers": [
                (b"host", host),
                (b"content-type", b"application/json"),
                *headers,
            ],
            **more,
        }

    def test_requests(self):
        scope = self.scope
        found = self.exchange(
            (scope(), [b'{"a"', b": 21}"]),
            (scope(), [b'{"a": "x"}']),
            (scope(host=b"evil.test"), [b'{"a": 21}']),
            (scope(headers=[(b"origin", b"http://evil.test")]), [b'{"a": 21}']),
            (scope(headers=[(b"origin", b"http://shop.test")]), [b'{"a": 21}']),
            (scope(headers=[(b"host", b"shop.test")]), [b'{"a": 21}']),
            (scope(scheme="https"), [b'{"a": 21}']),
            (scope("/%ff", raw_path=b"/%ff"), [b""]),
            (scope("/double", raw_path=b"/other"), [b""]),
            (scope("/" + "a" * 9000), [b""]),
            (scope(), [b"a" * 40000, b"a" * 40000]),
        )
        statuses = [status for status, _ in found]
        self.assertEqual(
            statuses, [200, 400, 403, 403, 200, 403, 403, 400, 400, 414, 413]
        )
        self.assertEqual(found[0][1], b"42")
        self.assertNotIn(threading.get_ident(), self.threads)

    def test_under_a_prefix(self):
        found = self.exchange(
            (self.scope("/shop/double", root_path="/shop"), [b'{"a": 4}']),
            (self.scope("/double", root_path="/shop"), [b'{"a": 4}']),
            (self.scope("/shop/double"), [b'{"a": 4}']),
            prefix="/shop",
        )
        self.assertEqual([status for status, _ in found], [200, 400, 400])

    def test_settings(self):
        from hug.asgi import Application

        for wrong in (
            {"host": "http://x"},
            {"host": "x", "concurrency": 9},
            {"host": "x", "prefix": "x"},
            {"host": "x", "scheme": "ftp"},
            {"host": "x", "body_timeout": 0},
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                Application(self.group, **wrong)


class Alone(unittest.TestCase):
    @unittest.skipUnless(ALONE, "hug-dev loads more")
    def test_it_brings_nothing_else(self):
        source = (
            "import sys, hug\ng = hug.Group()\n"
            "g.get('/x')(lambda: 1)\nhug.TestClient(g).__enter__().get('/x')\n"
            "from hug.asgi import Application\nApplication(g, host='x')\n"
            "print([m for m in sys.modules if m.startswith('_hug')])\n"
        )
        done = subprocess.run(
            [sys.executable, "-I", "-c", source],
            capture_output=True,
            text=True,
            check=True,
        )
        names = {name.partition(".")[0] for name in eval(done.stdout)}
        self.assertEqual(names, {"_hug_http"})

    @unittest.skipIf(find_spec("_hug_http") or hug._dev, "hug-http is here")
    def test_what_to_install(self):
        with self.assertRaisesRegex(ImportError, r'pip install "hug\[http\]"'):
            hug.Group().get("/x")


if __name__ == "__main__":
    unittest.main()
