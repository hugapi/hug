"""Ordinary applications from the Hug 2 migration audit."""

import socket
import subprocess
import tempfile
import unittest
from pathlib import Path

import hug
from hug import use
from test_runtime import HUG, server


class Everyday(unittest.TestCase):
    def test_public_text_inputs(self):
        app = hug.Group()
        calls = []

        @app.get("/hello/{team}")
        def hello(team, name):
            return [team, name]

        @app.post("/hello", examples="name=Ada&count=2&unknown=secret")
        def repeat(name, count: int = 1):
            calls.append(name)
            return name * count

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/hello/hug?name=007").json(), ["hug", "007"])
            self.assertEqual(
                client.post("/hello", json={"name": "Ada", "count": 2}).json(), "AdaAda"
            )
            self.assertEqual(
                client.post("/hello", data={"name": "Grace"}).json(), "Grace"
            )
            self.assertEqual(
                client.post("/hello?name=foo", json={"name": "bar"}).status_code, 400
            )
            self.assertEqual(
                client.get("/hello/hug?team=no&name=test").status_code, 400
            )
            self.assertEqual(client.get("/hello/hug").status_code, 400)
        media = app.openapi()["paths"]["/hello"]["post"]["requestBody"]["content"][
            "application/json"
        ]
        self.assertEqual(
            media["examples"]["example"]["value"], {"name": "Ada", "count": 2}
        )
        self.assertEqual(calls, ["Ada", "Grace"])

    def test_reserved_inputs(self):
        app = hug.Group()

        @app.get("/identity")
        def identity(hug_user):
            return hug_user

        for client in (hug.TestClient, hug.test.Client):
            with self.assertRaisesRegex(ValueError, "hug_user"), client(app):
                self.fail("Reserved parameter exposed")

    def test_local_timeout_and_public_field(self):
        app = hug.Group()

        @app.get("/status")
        def status(timeout: int, request):
            return [request.path, timeout]

        client = use.Local(app)
        self.assertEqual(
            client.get("status", timeout=2, fields={"timeout": 3}).data, ["/status", 3]
        )
        with self.assertRaises(ValueError):
            client.get("status", timeout=0, fields={"timeout": 3})

    def test_document_and_status(self):
        app = hug.Group()
        calls = []

        @app.post("/test")
        def post(body):
            calls.append(body)
            if body == {}:
                return hug.Response(body, status=400)
            return body.get("nested", body)

        with hug.TestClient(app) as c:
            value = {
                "nested": [1, None, {"ok": True}],
                "id": 2**64 + 1,
                "negative": -(2**63) - 1,
            }
            self.assertEqual(c.post("/test", json=value).json(), value["nested"])
            self.assertEqual(c.post("/test", data={"x": "abc"}).json(), {"x": "abc"})
            self.assertEqual(c.post("/test", json={}).status_code, 400)
            for media, data in [
                ("application/json", b'{"x":1,"x":2}'),
                ("application/x-www-form-urlencoded", b"x=a&x=b"),
            ]:
                self.assertEqual(
                    c.post(
                        "/test", content=data, headers={"content-type": media}
                    ).status_code,
                    400,
                )
            self.assertEqual(c.post("/test?response=ok", json=value).status_code, 400)
            self.assertEqual(c.post("/test?body=ok", json=value).status_code, 400)
        self.assertEqual(calls, [value, {"x": "abc"}, {}])

    def test_explicit_examples_win(self):
        app = hug.Group()

        @app.post(
            "/one",
            examples="name=short",
            request_examples={"full": {"name": "explicit"}},
        )
        def one(name):
            return name

        content = app.openapi()["paths"]["/one"]["post"]["requestBody"]["content"]
        self.assertEqual(list(content["application/json"]["examples"]), ["full"])

    def test_raw_bytes_and_redirects(self):
        app = hug.Group()
        called = []

        @app.get("/download")
        def download() -> bytes:
            return b"\xff\x00"

        @app.get("/proxy")
        def proxy():
            return b"abc"

        @app.get("/old")
        def old():
            return hug.redirect("/proxy", status=302)

        @app.get("/invalid")
        def invalid():
            return lambda: called.append(True)

        with hug.TestClient(app) as client:
            for path, body in [("/proxy", b"abc"), ("/download", b"\xff\x00")]:
                result = client.get(path)
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.content, body)
                self.assertEqual(
                    result.headers["content-type"], "application/octet-stream"
                )
            self.assertEqual(client.get("/invalid").status_code, 500)
        self.assertFalse(called)
        result = hug.test.get(app, "/old")
        self.assertEqual(result.status_code, 302)
        self.assertEqual(result.headers_dict["location"], "/proxy")

    def test_repeated_arguments(self):
        app = hug.Group()

        @app.cli()
        def add(numbers: list = None):  # noqa: RUF013 - unchanged Hug 2 example
            return sum(int(number) for number in numbers)

        @app.cli()
        def named(*, numbers: list[int]):
            return sum(numbers)

        self.assertEqual(hug.test.cli(add, 1, 2, 3, api=app), 6)
        self.assertEqual(hug.test.cli(add, numbers=[1, 2, 3], api=app), 6)
        self.assertIsInstance(hug.test.cli(named, 1, 2, 3, api=app), ValueError)

    def test_native_challenge_before_field_errors(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "auth_demo.py").write_text(
                """import hug
@hug.get("/private", requires=hug.auth.bearer(lambda token: token=="fixture"))
def private(count: int):
    return count
""",
                encoding="utf8",
            )
            with server(root, "auth_demo.py", api=True) as host:
                client = use.HTTP("http://" + host)
                for fields in ({}, {"count": 3}):
                    denial = client.get("private", **fields)
                    self.assertEqual(denial.status_code, 401)
                    self.assertEqual(denial.headers["www-authenticate"], "Bearer")
                    self.assertNotIn("count", str(denial.data))
                headers = {"Authorization": "Bearer fixture"}
                self.assertEqual(
                    client.get("private", headers=headers).status_code, 400
                )
                self.assertEqual(
                    client.get("private", headers=headers, count=3).data, 3
                )

    def test_launch_and_consume(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "demo.py").write_text(
                "import hug\n@hug.post()\ndef echo(name): return name\n",
                encoding="utf8",
            )
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = str(sock.getsockname()[1])
            with server(
                root, "demo.py", api=True, api_options=["--port", port]
            ) as host:
                self.assertEqual(host, "127.0.0.1:" + port)
                busy = subprocess.run(
                    [HUG, "serve", "demo.py", "-p", port],
                    cwd=root,
                    check=False,
                    capture_output=True,
                    timeout=10,
                )
                self.assertNotEqual(busy.returncode, 0)
                self.assertIn(host.encode(), busy.stderr)
                self.assertNotIn(b"Traceback", busy.stderr)
                client = use.HTTP("http://" + host, timeout=5)
                self.assertEqual(
                    client.post("echo", name="Ada", timeout=(1, 3)).data, "Ada"
                )
                self.assertEqual(client.timeout, 5)
                with self.assertRaises(ValueError):
                    client.post("echo", timeout=(1, 0))
                self.assertEqual(
                    client.post("echo", query_params={"name": "Grace"}).data, "Grace"
                )
                with self.assertRaisesRegex(ValueError, "once"):
                    client.post("echo", name="A", query_params={"name": "B"})
            invalid = subprocess.run(
                [HUG, "serve", "demo.py", "-p", "65536"],
                cwd=root,
                check=False,
                capture_output=True,
                timeout=10,
            )
            self.assertNotEqual(invalid.returncode, 0)
            self.assertIn(b"65535", invalid.stderr)
