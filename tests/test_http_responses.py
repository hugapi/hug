"""Exercise projected response envelopes through the installed HTTP worker."""

import json
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace

from hug._projection import ProjectionError
from hug._response import compile_response

import hug
from hug import FileResponse, Response, redirect
from test_runtime import server

APP = """
from dataclasses import dataclass
import hug
from hug import FileResponse, Response, redirect


@dataclass
class Item:
    sku: str
    count: int
    _owner: str


@dataclass
class Internal(Item):
    costs: int


@hug.post("/items", include=["sku"])
@hug.ensure(lambda result: result == {"sku": "a"})
def create(sku: str) -> Response[Item]:
    return Response(Internal(sku, 20, "private", 700), status=201,
                    headers={"Location": "/items/" + sku})


@hug.get("/result")
async def result(mode: str):
    if mode == "denied":
        raise PermissionError("private")
    if mode == "failed":
        raise RuntimeError("private")
    if mode == "redirect":
        return redirect("/items/a", status=303)
    if mode == "text":
        return Response("café", media_type="text/plain; charset=utf-8")
    if mode == "error":
        return Response({"reason": "missing", "_cause": "private"},
                        media_type="application/problem+json", status=404)
    if mode == "ordinary":
        return (201, {"location": "/private"}, "json", "value")
    if mode == "invalid":
        return Response("private", status=204)
    if mode == "header":
        return Response("private", headers={"X-Test": "value\\r\\nX-Bad: injected"})
    return Response(status=int(mode), headers={"ETag": '"123"'})


@hug.get("/file")
def download() -> FileResponse:
    return FileResponse("selected.bin", filename="café.bin")


@hug.get("/bad")
def bad() -> Response[Item]:
    return Response(Item("private", "invalid", "private"), status=201,
                    headers={"Location": "/private"})
"""


class SocketResponses(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "app.py").write_text(APP, encoding="utf-8")
        self.host = self.enterContext(server(self.root, "app.py", dev=True))

    def request(self, path, body=None, *, headers=None):
        conn = HTTPConnection(self.host, timeout=5)
        try:
            conn.request(
                "POST" if body else "GET",
                path,
                json.dumps(body) if body else None,
                {"Content-Type": "application/json", **(headers or {})},
            )
            with conn.getresponse() as response:
                return response.status, response.headers, response.read()
        finally:
            conn.close()

    def test_creation_and_invalid_request(self):
        status, headers, data = self.request("/items", {"sku": "a"})
        self.assertEqual(status, 201)
        self.assertEqual(headers["Location"], "/items/a")
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(json.loads(data), {"sku": "a"})
        self.assertEqual(self.request("/items", {"sku": 2})[0], 400)

    def test_no_content_and_redirect(self):
        for code in (204, 205, 304):
            status, headers, data = self.request(f"/result?mode={code}")
            self.assertEqual((status, data), (code, b""))
            self.assertEqual(headers["ETag"], '"123"')
            self.assertNotIn("Content-Type", headers)
        status, headers, data = self.request("/result?mode=redirect")
        self.assertEqual((status, headers["Location"], data), (303, "/items/a", b""))

    def test_media_types_and_ordinary_tuple(self):
        status, headers, data = self.request("/result?mode=text")
        self.assertEqual((status, data.decode()), (200, "café"))
        self.assertEqual(headers["Content-Type"], "text/plain; charset=utf-8")
        status, headers, data = self.request("/result?mode=error")
        self.assertEqual((status, json.loads(data)), (404, {"reason": "missing"}))
        self.assertEqual(headers["Content-Type"], "application/problem+json")
        status, headers, data = self.request("/result?mode=ordinary")
        self.assertEqual((status, json.loads(data)[0]), (200, 201))
        self.assertNotIn("Location", headers)

    def test_no_partial_metadata_or_data_on_failure(self):
        for path, body, expected in (
            ("/bad", None, 500),
            ("/items", {"sku": "b"}, 500),
            ("/result?mode=denied", None, 403),
            ("/result?mode=failed", None, 500),
            ("/result?mode=invalid", None, 500),
            ("/result?mode=header", None, 500),
            ("/file", None, 500),
        ):
            with self.subTest(path=path):
                status, headers, data = self.request(path, body)
                self.assertEqual(status, expected)
                self.assertNotIn("Location", headers)
                self.assertNotIn("X-Bad", headers)
                self.assertNotIn(b"private", data)
                self.assertNotIn(b"selected.bin", data)

    def test_binary_download(self):
        (self.root / "selected.bin").write_bytes(b"\x00\xffhello")
        status, headers, data = self.request("/file")
        self.assertEqual((status, data), (200, b"\x00\xffhello"))
        self.assertEqual(headers["Content-Type"], "application/octet-stream")
        self.assertEqual(
            headers["Content-Disposition"], "attachment; filename*=UTF-8''caf%C3%A9.bin"
        )
        self.assertEqual(headers["Accept-Ranges"], "bytes")
        status, headers, data = self.request("/file", headers={"Range": "bytes=1-3"})
        self.assertEqual((status, data), (206, b"\xffhe"))
        self.assertEqual(headers["Content-Length"], "3")
        self.assertEqual(headers["Content-Range"], "bytes 1-3/7")
        status, headers, data = self.request("/file", headers={"Range": "bytes=7-"})
        self.assertEqual((status, data), (416, b""))
        self.assertEqual(headers["Content-Range"], "bytes */7")


class Guide(unittest.TestCase):
    def test_inventory_walkthrough(self):
        import re

        guide = Path(__file__).resolve().parents[1] / "docs/http-responses.md"
        code = re.findall(
            r"```python\n(.*?)```", guide.read_text(encoding="utf-8"), re.DOTALL
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "app.py").write_text("\n".join(code), encoding="utf-8")
            with server(root, "app.py", dev=True) as host:
                conn = HTTPConnection(host, timeout=5)
                try:
                    for method, path, expected in (
                        ("POST", "/items", 201),
                        ("POST", "/items", 409),
                        ("GET", "/items/7", 200),
                        ("DELETE", "/items/7", 204),
                        ("GET", "/items/7", 404),
                        ("GET", "/latest", 307),
                        ("GET", "/note", 200),
                    ):
                        body = '{"sku":7,"count":2}' if method == "POST" else None
                        conn.request(
                            method, path, body, {"Content-Type": "application/json"}
                        )
                        with conn.getresponse() as result:
                            data = result.read()
                            self.assertEqual(result.status, expected, data)
                            self.assertNotIn(b"_revision", data)
                            if expected == 201:
                                self.assertEqual(result.headers["Location"], "/items/7")
                                self.assertEqual(
                                    json.loads(data), {"sku": "7", "count": 2}
                                )
                finally:
                    conn.close()


class Contracts(unittest.TestCase):
    def test_public_client_projects_status_specific_contracts(self):
        from dataclasses import dataclass

        @dataclass
        class Item:
            name: str
            cost: int
            _key: str

        @dataclass
        class Problem:
            reason: str
            _detail: str

        app = hug.Group()

        @app.put(
            "/items/{sku}",
            status=201,
            include=["name"],
            responses={200: Item, 404: Problem, 304: None},
        )
        def replace(sku: str) -> Response[Item]:
            if sku == "existing":
                return Response(Item(sku, 200, "private"), status=200)
            if sku == "missing":
                return Response(Problem("missing", "private"), status=404)
            if sku == "unchanged":
                return Response(status=304)
            if sku == "wrong":
                return Response({"reason": "private"}, status=404)
            return Response(
                Item(sku, 200, "private"), headers={"Location": f"/items/{sku}"}
            )

        @app.delete("/items/{sku}", status=204)
        def remove(sku: str) -> None:
            pass

        self.assertEqual(replace("abc").body.cost, 200)
        with hug.TestClient(app) as client:
            created = client.put("/items/abc", json={})
            self.assertEqual(created.status_code, 201)
            self.assertEqual(created.headers["Location"], "/items/abc")
            self.assertEqual(created.json(), {"name": "abc"})
            existing = client.put("/items/existing", json={})
            self.assertEqual(existing.status_code, 200)
            self.assertEqual(existing.json(), {"name": "existing"})
            missing = client.put("/items/missing", json={})
            self.assertEqual(missing.status_code, 404)
            self.assertEqual(missing.json(), {"reason": "missing"})
            unchanged = client.put("/items/unchanged", json={})
            self.assertEqual((unchanged.status_code, unchanged.content), (304, b""))
            invalid = client.put("/items/wrong", json={})
            self.assertEqual(invalid.status_code, 500)
            self.assertNotIn(b"private", invalid.content)
            deleted = client.delete("/items/abc")
            self.assertEqual((deleted.status_code, deleted.content), (204, b""))

    def test_temporary_download_finishes_inside_async_provider(self):
        from contextlib import asynccontextmanager

        events = []

        @asynccontextmanager
        async def prepare(request):
            if request.authorization != "permitted":
                raise PermissionError
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "report.csv"
                path.write_bytes(b"sku,count\n42,3\n")
                events.append("opened")
                try:
                    yield path
                finally:
                    events.append("closed")

        app = hug.Group()

        @app.get("/report", provide={"_path": prepare})
        async def report(*, _path) -> FileResponse:
            events.append("called")
            return FileResponse(_path, media_type="text/csv")

        with hug.TestClient(app) as client:
            denied = client.get("/report")
            self.assertEqual(denied.status_code, 403)
            self.assertNotIn("Content-Disposition", denied.headers)
            self.assertEqual(events, [])
            response = client.get("/report", headers={"Authorization": "permitted"})
            self.assertEqual(events, ["opened", "called", "closed"])
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, b"sku,count\n42,3\n")
            self.assertEqual(response.headers["Content-Type"], "text/csv")

    def test_range_selection_runs_after_authorization_and_whole_file_checks(self):
        app = hug.Group()
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "example"
        path.write_bytes(b"abcdef")

        def allow(request):
            if request.authorization != "ok":
                raise PermissionError
            return str(path)

        @app.get("/file", provide={"_path": allow}, auto_head=True)
        @hug.ensure(lambda result: result == b"abcdef")
        def report(*, _path) -> FileResponse:
            return FileResponse(_path, headers={"ETag": '"v1"'})

        @app.get("/bytes")
        def ordinary() -> Response[bytes]:
            return Response(b"abcdef")

        operation = hug.openapi(app)["paths"]["/file"]["get"]
        self.assertEqual(
            {p["name"] for p in operation["parameters"]}, {"Range", "If-Range"}
        )
        for status in ("206", "416"):
            self.assertIn("Content-Range", operation["responses"][status]["headers"])
        with hug.TestClient(app) as client:
            denied = client.get("/file", headers={"Range": "bytes=100-"})
            self.assertEqual(denied.status_code, 403)
            self.assertNotIn("Content-Range", denied.headers)
            head = client.head(
                "/file", headers={"Authorization": "ok", "Range": "bytes=2-3"}
            )
            self.assertEqual((head.status_code, head.content), (200, b""))
            self.assertNotIn("Content-Range", head.headers)
            self.assertEqual(head.headers["Accept-Ranges"], "bytes")
            full = client.get("/bytes", headers={"Range": "bytes=1-2"})
            self.assertEqual((full.status_code, full.content), (200, b"abcdef"))
            for value, expected in (
                ("bytes=2-", b"cdef"),
                ("bytes=-2", b"ef"),
                ("bytes=2-99", b"cdef"),
                ("bytes=-99", b"abcdef"),
                ("bytes=5-5", b"f"),
                ("bytes=-0", b""),
                ("bytes=9999999999999999999999999-", b""),
            ):
                fields = {"Range": value, "Authorization": "ok", "If-Range": '"v1"'}
                response = client.get("/file", headers=fields)
                self.assertEqual(response.status_code, 206 if expected else 416)
                self.assertEqual(response.content, expected)
            for value, tag in (
                ("bytes=1-2", '"old"'),
                ("bytes=1-2", 'W/"v1"'),
                ("items=0-2", '"v1"'),
                ("bytes=3-2", '"v1"'),
                ("bytes=+1-2", '"v1"'),
                ("bytes=abc", '"v1"'),
                ("bytes=0-1,4-5", '"v1"'),
            ):
                fields = {"Range": value, "Authorization": "ok", "If-Range": tag}
                full = client.get("/file", headers=fields)
                self.assertEqual((full.status_code, full.content), (200, b"abcdef"))
            path.write_bytes(b"private")
            failed = client.get(
                "/file", headers={"Authorization": "ok", "Range": "bytes=0-2"}
            )
            self.assertEqual(failed.status_code, 500)
            self.assertNotIn("Content-Range", failed.headers)

    def test_alternatives_cannot_replace_default_contract(self):
        for status in (200, "404", 600, True):
            binding = SimpleNamespace(status=200, responses={status: dict})
            with self.assertRaises(ProjectionError):
                compile_response(Response[int], None, None, binding)

    def test_default_status_and_alternate_error(self):
        binding = SimpleNamespace(status=201, responses={409: dict[str, str]})
        finish = compile_response(Response[int], None, None, binding)
        self.assertEqual(finish(2, (), {})[0], 201)
        problem = Response({"reason": "taken", "_id": "private"}, status=409)
        self.assertEqual(finish(problem, (), {})[-1], {"reason": "taken"})
        with self.assertRaises(ProjectionError):
            finish(Response({"reason": 4}, status=409), (), {})

    def test_invalid_envelopes(self):
        finish = compile_response(Response, None, None, None)
        for value in (
            Response(status=True),
            Response(status=103),
            Response(status=600),
            Response(headers={"Content-Length": "20"}),
            Response(headers={"Transfer-Encoding": "chunked"}),
            Response(headers={"Connection": "close"}),
            Response(headers={"X": "a", "x": "b"}),
            Response(headers={"invalid name": "a"}),
            Response(headers={"X": "a\nb"}),
            Response({}, media_type="text/plain"),
            Response("hi", media_type="text/plain\n"),
            Response(b"private", media_type="application/json"),
            FileResponse("unused", filename="../private"),
        ):
            with self.subTest(value=value), self.assertRaises(ProjectionError):
                finish(value, (), {})
        with self.assertRaises(ValueError):
            redirect("/items", status=200)

    def test_download_size_and_contract(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "large"
            with path.open("wb") as data:
                data.truncate(16 * 1024 * 1024 + 1)
            finish = compile_response(FileResponse, None, None, None)
            with self.assertRaisesRegex(ProjectionError, "16 MiB"):
                finish(FileResponse(path), (), {})
            finish = compile_response(Response[str], None, None, None)
            with self.assertRaisesRegex(ProjectionError, "Declare FileResponse"):
                finish(FileResponse(path), (), {})

    def test_alternate_wrappers_cannot_widen_selected_record(self):
        from dataclasses import dataclass

        @dataclass
        class Base:
            sku: str
            cost: int

        @dataclass
        class Item(Base):
            name: str

        @dataclass
        class Internal(Item):
            wholesale: int

        @dataclass
        class Wrapper:
            item: Item

        for alternate in (
            list,
            tuple,
            dict,
            Item | None,
            dict[str, Item],
            tuple[Item, ...],
            Base,
            Internal,
            Wrapper,
        ):
            app = hug.Group()

            @app.get("/item", include=["sku"], responses={202: alternate})
            def read() -> Item:
                self.fail("Planning must not run the operation.")

            with self.subTest(alternate=alternate):
                with self.assertRaisesRegex(ProjectionError, "selected record"):
                    hug.openapi(app)
                with (
                    self.assertRaisesRegex(ProjectionError, "selected record"),
                    hug.TestClient(app),
                ):
                    self.fail("Unexpected dispatch.")
