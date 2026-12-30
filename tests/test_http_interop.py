"""HTTP contracts shared by planning, native dispatch and the ASGI adapter."""

import asyncio
import unittest
from collections.abc import Iterator
from datetime import datetime, timedelta
from importlib.util import find_spec
from typing import Annotated, Literal

import hug
from hug.asgi import Application, StreamingUpload
from test_asgi import HOST, http


class HTTP(unittest.TestCase):
    def test_bodyless_query_and_negotiated_head(self):
        app = hug.Group(auto_head=True)

        @app.post("/search", inputs={"q": ("query", "q")})
        def search(q: str) -> str:
            return q

        @app.get("/note")
        def note() -> str:
            return "Ready"

        @app.head("/explicit", status=204)
        def explicit() -> None:
            pass

        fmt = hug.output_format
        negotiation = fmt.Negotiation(
            {"application/json": fmt.json, "text/plain": fmt.text},
            suffixes={"txt": "text/plain"},
        )
        self.assertNotIn("requestBody", hug.openapi(app)["paths"]["/search"]["post"])
        with hug.TestClient(app, negotiation=negotiation) as client:
            self.assertEqual(client.post("/search?q=yes").json(), "yes")
            self.assertEqual(
                client.request(
                    "HEAD", "/explicit", headers={"Accept": "image/png"}
                ).status_code,
                204,
            )
            for path in ("/note", "/note.txt"):
                reply = client.request("HEAD", path, headers={"Accept": "text/plain"})
                self.assertEqual(reply.headers["Content-Type"], "text/plain")
                self.assertFalse(reply.content)
            self.assertEqual(
                client.request(
                    "HEAD", "/note", headers={"Accept": "image/png"}
                ).status_code,
                406,
            )

    def test_datetime_preserves_offset(self):
        app = hug.Group()

        @app.post("/time")
        def echo(item: datetime) -> datetime:
            return item

        with hug.TestClient(app) as client:
            for suffix in ("Z", "+05:30", ""):
                stamp = "2026-12-29T01:02:03" + suffix
                self.assertEqual(
                    client.post("/time", json={"item": stamp}).json(),
                    datetime.fromisoformat(stamp).isoformat(),
                )
            self.assertEqual(
                client.post("/time", json={"item": "bad"}).status_code, 400
            )


@unittest.skipUnless(find_spec("pydantic"), "Requires Pydantic")
class Models(unittest.TestCase):
    def test_response_and_independent_errors(self):
        from pydantic import BaseModel, ConfigDict, PositiveInt

        class Entry(BaseModel):
            quantity: PositiveInt

        class Display(BaseModel):
            model_config = ConfigDict(str_min_length=3)
            name: str

        app = hug.Group()

        @app.post("/entries", response_model=Display)
        def entries(a: Entry, b: Entry):
            return {"name": "no"}

        op = hug.openapi(app)["paths"]["/entries"]["post"]
        self.assertIn("application/json", op["responses"]["400"]["content"])
        schema = op["responses"]["200"]["content"]["application/json"]["schema"]
        self.assertEqual(schema["properties"]["name"]["minLength"], 3)
        with hug.TestClient(app) as client:

            def submit(n):
                return client.post("/entries", json={k: {"quantity": n} for k in "ab"})

            self.assertEqual(
                [e["field"] for e in submit(0).json()["errors"]],
                ["a.quantity", "b.quantity"],
            )
            self.assertEqual(submit(1).status_code, 500)

    def test_nested_string_limits_and_form_eligibility(self):
        from pydantic import BaseModel, ConfigDict

        class Names(BaseModel):
            model_config = ConfigDict(str_min_length=3)
            title: str | None
            labels: list[str]

        class Nested(BaseModel):
            names: Names

        app = hug.Group()

        @app.post("/nested", response_model=Names)
        def names(payload: Nested):
            return {"title": "x", "labels": []}

        op = hug.openapi(app)["paths"]["/nested"]["post"]
        self.assertNotIn(
            "application/x-www-form-urlencoded", op["requestBody"]["content"]
        )
        schema = op["responses"]["200"]["content"]["application/json"]["schema"]
        self.assertEqual(schema["properties"]["labels"]["items"]["minLength"], 3)
        with hug.TestClient(app) as client:
            data = {"payload": {"names": {"title": None, "labels": ["abc"]}}}
            self.assertEqual(client.post("/nested", json=data).status_code, 500)

    def test_model_sources_and_limits(self):
        from pydantic import BaseModel, Field

        class Page(BaseModel):
            offset: int
            limit: int

        class Filter(BaseModel):
            ids: list[int] = Field(max_length=250)

        app = hug.Group()

        @app.get("/ids")
        def ids(filters: Filter) -> int:
            return len(filters.ids)

        @app.get("/cookie", inputs={"page": ("cookie", "page")})
        @app.get("/header", inputs={"page": ("header", "page")})
        @app.post("/form")
        def page(page: Page) -> int:
            return page.limit + page.offset

        op = hug.openapi(app)["paths"]["/ids"]["get"]
        self.assertEqual(op["parameters"][0]["schema"]["maxItems"], 128)
        with hug.TestClient(app) as client:
            self.assertEqual(
                client.get("/header", headers={"limit": "2", "offset": "1"}).json(), 3
            )
            self.assertEqual(
                client.get("/cookie", headers={"Cookie": "limit=2; offset=1"}).json(), 3
            )
            self.assertEqual(
                client.post(
                    "/form",
                    content=b"offset=1&limit=2",
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                ).json(),
                3,
            )
            self.assertEqual(
                client.get("/ids?" + "&".join(["ids=2"] * 129)).status_code, 400
            )

    def test_json_values(self):
        from pydantic import BaseModel, Field, PositiveInt, RootModel

        class Node(BaseModel):
            code: int
            children: list["Node"] = Field(default_factory=list)

        for hint, value in [
            (Node, {"code": 1, "children": [{"code": 2, "children": []}]}),
            (RootModel[list[PositiveInt]], [2]),
            (dict[str, int], {"a": 1}),
            (set[int], [1]),
            (timedelta, "PT1M"),
            (Literal[1, 2], 2),
            (Annotated[int | None, Field(gt=0)], 2),
            (list[PositiveInt], [1]),
        ]:
            with self.subTest(hint=hint):
                app = hug.Group()

                @app.post("/echo")
                def echo(item: hint) -> hint:
                    return item

                spec = hug.openapi(app)
                if hint is Node:
                    self.assertIn("NodeOutput", spec["components"]["schemas"])
                with hug.TestClient(app) as client:
                    self.assertEqual(
                        client.post("/echo", json={"item": value}).json(), value
                    )


class Streaming(unittest.IsolatedAsyncioTestCase):
    async def test_post(self):
        app = hug.Group()

        @app.stream("/feed/{start}", method="POST")
        def feed(start: int, count: int) -> Iterator[int]:
            yield from range(start, start + count)

        self.assertIn("post", hug.openapi(app)["paths"]["/feed/{start}"])
        bridge = Application(app, host="testserver")
        async with bridge.lifespan():
            messages = asyncio.Queue()
            await messages.put({"type": "http.request", "body": b'{"count":2}'})
            result = []

            async def send(message):
                result.append(message)

            await bridge(
                {
                    "type": "http",
                    "path": "/feed/3",
                    "method": "POST",
                    "headers": [HOST, (b"content-type", b"application/json")],
                },
                messages.get,
                send,
            )
            self.assertEqual(
                [m["body"] for m in result if m.get("more_body")], [b"3\n", b"4\n"]
            )

    async def test_upload(self):
        seen = []

        async def consume(chunks):
            async for part in chunks:
                seen.append(part)

        async def authorize(scope):
            return scope.get("allowed", False)

        protocol = StreamingUpload(consume, authorize=authorize, max_body_size=3)
        app = Application(
            hug.Group(), host="testserver", protocols={"/ingest": protocol}
        )
        first = {"type": "http.request", "body": b"ab", "more_body": True}
        async with app.lifespan():

            async def submit(*messages, allowed=True):
                return await http(
                    app, *messages, path="/ingest", method="POST", allowed=allowed
                )

            self.assertEqual((await submit(first, allowed=False))[0]["status"], 403)
            self.assertFalse(seen)

            def chunks():
                yield first
                self.assertEqual(seen, [b"ab"])
                yield {"type": "http.request", "body": b"c"}

            events = chunks()

            async def receive():
                return next(events)

            sent = []

            async def send(message):
                sent.append(message)

            await app(
                {
                    "type": "http",
                    "method": "POST",
                    "path": "/ingest",
                    "headers": [HOST],
                    "allowed": True,
                },
                receive,
                send,
            )
            self.assertEqual(sent[0]["status"], 204)
            self.assertEqual(seen, [b"ab", b"c"])
            self.assertEqual((await submit(first, first))[0]["status"], 413)
            self.assertEqual(await submit({"type": "http.disconnect"}), [])
