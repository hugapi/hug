"""The same multipart bytes cross the in-process, ASGI and native boundaries."""

import asyncio
import json
import tempfile
import threading
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

import hug
from hug.asgi import Application
from test_asgi import HOST, http
from test_runtime import api_request, server

APP = """
import hug

app = hug.Group()

@app.post("/upload", tags=["files"])
def upload(data: hug.UploadFile) -> int:
    return len(data.read())

@app.post("/legacy")
def legacy(body: hug.input_format.upload) -> int:
    return len(body["data"])

@app.post("/big/{item}", max_body_size=90000)
def large(item: int, data: hug.UploadFile) -> int:
    return item + data.size

@app.post("/big/small", max_body_size=120)
def small(data: hug.UploadFile) -> int:
    return data.size

@app.post("/raw", max_body_size=4)
def raw(body: bytes) -> str:
    return body.hex()

@app.post("/form")
def form(count: int) -> int:
    return count + 1

@app.post("/flag")
def flag(b: bool) -> bool:
    return b
"""

MULTIPART = "multipart/form-data; boundary=sample"
END = b"--sample--\r\n"


def part(data, name="data", filename="a.dat"):
    headers = f'--sample\r\nContent-Disposition: form-data; name="{name}"'
    if filename is not None:
        headers += f'; filename="{filename}"\r\nContent-Type: application/octet-stream'
    return headers.encode() + b"\r\n\r\n" + data + b"\r\n"


def cases():
    for size in (3, 52000):
        data = part(b"\xff" * size) + END
        for path in ("/upload", "/legacy"):
            yield path, MULTIPART, data, 200, size
    one = part(b"abc")
    for path in ("/upload", "/legacy"):
        yield path, MULTIPART, one + one + END, 400, None
        yield path, MULTIPART, one, 400, None
        yield path, MULTIPART, one + END + b"x" * 65536, 413, None
    yield "/big/2", MULTIPART, part(b"b" * 80000) + END, 200, 80002
    yield "/big/2", MULTIPART, part(b"b" * 90000) + END, 413, None
    yield "/big/small", MULTIPART, one + END, 413, None
    yield "/raw", "application/json", b"\xff\x00{}", 200, "ff007b7d"
    yield "/raw", "application/octet-stream", b"12345", 413, None
    yield "/form", "application/x-www-form-urlencoded", b"count=2", 200, 3
    yield "/form", "application/x-www-form-urlencoded", b"count=2&count=3", 400, None
    encoded = "application/x-www-form-urlencoded"
    for value in (b"yes", b"on", b"1", b"t", b"T", b"True", b"TRUE", b"true"):
        yield "/flag", encoded, b"b=" + value, 200, True
    for value in (b"0", b"f", b"F", b"False", b"FALSE", b"false", b""):
        yield "/flag", encoded, b"b=" + value, 200, False
    for invalid in (b"b=maybe", b"b=1&b=0", b"b=+t"):
        yield "/flag", encoded, invalid, 400, None
    yield "/flag", "application/json", b'{"b": "1"}', 400, None


def application():
    namespace = {}
    exec(APP, namespace)  # noqa: S102 - fixed fixture shared with the native listener
    return namespace["app"]


class BodyHosts(unittest.IsolatedAsyncioTestCase):
    async def test_asgi_and_client(self):
        app = application()
        bridge = Application(app, host="testserver")
        async with bridge.lifespan():
            with hug.TestClient(app) as client:
                for path, media, body, status, value in cases():
                    with self.subTest(path=path, size=len(body), status=status):
                        response = client.post(
                            path, headers={"Content-Type": media}, content=body
                        )
                        self.assertEqual(response.status_code, status, response.content)
                        result = await http(
                            bridge,
                            {
                                "type": "http.request",
                                "body": body[:9],
                                "more_body": True,
                            },
                            {"type": "http.request", "body": body[9:]},
                            path=path,
                            method="POST",
                            headers=(HOST, (b"content-type", media.encode())),
                        )
                        self.assertEqual(result[0]["status"], status, result)
                        if value is not None:
                            self.assertEqual(json.loads(result[1]["body"]), value)
                            self.assertEqual(response.json(), value)

    def test_native(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text(APP + "\nhug.mount(app)\n")
            with server(root, "app.py", api=True) as host:
                for path, media, body, status, value in cases():
                    with self.subTest(path=path, size=len(body), status=status):
                        result, raw = api_request(
                            host, path, body, **{"Content-Type": media}
                        )
                        self.assertEqual(result, status, raw)
                        if value is not None:
                            self.assertEqual(json.loads(raw), value)

    async def test_disconnect_and_cleanup_after_running_callback(self):
        app = hug.Group()
        opened = []
        entered = threading.Event()
        release = threading.Event()

        @app.post("/slow")
        def slow(data: hug.UploadFile) -> int:
            opened.append(data.file)
            entered.set()
            release.wait(5)
            return data.size

        bridge = Application(app, host="testserver")
        args = {
            "method": "POST",
            "path": "/slow",
            "headers": (HOST, (b"content-type", MULTIPART.encode())),
        }
        message = {"type": "http.request", "body": part(b"x" * 52000) + END}
        async with bridge.lifespan():
            reply = await http(
                bridge,
                message | {"more_body": True},
                {"type": "http.disconnect"},
                **args,
            )
            self.assertFalse(reply)
            self.assertFalse(opened)
            pending = asyncio.create_task(http(bridge, message, **args))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 3))
                pending.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await pending
            finally:
                release.set()
        self.assertTrue(opened[0].closed)


class BodyFields(unittest.TestCase):
    def test_unauthorized_requests_never_spool(self):
        app = hug.Group()
        events = []
        opened = []

        def permit(request):
            events.append("check")
            return request.get_header("X-Office") == "north"

        @asynccontextmanager
        async def access(request):
            events.append("provider")
            if request.authorization != "Bearer reader":
                raise PermissionError
            yield "reader"
            self.assertFalse(opened[-1].closed)
            events.append("cleanup")

        @app.post("/protected", requires=permit, provide={"_actor": access})
        async def store(data: hug.UploadFile, *, _actor) -> int:
            events.append(_actor)
            opened.append(data.file)
            return data.size

        headers = {"content-type": MULTIPART}
        body = part(b"a" * 52000) + END
        with (
            hug.TestClient(app) as client,
            patch(
                "tempfile.SpooledTemporaryFile", wraps=tempfile.SpooledTemporaryFile
            ) as spool,
        ):

            def send():
                return client.post("/protected", headers=headers, content=body)

            self.assertEqual(send().status_code, 403)
            headers["X-Office"] = "north"
            self.assertEqual(send().status_code, 403)
            spool.assert_not_called()
            self.assertEqual(events, ["check", "check", "provider"])
            headers["authorization"] = "Bearer reader"
            self.assertEqual(send().json(), 52000)
            spool.assert_called_once()
            self.assertEqual(events[-4:], ["check", "provider", "reader", "cleanup"])
            self.assertTrue(opened[0].closed)

    def test_boolean_spellings_in_query_and_multipart(self):
        app = hug.Group()

        @app.post("/mixed", inputs={"query": ("query", "query")})
        def mixed(query: bool, flag: bool, data: hug.UploadFile) -> bool:
            return query and flag

        with hug.TestClient(app) as client:
            for query, field, status in (
                ("1", b"true", 200),
                ("true", b"1", 200),
                ("maybe", b"1", 400),
                ("1", b"maybe", 400),
            ):
                result = client.post(
                    f"/mixed?query={query}",
                    headers={"content-type": MULTIPART},
                    content=part(b"a") + part(field, "flag", None) + END,
                )
                self.assertEqual(result.status_code, status)
                if status == 200:
                    self.assertIs(result.json(), True)

    def test_metadata_repetitions_and_cleanup(self):
        app = hug.Group()
        seen = []

        @app.put("/files", inputs={"count": ("query", "n")})
        async def batch(
            count: int,
            files: list[hug.UploadFile],
            labels: list[str],
            cover: hug.UploadFile | None = None,
        ) -> str:
            seen.extend(files)
            self.assertIsNone(cover)
            self.assertEqual(count, 2)
            self.assertEqual(labels, ["a", "b"])
            self.assertEqual(files[0].content_type, "application/octet-stream")
            self.assertEqual(files[0].size, 52000)
            self.assertEqual(files[0].read(2), b"\x00\x00")
            files[0].seek(-1, 2)
            self.assertEqual(files[0].file.read(), b"z")
            return ",".join(item.filename for item in files)

        headers = {"content-type": MULTIPART}
        fields = part(b"a", "labels", None) + part(b"b", "labels", None)
        first = part(b"\0" * 51999 + b"z", "files", "a.dat")
        second = part(b"2", "files", "b.dat")
        with hug.TestClient(app) as client:

            def send(parts):
                return client.put("/files?n=2", content=parts + END, headers=headers)

            self.assertEqual(send(fields + first + second).json(), "a.dat,b.dat")
            self.assertTrue(seen[0].file._rolled)
            self.assertFalse(seen[1].file._rolled)
            self.assertTrue(all(item.file.closed for item in seen))
            for parts in (
                fields,
                first + fields + part(b"3", "count", None),
                part(b"1", "files", None),
                second + part(b"x", "labels"),
                first + fields + part(b"x", "extra"),
            ):
                self.assertEqual(send(parts).status_code, 400)
            self.assertEqual(len(seen), 2)
            self.assertEqual(
                client.put("/files?n=2", json={"files": ["fake"]}).status_code, 415
            )
            op = client.get("/openapi.json").json()["paths"]["/files"]["put"]
            content = op["requestBody"]["content"]
            self.assertEqual(list(content), ["multipart/form-data"])
            schema = content["multipart/form-data"]["schema"]
            self.assertNotIn("cover", schema["required"])
            self.assertEqual(schema["properties"]["files"]["items"]["format"], "binary")

    def test_denial_failure_and_schema(self):
        app = application()
        seen = []

        @app.post("/fail")
        def fail(data: hug.UploadFile) -> int:
            seen.append(data.file)
            if data.size == 1:
                raise PermissionError
            raise RuntimeError("private")

        with hug.TestClient(app) as client:
            for value, status in ((b"x", 403), (b"x" * 52000, 500)):
                result = client.post(
                    "/fail",
                    headers={"content-type": MULTIPART},
                    content=part(value) + END,
                )
                self.assertEqual(result.status_code, status)
                self.assertNotIn(b"private", result.content)
                self.assertTrue(seen[-1].closed)
            paths = client.get("/openapi.json").json()["paths"]
            raw = paths["/raw"]["post"]["requestBody"]
            self.assertEqual(raw["x-hug-max-body-size"], 4)
            self.assertEqual(
                raw["content"]["application/octet-stream"]["schema"]["format"], "binary"
            )

    def test_planning_rejects_ambiguous_declarations(self):
        for limit in (-1, 0, True, 2**27):
            with self.assertRaisesRegex(ValueError, "max_body_size"):
                hug.Group().post("/upload", max_body_size=limit)(lambda: None)
        app = hug.Group()

        @app.post("/raw")
        def mixed(body: bytes, other: int) -> int:
            return other

        with (
            self.assertRaisesRegex(ValueError, "consumes the whole request"),
            hug.TestClient(app),
        ):
            self.fail("unexpected start")
