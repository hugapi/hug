"""Compare application documentation with actual protected native routes."""

import json
import unittest
from collections.abc import Iterator
from dataclasses import dataclass

import hug


@dataclass
class Item:
    stock: int
    _editor: str


@dataclass
class Problem:
    message: str
    _trace: str


class ApplicationOpenAPI(unittest.TestCase):
    def test_names_locations_auth_and_response_projection(self):
        calls = []

        def identify(request):
            calls.append("provider")
            raise PermissionError

        items = hug.Group(prefix="/items", tags=("Stock",))
        auth = {"Staff": {"type": "http", "scheme": "bearer"}}

        @items.get("/{sku}", provide={"_user": identify}, security=auth)
        def read(sku: int, *, _user) -> Item:
            calls.append("read")
            return Item(5, _user)

        @items.put(
            "/{sku}",
            inputs={
                "trace": ("header", "X-Trace"),
                "branch": ("cookie", "office"),
                "quiet": ("query", "silent"),
            },
            operation_id="save_item",
            status=201,
            responses={404: Problem},
        )
        @hug.example(sku=7, stock=10, trace="a", branch="west", quiet=True)
        def store(
            sku: int, stock: int, trace: str, branch: str, quiet: bool
        ) -> hug.Response[Item]:
            """Save the inventory.
            >>> never_publish()
            """
            calls.append((sku, stock, trace, branch, quiet))
            if sku == 0:
                return hug.Response(Problem("Missing", "internal"), status=404)
            return hug.Response(Item(stock, "internal"), status=201)

        @items.delete("/{sku}", status=204)
        def remove(sku: int) -> None:
            calls.append("delete")

        @items.cli("inventory")
        def command():
            calls.append("command")

        app = hug.Group(title="Warehouse", version="2")
        app.include(items, prefix="/v1")
        doc = hug.openapi(app)
        self.assertEqual(doc["info"], {"title": "Warehouse", "version": "2"})
        self.assertEqual(list(doc["paths"]), ["/v1/items/{sku}"])
        ops = doc["paths"]["/v1/items/{sku}"]
        self.assertEqual(list(ops), ["get", "put", "delete"])
        self.assertEqual(ops["get"]["security"], [{"Staff": []}])
        self.assertEqual(doc["components"]["securitySchemes"], auth)
        self.assertNotIn("content", ops["delete"]["responses"]["204"])
        put = ops["put"]
        self.assertEqual(put["operationId"], "save_item")
        self.assertEqual(put["tags"], ["Stock"])
        self.assertEqual(
            [(p["in"], p["name"]) for p in put["parameters"]],
            [
                ("path", "sku"),
                ("header", "X-Trace"),
                ("cookie", "office"),
                ("query", "silent"),
            ],
        )
        media = put["requestBody"]["content"]["application/json"]
        self.assertEqual(media["schema"]["required"], ["stock"])
        self.assertEqual(media["examples"]["case1"]["value"], {"stock": 10})
        for private in ("_editor", "_user", "_trace", "never_publish", "internal"):
            self.assertNotIn(private, json.dumps(doc))

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/openapi.json").json(), doc)
            self.assertEqual(client.get("/docs").status_code, 200)
            self.assertEqual(client.get("/redoc").status_code, 200)
            self.assertEqual(calls, [])
            self.assertEqual(client.get("/v1/items/7").status_code, 403)
            for sku, code, field in [(7, 201, "stock"), (0, 404, "message")]:
                reply = client.put(
                    f"/v1/items/{sku}?silent=true",
                    headers={"X-Trace": "a"},
                    cookies={"office": "west"},
                    json={"stock": 10},
                )
                self.assertEqual(reply.status_code, code, reply.text)
                self.assertEqual(list(reply.json()), [field])
                result = put["responses"][str(code)]["content"]["application/json"]
                self.assertEqual(result["schema"]["required"], [field])
                self.assertEqual(calls[-1], (sku, 10, "a", "west", True))

    def test_same_record_on_an_alternate_status_keeps_selection(self):
        @dataclass
        class Stock:
            count: int
            editor: str

        app = hug.Group()

        @app.put("/stock", include=["count"], status=201, responses={200: Stock})
        def store() -> hug.Response[Stock]:
            return hug.Response(Stock(3, "internal"), status=200)

        with hug.TestClient(app) as client:
            document = client.get("/openapi.json").json()
            self.assertNotIn("editor", json.dumps(document))
            responses = document["paths"]["/stock"]["put"]["responses"]
            for status in ("200", "201"):
                schema = responses[status]["content"]["application/json"]["schema"]
                self.assertEqual(schema["required"], ["count"])
            self.assertEqual(client.put("/stock", json={}).json(), {"count": 3})

    def test_stream_input_documentation_and_snapshot(self):
        app = hug.Group()
        scheme = {"Api": {"type": "apiKey", "in": "header", "name": "X-Key"}}

        @app.stream("/lines", security=scheme, inputs={"batch": ("header", "X-Batch")})
        def lines(batch: int) -> Iterator[int]:
            yield batch

        scheme["Api"]["name"] = "Changed"
        with hug.TestClient(app) as client:
            doc = client.get("/openapi.json").json()
            self.assertEqual(
                doc["components"]["securitySchemes"]["Api"]["name"], "X-Key"
            )
            response = client.get("/lines", headers={"X-Batch": "3"})
            self.assertEqual(response.text, "3\n")
            self.assertEqual(client.get("/lines?batch=3").status_code, 400)
        with self.assertRaisesRegex(TypeError, "Unknown stream"):
            app.stream("/elsewhere", status=202)
        with self.assertRaises(TypeError):
            hug.Group(tags="Stock")

    def test_sse_item_schema_and_framing(self):
        app = hug.Group(openapi_url="/spec")
        calls = []

        @app.stream("/feed", format="sse", include=["message"])
        def feed() -> Iterator[Problem]:
            calls.append("run")
            yield Problem("one\r\n\nevent: injected", "private")
            yield Problem("café", "private")

        with hug.TestClient(app) as client:
            op = client.get("/spec").json()["paths"]["/feed"]["get"]
            self.assertEqual(calls, [])
            content = op["responses"]["200"]["content"]
            self.assertEqual(list(content), ["text/event-stream"])
            media = content["text/event-stream"]
            self.assertEqual(media["x-hug-item-schema"]["required"], ["message"])
            self.assertNotIn("_trace", json.dumps(op))
            response = client.get("/feed")
            self.assertEqual(response.headers.get_content_type(), "text/event-stream")
            self.assertEqual(
                response.text,
                'data: {"message":"one\\r\\n\\nevent: injected"}\n\n'
                'data: {"message":"café"}\n\n',
            )
            self.assertEqual(calls, ["run"])

    def test_typed_sse_and_binary_contracts(self):
        app = hug.Group()
        event = hug.ServerSentEvent(
            Problem("one\nline", "private"), event="訂單", id="", retry=500
        )
        chunk = b"\xff" * 65536

        @app.stream("/feed", format="sse", heartbeat=15, include=["message"])
        def feed() -> Iterator[hug.ServerSentEvent[Problem]]:
            yield event

        @app.stream("/media", format="binary")
        def media() -> Iterator[bytes]:
            yield chunk

        paths = hug.openapi(app)["paths"]
        sse = paths["/feed"]["get"]["responses"]["200"]["content"]["text/event-stream"]
        self.assertEqual(sse["x-hug-item-schema"]["required"], ["message"])
        self.assertEqual(sse["x-hug-sse-fields"], ["event", "id", "retry"])
        self.assertEqual(sse["x-hug-heartbeat-seconds"], 15)
        binary = paths["/media"]["get"]["responses"]["200"]["content"]
        self.assertEqual(
            binary["application/octet-stream"]["schema"]["format"], "binary"
        )
        with hug.TestClient(app) as client:
            self.assertEqual(
                client.get("/feed").text,
                'event: 訂單\nid: \nretry: 500\ndata: {"message":"one\\nline"}\n\n',
            )
            for metadata in (
                {"event": "private\ndata: injected"},
                {"id": "private\r"},
                {"id": "private\0"},
                {"event": 1},
                {"retry": -1},
                {"retry": True},
                {"retry": 1.2},
                {"id": "a" * 65530},
            ):
                event = hug.ServerSentEvent(Problem("private", "private"), **metadata)
                response = client.get("/feed")
                self.assertEqual(response.status_code, 500)
                self.assertNotIn(b"private", response.content)
            self.assertEqual(client.get("/media").content, chunk)
            for chunk in (b"x" * 65537, b"", bytearray(b"private"), "private"):
                response = client.get("/media")
                self.assertEqual(response.status_code, 500)
                self.assertNotIn(b"private", response.content)

    def test_stream_format_must_match_the_annotation(self):
        for register in (hug.stream, hug.Group().stream):
            for interval in (0, -1, True, float("nan"), float("inf"), "never"):
                with self.assertRaisesRegex(ValueError, "heartbeat"):
                    register("/feed", format="sse", heartbeat=interval)
            with self.assertRaisesRegex(ValueError, "heartbeat"):
                register("/feed", format="binary", heartbeat=5)
        for mode, item in (
            ("binary", int),
            ("ndjson", bytes),
            ("ndjson", hug.ServerSentEvent[str]),
            ("sse", hug.ServerSentEvent),
        ):
            app = hug.Group()

            @app.stream("/feed", format=mode)
            def feed() -> Iterator[item]:
                raise AssertionError("never execute while planning")
                yield

            with self.assertRaisesRegex(TypeError, "binary|ServerSentEvent"):
                hug.openapi(app)

    def test_configurable_static_documents_and_denial(self):
        app = hug.Group(openapi_url="/spec", docs_url="/explore", redoc_url=None)

        @app.stream("/rows")
        def rows() -> Iterator[Item]:
            raise AssertionError("never execute during discovery")
            yield

        with hug.TestClient(app) as client:
            for path in ("/docs", "/redoc", "/openapi.json"):
                self.assertEqual(client.get(path).status_code, 404)
            result = client.get("/spec").json()["paths"]["/rows"]["get"]["responses"][
                "200"
            ]
            media = result["content"]["application/x-ndjson"]
            self.assertEqual(media["x-hug-item-schema"]["required"], ["stock"])
            self.assertEqual(client.post("/spec").status_code, 405)
            self.assertEqual(
                client.get(
                    "/explore", headers={"Origin": "https://example.invalid"}
                ).status_code,
                403,
            )
            page = client.get("/explore")
            self.assertEqual(page.status_code, 200)
            self.assertIn("/spec", page.text)
            self.assertIn("connect-src 'self'", page.headers["Content-Security-Policy"])
            self.assertNotEqual(page.text, client.get("/explore").text)

        private = hug.Group(docs=False)
        private.include(app)
        with hug.TestClient(private) as client:
            for path in ("/docs", "/redoc", "/openapi.json", "/spec", "/explore"):
                self.assertEqual(client.get(path).status_code, 404)
        self.assertIn("/rows", hug.openapi(private)["paths"])

    def test_documents_own_fixed_paths_alongside_a_root_capture(self):
        app = hug.Group()
        calls = []

        @app.get("/{slug}")
        @app.post("/{slug}")
        def read(slug: str) -> str:
            calls.append(slug)
            return slug

        with hug.TestClient(app) as client:
            paths = client.get("/openapi.json").json()["paths"]
            self.assertEqual(set(paths["/{slug}"]), {"get", "post"})
            for path in ("/docs", "/redoc", "/openapi.json"):
                self.assertEqual(client.get(path).status_code, 200)
                self.assertEqual(client.post(path, json={}).status_code, 405)
                self.assertEqual(
                    client.get(
                        path, headers={"Origin": "https://other.invalid"}
                    ).status_code,
                    403,
                )
            self.assertEqual(calls, [])
            self.assertEqual(client.get("/news").json(), "news")
            self.assertEqual(calls, ["news"])

    def test_collisions_fail_before_execution(self):
        app = hug.Group()

        @app.get("/docs")
        def custom():
            raise AssertionError

        with (
            self.assertRaisesRegex(ValueError, "Documentation path /docs conflicts"),
            hug.TestClient(app),
        ):
            self.fail("conflicting documentation was served")

        app = hug.Group()

        @app.get("/first", operation_id="get_second")
        @app.get("/second")
        def ambiguous():
            raise AssertionError

        with self.assertRaisesRegex(ValueError, "Duplicate operation ID"):
            hug.openapi(app)


class BodyRecords(unittest.TestCase):
    def test_bare_dataclass_and_list_share_the_named_binder(self):
        @dataclass
        class Stock:
            count: int
            _private: int = 3

        app = hug.Group()
        seen = []

        @app.put("/items/{sku}", inputs={"item": ("body", ""), "dry": ("query", "dry")})
        def update(sku: int, item: Stock, dry: bool = False) -> Stock:
            seen.append((sku, item, dry))
            return item

        @app.post("/batch", inputs={"items": ("body", "")})
        def batch(items: list[Stock]) -> list[Stock]:
            return items

        with hug.TestClient(app) as client:
            self.assertEqual(
                client.put("/items/2?dry=true", json={"count": 4}).json(), {"count": 4}
            )
            for invalid in (
                {"count": "four"},
                {"count": 4, "_private": 1},
                {"item": {"count": 3}},
                [],
                None,
            ):
                self.assertEqual(client.put("/items/2", json=invalid).status_code, 400)
            self.assertEqual(seen, [(2, Stock(4), True)])
            self.assertEqual(
                client.post("/batch", json=[{"count": 2}]).json(), [{"count": 2}]
            )
            doc = client.get("/openapi.json").json()
            request = doc["paths"]["/items/{sku}"]["put"]["requestBody"]
            self.assertEqual(
                list(request["content"]["application/json"]["schema"]["properties"]),
                ["count"],
            )
            self.assertNotIn("_private", json.dumps(doc))
