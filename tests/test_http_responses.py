"""Exercise projected response envelopes through the installed HTTP worker."""

import json
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace

from hug._projection import ProjectionError
from hug._response import FileResponse, Response, compile_response, redirect
from test_runtime import server

APP = """
from dataclasses import dataclass
import hug
from hug._response import FileResponse, Response, redirect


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

    def request(self, path, body=None):
        conn = HTTPConnection(self.host, timeout=5)
        try:
            conn.request(
                "POST" if body else "GET",
                path,
                json.dumps(body) if body else None,
                {"Content-Type": "application/json"},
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


class Contracts(unittest.TestCase):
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
