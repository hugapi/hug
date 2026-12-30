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
    def test_python_client_export_preserves_wire_schema(self):
        app = hug.Group()

        @app.get("/items", inputs={"colors": ("header", "X-Color")})
        def items(colors: list[str], counts: list[int]) -> int:
            return len(colors) + len(counts)

        original = hug.openapi(app)
        converted = hug.openapi_for_python_client(original)

        def params(spec):
            return {p["name"]: p for p in spec["paths"]["/items"]["get"]["parameters"]}

        self.assertEqual(params(original)["X-Color"]["schema"]["type"], "array")
        self.assertEqual(params(converted)["X-Color"]["schema"]["type"], "string")
        self.assertEqual(
            params(converted)["X-Color"]["x-hug-array-schema"],
            params(original)["X-Color"]["schema"],
        )
        self.assertEqual(params(original)["counts"], params(converted)["counts"])
        self.assertEqual(hug.openapi_for_python_client(converted), converted)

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

    def test_stream_postconditions_are_rejected_before_dispatch(self):
        app = hug.Group()

        @app.stream("/updates", method="POST")
        @hug.ensure(lambda result: False)
        def updates() -> Iterator[int]:
            yield 1

        with self.assertRaisesRegex(ValueError, "non-streaming"):
            hug.openapi(app)

    def test_ordered_datetimes(self):
        app = hug.Group()

        @app.post("/slot")
        @hug.not_before("start", field="end", message="Check the end.")
        def slot(start: datetime, end: datetime) -> int:
            return 1

        with hug.TestClient(app) as client:
            for end, status in [
                ("10:30+01:00", 400),
                ("11:30+01:00", 200),
                ("11:30", 400),
            ]:
                data = {"start": "2026-01-01T10:00Z", "end": "2026-01-01T" + end}
                self.assertEqual(client.post("/slot", json=data).status_code, status)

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
            data = {"names": {"title": None, "labels": ["abc"]}}
            self.assertEqual(client.post("/nested", json=data).status_code, 500)

    def test_optional_form_list(self):
        from pydantic import BaseModel

        class Filter(BaseModel):
            tags: list[str] | None = None

        app = hug.Group()

        @app.post("/filter")
        def filter_tags(filters: Filter) -> list[str]:
            return filters.tags or []

        with hug.TestClient(app) as client:
            for body, tags in [(b"tags=x", ["x"]), (b"tags=x&tags=y", ["x", "y"])]:
                response = client.post(
                    "/filter",
                    content=body,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                self.assertEqual(response.json(), tags)

    def test_validator_is_not_run_after_failure(self):
        from pydantic import BaseModel, field_validator

        called = []

        class First(BaseModel):
            count: int

        class Second(BaseModel):
            count: int

            @field_validator("count")
            @classmethod
            def observe(cls, value):
                called.append(value)
                return value

        app = hug.Group()

        @app.post("/combine")
        def combine(a: First, b: Second) -> int:
            return a.count + b.count

        with hug.TestClient(app) as client:
            self.assertEqual(
                client.post("/combine", json={"a": {}, "b": {"count": 2}}).status_code,
                400,
            )
        self.assertEqual(called, [])

    def test_recursive_names_and_union_results(self):
        from pydantic import BaseModel

        def node(kind):
            class Node(BaseModel):
                value: kind
                children: list["Node"] = []

            return Node

        first, second = node(str), node(int)
        app = hug.Group()

        @app.get("/one")
        def one() -> first:
            return first(value="ok")

        @app.get("/two")
        def two() -> second:
            return second(value=2)

        def same_names(order):
            group = hug.Group()
            for path, kind in order:

                @group.post(path)
                def echo(value: kind) -> kind:
                    return value

            return hug.openapi(group)["components"]["schemas"]

        routes = [("/a", first), ("/b", second), ("/c", second), ("/d", first)]
        schemas = same_names(routes)
        self.assertEqual(len(schemas), 4)
        self.assertEqual(schemas, same_names(reversed(routes)))

        class Basic(BaseModel):
            sku: int

        class Extended(Basic):
            quantity: int

        class Internal(Extended):
            private_note: str

        @app.get("/child")
        def child() -> Basic | Extended:
            return Internal(sku=1, quantity=2, private_note="private")

        @app.get("/record")
        def record() -> Basic | Extended:
            return Extended(sku=1, quantity=2)

        @app.get("/mapping", response_model=Basic | Extended)
        def mapping():
            return {"sku": 1, "quantity": 2}

        spec = hug.openapi(app)
        for path, kind in (("/one", "string"), ("/two", "integer")):
            schema = spec["paths"][path]["get"]["responses"]["200"]["content"][
                "application/json"
            ]["schema"]
            ref = schema["properties"]["children"]["items"]["$ref"].split("/")[-1]
            self.assertEqual(
                spec["components"]["schemas"][ref]["properties"]["value"]["type"], kind
            )
        with hug.TestClient(app) as client:
            for path in ("/record", "/mapping", "/child"):
                self.assertEqual(client.get(path).json(), {"sku": 1, "quantity": 2})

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
                        client.post(
                            "/echo", json=value if hint is Node else {"item": value}
                        ).json(),
                        value,
                    )


class Streaming(unittest.IsolatedAsyncioTestCase):
    async def test_stream_preflight_and_datetime(self):
        import sys
        from types import ModuleType

        module = ModuleType("stream_cors")
        sys.modules[module.__name__] = module
        self.addCleanup(sys.modules.pop, module.__name__)
        exec(  # noqa: S102 - isolated registration fixture
            """import hug
from collections.abc import Iterator
from datetime import datetime
api=hug.API(__name__)
api.http.add_middleware(hug.middleware.CORSMiddleware(api,allow_origins="https://app.example"))
@hug.stream("/times",method="POST")
def times()->Iterator[datetime]:
    yield datetime(2026,1,1)
""",
            vars(module),
        )
        app = Application(module, host="testserver")
        origin = (b"origin", b"https://app.example")
        async with app.lifespan():
            result = await http(
                app,
                path="/times",
                method="OPTIONS",
                headers=(
                    HOST,
                    origin,
                    (b"access-control-request-method", b"POST"),
                    (b"access-control-request-headers", b"content-type"),
                ),
            )
            self.assertEqual(result[0]["status"], 204)
            self.assertEqual(
                dict(result[0]["headers"])[b"access-control-allow-origin"], origin[1]
            )
        with hug.TestClient(module) as client:
            self.assertEqual(client.post("/times").text, '"2026-01-01T00:00:00"\n')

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
