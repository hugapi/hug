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
                if part is None:
                    return {"type": "http.other"}
                return {"type": "http.request", "body": part, "more_body": bool(parts)}

            async def send(event):
                sent.append(event)

            await app(scope, receive, send)
            self.sent = sent[0]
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
            (scope(headers=[(b"content-type", b"text/plain")]), [b'{"a": 21}']),
            (scope(headers=[(b"authorization", b"a")] * 2), [b'{"a": 21}']),
            (scope(headers=[(b"x-a", b"a")] * 2), [b'{"a": 21}']),
            (scope(), [None]),
        )
        statuses = [status for status, _ in found]
        self.assertEqual(
            statuses,
            [200, 400, 403, 403, 200, 403, 403, 400, 400, 414, 413]
            + [400, 400, 200, 400],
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

    @unittest.skipUnless(ALONE, "hug-dev has its own server")
    def test_the_other_slash_keeps_the_prefix(self):
        from _hug_http._app import App

        for prefix in ("", "/shop"):
            answer = App(self.group, prefix).answer("POST", "/double/?a=1")
            self.assertEqual(answer[0], 307)
            self.assertIn(("location", prefix + "/double?a=1"), answer[1])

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


@unittest.skipUnless(ALONE and find_spec("_hug_http"), "needs hug-http alone")
class Wsgi(unittest.TestCase):
    """hug.wsgi.Application, checked by the validator of the standard library."""

    def ask(self, app, method="GET", path="/", body=b"", strict=False, **more):
        from io import BytesIO
        from wsgiref.util import setup_testing_defaults
        from wsgiref.validate import validator

        environ = {
            "REQUEST_METHOD": method,
            "SCRIPT_NAME": "",
            "PATH_INFO": path,
            "HTTP_HOST": "shop.test",
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(body)),
            "QUERY_STRING": "",
            "wsgi.input": BytesIO(body),
        }
        setup_testing_defaults(environ)
        environ |= more
        seen = []
        # The validator wants a media type on every answer, also an empty one.
        checked = validator(app) if strict else app
        parts = checked(environ, lambda status, fields, *_: seen.append(status))
        try:
            return int(seen[0][:3]), b"".join(parts)
        finally:
            if strict:
                parts.close()

    def test_requests(self):
        from hug.wsgi import Application

        group = hug.Group()

        @group.get("/text/{x}", requires=lambda request: "x-no" not in request.headers)
        def text(x: str) -> str:
            return x

        @group.post("/double")
        def double(a: int) -> int:
            return 2 * a

        app = Application(group, host="shop.test")
        raw = {"RAW_URI": "/text/a%2Fb"}
        for given, wanted in (
            ({"path": "/text/a b"}, (200, b'"a b"')),
            ({"path": "/text/\u00c3\u00a9"}, (200, '"\u00e9"'.encode())),
            ({"path": "/text/\u00ff"}, (400, b"")),
            ({"path": "/text/a", "HTTP_X_NO": "1"}, (403, b"")),
            ({"path": "/text/a", "HTTP_HOST": "evil.test"}, (403, b"")),
            ({"path": "/text/a", "HTTP_ORIGIN": "http://evil.test"}, (403, b"")),
            ({"path": "/text/a", "wsgi.url_scheme": "https"}, (403, b"")),
            ({"path": "/text/a/b"}, (404, b"")),
            ({"method": "POST", "path": "/double", "body": b'{"a":21}'}, (200, b"42")),
            ({"method": "POST", "path": "/double", "body": b"a" * 70000}, (413, b"")),
        ):
            with self.subTest(given=str(given)[:90]):
                strict = wanted[0] == 200
                self.assertEqual(self.ask(app, strict=strict, **given), wanted)
        # Only the target as it was sent tells this from two parts.
        self.assertEqual(self.ask(app, path="/text/a/b", **raw)[0], 400)
        for more in (
            {"HTTP_X_A": "a\x00"},
            {"HTTP_X_A": "a\r\nb: c"},
            {"HTTP_X_A": "\u00e9"},
            {"HTTP_X A": "1"},
            {"HTTP_X:A": "1"},
            {"HTTP_X_\u00c9": "1"},
            {"HTTP_": "1"},
            {"CONTENT_LENGTH": "+0"},
            {"CONTENT_LENGTH": "-1"},
            {"REQUEST_METHOD": "GET /"},
            {"REQUEST_METHOD": "get"},
            {"SCRIPT_NAME": "/shop"},
            {"RAW_URI": "/text/b"},
            {"RAW_URI": "/text/%ff"},
        ):
            with self.subTest(more=more):
                self.assertEqual(self.ask(app, path="/text/a", **more)[0], 400)
        short = self.ask(app, "POST", "/double", b"{}", CONTENT_LENGTH="9")
        self.assertEqual(short[0], 400)

    def test_under_a_prefix(self):
        """With the target as it was sent, and without."""
        from hug.wsgi import Application

        group = hug.Group()
        group.get("/")(lambda: "root")

        @group.get("/a/{x}")
        def show(x: str) -> str:
            return x

        group.get("/shop/a")(lambda: "inside")
        app = Application(group, host="shop.test", prefix="/shop")
        for path, sent, wanted in (
            ("/", "/shop/", (200, b'"root"')),
            ("", "/shop", (200, b'"root"')),
            ("/a/b", "/shop/a/b", (200, b'"b"')),
            ("/a/b/", "/shop/a/b/", (307, b"")),
            ("/shop/a", "/shop/shop/a", (200, b'"inside"')),
            ("/a/b", "/a/b", (400, b"")),
            ("/a/b", "/shop%2Fa/b", (400, b"")),
            ("opper", "/shopper", (400, b"")),
        ):
            for more in ({}, {"RAW_URI": sent + "?"}, {"REQUEST_URI": sent}):
                if not more and wanted[0] == 400:
                    continue
                with self.subTest(path=path, more=more):
                    found = self.ask(app, path=path, SCRIPT_NAME="/shop", **more)
                    self.assertEqual(found, wanted)
        self.assertEqual(self.ask(app, path="/shop/a")[0], 400)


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
        parts = {name for name in eval(done.stdout) if "." in name}
        # The core asks each package for its folder, which loads no part of it.
        self.assertEqual({name.partition(".")[0] for name in parts}, {"_hug_http"})

    @unittest.skipIf(find_spec("_hug_http") or hug._dev, "hug-http is here")
    def test_what_to_install(self):
        with self.assertRaisesRegex(ImportError, r'pip install "hug\[http\]"'):
            hug.Group().get("/x")


if __name__ == "__main__":
    unittest.main()
