"""The same public invoice in independent installations."""

import asyncio
import unittest
from dataclasses import dataclass
from decimal import Decimal
from importlib.util import find_spec
from typing import Annotated

import hug


@dataclass
class Money:
    amount: Decimal
    currency: str


@dataclass
class Invoice:
    total: Money
    _margin: Money


bill = Invoice(Money(Decimal("19.90"), "USD"), Money(Decimal("8.71"), "USD"))
calls = []


def invoice() -> Invoice:
    calls.append(1)
    return bill


def photo() -> type(hug.image("/path", alt="Map")):
    return hug.image("/private", alt="Map")


@hug.output_format.json_convert(Money)
def money(value: Money) -> str:
    return f"{value.amount} {value.currency}"


@hug.output_format(to="text")
def label(value: Money) -> str:
    return f"{value.currency} {value.amount}"


class Formats(unittest.TestCase):
    def test_unresolved_private_annotation(self):
        from typing import TypedDict

        class Public(TypedDict):
            amount: str
            _audit: "Unavailable"  # noqa: F821 - private to the app

        @dataclass
        class Internal:
            total: Money
            _details: "Unavailable"  # noqa: F821 - exists only for type checking

        def read() -> Internal:
            return Internal(bill.total, None)

        self.assertEqual(hug.present(read, read()), {"total": "19.90 USD"})

        @hug.override(read, Money, to="json")
        def view(value) -> Public:
            return {"amount": str(value.amount)}

        self.assertEqual(hug.present(read, read()), {"total": {"amount": "19.90"}})

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_dynamic_http(self):
        app = hug.Group()

        @app.get("/photo")
        def picture():
            return photo()

        @app.get("/total")
        def price():
            return bill.total

        @app.get("/nested")
        def nested():
            return [bill.total]

        with hug.TestClient(app) as client:
            plain = {"Accept": "text/plain"}
            self.assertEqual(client.get("/photo", headers=plain).content, b"Map")
            self.assertEqual(
                client.get(
                    "/photo", headers={"Accept": "application/json"}
                ).status_code,
                406,
            )
            self.assertEqual(client.get("/total", headers=plain).content, b"USD 19.90")
            self.assertEqual(client.get("/nested", headers=plain).status_code, 406)
            self.assertEqual(client.get("/nested").json(), ["19.90 USD"])

    def test_union_conversion_failure_is_final(self):
        @dataclass
        class A:
            x: int

        @dataclass
        class B(A):
            note: str

        def read() -> list[A] | list[B]:
            return [B(1, "extra")]

        @hug.override(read, A, to="json")
        def broken(value) -> str:
            raise ValueError("private")

        with self.assertRaises(hug.GuaranteeError):
            hug.present(read, read())

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_http_image_and_known_media(self):
        app = hug.Group()
        events = []
        app.get("/photo")(photo)

        @app.get("/gallery")
        def gallery():
            return [photo()]

        @app.post("/write")
        def write() -> str:
            events.append("write")
            return "ok"

        with hug.TestClient(app) as client:
            self.assertEqual(
                client.post("/write", headers={"Accept": "image/png"}).status_code, 406
            )
            self.assertEqual(events, [])
            self.assertEqual(client.get("/photo").json(), "Map")
            self.assertEqual(client.get("/gallery").json(), ["Map"])
        self.assertNotIn(
            "path", str(app.openapi()["paths"]["/photo"]["get"]["responses"]["200"])
        )

    @unittest.skipUnless(find_spec("_hug_dev"), "needs response envelopes")
    def test_dynamic_envelope(self):
        app = hug.Group()

        @app.get("/html")
        def page():
            return hug.output_format.html("hello")

        with hug.TestClient(app) as client:
            self.assertEqual(
                client.get("/html", headers={"Accept": "text/html"}).content, b"hello"
            )
            self.assertEqual(
                client.get("/html", headers={"Accept": "application/json"}).status_code,
                406,
            )

    def test_constrained_scalar_schema(self):
        from typing import Annotated

        for nullable in (False, True):
            with self.subTest(nullable=nullable):
                positive = Annotated[int | None if nullable else int, hug.Range(gt=0)]
                expected = {"type": "string"}
                if nullable:
                    expected = {"anyOf": [expected, {"type": "null"}]}
                self._check_count(positive, expected, nullable)

    def _check_count(self, positive, expected, nullable):
        from hug._formats import formats
        from hug._json_schema import result

        def count() -> positive:
            return 3

        @hug.override(count, int, to="json")
        def words(value) -> str:
            return "three"

        self.assertEqual(result(positive, converters=formats(count, "json")), expected)
        self.assertEqual(hug.present(count, 3), "three")
        if nullable:
            self.assertIsNone(hug.present(count, None))
        with self.assertRaises(hug.GuaranteeError):
            hug.present(count, 0)

        if find_spec("_hug_http"):
            app = hug.Group()
            app.get("/count")(count)
            media = app.openapi()["paths"]["/count"]["get"]["responses"]["200"][
                "content"
            ]
            self.assertEqual(media["application/json"]["schema"], expected)
            with hug.TestClient(app) as client:
                self.assertEqual(client.get("/count").json(), "three")

        if find_spec("_hug_mcp"):
            server = hug.MCP("counts")
            server.tool()(count)

            async def run():
                async with hug.MCPClient(server) as client:
                    (tool,) = await client.list_tools()
                    self.assertEqual(
                        tool.outputSchema["properties"]["result"], expected
                    )
                    reply = await client.call_tool("count", {})
                    self.assertEqual(reply.structured_content, {"result": "three"})

            asyncio.run(run())

    def test_only_null_converted(self):
        from hug._formats import formats
        from hug._json_schema import result

        hint = Annotated[int | None, hug.Range(gt=0), "Count"]

        def count() -> hint:
            return 3

        @hug.override(count, type(None), to="json")
        def missing(value) -> str:
            return "missing"

        expected = {
            "description": "Count",
            "anyOf": [
                {"type": "integer", "format": "int64", "exclusiveMinimum": 0},
                {"type": "string"},
            ],
        }
        self.assertEqual(result(hint, converters=formats(count, "json")), expected)
        self.assertEqual(hug.present(count, None), "missing")
        with self.assertRaises(hug.GuaranteeError):
            hug.present(count, 0)
        if find_spec("_hug_http"):
            app = hug.Group()
            app.get("/count")(count)
            media = app.openapi()["paths"]["/count"]["get"]["responses"]["200"][
                "content"
            ]
            self.assertEqual(media["application/json"]["schema"], expected)

    def test_bare_page_items(self):
        def gallery() -> hug.Page:
            return hug.Page([photo(), bill.total])

        self.assertEqual(hug.present(gallery, gallery())["items"], ["Map", "19.90 USD"])

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_dynamic_collection_items(self):
        app = hug.Group()

        @app.get("/prices")
        def prices() -> list:
            return [bill.total]

        @app.get("/gallery")
        def gallery() -> hug.Page:
            return hug.Page([photo()])

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/prices").json(), ["19.90 USD"])
            self.assertEqual(client.get("/gallery").json()["items"], ["Map"])

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_repeated_accept_and_bodyless(self):
        app = hug.Group()
        events = []

        @app.post("/write")
        def write() -> str:
            events.append("write")
            return "ok"

        @app.post("/empty", status=204)
        def empty() -> None:
            events.append("empty")

        with hug.TestClient(app) as client:
            headers = [("Accept", "application/json;q=0"), ("accept", "*/*")]
            self.assertEqual(client.post("/write", headers=headers).status_code, 406)
            self.assertEqual(
                client.post("/empty", headers={"Accept": "*/*;q=oops"}).status_code, 204
            )
            self.assertEqual(events, ["empty"])

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_converted_set_schema(self):
        @dataclass(frozen=True)
        class Token:
            value: int

        app = hug.Group()

        @app.format(Token, to="json")
        def show(value) -> str:
            return "same"

        @app.get("/tokens")
        def tokens() -> set[Annotated[Token, "Public token."]]:
            return {Token(1), Token(2)}

        media = app.openapi()["paths"]["/tokens"]["get"]["responses"]["200"]["content"]
        self.assertFalse(media["application/json"]["schema"].get("uniqueItems"))
        self.assertEqual(
            media["application/json"]["schema"]["items"],
            {"type": "string", "description": "Public token."},
        )
        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/tokens").json(), ["same", "same"])

    @unittest.skipUnless(find_spec("_hug_dev"), "needs full client")
    def test_client_reuses_annotations(self):
        events = []

        @dataclass
        class Item:
            checks = events
            value: "checks.append(1) or str"

        app = hug.Group()

        @app.get("/item")
        def item() -> Item:
            return Item("ok")

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/item").json(), {"value": "ok"})
        self.assertEqual(events, [1])

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_unrelated_text_converter_keeps_mcp_redaction(self):
        import typing

        hints = [None, typing.Any, typing.Annotated[typing.Any, "public"]]
        if hasattr(typing, "TypeAliasType"):
            hints.append(typing.TypeAliasType("Dynamic", typing.Any))
        for hint in hints:
            with self.subTest(hint=hint):
                self._check_redaction(hint)
        for hint, wrap in (
            (list[typing.Any], list),
            (tuple[typing.Any, ...], tuple),
            (dict[str, list[typing.Any]], lambda items: {"items": items}),
            (hug.Page[typing.Any], hug.Page),
        ):
            with self.subTest(hint=hint):
                self._check_redaction(hint, wrap)

    def _check_redaction(self, hint, wrap=None):
        @dataclass
        class Entry:
            name: str
            note: str

        events = []

        def read(many: bool = False):
            entry = Entry("shown", "omitted")
            if wrap:
                return wrap([entry])
            return [entry] if many else entry

        if hint is not None:
            read.__annotations__["return"] = hint

        @hug.override(read, Entry, to="json")
        def public(value) -> str:
            events.append("public")
            return value.name

        @hug.override(read, int, to="text")
        def unrelated(value) -> str:
            return str(value)

        server = hug.MCP("records")
        server.tool()(read)

        async def run():
            async with hug.MCPClient(server) as client:
                for many in (False, True):
                    answer = await client.call_tool("read", {"many": many})
                    self.assertIn("shown", str(answer.content))
                    self.assertNotIn("omitted", str(answer.content))

        asyncio.run(run())
        self.assertEqual(events, ["public", "public"])

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_typed_dict_resolution_once(self):
        from typing import TypedDict

        class Row(TypedDict):
            value: "checks.append(1) or int"  # noqa: F821 - resolved on Row

        Row.checks = []
        app = hug.Group()

        @app.format(int, to="json")
        def shown(value) -> str:
            return str(value)

        @app.get("/row")
        def row() -> Row:
            return {"value": 1}

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/row").json(), {"value": "1"})
        self.assertEqual(Row.checks, [1])

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_wrapped_http_text_offers(self):
        import typing

        hints = [typing.Annotated[Money, "help"], typing.Annotated[typing.Any, "help"]]
        if hasattr(typing, "TypeAliasType"):
            hints.extend(
                [
                    typing.TypeAliasType("Price", Money),
                    typing.TypeAliasType("Label", hints[0]),
                    typing.TypeAliasType("Dynamic", typing.Any),
                    typing.TypeAliasType("Wrapped", hints[1]),
                ]
            )
        for hint in hints:
            with self.subTest(hint=hint):
                app = hug.Group()

                @app.get("/price")
                def price() -> hint:
                    return bill.total

                media = app.openapi()["paths"]["/price"]["get"]["responses"]["200"][
                    "content"
                ]
                self.assertIn("text/plain", media)
                with hug.TestClient(app) as client:
                    self.assertEqual(client.get("/price").json(), "19.90 USD")
                    self.assertEqual(
                        client.get("/price", headers={"Accept": "text/plain"}).content,
                        b"USD 19.90",
                    )

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_dynamic_alias_without_json_converter(self):
        import typing

        if not hasattr(typing, "TypeAliasType"):
            self.skipTest("requires Python 3.12")
        namespace = {
            "Dynamic": typing.TypeAliasType("Dynamic", typing.Any),
            "photo": photo,
            "__name__": "gallery",
        }
        exec("def picture() -> Dynamic: return photo()", namespace)  # noqa: S102 - isolated module
        app = hug.Group()
        app.get("/picture")(namespace["picture"])
        with hug.TestClient(app) as client:
            self.assertEqual(
                client.get("/picture", headers={"Accept": "text/plain"}).content, b"Map"
            )
            self.assertEqual(
                client.get(
                    "/picture", headers={"Accept": "application/json"}
                ).status_code,
                406,
            )

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_collection_alias(self):
        import typing

        if not hasattr(typing, "TypeAliasType"):
            self.skipTest("requires Python 3.12")
        Rows = typing.TypeAliasType("Rows", list[Money])
        app = hug.Group()

        @app.get("/rows")
        def rows() -> Rows:
            return [bill.total]

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/rows").json(), ["19.90 USD"])

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_mcp_dynamic_dual_views(self):
        from typing import Any

        server = hug.MCP("shop")
        events = []

        def bare() -> list:
            events.append("bare")
            return [bill.total]

        def dynamic() -> list[Any]:
            events.append("dynamic")
            return [bill.total]

        def scalar():
            events.append("scalar")
            return bill.total

        for tool in (bare, dynamic, scalar):
            server.tool()(tool)
        if find_spec("_hug_dev"):
            server.tool(name="label", output_schema=None)(bare)

        async def run():
            async with hug.MCPClient(server) as client:
                tools = {tool.name: tool for tool in await client.list_tools()}
                for name in ("bare", "dynamic", "scalar"):
                    reply = await client.call_tool(name, {})
                    expected = "19.90 USD" if name == "scalar" else ["19.90 USD"]
                    self.assertEqual(reply.structured_content, {"result": expected})
                    self.assertIn("USD 19.90", str(reply.content))
                    if name != "scalar":
                        schema = tools[name].outputSchema["properties"]["result"]
                        self.assertEqual(schema["type"], "array")
                self.assertEqual(events, ["bare", "dynamic", "scalar"])
                if "label" in tools:
                    reply = await client.call_tool("label", {})
                    self.assertIsNone(reply.structured_content)
                    self.assertIn("USD 19.90", str(reply.content))

        asyncio.run(run())

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_mcp_converted_container_contracts(self):
        from unittest.mock import patch

        self.enterContext(patch.dict(globals()["__hug_formats__"], clear=True))
        server = hug.MCP("containers")

        def record() -> dict:
            return {"name": "Ada", "_secret": "hidden"}

        def records() -> list[dict]:
            return [record()]

        def numbers() -> list:
            return [1, 2]

        def pair() -> tuple:
            return (1, 2)

        def unique() -> set:
            return {1, 2}

        def values() -> tuple:
            return (1, 2)

        @hug.override(values, tuple, to="json")
        def array(value) -> list:
            return list(value)

        server.tool()(values)

        def name(value) -> str:
            self.assertNotIn("_secret", value)
            return value["name"]

        def size(value) -> int:
            return len(value)

        for fn in (record, records):
            hug.override(fn, dict, to="json")(name)
            server.tool()(fn)
        for fn, kind in ((numbers, list), (pair, tuple), (unique, set)):
            hug.override(fn, kind, to="json")(size)
            server.tool()(fn)

        async def run():
            async with hug.MCPClient(server) as client:
                tools = {tool.name: tool for tool in await client.list_tools()}
                for key, expected, shape in (
                    ("record", "Ada", {"type": "string"}),
                    (
                        "records",
                        ["Ada"],
                        {"type": "array", "items": {"type": "string"}},
                    ),
                    ("numbers", 2, {"type": "integer"}),
                    ("pair", 2, {"type": "integer"}),
                    ("unique", 2, {"type": "integer"}),
                    ("values", [1, 2], {"type": "array", "items": {}}),
                ):
                    with self.subTest(tool=key):
                        schema = tools[key].outputSchema
                        self.assertIsNotNone(schema)
                        self.assertEqual(schema["properties"]["result"], shape)
                        reply = await client.call_tool(key, {})
                        self.assertEqual(reply.structured_content, {"result": expected})

        asyncio.run(run())

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_mcp_mapping_labels_and_redaction(self):
        import typing
        from unittest.mock import patch

        self.enterContext(patch.dict(globals()["__hug_formats__"], clear=True))

        @dataclass
        class Item:
            note: str

        variants = [typing.TypedDict]
        if find_spec("typing_extensions"):
            import typing_extensions

            variants.append(typing_extensions.TypedDict)
        for mapping in variants:
            for target in ("text", "json"):
                with self.subTest(mapping=mapping, target=target):
                    Row = mapping("Row", {"item": Item})

                    def read() -> Row:
                        return {"item": Item("omitted"), "_private": "secret"}

                    @hug.override(read, Item, to=target)
                    def redact(value) -> str:
                        return "redacted"

                    server = hug.MCP("mapping")
                    server.tool()(read)

                    async def run(server=server, target=target):
                        async with hug.MCPClient(server) as client:
                            (tool,) = await client.list_tools()
                            reply = await client.call_tool("read", {})
                            self.assertIn("redacted", str(reply.content))
                            self.assertNotIn("omitted", str(reply.content))
                            if target == "json":
                                self.assertNotIn("note", str(tool.outputSchema))
                                self.assertEqual(
                                    reply.structured_content, {"item": "redacted"}
                                )

                    asyncio.run(run())

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_mcp_sequence_conversion(self):
        from collections.abc import Sequence

        def prices(pair: bool = False) -> Sequence[Money]:
            return (bill.total,) if pair else [bill.total]

        server = hug.MCP("sequences")
        server.tool()(prices)

        async def run():
            async with hug.MCPClient(server) as client:
                (tool,) = await client.list_tools()
                self.assertEqual(
                    tool.outputSchema["properties"]["result"]["items"],
                    {"type": "string"},
                )
                for pair in (True, False):
                    reply = await client.call_tool("prices", {"pair": pair})
                    self.assertEqual(
                        reply.structured_content, {"result": ["19.90 USD"]}
                    )
                    self.assertIn("USD 19.90", str(reply.content))

        asyncio.run(run())

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_mcp_resolves_once(self):
        events = []

        @dataclass
        class Row:
            checks = events
            total: "checks.append(1) or Money"

        def read() -> Row:
            return Row(bill.total)

        server = hug.MCP("once")
        server.tool()(read)

        async def run():
            async with hug.MCPClient(server) as client:
                reply = await client.call_tool("read", {})
                self.assertEqual(reply.structured_content, {"total": "19.90 USD"})
                self.assertEqual(events, [1])

        asyncio.run(run())

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_mcp_null_with_label(self):
        def price():
            return bill.total

        @hug.override(price, Money, to="json")
        def unavailable(value) -> None:
            return None

        server = hug.MCP("null")
        server.tool()(price)

        async def run():
            async with hug.MCPClient(server) as client:
                reply = await client.call_tool("price", {})
                self.assertEqual(reply.structured_content, {"result": None})
                self.assertIn("USD 19.90", str(reply.content))

        asyncio.run(run())

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_empty_and_negotiated_headers(self):
        app = hug.Group()
        events = []

        @app.format(type(None), to="json")
        def done(value) -> str:
            events.append("converted")
            return "done"

        @app.post("/empty", status=204)
        def empty() -> type(None):
            events.append("empty")

        @app.get("/price")
        def price() -> Money:
            return bill.total

        with hug.TestClient(app) as client:
            self.assertEqual(client.post("/empty").status_code, 204)
            self.assertEqual(events, ["empty"])
            for accept in ("text/plain", "application/json"):
                reply = client.get("/price", headers={"Accept": accept})
                self.assertEqual(reply.status_code, 200)
                self.assertEqual(reply.headers.get("vary"), "Accept")

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_mcp_dynamic_inheritance_and_null(self):
        @dataclass
        class Special(Money):
            pass

        def price():
            return Special(bill.total.amount, "USD")

        @hug.override(price, Special, to="json")
        def special(value) -> str:
            return "special"

        def empty() -> None:
            return None

        @hug.override(empty, type(None), to="json")
        def done(value) -> str:
            return "done"

        server = hug.MCP("views")
        server.tool()(price)
        server.tool()(empty)

        async def run():
            async with hug.MCPClient(server) as client:
                for name, result, text in (
                    ("price", "special", "USD 19.90"),
                    ("empty", "done", "done"),
                ):
                    with self.subTest(name=name):
                        reply = await client.call_tool(name, {})
                        self.assertEqual(reply.structured_content, {"result": result})
                        self.assertIn(text, str(reply.content))

        asyncio.run(run())

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_mcp_wrapped_text_only(self):
        from typing import Annotated, TypedDict

        @dataclass
        class Item:
            number: int

        class Row(TypedDict):
            item: Item

        for hint in (list[Row], Annotated[Row, "public"], Row | None):
            with self.subTest(hint=hint):

                def read() -> hint:
                    row = {"item": Item(1)}
                    return [row] if hint == list[Row] else row  # noqa: B023 - invoked inside the loop

                @hug.override(read, Item, to="text")
                def show(value) -> str:
                    return "one"

                server = hug.MCP("rows")
                server.tool()(read)

                async def run(server=server):
                    async with hug.MCPClient(server) as client:
                        reply = await client.call_tool("read", {})
                        self.assertIn("one", str(reply.content))
                        self.assertIn("number", str(reply.structured_content))

                asyncio.run(run())

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_bare_sequence(self):
        import typing
        from collections.abc import Sequence

        for hint in (Sequence, typing.Sequence):

            def prices() -> hint:
                return [bill.total]

            server = hug.MCP("prices")
            server.tool()(prices)

            async def run(server=server):
                async with hug.MCPClient(server) as client:
                    reply = await client.call_tool("prices", {})
                    self.assertEqual(
                        reply.structured_content, {"result": ["19.90 USD"]}
                    )
                    self.assertIn("USD 19.90", str(reply.content))

            asyncio.run(run())

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_mcp_shared_sibling(self):
        seen = []

        @dataclass
        class Item:
            number: int

        @dataclass
        class Pair:
            item: Item
            price: Money

        def read() -> Pair:
            return Pair(Item(7), bill.total)

        @hug.override(read, Item, to="json")
        def number(value) -> str:
            seen.append(value.number)
            return "seven"

        server = hug.MCP("shared")
        server.tool()(read)

        async def run():
            async with hug.MCPClient(server) as client:
                for _ in range(2):
                    reply = await client.call_tool("read", {})
                    self.assertIn("seven", str(reply.content))
                    self.assertIn("USD 19.90", str(reply.content))
                    self.assertEqual(reply.structured_content["item"], "seven")
                self.assertEqual(seen, [7, 7])

        asyncio.run(run())

    @unittest.skipUnless(find_spec("typing_extensions"), "needs typing_extensions")
    def test_read_only_field(self):
        import typing_extensions as ext

        if not hasattr(ext, "ReadOnly"):
            self.skipTest("needs ReadOnly")

        class Row(ext.TypedDict):
            total: ext.ReadOnly[Money]

        def read() -> Row:
            return {"total": bill.total}

        self.assertEqual(hug.present(read, read()), {"total": "19.90 USD"})

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_mcp_json_only_arrays(self):
        import typing
        from collections.abc import Sequence
        from unittest.mock import patch

        self.enterContext(patch.dict(globals()["__hug_formats__"], clear=True))

        @dataclass
        class Item:
            n: int

        @hug.output_format(Item, to="json")
        def number(value) -> int:
            return value.n

        async def check(server):
            async with hug.MCPClient(server) as client:
                (tool,) = await client.list_tools()
                reply = await client.call_tool("read", {})
                self.assertEqual(reply.structured_content, {"result": [4]})
                self.assertEqual(
                    tool.outputSchema["properties"]["result"]["type"], "array"
                )

        for hint in (
            Sequence,
            typing.Sequence,
            Sequence[typing.Any],
            list[typing.Any],
            list,
        ):
            with self.subTest(hint=hint):

                def read() -> hint:
                    return [Item(4)]

                server = hug.MCP("array")
                server.tool()(read)
                asyncio.run(check(server))

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_mcp_copied_context(self):
        from contextvars import copy_context

        saved = []
        item = Money(Decimal(1), "USD")

        def read() -> list[Money]:
            return [item]

        @hug.override(read, Money, to="json")
        def amount(value) -> str:
            saved.append(copy_context())
            return str(value.amount)

        server = hug.MCP("copied")
        server.tool()(read)

        async def run():
            async with hug.MCPClient(server) as client:
                reply = await client.call_tool("read", {})
                self.assertEqual(reply.structured_content, {"result": ["1"]})

        asyncio.run(run())
        for n in ("2", "3"):
            item.amount = Decimal(n)
            self.assertEqual(saved[0].run(hug.present, read, read()), [n])

    def test_projection(self):
        self.assertIs(invoice(), bill)
        self.assertIs(hug.local(invoice)(), bill)
        self.assertEqual(hug.present(invoice, bill), {"total": "19.90 USD"})

        def prices() -> list[Money]:
            return []

        self.assertEqual(hug.present(prices, []), [])
        self.assertEqual(hug.present(prices, [bill.total]), ["19.90 USD"])

        def price() -> Money:
            return bill.total

        self.assertEqual(hug.present(price, price(), to="text"), "USD 19.90")

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_groups(self):
        first, second = hug.Group(), hug.Group()

        def route() -> Invoice:
            return invoice()

        @first.format(Money, to="json")
        def amount(value: Money) -> str:
            return str(value.amount)

        for app, expected in ((first, "19.90"), (second, "19.90 USD")):
            app.get("/bill")(route)
            app.get("/short", output=lambda public: public["total"])(route)
            path = app.openapi()["paths"]["/bill"]
            schema = path["get"]["responses"]["200"]["content"]["application/json"][
                "schema"
            ]
            self.assertEqual(schema["properties"], {"total": {"type": "string"}})
            with hug.TestClient(app) as client:
                self.assertEqual(client.get("/bill").json(), {"total": expected})
                self.assertEqual(client.get("/short").content, expected.encode())

    @unittest.skipUnless(find_spec("_hug_tui"), "needs terminal")
    def test_image(self):
        from hug._tui_form import Form

        self.assertEqual(Form(photo).answer(), "Map")

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_tool(self):
        app = hug.MCP("shop")
        app.tool()(invoice)
        app.tool()(photo)

        async def run():
            async with hug.MCPClient(app) as client:
                self.assertNotIn("/private", str(await client.call_tool("photo", {})))
                calls.clear()
                reply = await client.call_tool("invoice", {})
                self.assertEqual(len(calls), 1)
                self.assertEqual(reply.structured_content, {"total": "19.90 USD"})
                self.assertIn("USD 19.90", str(reply.content))
                self.assertNotIn("8.71", str(reply))

        asyncio.run(run())

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_accept(self):
        app = hug.Group()
        ran = []

        @app.post("/price")
        def price() -> Money:
            ran.append(1)
            return bill.total

        with hug.TestClient(app) as client:
            self.assertEqual(
                client.post("/price", headers={"Accept": "image/png"}).status_code, 406
            )
            self.assertEqual(ran, [])
            self.assertEqual(
                client.post(
                    "/price", headers={"Accept": "application/json;q=0, */*;q=.7"}
                ).content,
                b"USD 19.90",
            )
            self.assertEqual(client.post("/price").json(), "19.90 USD")
            self.assertEqual(len(ran), 2)

    def test_neutral_atomic_and_specific(self):
        import json
        import plistlib

        group = hug.Group()

        @dataclass
        class Price(Money):
            pass

        item = Price(bill.total.amount, bill.total.currency)

        def show(value) -> str:
            return value.currency

        self.assertIs(group.format(Price, to="structured")(show), show)

        @dataclass
        class Other:
            currency: str

        with self.assertRaisesRegex(ValueError, "Duplicate"):
            group.format(Other, Price, to="structured")(show)
        group.format(Other, to="structured")(show)

        def price() -> Price:
            return item

        hug.override(price, Price, to="text")(label)

        def render(to):
            return hug.present(price, price(), group=group, to=to)

        self.assertEqual(json.dumps(render("json")), '"USD"')
        self.assertEqual(plistlib.loads(plistlib.dumps(render("plist"))), "USD")

        @group.format(Price, to="plist")
        def specific(value) -> str:
            return str(value.amount)

        self.assertEqual(plistlib.loads(plistlib.dumps(render("plist"))), "19.90")
        self.assertEqual(render("json"), "USD")
        self.assertIs(price(), item)
        self.assertEqual(render("text"), "USD 19.90")
        self.assertEqual(hug.present(price, price(), to="text"), "USD 19.90")

    def test_declared_and_dynamic(self):
        @dataclass
        class Special(Money):
            extra: str

        @dataclass
        class Child(Special):
            pass

        def dynamic():
            return [Child(Decimal("2.00"), "CAD", "unexpected")]

        def declared() -> list[Money | None]:
            return dynamic()

        def special(value) -> str:
            return "special"

        for order in (True, False):
            group = hug.Group()
            pairs = [(Special, special), (Money, money)]
            for kind, converter in pairs if order else reversed(pairs):
                group.format(kind, to="json")(converter)
            self.assertEqual(hug.present(dynamic, dynamic(), group=group), ["special"])
            self.assertEqual(
                hug.present(declared, [*declared(), None], group=group),
                ["2.00 CAD", None],
            )
        loop = []
        loop.append(loop)
        with self.assertRaises(hug.GuaranteeError):
            hug.present(dynamic, loop)

    def test_validated_copy(self):
        from typing import Annotated, TypedDict

        class Amount(TypedDict):
            cents: Annotated[int, hug.Range(gt=0)]

        group = hug.Group()
        seen = []

        @group.format(Invoice, to="json")
        def cents(value) -> Amount:
            seen.append(vars(value))
            return {"cents": int(value.total.amount * 100), "_secret": "no", "extra": 2}

        self.assertEqual(hug.present(invoice, bill, group=group), {"cents": 1990})
        self.assertEqual(list(seen[0]), ["total"])
        with self.assertRaises(hug.GuaranteeError):
            hug.present(
                invoice, Invoice(Money(Decimal(-1), "USD"), bill._margin), group=group
            )
        broken = Invoice(bill.total, bill._margin)
        del broken.total
        with self.assertRaises(hug.GuaranteeError):
            hug.present(invoice, broken, group=group)
        self.assertEqual(len(seen), 2)

    def test_converter_errors(self):
        def wrong(value) -> int:
            return None

        def raised(value) -> int:
            raise RuntimeError("private")

        for failing in (wrong, raised):
            group = hug.Group()
            group.format(Invoice, to="json")(failing)
            with self.assertRaises(hug.GuaranteeError) as error:
                hug.present(invoice, bill, group=group)
            self.assertNotIn("private", str(error.exception))

        def cycle(value) -> Invoice:
            return bill

        with self.assertRaisesRegex(TypeError, "Recursive"):
            group = hug.Group()
            group.format(Invoice, to="json")(cycle)
            hug.present(invoice, bill, group=group)
        with self.assertRaisesRegex(TypeError, "return type"):
            group.format(Money, to="json")(lambda v: v)

        def unknown(value) -> "Missing":  # noqa: F821
            return 1

        with self.assertRaisesRegex(TypeError, "Import"):
            group.format(Money, to="json")(unknown)

    def test_handler_overrides(self):
        def price() -> Money:
            return bill.total

        @hug.override(price, Money, to="ui")
        def shared(value) -> str:
            return "shared"

        @hug.override(price, Money, to="ui", interface="web")
        def website(value) -> str:
            return "web"

        self.assertEqual(
            hug.present(price, price(), to="ui", interface="desktop"), "shared"
        )
        self.assertEqual(hug.present(price, price(), to="ui", interface="web"), "web")

    @unittest.skipUnless(find_spec("_hug_cli"), "needs CLI")
    def test_group_flag(self):
        import io
        from contextlib import redirect_stdout

        app = hug.Group()
        namespace = {"Money": Money, "bill": bill, "__name__": "catalog"}
        exec("def total() -> Money: return bill.total", namespace)  # noqa: S102 - isolated module
        app.cli()(namespace["total"])
        app.format(Money, to="json")(money)
        app.format(Money, to="text")(label)
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(app.main(["total", "--json"]), 0)
        self.assertEqual(output.getvalue().strip(), '"19.90 USD"')

    @unittest.skipUnless(find_spec("_hug_cli"), "needs CLI")
    def test_cli(self):
        import io
        from contextlib import redirect_stdout

        def price() -> Money:
            return bill.total

        @hug.override(price, Money, to="text", interface="cli")
        def command(value) -> str:
            return "cli"

        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(hug.Command(price, result="print").main(["--json"]), 0)
        self.assertEqual(output.getvalue().strip(), '"19.90 USD"')
        for policy, expected in (("print", "cli"), ("json", '"19.90 USD"')):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(
                    hug.Command(
                        price,
                        **(
                            {"output": "json"}
                            if policy == "json"
                            else {"result": policy}
                        ),
                    ).main([]),
                    0,
                )
            self.assertEqual(output.getvalue().strip(), expected)

    @unittest.skipUnless(find_spec("_hug_tui"), "needs terminal")
    def test_terminal(self):
        from hug._tui_form import Form

        def price() -> Money:
            return bill.total

        @hug.override(price, Money, to="ui", interface="tui")
        def terminal(value) -> type(hug.text("ok")):
            return hug.text("terminal")

        self.assertEqual(Form(price).answer(), "terminal")

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_inclusion_and_override(self):
        parent, child = hug.Group(), hug.Group()

        @parent.format(Money, to="json")
        def outer(value) -> str:
            return "outer"

        @child.format(Money, to="json")
        def inner(value) -> str:
            return "inner"

        def price() -> Money:
            return bill.total

        def other() -> Money:
            return bill.total

        @hug.override(other, Money, to="json")
        def shared(value) -> str:
            return "shared"

        @hug.override(other, Money, to="json", interface="http")
        def route(value) -> str:
            return "http"

        child.get("/price")(price)
        child.get("/other")(other)
        parent.include(child)
        with hug.TestClient(parent) as client:
            self.assertEqual(client.get("/price").json(), "inner")
            self.assertEqual(client.get("/other").json(), "http")

    @unittest.skipUnless(find_spec("_hug_http"), "needs HTTP")
    def test_denied_and_failed(self):
        import io
        from contextlib import redirect_stderr

        group = hug.Group()
        events = []

        @group.format(Money, to="json")
        def invalid(value) -> str:
            events.append("convert")
            raise RuntimeError("private")

        @group.post("/denied", requires=lambda: False)
        def denied() -> Money:
            events.append("denied")
            return bill.total

        @group.post("/save")
        def save() -> Money:
            events.append("saved")
            return bill.total

        with redirect_stderr(io.StringIO()), hug.TestClient(group) as client:
            self.assertEqual(client.post("/denied").status_code, 403)
            response = client.post("/save")
            self.assertEqual(response.status_code, 500)
            self.assertNotIn(b"private", response.content)
        self.assertEqual(events, ["saved", "convert"])

    @unittest.skipUnless(find_spec("_hug_mcp"), "needs MCP")
    def test_mcp_override_and_empty_schema(self):
        app = hug.MCP("shop")

        def prices() -> list[Money]:
            return []

        @hug.override(prices, Money, to="json", interface="mcp")
        def cents(value) -> int:
            return int(value.amount * 100)

        app.tool()(prices)

        async def run():
            async with hug.MCPClient(app) as client:
                (tool,) = await client.list_tools()
                shape = tool.outputSchema["properties"]["result"]
                self.assertEqual(shape["items"]["type"], "integer")
                result = await client.call_tool("prices", {})
                self.assertEqual(result.structured_content, {"result": []})

        asyncio.run(run())

    def test_typed_mapping_and_enum(self):
        from enum import Enum
        from typing import TypedDict

        class State(Enum):
            OPEN = "open"

        class Line(TypedDict):
            amount: Money | None
            state: State

        def rows() -> list[Line]:
            return [{"amount": None, "state": State.OPEN, "extra": "private"}]

        group = hug.Group()

        @group.format(State, to="json")
        def state(public) -> str:
            return public.upper()

        self.assertEqual(
            hug.present(rows, rows(), group=group), [{"amount": None, "state": "OPEN"}]
        )
        with self.assertRaises(hug.GuaranteeError):
            hug.present(rows, [{"state": State.OPEN}], group=group)

    def test_explicit_foreign_provider(self):
        class Measurement:
            def __init__(self, n):
                self.n = n

        class Extra(Measurement):
            pass

        def length() -> Measurement:
            return Measurement(7)

        group = hug.Group()

        @group.format(Measurement, to="structured", opaque=True)
        def units(value) -> int:
            return value.n

        self.assertEqual(hug.present(length, length(), group=group), 7)
        with self.assertRaises(hug.GuaranteeError):
            hug.present(length, Extra(7), group=group)
        with self.assertRaises(TypeError):
            hug.present(length, length())
        with self.assertRaises(TypeError):
            group.format(Invoice, to="structured", opaque=True)(units)

    @unittest.skipUnless(find_spec("_hug_dev"), "full negotiation")
    def test_suffix(self):
        app = hug.Group()

        @app.get("/price")
        def price() -> Money:
            return bill.total

        fmt = hug.output_format
        negotiation = fmt.Negotiation(
            {"application/json": fmt.json, "text/plain": fmt.text},
            suffixes={"txt": "text/plain"},
        )
        with hug.TestClient(app, negotiation=negotiation) as client:
            reply = client.get("/price.txt")
            self.assertEqual(reply.content, b"USD 19.90")
