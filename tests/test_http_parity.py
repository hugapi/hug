"""Native and ASGI contracts for the HTTP inputs and validation."""

import io
import tempfile
import unittest
from collections.abc import Iterator
from enum import StrEnum
from importlib.util import find_spec
from pathlib import Path
from typing import Annotated

import hug
from hug.asgi import Application
from test_asgi import HOST, http
from test_runtime import request, server

if find_spec("pydantic"):
    import pydantic

PYDANTIC = (
    find_spec("pydantic")
    and pydantic.VERSION.startswith("2.")
    and int(pydantic.VERSION.split(".")[1]) >= 12
)


class Routes(unittest.TestCase):
    def test_gathered_validation_source(self):
        app = hug.Group(validation_status=422)

        @app.post("/count")
        def count(value: int):
            return value

        with hug.TestClient(app) as client:
            for source, reply in [
                ("query", client.post("/count?value=bad")),
                ("body", client.post("/count", json={"value": "bad"})),
            ]:
                self.assertEqual(reply.status_code, 422)
                self.assertEqual(reply.json()["detail"][0]["loc"], [source, "value"])

    def test_gather_by_name(self):
        app = hug.Group()
        calls = []

        @app.post("/sum/{n}")
        def add(n: int, a: int, b: int):
            calls.append(n)
            return n + a + b

        @app.post("/restricted", inputs={"a": "json", "b": "query"})
        def restricted(a: int, b: int):
            return a + b

        @app.post("/form-only", inputs={"a": "form"})
        def form_only(a: int, b: int):
            return a + b

        with hug.TestClient(app) as client:
            for kwargs in ({"json": {"b": 3}}, {"data": {"b": 3}}):
                self.assertEqual(client.post("/sum/1?a=2", **kwargs).json(), 6)
            self.assertEqual(client.post("/sum/1?a=2&b=3").json(), 6)
            self.assertEqual(client.post("/sum/1", json={"a": 2, "b": 3}).json(), 6)
            for path, values in (
                ("?a=2", {"a": 2, "b": 3}),
                ("?a=2&a=4", {"b": 3}),
                ("?n=9", {"a": 2, "b": 3}),
                ("", {"a": 2, "b": 3, "n": 9}),
            ):
                for arg in ("json", "data"):
                    self.assertEqual(
                        client.post("/sum/1" + path, **{arg: values}).status_code, 400
                    )
            self.assertEqual(calls, [1] * 4)
            self.assertEqual(client.post("/restricted?b=2", json={"a": 1}).json(), 3)
            self.assertEqual(
                client.post("/restricted?b=2", data={"a": 1}).status_code, 415
            )
            self.assertEqual(client.post("/restricted?a=1&b=2").status_code, 400)
            self.assertEqual(
                client.post("/restricted", json={"a": 1, "b": 2}).status_code, 400
            )
            self.assertEqual(client.post("/form-only?b=2", data={"a": 1}).json(), 3)
            self.assertEqual(client.post("/form-only?a=1&b=2").status_code, 400)

    def test_group_input_contract_survives_inclusion(self):
        outer = hug.Group()
        child = hug.Group(validation_status=422)

        @child.post("/named", inputs={"name": "json"})
        @outer.post("/inferred")
        def save(name: str):
            return name

        outer.include(child)
        with hug.TestClient(outer) as client:
            self.assertEqual(client.post("/named", json={"name": "a"}).json(), "a")
            self.assertEqual(client.post("/named?name=a").status_code, 422)
            self.assertEqual(client.post("/inferred?name=a").json(), "a")
            self.assertEqual(client.post("/inferred").status_code, 400)
        paths = outer.openapi()["paths"]
        self.assertIn("422", paths["/named"]["post"]["responses"])
        self.assertNotIn("422", paths["/inferred"]["post"]["responses"])
        with self.assertRaises(ValueError):
            hug.Group(validation_status=200)

    def test_native_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("""import hug
app = hug.Group(validation_status=422)
@app.get("/items/{item}/")
def item(item:int, active:bool=False):
    return item if active else 0
hug.mount(app)
""")
            with server(root, "app.py", api=True) as host:
                self.assertEqual(request(host, path="/items/4/?active=YeS")[2], "4")
                self.assertEqual(request(host, path="/items/no/")[0], 422)
                self.assertEqual(request(host, path="/items/4")[0], 307)
                self.assertEqual(request(host, path="/nope")[0], 404)

    def test_routing_and_binding(self):
        app = hug.Group(validation_status=422)
        seen = []

        class Color(StrEnum):
            red = "red"

        @app.get("/items/{sku}/", summary="Lookup", description="Choose an item.")
        def lookup(sku: int, short: bool, color: Color):
            seen.append(sku)
            return {"short": short, "color": color}

        @app.post("/publish", status_code=201, inputs={"name": "query"})
        def publish(name: str) -> str:
            return name

        @app.get("/other")
        def other() -> int:
            return 1

        with hug.TestClient(app) as client:
            for value in ("no", "OFF", "0", "f", "FaLsE", "on", "1", "true", "t", "Y"):
                reply = client.get("/items/7/", params={"short": value, "color": "red"})
                self.assertEqual(
                    reply.json(),
                    {"short": value in ("on", "1", "true", "t", "Y"), "color": "red"},
                )
            err = client.get("/items/bad/?short=private-value&color=red")
            self.assertEqual(err.status_code, 422)
            self.assertNotIn("private-value", err.text)
            self.assertEqual(
                [i["loc"] for i in err.json()["detail"]],
                [["path", "sku"], ["query", "short"]],
            )
            self.assertEqual(len(seen), 10)
            redirect = client.get("/items/4?short=0&color=red")
            self.assertEqual(redirect.status_code, 307)
            self.assertEqual(
                redirect.headers["Location"], "/items/4/?short=0&color=red"
            )
            self.assertEqual(client.get("/other/").headers["Location"], "/other")
            self.assertEqual(client.get("/random").status_code, 404)
            self.assertEqual(
                client.get(
                    "/items/4", headers={"Origin": "https://wrong.example"}
                ).status_code,
                403,
            )
            self.assertEqual(client.post("/publish?name=x").status_code, 201)
            self.assertEqual(
                client.post("/publish", json={"name": "x"}).status_code, 422
            )
        paths = app.openapi()["paths"]
        self.assertNotIn("requestBody", paths["/publish"]["post"])
        self.assertEqual(paths["/publish"]["post"]["parameters"][0]["in"], "query")
        op = paths["/items/{sku}/"]["get"]
        self.assertEqual(op["description"], "Choose an item.")
        self.assertEqual(op["summary"], "Lookup")
        self.assertIn("422", op["responses"])
        if find_spec("openapi_spec_validator"):
            from openapi_spec_validator import validate

            validate(app.openapi())

    def test_multipart_and_forms(self):
        app = hug.Group(validation_status=422)

        @app.post("/file")
        def upload(file: bytes, parts: list[bytes], label: str):
            return [file.decode(), len(parts), label]

        @app.post("/read")
        def read(file: hug.UploadFile):
            return [file.filename, file.content_type, file.size]

        @app.post("/form", inputs={"qty": "form"})
        def form(qty: int) -> int:
            return qty

        with hug.TestClient(app) as client:
            r = client.post(
                "/file",
                data={"label": "May"},
                files=[
                    ("file", ("a", b"abc")),
                    ("parts", ("b", b"")),
                    ("parts", ("c", b"hi")),
                ],
            )
            self.assertEqual(r.json(), ["abc", 2, "May"])
            f = io.BytesIO(b"123")
            self.assertEqual(
                client.post(
                    "/read", files={"file": ("note.txt", f, "text/plain")}
                ).json(),
                ["note.txt", "text/plain", 3],
            )
            self.assertFalse(f.closed)
            self.assertEqual(client.post("/form", data={"qty": 5}).json(), 5)
            self.assertEqual(client.post("/form", json={"qty": 5}).status_code, 415)
            self.assertEqual(
                client.post("/read", files={"file": b"x" * 70000}).status_code, 413
            )
            with self.assertRaises(ValueError):
                client.post("/file", data={}, json={})
            with self.assertRaises(ValueError):
                client.post("/file", files={"file": ("bad\nname", b"")})
        self.assertEqual(
            set(app.openapi()["paths"]["/form"]["post"]["requestBody"]["content"]),
            {"application/x-www-form-urlencoded"},
        )

    def test_database_request_scope(self):
        import sqlite3
        from contextlib import closing, contextmanager

        app = hug.Group(
            validation_status=422,
            requires=hug.auth.bearer(lambda token: token == "demo"),
        )
        opened = []
        closed = []

        @contextmanager
        def database(request):
            with closing(sqlite3.connect(path)) as connection, connection:
                opened.append(connection)
                yield connection
            closed.append(connection)

        @app.post("/items", provide={"_db": database})
        def save(name: str, *, _db):
            _db.execute("INSERT INTO items VALUES (?)", (name,))
            return name

        @app.get("/items", provide={"_db": database})
        def items(*, _db):
            return [row[0] for row in _db.execute("SELECT name FROM items")]

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "items.db"
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE items(name TEXT)")
            headers = {"Authorization": "Bearer demo"}
            with hug.TestClient(app) as client:
                self.assertEqual(client.post("/items?name=a").status_code, 403)
                self.assertFalse(opened)
                self.assertEqual(
                    client.post("/items", headers=headers).status_code, 422
                )
                self.assertEqual(
                    client.post("/items?name=a", headers=headers).json(), "a"
                )
                self.assertEqual(client.get("/items", headers=headers).json(), ["a"])
            self.assertEqual(closed, opened)

    def test_stream_and_provider(self):
        app = hug.Group(validation_status=422)

        def authorize(request):
            raise PermissionError

        @app.stream("/feed", provide={"_user": authorize})
        def feed(active: bool, *, _user) -> Iterator[int]:
            if active:
                yield _user

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/feed?active=true").status_code, 403)
        with hug.TestClient(app, overrides={authorize: lambda request: 7}) as client:
            self.assertEqual(client.get("/feed?active=y").text.strip(), "7")
            self.assertEqual(client.get("/feed?active=bad").status_code, 422)


@unittest.skipUnless(PYDANTIC, "requires Pydantic 2.12+")
class Models(unittest.TestCase):
    def test_recursive_unset_schema_and_embedded_patch(self):
        class Node(pydantic.BaseModel):
            value: int
            child: "Node | None" = None

        app = hug.Group()

        @app.get("/node", response_model=Node, response_model_exclude_unset=True)
        def node():
            return Node(value=1, child=Node(value=2))

        @app.patch("/edit", inputs={"change": "embedded"})
        def edit(change: Node = hug.UNSET):
            return None if change is hug.UNSET else change.value

        with hug.TestClient(app) as client:
            self.assertEqual(
                client.get("/node").json(), {"value": 1, "child": {"value": 2}}
            )
            self.assertEqual(client.patch("/edit", json={}).json(), None)
            self.assertEqual(
                client.patch("/edit", json={"change": {"value": 4}}).json(), 4
            )
        self.assertEqual(
            app.openapi()["components"]["schemas"]["NodeOutput"]["required"], ["value"]
        )

    def test_response_fields_and_limits(self):
        class Item(pydantic.BaseModel):
            name: str
            stock: int = 1

        app = hug.Group(max_body_size=32)

        @app.post("/items", response_model=Item)
        def create(item: Item):
            return {"name": item.name}

        @app.get("/short", response_model=Item, response_model_exclude_unset=True)
        def short():
            return Item(name="a")

        @app.get("/stock", response_model=Item, response_model_include={"stock"})
        def stock():
            return Item(name="a")

        @app.get("/names", response_model=Item, response_model_exclude={"stock"})
        def names():
            return Item(name="a")

        with hug.TestClient(app) as client:
            self.assertEqual(
                client.post("/items", json={"name": "a"}).json(),
                {"name": "a", "stock": 1},
            )
            self.assertEqual(
                client.post("/items", json={"name": "a" * 40}).status_code, 413
            )
            self.assertEqual(client.get("/short").json(), {"name": "a"})
            self.assertEqual(client.get("/stock").json(), {"stock": 1})
            self.assertEqual(client.get("/names").json(), {"name": "a"})
        with self.assertRaises(ValueError):
            app.post("/bad", max_body_size=None)

    def test_body_contracts(self):
        class Item(pydantic.BaseModel):
            price: int

        app = hug.Group(validation_status=422)

        @app.put("/items/{sku}", inputs={"notify": "query"})
        def update(sku: int, item: Item, notify: bool = False):
            return [sku, item.price, notify]

        @app.post("/optional")
        def optional(item: Item | None = None) -> int:
            return item.price if item else 0

        @app.post("/embedded", inputs={"item": "embedded"})
        def embedded(item: Item) -> int:
            return item.price

        @app.post("/form", inputs={"item": "form"})
        def form(item: Item) -> int:
            return item.price

        @app.get("/search")
        def search(
            q: Annotated[
                str | None, pydantic.Field(pattern="^sku", min_length=4)
            ] = None,
        ):
            return q

        with hug.TestClient(app) as client:
            self.assertEqual(
                client.put("/items/1?notify=1", json={"price": 3}).json(), [1, 3, True]
            )
            self.assertEqual(client.post("/optional").json(), 0)
            error = client.put("/items/1", json={})
            self.assertEqual(error.status_code, 422)
            self.assertEqual(error.json()["detail"][0]["loc"], ["body", "price"])
            self.assertEqual(
                client.put("/items/1", data={"price": 2}).json(), [1, 2, False]
            )
            self.assertEqual(client.post("/form", data={"price": 3}).json(), 3)
            self.assertEqual(
                client.post("/embedded", json={"price": 3}).status_code, 422
            )
            self.assertEqual(
                client.post("/embedded", json={"item": {"price": 3}}).json(), 3
            )
            self.assertEqual(client.get("/search?q=sku1").json(), "sku1")
            for q in ("nope", "sku"):
                self.assertEqual(client.get("/search?q=" + q).status_code, 422)
        paths = app.openapi()["paths"]
        self.assertFalse(paths["/optional"]["post"]["requestBody"]["required"])
        self.assertEqual(
            paths["/search"]["get"]["parameters"][0]["schema"]["pattern"], "^sku"
        )
        self.assertEqual(
            set(paths["/items/{sku}"]["put"]["requestBody"]["content"]),
            {"application/json", "application/x-www-form-urlencoded"},
        )

    def test_explicit_whole_body_is_json_only(self):
        class Price(pydantic.BaseModel):
            value: int

        app = hug.Group()

        @app.post("/raw", inputs={"price": "body"})
        def raw(price: Price) -> int:
            return price.value

        with hug.TestClient(app) as client:
            self.assertEqual(client.post("/raw", json={"value": 4}).json(), 4)
            self.assertEqual(client.post("/raw", data={"value": 4}).status_code, 415)

    def test_extra_fields_and_names(self):
        class Page(pydantic.BaseModel):
            model_config = {"extra": "forbid"}
            p: int

        app = hug.Group()

        @app.get("/query")
        def query(p: Page) -> int:
            return p.p

        @app.get("/cookie", inputs={"page": "cookie"})
        def cookie(page: Page) -> int:
            return page.p

        @app.get("/header", inputs={"page": "header"})
        def header(page: Page) -> int:
            return page.p

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/query?p=2").json(), 2)
            self.assertEqual(client.get("/cookie", cookies={"p": "3"}).json(), 3)
            self.assertEqual(client.get("/header", headers={"p": "4"}).json(), 4)
            for result in (
                client.get("/cookie", cookies={"p": "3", "hidden": "private"}),
                client.get("/header", headers={"p": "4", "hidden": "private"}),
            ):
                self.assertEqual(result.status_code, 400)
                self.assertNotIn("private", result.text)
                self.assertNotIn("hidden", result.text)


@unittest.skipUnless(PYDANTIC, "requires Pydantic 2.12+")
class Mounted(unittest.IsolatedAsyncioTestCase):
    async def test_authority(self):
        class Headers(pydantic.BaseModel):
            model_config = {"extra": "forbid"}
            host: str

        routes = hug.Group()

        @routes.get("/read/", inputs={"params": "header"})
        def read(params: Headers) -> str:
            return params.host

        app = Application(routes, host="testserver", prefix="/tools")
        async with app.lifespan():

            async def get(path, headers=(HOST,)):
                return await http(app, path=path, root_path="/tools", headers=headers)

            start, body = await get("/tools/read/")
            self.assertEqual(start["status"], 200)
            self.assertEqual(body["body"], b'"testserver"')
            self.assertEqual(
                dict((await get("/tools/read"))[0]["headers"])[b"location"],
                b"/tools/read/",
            )
            self.assertEqual(
                (await get("/tools/read/", ((b"host", b"wrong"),)))[0]["status"], 403
            )
