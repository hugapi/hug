"""Explicit local MCP applications, tested from the installed wheel."""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


async def tool_named(app, name):
    return next((t for t in await app.list_tools() if t.name == name), None)


class Selection(unittest.TestCase):
    def test_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            script = root / "app.py"
            script.write_text("""from hug import MCP as Server
from pathlib import Path
Path("imported").touch()
api = Server()
def helper(): pass
@api.tool(name="one", timeout=3)
def add(n: int) -> int: return n + 1
@api.tool(name="price", version=1)
def old_price() -> int: return 1
@api.tool(name="price", version="2.0")
def price() -> int: return 2
@api.prompt
def hello() -> str: return "Hello"
@api.resource("demo://info")
def info() -> str: return "Info"
""")

            def preview(*args):
                return subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-m",
                        "hug._mcp",
                        "app.py",
                        "--preview",
                        *args,
                    ],
                    capture_output=True,
                    check=False,
                    text=True,
                    cwd=root,
                    timeout=10,
                )

            all_items = preview()
            self.assertEqual(all_items.returncode, 0, all_items.stderr)
            self.assertIn("prompt hello", all_items.stdout)
            self.assertIn("resource demo://info", all_items.stdout)
            self.assertIn("tool price@1 <- old_price", all_items.stdout)
            self.assertIn("tool price@2.0 <- price", all_items.stdout)
            self.assertNotIn("helper", all_items.stdout)
            self.assertEqual(preview("--tool", "one").stdout.strip(), "tool one <- add")
            self.assertEqual(preview("--tool", "helper").returncode, 2)
            self.assertFalse((root / "imported").exists())
            script.write_text(script.read_text().replace("old_price", "price"))
            self.assertIn("tool price@1 <- price", preview().stdout)
            self.assertFalse((root / "imported").exists())
            if not importlib.util.find_spec("mcp"):
                return  # Review needs no SDK. Serving does.
            bound = subprocess.run(
                [sys.executable, "-I", "-m", "hug._mcp", "app.py"],
                cwd=root,
                input="",
                text=True,
                capture_output=True,
                check=False,
                timeout=10,
            )
            self.assertEqual(bound.returncode, 0, bound.stderr)
            script.write_text(script.read_text() + "api.tool(helper)\n")
            result = subprocess.run(
                [sys.executable, "-I", "-m", "hug._mcp", "app.py"],
                cwd=root,
                input="",
                text=True,
                capture_output=True,
                check=False,
                timeout=10,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")

    def test_duplicate(self):
        from hug import MCP

        app = MCP()

        @app.tool
        def echo(text: str) -> str:
            return text

        self.assertEqual(echo("direct"), "direct")
        with self.assertRaises(ValueError):
            app.tool(echo)


@unittest.skipUnless(importlib.util.find_spec("mcp"), "needs hug[mcp]")
class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_catalog_pages_and_metadata(self):
        from mcp.shared.exceptions import McpError

        from hug import MCP

        with self.assertRaises(ValueError):
            MCP(list_page_size=0)
        app = MCP(list_page_size=1)

        @app.tool
        def first_item(limit: int = 1) -> int:
            return limit

        @app.tool(title="Last page")
        def last() -> str:
            return "ok"

        for name in ("a", "b"):
            app.resource(f"sample://{name}/{{limit}}")(first_item)
            app.resource(f"sample://{name}")(last)
            app.prompt(name=name)(last)

        async with app.session() as raw:
            self.assertEqual(
                (await raw.call_tool("last")).structuredContent, {"result": "ok"}
            )
            page = await raw.list_tools()
            self.assertEqual(len(page.tools), 1)
            tool = page.tools[0]
            self.assertEqual(tool.title, "First Item")
            self.assertIsNone(tool.description)
            self.assertNotIn("required", tool.inputSchema)
            self.assertFalse(tool.inputSchema["additionalProperties"])
            self.assertEqual(
                tool.outputSchema["properties"]["result"], {"type": "integer"}
            )
            self.assertIsNotNone(page.nextCursor)
            with self.assertRaises(McpError) as err:
                await raw.list_tools(cursor="unknown")
            self.assertEqual(err.exception.error.code, -32602)
        async with app.client() as client:
            self.assertEqual(
                [tool.title for tool in await client.list_tools()],
                ["First Item", "Last page"],
            )
            self.assertEqual(len(await client.list_prompts()), 2)
            self.assertEqual(len(await client.list_resources()), 2)
            self.assertEqual(len(await client.list_resource_templates()), 2)
            self.assertEqual((await client.call_tool("last")).data, "ok")

    async def test_protocol_imports_and_raw_session(self):
        from mcp import types
        from mcp.types import TextResourceContents, ToolAnnotations
        from pydantic import AnyUrl

        from hug import MCP

        self.assertIs(ToolAnnotations, types.ToolAnnotations)
        self.assertIs(TextResourceContents, types.TextResourceContents)
        app = MCP()

        @app.resource("guide://start")
        def start() -> str:
            return "Start here"

        async with app.session() as session:
            result = await session.read_resource(AnyUrl("guide://start"))
            self.assertIsInstance(result.contents[0], TextResourceContents)
            self.assertEqual(result.contents[0].text, start())

    async def test_catalog_selection_before_dispatch(self):
        from hug import MCP

        child = MCP()
        calls = []

        @child.tool(name="price", version="2", tags={"preview"})
        def latest() -> str:
            calls.append("latest")
            return "new"

        @child.tool(name="price", version="1", tags={"public"})
        def stable() -> int:
            calls.append("stable")
            return 1

        @child.tool
        def private() -> str:
            calls.append("private")
            return "private"

        child.disable(tags=set())
        self.assertEqual(len(await child.list_tools()), 3)
        child.enable(tags={"public"}, only=True)
        parent = MCP()
        parent.mount(child)
        child.enable(names={"price", "private"})
        self.assertEqual(len(await child.list_tools()), 3)
        self.assertEqual(calls, [])
        async with parent.client() as client:
            self.assertEqual([t.name for t in await client.list_tools()], ["price"])
            with self.assertRaises(MCP.Error):
                await client.call_tool("private")
            self.assertEqual((await client.call_tool("price")).data, 1)
        self.assertEqual(calls, ["stable"])
        parent.disable(keys={"tool:price@1"})
        self.assertEqual(await parent.list_tools(), [])
        self.assertEqual(private(), "private")

    async def test_typed_client_values_preserve_wire_types(self):
        from datetime import date

        from hug import MCP

        app = MCP()

        @app.tool
        def pair() -> tuple[date, int]:
            return date(2026, 8, 27), 3

        @app.tool(
            output_schema={
                "type": "object",
                "properties": {"count": {"enum": [True, 1]}},
            }
        )
        def counts() -> dict:
            return {"count": 1.0}

        async with app.client() as client:
            result = await client.call_tool("pair")
            self.assertEqual(result.data, pair())
            self.assertEqual(result.structured_content, {"result": ["2026-08-27", 3]})
            result = await client.call_tool("counts")
            self.assertIs(type(result.structured_content["count"]), float)
            self.assertIs(type(result.data.count), int)

    async def test_version_views(self):
        from hug import MCP

        app = MCP()
        calls = []

        @app.tool(version="2025-01-01")
        def quote(metadata: dict | None = None) -> str:
            calls.append(metadata)
            return "old"

        @app.tool(name="quote", version="2025-02-01")
        def new() -> str:
            calls.append(None)
            return "new"

        @app.tool
        def shared() -> int:
            return 5

        @app.resource("demo://notes/{number}")
        def note(number: int) -> str:
            return str(number)

        older = app.versions("<2025-02-01", name="January")
        self.assertEqual(older.name, "January")
        self.assertEqual(len(await older.list_resource_templates()), 1)
        self.assertIsNotNone(await tool_named(older, "shared"))
        self.assertIsNone(
            await tool_named(
                app.versions("2025-01-01", include_unversioned=False), "shared"
            )
        )
        async with app.client() as client:
            tool = next(t for t in await client.list_tools() if t.name == "quote")
            self.assertEqual(tool.meta["hug"]["versions"], ["2025-02-01", "2025-01-01"])
            self.assertEqual(calls, [])
            self.assertEqual(
                (await older.call_tool("quote", {"metadata": {"a": 1}})).data,
                "old",
            )
            self.assertEqual((await client.call_tool("quote")).data, "new")
        app.disable(version="<2025-02-01")
        self.assertIsNone(await tool_named(app.versions("2025-01-01"), "quote"))
        self.assertEqual(
            (await tool_named(app, "quote")).meta["hug"]["versions"], ["2025-02-01"]
        )
        self.assertIsNotNone(await tool_named(older, "quote"))
        self.assertEqual(calls, [{"a": 1}, None])

    async def test_version_selection(self):
        from hug import MCP

        calls = []
        child = MCP()

        @child.tool(name="quote", version="1.10")
        def current() -> int:
            calls.append("current")
            return 10

        @child.tool(name="quote", version="1.9")
        def earlier() -> str:
            calls.append("earlier")
            return "nine"

        with self.assertRaises(ValueError):
            child.tool(earlier, name="quote")
        with self.assertRaises(ValueError):
            child.tool(earlier, name="quote", version="1.9")
        with self.assertRaises(ValueError):
            child.tool(earlier, meta={"hug": {"version": "2"}})
        app = MCP()
        app.mount(child, "desk")
        child.tool(current, name="quote", version=2)
        self.assertEqual([t.version for t in await app.list_tools()], ["1.10", "1.9"])
        self.assertEqual((await tool_named(child, "quote")).version, "2")
        async with app.client() as client:
            self.assertEqual(
                [t.name for t in await client.list_tools()], ["desk_quote"]
            )
            self.assertEqual((await client.call_tool("desk_quote")).data, 10)
        self.assertEqual(
            (await app.versions("1.9").call_tool("desk_quote")).data, "nine"
        )
        self.assertEqual(calls, ["current", "earlier"])
        self.assertEqual(earlier(), "nine")

    async def test_alternate_success_schemas(self):
        from copy import deepcopy
        from dataclasses import asdict

        import httpx

        from hug import MCP

        def response(key):
            return {
                "description": key,
                "content": {
                    "application/json": {
                        "schema": {
                            "type": "object",
                            "properties": {key: {"type": "integer"}},
                            "required": [key],
                        }
                    }
                },
            }

        spec = {
            "openapi": "3.1.0",
            "paths": {
                "/reports": {
                    "post": {
                        "operationId": "submit",
                        "responses": {
                            "202": response("job"),
                            "200": response("report"),
                            "400": response("rejected"),
                        },
                    }
                }
            },
        }
        before = deepcopy(spec)
        calls = []

        def respond(request):
            calls.append(request.url.path)
            return httpx.Response(202, json={"job": 1, "_internal": "private"})

        async with httpx.AsyncClient(
            base_url="https://example.test", transport=httpx.MockTransport(respond)
        ) as upstream:
            app = MCP.from_openapi(spec, upstream, "submit")
            async with app.client() as client:
                (tool,) = await client.list_tools()
                self.assertEqual(len(tool.outputSchema["anyOf"]), 2)
                self.assertNotIn("rejected", str(tool.outputSchema))
                self.assertEqual(calls, [])
                result = await client.call_tool("submit")
                self.assertEqual(asdict(result.data), {"job": 1})
                self.assertEqual(result.structured_content, {"job": 1})
            self.assertEqual(calls, ["/reports"])
            self.assertEqual(spec, before)
            schema = spec["paths"]["/reports"]["post"]["responses"]["200"]["content"][
                "application/json"
            ]
            schema["schema"] = {"$ref": "https://example.test/types"}
            with self.assertRaisesRegex(ValueError, "local"):
                MCP.from_openapi(spec, upstream, "submit")
            self.assertEqual(calls, ["/reports"])

    async def test_prompt_wire_arguments(self):
        from hug import MCP

        app = MCP()
        calls = []

        @app.prompt(meta={"team": "docs"})
        def total(numbers: list[int], title: str) -> str:
            calls.append(numbers)
            return f"{title} {sum(numbers)}"

        async with app.client() as client:
            reply = await client.get_prompt(
                "total", {"numbers": "[2,3]", "title": "null"}
            )
            self.assertEqual(reply.messages[0].content.text, "null 5")
            self.assertEqual(reply.meta, {"team": "docs"})
            self.assertEqual(calls, [[2, 3]])

    async def test_public_openapi_operation(self):
        import json

        import httpx

        from hug import MCP

        sent = []

        def send(request):
            sent.append(request)
            if "fail" in request.url.path:
                return httpx.Response(503, text="backend detail")
            if "move" in request.url.path:
                return httpx.Response(
                    307, headers={"Location": "https://other.invalid/"}
                )
            return httpx.Response(200, json={"updated": True, "_internal": "hidden"})

        route = {
            "operationId": "update",
            "parameters": [
                {
                    "in": "path",
                    "name": "item",
                    "required": True,
                    "schema": {"type": "string"},
                }
            ],
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {
                            "type": "object",
                            "properties": {"amount": {"type": "integer", "minimum": 1}},
                            "required": ["amount"],
                        }
                    }
                },
            },
            "responses": {"200": {"description": "OK"}},
        }
        spec = {
            "openapi": "3.1.0",
            "paths": {
                "/items/{item}": {"post": route},
                "/erase": {"post": {"operationId": "erase"}},
            },
        }
        async with httpx.AsyncClient(
            base_url="https://example.invalid",
            transport=httpx.MockTransport(send),
            follow_redirects=True,
        ) as http:
            with self.assertRaises(ValueError):
                MCP.from_openapi(spec, http)
            with self.assertRaises(ValueError):
                MCP.from_openapi(spec, http, "unknown")
            selected = MCP.from_openapi(spec, http, "update")
            app = MCP()
            app.mount(selected, "store")
            names = [t.name for t in await app.list_tools()]
            self.assertEqual(names, ["store_update"])
            route.clear()
            self.assertEqual(sent, [])
            async with app.client() as client:
                for arguments in (
                    {"item": "x", "amount": 0},
                    {"item": "a/b", "amount": 1},
                    {"item": "a", "amount": 1, "extra": True},
                ):
                    with self.assertRaises(MCP.Error):
                        await client.call_tool("store_update", arguments)
                self.assertEqual(sent, [])
                result = await client.call_tool(
                    "store_update", {"item": "a b", "amount": 2}
                )
                self.assertEqual(result.structured_content, {"updated": True})
                self.assertNotIn("hidden", result.content[0].text)
                self.assertEqual(sent[0].url.raw_path, b"/items/a%20b")
                self.assertEqual(json.loads(sent[0].content), {"amount": 2})
                for item in ("fail", "move"):
                    with self.assertRaises(MCP.Error) as failure:
                        await client.call_tool(
                            "store_update", {"item": item, "amount": 3}
                        )
                    self.assertNotIn("backend detail", str(failure.exception))
                self.assertEqual(len(sent), 3)

    async def test_uri_bindings(self):
        from mcp.shared.exceptions import McpError
        from pydantic import Field

        from hug import MCP
        from hug import _mcp_uri as mcp_uri

        template = "data://docs/café/{path*}.txt{?limit,tags*}"
        args = {"path": "a/b", "limit": "2", "tags": ["a,b", "x y"]}
        uri = "data://docs/caf%C3%A9/a/b.txt?limit=2&tags=a%2Cb&tags=x%20y"
        self.assertEqual(mcp_uri.match(uri, template), args)
        self.assertIsNone(mcp_uri.match("demo://a/b", "demo://{x}/{x}"))
        self.assertEqual(
            mcp_uri.match("demo://x/y/x", "demo://{x}/{rest*}/{x}"),
            {"x": "x", "rest": "y"},
        )
        self.assertIsNone(mcp_uri.match("demo://x/y", "demo://{x}"))
        self.assertEqual(mcp_uri.match("demo://x%2Fy", "demo://{x}"), {"x": "x/y"})

        app = MCP()
        calls = []

        @app.resource(template)
        def docs(
            path: str, tags: list[str], limit: int = Field(default=3, alias="size")
        ) -> str:
            calls.append((path, tags, limit))
            return path

        self.assertEqual((await app.read_resource(uri)).contents[0].text, "a/b")
        self.assertEqual(calls, [("a/b", ["a,b", "x y"], 2)])
        await app.read_resource(uri.replace("limit=2&", ""))
        self.assertEqual(calls.pop(), ("a/b", ["a,b", "x y"], 3))
        with self.assertRaises(McpError):
            await app.read_resource(uri.replace("limit=2", "limit=bad"))
        self.assertEqual(len(calls), 1)

        @app.resource("items://{category}{?tags,ids}")
        def search(
            category: str,
            tags: list[str] = Field(default_factory=list),  # noqa: B008 - exercise declaration syntax
            ids: list[int] | None = None,
        ) -> str:
            return f"{category} {tags} {ids}"

        self.assertEqual(
            (await app.read_resource("items://books?ids=1,2")).contents[0].text,
            "books [] [1, 2]",
        )

    async def test_single_request(self):
        from hug import MCP

        app = MCP()
        calls = []
        schema = {
            "type": "object",
            "required": ["value"],
            "properties": {"value": {"type": "integer"}},
        }

        @app.tool(output_schema=schema)
        def number(value: int) -> dict[str, int]:
            calls.append(value)
            return {"value": value} if value >= 0 else {"other": value}

        @app.tool(output_schema=None)
        def answer() -> int:
            return 42

        @app.resource("item://data/{name}")
        def item(name: str) -> str:
            return name

        @app.prompt
        def greet(name: str) -> str:
            return "Hi " + name

        schema.clear()
        parent = MCP()
        parent.mount(app, "one")
        tools = {t.name: t for t in await parent.list_tools()}
        self.assertEqual(tools["one_number"].outputSchema["required"], ["value"])
        self.assertIsNone(tools["one_answer"].outputSchema)
        self.assertEqual(calls, [])
        self.assertEqual(
            (await parent.call_tool("one_number", {"value": 1})).data.value, 1
        )
        with self.assertRaisesRegex(MCP.Error, "Invalid structured content"):
            await parent.call_tool("one_number", {"value": -1})
        failure = await parent.call_tool(
            "one_number", {"value": "bad"}, raise_on_error=False
        )
        self.assertTrue(failure.is_error)
        self.assertEqual(calls, [1, -1])
        self.assertEqual(number(-1), {"other": -1})
        reply = await app.call_tool("answer")
        self.assertIsNone(reply.structured_content)
        self.assertEqual(reply.content[0].text, "42")
        self.assertEqual(
            (await app.read_resource("item://data/book")).contents[0].text, "book"
        )
        self.assertEqual(
            (await app.render_prompt("greet", {"name": "Ada"}))
            .messages[0]
            .content.text,
            "Hi Ada",
        )
        with self.assertRaises(ValueError):
            app.tool(answer, name="invalid", output_schema={"type": "integer"})

    async def test_catalog(self):
        from mcp.shared.exceptions import McpError
        from pydantic import AnyUrl

        from hug import MCP

        app = MCP()
        calls = []

        @app.tool
        def result(x: int) -> dict[str, int]:
            calls.append(x)
            return {"result": x}

        @app.tool
        async def twice(x: int) -> int:
            return 2 * x

        @app.resource("demo://item/{name}")
        def item(name: str) -> str:
            calls.append(name)
            return name

        @app.resource("demo://item/latest")
        def latest() -> str:
            return "static"

        @app.prompt
        def greet(name: str = "World") -> str:
            if name == "error":
                raise ValueError("internal detail")
            return f"Hello {name}"

        async with app.session() as client:
            tools = (await client.list_tools()).tools
            self.assertEqual([tool.name for tool in tools], ["result", "twice"])
            self.assertNotIn("x-fastmcp-wrap-result", tools[0].outputSchema)
            self.assertTrue(tools[1].outputSchema["x-fastmcp-wrap-result"])
            self.assertFalse(
                (await client.list_prompts()).prompts[0].arguments[0].required
            )
            self.assertEqual(
                len((await client.list_resource_templates()).resourceTemplates), 1
            )
            self.assertEqual(calls, [])
            self.assertTrue((await client.call_tool("result", {"x": "bad"})).isError)
            self.assertEqual(calls, [])
            self.assertEqual(
                (await client.call_tool("result", {"x": 4})).structuredContent,
                {"result": 4},
            )
            self.assertEqual(
                (await client.call_tool("twice", {"x": 4})).structuredContent,
                {"result": 8},
            )
            self.assertEqual(
                (await client.read_resource(AnyUrl("demo://item/latest")))
                .contents[0]
                .text,
                "static",
            )
            self.assertEqual(
                (await client.read_resource(AnyUrl("demo://item/A%20B")))
                .contents[0]
                .text,
                "A B",
            )
            self.assertEqual(
                (await client.get_prompt("greet")).messages[0].content.text,
                "Hello World",
            )
            with self.assertRaises(McpError) as error:
                await client.get_prompt("greet", {"name": "error"})
            self.assertNotIn("internal detail", str(error.exception))
            with self.assertRaises(McpError):
                await client.read_resource(AnyUrl("demo://item/missing/path"))
            self.assertEqual(calls, [4, "A B"])

        async with app.client() as client:
            self.assertEqual(
                (await client.call_tool("result", {"x": 6})).data, {"result": 6}
            )
            self.assertEqual((await client.call_tool("twice", {"x": 6})).data, 12)

    async def test_nested_constraints(self):
        from typing import Annotated

        from pydantic import BaseModel, Field

        from hug import MCP

        class Item(BaseModel):
            name: Annotated[str, Field(max_length=3)]

        app = MCP()
        calls = []

        @app.tool
        def collect(
            item: Item, extra: Annotated[list[str], Field(max_length=1)]
        ) -> list[str]:
            calls.append(item.name)
            return [item.name, *extra]

        async with app.session() as client:
            for name, extra in (("long", []), ("a", ["b", "c"])):
                self.assertTrue(
                    (
                        await client.call_tool(
                            "collect", {"item": {"name": name}, "extra": extra}
                        )
                    ).isError
                )
            self.assertEqual(calls, [])
            reply = await client.call_tool(
                "collect", {"item": {"name": "a"}, "extra": ["b"]}
            )
            self.assertEqual(reply.structuredContent, {"result": ["a", "b"]})
            self.assertEqual(calls, ["a"])

    async def test_interaction(self):
        from mcp import types

        from hug import MCP

        app = MCP()
        actions = iter(["accept", "decline", "cancel"])
        progress = []

        async def answer(context, params):
            action = next(actions)
            return types.ElicitResult(
                action=action, content={"value": "Ada"} if action == "accept" else None
            )

        async def record(fraction, total, message):
            progress.append((fraction, total, message))

        @app.tool
        async def ask() -> str:
            response = await app.elicit("Name?")
            await app.progress(0.5, "half")
            return response.data if response.action == "accept" else response.action

        @app.tool
        def pixel() -> MCP.Image:
            return MCP.Image(b"abc", "png")

        async with app.client(elicitation_callback=answer) as client:
            for expected in ("Ada", "decline", "cancel"):
                self.assertEqual(
                    (await client.call_tool("ask", progress_callback=record)).data,
                    expected,
                )
            self.assertEqual(progress, [(0.5, 1.0, "half")] * 3)
            image = (await client.call_tool("pixel")).content[0]
            self.assertEqual(
                (image.type, image.mimeType, image.data), ("image", "image/png", "YWJj")
            )
        with self.assertRaises(RuntimeError):
            await app.elicit("Name?")

    async def test_mounted_lifecycle(self):
        import asyncio
        from contextlib import asynccontextmanager
        from typing import Literal

        from hug import MCP

        events = []

        @asynccontextmanager
        async def lifespan(app):
            loop = asyncio.get_running_loop()
            events.append("start")
            try:
                yield {"name": "child", "loop": loop}
            finally:
                self.assertIs(asyncio.get_running_loop(), loop)
                events.append("stop")

        child = MCP(lifespan=lifespan)

        @child.tool(title="Check", tags={"read"}, annotations={"readOnlyHint": True})
        async def check() -> Literal[False]:
            self.assertIs(asyncio.get_running_loop(), child.state["loop"])
            return False

        @child.resource("test://name")
        def name() -> str:
            return child.state["name"]

        @child.prompt
        def question() -> str:
            return child.state["name"] + "?"

        app = MCP()
        app.mount(child, namespace="one")
        with self.assertRaises(ValueError):
            app.mount(child, namespace="one")
        self.assertEqual([t.name for t in await app.list_tools()], ["one_check"])
        self.assertEqual(len(await app.list_resources()), 1)
        self.assertEqual([p.name for p in await app.list_prompts()], ["one_question"])
        self.assertEqual(events, [])
        async with app.client() as client:
            (tool,) = await client.list_tools()
            self.assertEqual(tool.title, "Check")
            self.assertEqual(tool.meta["hug"]["tags"], ["read"])
            self.assertTrue(tool.annotations.readOnlyHint)
            self.assertIs((await client.call_tool("one_check")).data, False)
            self.assertEqual(
                (await client.read_resource("test://one/name"))[0].text, "child"
            )
            self.assertEqual(
                (await client.get_prompt("one_question")).messages[0].content.text,
                "child?",
            )
        self.assertEqual(events, ["start", "stop"])
        with self.assertRaises(RuntimeError):
            _ = child.state

    async def test_public_error(self):
        from hug import MCP

        app = MCP()

        @app.tool
        def fail(public: bool) -> str:
            if public:
                raise MCP.Error("Check your choice")
            raise RuntimeError("sensitive text")

        async with app.client() as client:
            with self.assertRaisesRegex(MCP.Error, "Check your choice"):
                await client.call_tool("fail", {"public": True})
            reply = await client.call_tool(
                "fail", {"public": False}, raise_on_error=False
            )
            self.assertTrue(reply.is_error)
            self.assertNotIn("sensitive text", str(reply.content))

    async def test_http_catalog(self):
        import asyncio

        import httpx

        from hug import MCP

        app = MCP()
        calls = []

        @app.tool
        def value(n: int) -> int:
            calls.append(n)
            return n

        with self.assertRaises(TypeError):
            app.http_app(host="example", authorize=None)

        for token in ("", "contains whitespace"):
            with self.assertRaises(ValueError):
                app.http_app(host="example", bearer=token)
        with self.assertRaises(ValueError):
            app.http_app(host="example", bearer="demo", authorize=lambda h: True)
        asgi = app.http_app(host="example", bearer="demo")
        incoming, outgoing = asyncio.Queue(), asyncio.Queue()
        task = asyncio.create_task(
            asgi({"type": "lifespan"}, incoming.get, outgoing.put)
        )
        await incoming.put({"type": "lifespan.startup"})
        self.assertEqual(
            await asyncio.wait_for(outgoing.get(), 5),
            {"type": "lifespan.startup.complete"},
        )
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=asgi), base_url="http://example"
            ) as http:
                request = {
                    "jsonrpc": "2.0",
                    "method": "tools/call",
                    "params": {"name": "value", "arguments": {"n": 9}},
                    "id": 1,
                }
                http.headers["Accept"] = "application/json, text/event-stream"
                self.assertEqual(
                    (await http.post("/mcp", json=request)).status_code, 401
                )
                denied = await http.post(
                    "/mcp", json=request, headers={"Authorization": "Bearer wrong"}
                )
                self.assertEqual(denied.status_code, 401)
                self.assertEqual(denied.headers["www-authenticate"], "Bearer")
                response = await http.post(
                    "/mcp", json=request, headers={"Authorization": "Bearer demo"}
                )
                self.assertEqual(
                    response.json()["result"]["structuredContent"], {"result": 9}
                )
                self.assertEqual(
                    (await http.post("/mcp", json=request)).status_code, 401
                )
                self.assertEqual(calls, [9])
        finally:
            await incoming.put({"type": "lifespan.shutdown"})
            await asyncio.wait_for(task, 5)

    async def test_input_policy(self):
        from typing import Annotated

        from pydantic import Field, StrictInt

        from hug import MCP, MCPClient

        app = MCP()
        calls = []

        @app.tool
        def count(
            items: list[int],
            n: Annotated[int, Field(title="Count")],
            limit: StrictInt,
            offset: int | None = None,
        ) -> int:
            calls.append((items, n, limit, offset))
            return sum(items) + n

        args = {"items": ["1"], "n": "2", "limit": 4, "offset": None}
        client = MCPClient(app)
        async with client:
            self.assertEqual(
                (await client.list_tools())[0].inputSchema["properties"]["n"]["title"],
                "Count",
            )
            self.assertEqual((await client.call_tool("count", args)).data, 3)
            self.assertTrue(
                (
                    await client.call_tool(
                        "count", args | {"limit": "4"}, raise_on_error=False
                    )
                ).is_error
            )
        strict = MCP(strict_input_validation=True)
        strict.mount(app)
        async with strict.client() as connection:
            self.assertTrue(
                (
                    await connection.call_tool("count", args, raise_on_error=False)
                ).is_error
            )
        self.assertEqual(calls, [([1], 2, 4, None)])
        async with client:
            self.assertEqual(len(await client.list_tools()), 1)

    async def test_custom_results(self):
        from dataclasses import dataclass

        from hug import MCP

        app = MCP()

        @dataclass
        class Receipt:
            status: str
            _internal: str

        @app.tool
        def receipt() -> MCP.Result:
            return MCP.Result("Queued", Receipt("queued", "private"), {"attempt": 1})

        async with app.client() as client:
            reply = await client.call_tool("receipt")
            self.assertEqual(reply.content[0].text, "Queued")
            self.assertEqual(reply.data, {"status": "queued"})
            self.assertEqual(reply.meta, {"attempt": 1})
            self.assertNotIn("private", str(reply.raw))

    async def test_server_identity_and_prompts(self):
        from mcp.shared.exceptions import McpError
        from mcp.types import Icon

        from hug import MCP
        from hug.mcp_protocol import Message, PromptResult

        icons = [Icon(src="https://example.invalid/icon.png", mimeType="image/png")]
        app = MCP(
            "Helper", icons=icons, website_url="https://example.invalid", version="2"
        )
        calls = []

        @app.prompt(icons=icons, meta={"category": "guide"})
        async def guide(topic: str) -> PromptResult:
            calls.append(topic)
            return PromptResult(
                [Message(topic), Message("Got it", role="assistant")],
                description="Guide",
                meta={"locale": "en"},
            )

        @app.prompt
        def invalid():
            return object()

        self.assertEqual((await app.list_prompts())[0].icons, icons)
        self.assertEqual(calls, [])
        async with app.client() as client:
            identity = client.initialize_result.serverInfo
            self.assertEqual(
                (identity.version, identity.icons, identity.websiteUrl),
                ("2", icons, "https://example.invalid"),
            )
            reply = await client.get_prompt("guide", {"topic": "weather"})
            self.assertEqual(
                [(m.role, m.content.text) for m in reply.messages],
                [("user", "weather"), ("assistant", "Got it")],
            )
            self.assertEqual(reply.description, "Guide")
            self.assertEqual(reply.meta, {"locale": "en", "category": "guide"})
            with self.assertRaises(McpError):
                await client.get_prompt("invalid")
        self.assertEqual(calls, ["weather"])

    async def test_explicit_result_contract(self):
        from datetime import date

        from hug import MCP

        schema = {
            "type": "object",
            "properties": {"day": {"$ref": "#/$defs/due%20date"}},
            "required": ["day"],
            "$defs": {"due date": {"type": "string", "format": "date"}},
        }
        for inline in (True, False):
            app = MCP(dereference_schemas=inline)

            @app.tool(output_schema=schema)
            def due() -> MCP.Result:
                return MCP.Result(structured_content={"day": "2026-01-31"})

            @app.tool(output_schema=schema)
            def incomplete() -> MCP.Result:
                return MCP.Result("private", {"bad": "private"})

            @app.tool
            def denied() -> MCP.Result:
                return MCP.Result("Denied", is_error=True)

            async with app.client() as client:
                shape = (await tool_named(app, "due")).outputSchema
                self.assertEqual("$defs" in shape, not inline)
                reply = await client.call_tool("due")
                self.assertEqual(reply.data.day, date(2026, 1, 31))
                self.assertEqual(reply.structured_content, {"day": "2026-01-31"})
                failure = await client.call_tool("incomplete", raise_on_error=False)
                self.assertTrue(failure.is_error)
                self.assertNotIn("private", str(failure))
                with self.assertRaisesRegex(MCP.Error, "Denied"):
                    await client.call_tool("denied")
        self.assertIn("$defs", schema)

    async def test_request_notifications(self):
        from hug import MCP

        app = MCP()
        events = []
        logs = []

        @app.tool
        async def notify() -> str:
            await app.info("working", extra={"items": 3})
            await app.progress(2, "busy", total=3)
            return app.request_id

        async def message(event):
            logs.append((event.level, event.data))

        async def update(value, total, text):
            events.append((value, total, text))

        with self.assertRaises(RuntimeError):
            _ = app.request_id
        with self.assertRaises(ValueError):
            await app.progress(4, total=3)
        async with app.client(
            logging_callback=message, progress_callback=update
        ) as client:
            self.assertTrue((await client.call_tool("notify")).data)
            await client.call_tool("notify", progress_callback=None)
        self.assertEqual(events, [(2, 3, "busy")])
        self.assertEqual(
            logs, [("info", {"msg": "working", "extra": {"items": 3}})] * 2
        )

    async def test_literal_resource_query(self):
        from hug import _mcp_uri as mcp_uri

        template = "docs://items?q={term}{&tags*}&format=json{&limit}#summary"
        args = {"term": "a/b", "tags": ["a,b", "x+y"], "limit": "5"}
        uri = "docs://items?q=a%2Fb&tags=a%2Cb&tags=x%2By&format=json&limit=5#summary"
        self.assertEqual(mcp_uri.match(uri, template), args)
        self.assertIsNone(mcp_uri.match(uri.replace("limit", "undeclared"), template))
        self.assertIsNone(mcp_uri.match(uri.replace("#summary", "#other"), template))
        self.assertIsNone(mcp_uri.match(uri.replace("tags=", "limit="), template))

    async def test_query_fields_and_optional_response(self):
        import httpx

        from hug import MCP

        requests = []

        def send(request):
            requests.append(request)
            return (
                httpx.Response(200, json=False)
                if len(requests) == 1
                else httpx.Response(204)
            )

        route = {
            "operationId": "search",
            "parameters": [
                {
                    "name": "ids",
                    "in": "query",
                    "schema": {"type": "array", "items": {"type": "integer"}},
                    "style": "pipeDelimited",
                },
                {
                    "name": "filter",
                    "in": "query",
                    "schema": {
                        "type": "object",
                        "properties": {"active": {"type": "boolean"}},
                    },
                },
            ],
            "responses": {
                "200": {
                    "content": {"application/json": {"schema": {"type": "boolean"}}}
                },
                "204": {"description": "Empty"},
            },
        }
        spec = {
            "openapi": "3.1.0",
            "info": {"title": "Items", "version": "1"},
            "paths": {"/items": {"get": route}},
        }
        async with httpx.AsyncClient(
            base_url="https://example.invalid", transport=httpx.MockTransport(send)
        ) as http:
            app = MCP.from_openapi(spec, http, "search")
            async with app.client() as client:
                reply = await client.call_tool(
                    "search", {"ids": [1, 2], "filter": {"active": True}}
                )
                self.assertIs(reply.data, False)
                self.assertEqual(reply.structured_content, {"result": False})
                self.assertEqual(
                    dict(requests[0].url.params), {"ids": "1|2", "active": "true"}
                )
                self.assertIsNone((await client.call_tool("search")).data)
                with self.assertRaises(MCP.Error):
                    await client.call_tool("search", {"filter": {"other": True}})
                self.assertEqual(len(requests), 2)

    async def test_selected_tool_adapters(self):
        import json

        from hug import MCP

        calls = []
        app = MCP()

        @app.resource("docs://item/{name}")
        def item(name: str) -> str:
            calls.append(name)
            return name

        @app.prompt
        def hello(name: str, formal: str = "no") -> str:
            calls.append(name)
            return f"Hello {name}"

        @app.resource("docs://hidden", tags={"hidden"})
        def hidden() -> str:
            calls.append("hidden")
            return "private"

        app.disable(tags={"hidden"})
        app.as_tools("resources", "prompts")
        with self.assertRaises(ValueError):
            app.as_tools("prompts")
        with self.assertRaises(ValueError):
            MCP().mount(app)
        async with app.client() as client:
            prompts = json.loads((await client.call_tool("list_prompts")).data)
            self.assertEqual(
                [a["name"] for a in prompts[0]["arguments"]], ["name", "formal"]
            )
            resources = json.loads((await client.call_tool("list_resources")).data)
            self.assertEqual(
                [r["uri_template"] for r in resources], ["docs://item/{name}"]
            )
            with self.assertRaisesRegex(MCP.Error, "Unknown resource"):
                await client.call_tool("read_resource", {"uri": "docs://hidden"})
            self.assertEqual(calls, [])
            self.assertEqual(
                (
                    await client.call_tool("read_resource", {"uri": "docs://item/one"})
                ).data,
                "one",
            )
            reply = await client.call_tool(
                "get_prompt", {"name": "hello", "arguments": {"name": "Ada"}}
            )
            self.assertEqual(
                json.loads(reply.data)["messages"],
                [{"role": "user", "content": "Hello Ada"}],
            )
            self.assertEqual(calls, ["one", "Ada"])

    async def test_explicit_script_client(self):
        from contextlib import redirect_stdout
        from io import StringIO

        from hug import MCPClient
        from hug._mcp_catalog import review_app

        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "server.py"
            script.write_text("""from hug import MCP
from pathlib import Path
Path(__file__).with_suffix(".started").touch()
app=MCP()
@app.resource("demo://readme")
def readme()->str: return "Read me"
app.as_tools("resources")
if __name__ == "__main__":
    app.run()
""")
            preview = StringIO()
            with redirect_stdout(preview):
                review_app(script, ()).show()
            self.assertIn("tool read_resource <- app.as_tools", preview.getvalue())
            self.assertFalse(script.with_suffix(".started").exists())
            async with MCPClient(script) as client:
                self.assertEqual(
                    (
                        await client.call_tool(
                            "read_resource", {"uri": "demo://readme"}
                        )
                    ).data,
                    "Read me",
                )
            self.assertTrue(script.with_suffix(".started").exists())

    async def test_choice_forms(self):
        from enum import Enum
        from typing import Literal

        from mcp import types

        from hug import MCP

        class Priority(Enum):
            LOW = "low"
            HIGH = "high"

        app = MCP()
        labels = {"low": {"title": "Low priority"}, "high": {"title": "High priority"}}
        forms = [
            ["low", "high"],
            Literal["low", "high"],
            Priority,
            labels,
            [["low", "high"]],
            list[Priority],
            [labels],
        ]
        schemas = []
        accepted = []
        replies = iter(["high"] * 4 + [["low"]] * 3 + ["invalid", ["invalid"]])

        async def answer(context, params):
            schemas.append(params.requestedSchema["properties"]["value"])
            return types.ElicitResult(action="accept", content={"value": next(replies)})

        @app.tool
        async def choose(index: int) -> str:
            result = await app.elicit(
                "Choose",
                forms[index],
                response_title="Priority",
                response_description="Sort order",
            )
            accepted.append(result.data)
            return result.action

        async with app.client(elicitation_callback=answer) as client:
            for index in range(len(forms)):
                self.assertEqual(
                    (await client.call_tool("choose", {"index": index})).data, "accept"
                )
            for index in (0, 6):
                result = await client.call_tool(
                    "choose", {"index": index}, raise_on_error=False
                )
                self.assertTrue(result.is_error)
        self.assertEqual(
            accepted,
            ["high", "high", Priority.HIGH, "high", ["low"], [Priority.LOW], ["low"]],
        )
        for schema in schemas:
            self.assertEqual(schema["title"], "Priority")
            self.assertEqual(schema["description"], "Sort order")
        self.assertEqual(schemas[0]["enum"], ["low", "high"])
        self.assertEqual(
            schemas[3]["oneOf"][0], {"const": "low", "title": "Low priority"}
        )
        self.assertEqual(schemas[4]["items"]["enum"], ["low", "high"])
        self.assertEqual(schemas[6]["items"]["anyOf"], schemas[3]["oneOf"])
        for invalid in ([], {}, ["x", "x"], ["x", 1], {"x": {"const": "y"}}):
            with self.assertRaises(ValueError):
                await app.elicit("Bad choices", invalid)

    async def test_structured_choice_form(self):
        from dataclasses import dataclass
        from enum import Enum

        from mcp import types
        from pydantic import BaseModel, SecretStr

        from hug import MCP
        from hug._mcp_elicitation import AcceptedElicitation

        class Size(Enum):
            S = "small"
            L = "large"

        @dataclass
        class Order:
            first: Size
            second: Size | None = None

        class Secret(BaseModel):
            token: SecretStr

        class Nested(BaseModel):
            order: Order

        app = MCP()
        seen = []
        replies = iter(
            [
                {"first": "small"},
                {"first": "large", "second": "small"},
                {"first": "invalid"},
            ]
        )

        async def answer(context, params):
            seen.append(params.requestedSchema)
            return types.ElicitResult(action="accept", content=next(replies))

        @app.tool
        async def choose() -> str:
            response = await app.elicit("Sizes", Order)
            assert isinstance(response, AcceptedElicitation)
            assert isinstance(response.data, Order)
            return (response.data.second or response.data.first).value

        async with app.client(elicitation_callback=answer) as client:
            for _ in range(2):
                self.assertEqual((await client.call_tool("choose")).data, "small")
            self.assertTrue(
                (await client.call_tool("choose", raise_on_error=False)).is_error
            )
        self.assertEqual(len(seen), 3)
        self.assertEqual(seen[0]["required"], ["first"])
        self.assertNotIn("$defs", seen[0])
        for field in seen[0]["properties"].values():
            self.assertEqual(field["enum"], ["small", "large"])
            self.assertNotIn("anyOf", field)
        for unsupported in (Secret, Nested):
            with self.assertRaises(TypeError):
                await app.elicit("Invalid", unsupported)
        with self.assertRaises(TypeError):
            await app.elicit("Sizes", Order, response_title="Title")

    async def test_json_query_content(self):
        import json

        import httpx

        from hug import MCP

        observed = []

        def send(request):
            observed.append(request.url.params)
            return httpx.Response(200, json={"ok": True})

        parameter = {
            "in": "query",
            "name": "filter",
            "content": {
                "application/problem+json": {
                    "schema": {"$ref": "#/components/schemas/Filter"}
                }
            },
        }
        route = {
            "operationId": "search",
            "parameters": [{"$ref": "#/components/parameters/Filter"}],
            "responses": {"200": {"description": "OK"}},
        }
        spec = {
            "openapi": "3.0.3",
            "paths": {"/search": {"get": route}},
            "components": {
                "parameters": {"Filter": parameter},
                "schemas": {"Filter": {"type": "object", "nullable": True}},
            },
        }
        async with httpx.AsyncClient(
            base_url="https://example.test",
            params={"page": "1"},
            transport=httpx.MockTransport(send),
        ) as http:
            app = MCP.from_openapi(spec, http, "search")
            async with app.client() as client:
                value = {"page": 3, "tags": ["a&b", "中文"]}
                for args in ({"filter": value}, {"filter": None}, {}):
                    await client.call_tool("search", args)
                for args in ({"filter": 3}, {"unknown": "x"}):
                    self.assertTrue(
                        (
                            await client.call_tool("search", args, raise_on_error=False)
                        ).is_error
                    )
            self.assertEqual(len(observed), 3)
            self.assertEqual(observed[0].get_list("page"), ["1"])
            self.assertEqual(json.loads(observed[0]["filter"]), value)
            self.assertEqual(observed[1]["filter"], "null")
            self.assertNotIn("filter", observed[2])
            parameter["content"] = {"image/png": {}}
            with self.assertRaises(ValueError):
                MCP.from_openapi(spec, http, "search")
            route["parameters"] = [{"$ref": "https://example.test/parameter"}]
            with self.assertRaises(ValueError):
                MCP.from_openapi(spec, http, "search")
            self.assertEqual(len(observed), 3)

    async def test_connection_local_tools(self):
        from hug import MCP

        app = MCP(list_page_size=1)
        calls = []

        @app.tool(hidden=True, tags={"optional"}, version="2")
        def report() -> str:
            calls.append("report")
            return "report"

        @app.tool(tags={"optional"})
        def unpublished() -> str:
            calls.append("private")
            return "private"

        app.disable(names={"unpublished"})

        @app.tool
        async def configure(show: bool) -> list[str]:
            if show:
                await app.show(tags={"optional"})
            else:
                await app.hide(names={"report"})
            return sorted(t.name for t in await app.list_tools())

        async with app.client() as first, app.client() as second:
            self.assertEqual([t.name for t in await first.list_tools()], ["configure"])
            with self.assertRaises(MCP.Error):
                await first.call_tool("report")
            self.assertEqual(
                (await first.call_tool("configure", {"show": True})).data,
                ["configure", "report"],
            )
            self.assertEqual(
                sorted(t.name for t in await first.list_tools()),
                ["configure", "report"],
            )
            with self.assertRaises(MCP.Error):
                await first.call_tool("unpublished")
            self.assertEqual((await first.call_tool("report")).data, "report")
            self.assertEqual([t.name for t in await second.list_tools()], ["configure"])
            with self.assertRaises(MCP.Error):
                await second.call_tool("report")
            self.assertEqual(
                (await first.call_tool("configure", {"show": False})).data,
                ["configure"],
            )
            with self.assertRaises(MCP.Error):
                await first.call_tool("report")
        self.assertEqual(calls, ["report"])
        with self.assertRaises(RuntimeError):
            await app.show(names={"report"})
        self.assertEqual(report(), "report")

    async def test_mounted_session_visibility(self):
        from hug import MCP

        parent, child = MCP(), MCP()

        @parent.tool(hidden=True)
        def sibling() -> str:
            return "sibling"

        @child.tool(hidden=True)
        def report() -> str:
            return "report"

        @child.tool
        async def show() -> list[str]:
            await child.show()
            return sorted(t.name for t in await child.list_tools())

        parent.mount(child, namespace="sub")
        async with parent.client() as client:
            self.assertEqual([t.name for t in await client.list_tools()], ["sub_show"])
            self.assertEqual(
                (await client.call_tool("sub_show")).data, ["sub_report", "sub_show"]
            )
            self.assertEqual((await client.call_tool("sub_report")).data, "report")
            with self.assertRaises(MCP.Error):
                await client.call_tool("sibling")

    async def test_visibility_notifications_and_reset(self):
        from mcp import types

        from hug import MCP

        app = MCP()
        notifications = []

        async def capture(message):
            if isinstance(message, types.ServerNotification):
                notifications.append(message.root.method)

        @app.tool(hidden=True)
        def report() -> str:
            return "ok"

        @app.tool
        async def change(mode: str) -> list[str]:
            if mode == "reset":
                await app.reset()
            elif mode == "empty":
                await app.show(tags=set())
            else:
                await app.show(names={"report"})
            return sorted(t.name for t in await app.list_tools())

        async with app.client(message_handler=capture) as client:
            self.assertTrue(client.initialize_result.capabilities.tools.listChanged)
            for mode, names in [
                ("empty", ["change"]),
                ("show", ["change", "report"]),
                ("show", ["change", "report"]),
                ("reset", ["change"]),
            ]:
                self.assertEqual(
                    (await client.call_tool("change", {"mode": mode})).data, names
                )
        self.assertEqual(notifications, ["notifications/tools/list_changed"] * 2)

    async def test_multipart_optional_part_header(self):
        import httpx

        from hug import MCP

        requests = []

        def send(request):
            requests.append(request)
            return httpx.Response(200, json={"ok": True})

        header = {"schema": {"type": "string"}}
        media = {
            "schema": {
                "type": "object",
                "properties": {"tags": {"type": "array", "items": {"type": "string"}}},
            },
            "encoding": {"tags": {"headers": {"X-Part": header}}},
        }
        spec = {
            "openapi": "3.1.0",
            "paths": {
                "/items": {
                    "post": {
                        "operationId": "submit",
                        "requestBody": {
                            "required": True,
                            "content": {"multipart/form-data": media},
                        },
                        "responses": {"200": {"description": "OK"}},
                    }
                }
            },
        }
        async with httpx.AsyncClient(
            base_url="https://example.test", transport=httpx.MockTransport(send)
        ) as http:
            app = MCP.from_openapi(spec, http, "submit")
            async with app.client() as client:
                await client.call_tool("submit", {"tags": ["x", "y"]})
                invalid = await client.call_tool(
                    "submit", {"tags": ["x"], "X-Part": "value"}, raise_on_error=False
                )
                self.assertTrue(invalid.is_error)
            self.assertEqual(len(requests), 1)
            self.assertEqual(requests[0].content.count(b'name="tags"'), 1)
            self.assertIn(b"['x', 'y']", requests[0].content)
            self.assertNotIn(b"X-Part", requests[0].content)
            self.assertNotIn("X-Part", requests[0].headers)
            for option in (
                {"required": True},
                {"schema": {"default": "unused"}},
                {"$ref": "#/components/headers/Part"},
            ):
                header.clear()
                header.update(option)
                with self.assertRaises(ValueError):
                    MCP.from_openapi(spec, http, "submit")
            self.assertEqual(len(requests), 1)

    async def test_empty_namespace_preserves_name_and_collisions(self):
        from hug import MCP

        parent, child = MCP(), MCP()

        @child.tool
        def multiply(a: int, b: int) -> int:
            return a * b

        parent.mount(child, namespace="")
        with self.assertRaises(ValueError):
            parent.mount(child)
        self.assertEqual(
            (await parent.call_tool("multiply", {"a": 3, "b": 4})).data, 12
        )

    async def test_resource_blocks(self):
        from mcp.shared.exceptions import McpError

        from hug import MCP
        from hug.mcp_protocol import ResourceContent, ResourceResult

        app = MCP(cache_ttl=60)
        calls = []

        @app.resource("report://items/{item}")
        async def report(item: str) -> ResourceResult:
            calls.append(item)
            return ResourceResult(
                [
                    ResourceContent(
                        {"name": item, "_internal": "hidden"}, meta={"version": 2}
                    ),
                    ResourceContent(b"\x00\xff", mime_type="application/octet-stream"),
                ],
                meta={"source": "test"},
                ttl_ms=0,
            )

        @app.resource("report://many", meta={"team": "red"})
        def many() -> list[ResourceContent]:
            return [
                ResourceContent("one"),
                ResourceContent("two", meta={"team": "blue"}),
            ]

        @app.resource("report://broken")
        def broken() -> ResourceResult:
            return "bad"

        async with app.session() as session:
            self.assertEqual(calls, [])
            response = await session.read_resource("report://items/first")
            self.assertEqual(calls, ["first"])
            self.assertEqual(response.ttlMs, 0)
            self.assertEqual(response.cacheScope, "private")
            self.assertEqual(response.meta, {"source": "test"})
            first, second = response.contents
            self.assertEqual(first.mimeType, "application/json")
            self.assertEqual(first.text, '{"name":"first"}')
            self.assertEqual(first.meta, {"version": 2})
            self.assertEqual(second.blob, "AP8=")
            self.assertEqual(str(second.uri), "report://items/first")
            data = await session.read_resource("report://many")
            self.assertEqual(
                [entry.meta for entry in data.contents],
                [{"team": "red"}, {"team": "blue"}],
            )
            with self.assertRaises(McpError):
                await session.read_resource("report://broken")
        self.assertEqual((await report("direct")).contents[1].content, b"\x00\xff")
        with self.assertRaises(ValueError):
            ResourceResult("x", ttl_ms=-1)
        with self.assertRaises(TypeError):
            ResourceResult(["bad"])

    async def test_resource_registration_checks(self):
        from hug import MCP

        app = MCP()
        calls = []

        def read(item: str) -> str:
            calls.append(item)
            return item

        with self.assertRaisesRegex(TypeError, "Supply a URI"):
            app.resource(read)
        with self.assertRaisesRegex(ValueError, "at least one parameter"):
            app.resource("docs://all")(read)
        with self.assertRaisesRegex(ValueError, "Required function arguments"):
            app.resource("docs://{missing}")(read)
        with self.assertRaisesRegex(ValueError, "URI parameters"):
            app.resource("docs://{item}/{extra}")(read)
        with self.assertRaisesRegex(ValueError, "must be optional"):
            app.resource("docs://{item}{?item}")(read)
        self.assertEqual(await app.list_resource_templates(), [])
        self.assertIs(app.resource("docs://all{?item}")(read), read)
        self.assertEqual(calls, [])
        result = await app.read_resource("docs://all?item=one")
        self.assertEqual(result.contents[0].text, "one")
        self.assertEqual(calls, ["one"])

    async def test_namespaced_file_registration_is_atomic(self):
        from hug import MCP

        calls = []
        for name in ["report", "{item}"]:
            parent, child = MCP(), MCP()

            @parent.resource("file://code/docs/report")
            def original() -> str:
                calls.append("parent")
                return "parent"

            @child.tool
            def health() -> str:
                return "ok"

            @child.resource(f"file:///docs/{name}")
            def report(item: str = "report") -> str:
                calls.append(item)
                return item

            with self.assertRaisesRegex(
                ValueError, "distinct resource scheme|Duplicate resource"
            ):
                parent.mount(child, namespace="code")
            self.assertEqual(calls, [])
            self.assertEqual(await parent.list_tools(), [])
            self.assertEqual(len(await parent.list_resources()), 1)
            self.assertEqual(await parent.list_resource_templates(), [])
            self.assertEqual(calls, [])

        fixed = MCP()
        fixed.resource("file:///docs/report")(report)
        parent = MCP()
        parent.mount(fixed, "code")
        (item,) = await parent.list_resources()
        self.assertEqual(str(item.uri), "file://code/docs/report")
        self.assertEqual(
            (await parent.read_resource(item.uri)).contents[0].text, "report"
        )
        self.assertEqual(calls, ["report"])

    async def test_tool_parameter_diagnostics(self):
        from hug import MCP

        calls = []

        def unnamed(*args: int) -> int:
            calls.append(args)
            return 0

        def arbitrary(**kwargs: str) -> str:
            calls.append(kwargs)
            return "ok"

        for fn, text in [(unnamed, r"\*args"), (arbitrary, r"\*\*kwargs")]:
            rejected = MCP()
            rejected.tool(fn)
            with self.assertRaisesRegex(ValueError, text):
                await rejected.list_tools()
        self.assertEqual(calls, [])

        app = MCP()

        @app.tool
        def add(a: int, /, b: int) -> int:
            calls.append((a, b))
            return a + b

        self.assertEqual((await app.call_tool("add", {"a": 3, "b": 4})).data, 7)
        self.assertEqual(calls, [(3, 4)])
        self.assertEqual(add(3, b=4), 7)

    async def test_catalog_extensions_stay_off_replies(self):
        from hug import MCP
        from hug.mcp_protocol import ResourceContent, ResourceResult

        app = MCP()
        custom = {"source": "registry"}
        with self.assertRaisesRegex(ValueError, "reserved"):
            app.prompt(lambda: "x", name="x", meta={"hug": {}})

        @app.tool
        def ping() -> str:
            return "ok"

        @app.resource("notes://{name}", tags={"docs"}, version="2", meta=custom)
        def note(name: str) -> ResourceResult:
            return ResourceResult([ResourceContent(name, meta={"subject": name})])

        @app.prompt(version="3", meta=custom)
        def summarize() -> str:
            return "Write a summary"

        self.assertEqual((await tool_named(app, "ping")).meta, {})
        async with app.session() as session:
            (tool,) = (await session.list_tools()).tools
            self.assertIsNone(tool.meta)
            (template,) = (await session.list_resource_templates()).resourceTemplates
            self.assertEqual(template.meta["hug"]["tags"], ["docs"])
            self.assertEqual(template.meta["hug"]["versions"], ["2"])
            (prompt,) = (await session.list_prompts()).prompts
            self.assertEqual(prompt.meta["hug"]["version"], "3")
            reply = await session.read_resource("notes://summary")
            self.assertEqual(reply.contents[0].meta, {**custom, "subject": "summary"})
            self.assertEqual((await session.get_prompt("summarize")).meta, custom)
        self.assertEqual(custom, {"source": "registry"})

    async def test_openapi_whole_body_location(self):
        import json

        import httpx

        from hug import MCP

        requests = []

        def send(request):
            requests.append(request)
            return httpx.Response(200, json={"ok": True})

        async with httpx.AsyncClient(
            base_url="https://local.invalid", transport=httpx.MockTransport(send)
        ) as http:
            for location in ("path", "query"):
                path = "/notes/{body}" if location == "path" else "/notes"
                field = {
                    "name": "body",
                    "in": location,
                    "required": True,
                    "schema": {"type": "string"},
                }
                route = {
                    "operationId": "replace",
                    "parameters": [field],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"type": "string"}}},
                    },
                    "responses": {"200": {"description": "OK"}},
                }
                spec = {"openapi": "3.1.0", "paths": {path: {"post": route}}}
                app = MCP.from_openapi(spec, http, "replace")
                alias = "body__" + location
                (tool,) = await app.list_tools()
                self.assertEqual(set(tool.inputSchema["required"]), {"body", alias})
                requests.clear()
                async with app.client() as client:
                    denied = await client.call_tool(
                        "replace", {"body": "value"}, raise_on_error=False
                    )
                    self.assertTrue(denied.is_error)
                    self.assertEqual(requests, [])
                    await client.call_tool(
                        "replace", {"body": "value", alias: "target"}
                    )
                (request,) = requests
                self.assertEqual(json.loads(request.content), "value")
                self.assertEqual(
                    request.url.path,
                    "/notes/target" if location == "path" else "/notes",
                )
                self.assertEqual(
                    dict(request.url.params),
                    {} if location == "path" else {"body": "target"},
                )
                route["parameters"].append({**field, "name": alias, "in": "query"})
                with self.assertRaisesRegex(ValueError, "distinct names"):
                    MCP.from_openapi(spec, http, "replace")

    async def test_openapi_directional_fields(self):
        import json

        import httpx

        from hug import MCP

        record = {
            "type": "object",
            "properties": {
                "id": {"type": "integer", "readOnly": True},
                "title": {"type": "string"},
                "draft": {"type": "string", "writeOnly": True},
            },
            "required": ["id", "title", "draft"],
        }
        records = {"type": "array", "items": {"$ref": "#/components/schemas/Record"}}
        content = {"application/json": {"schema": records}}
        route = {
            "operationId": "submit",
            "requestBody": {"content": content, "required": True},
            "responses": {"201": {"description": "OK", "content": content}},
        }
        spec = {
            "openapi": "3.1.0",
            "paths": {"/notes": {"post": route}},
            "components": {"schemas": {"Record": record}},
        }
        sent = []
        replies = iter(
            [
                httpx.Response(
                    201, json=[{"id": 3, "title": "ok", "draft": "discard"}]
                ),
                httpx.Response(201, text="discard"),
                httpx.Response(202, json=[{"draft": "discard"}]),
            ]
        )

        def dispatch(request):
            sent.append(json.loads(request.content))
            return next(replies)

        async with httpx.AsyncClient(
            base_url="https://local.invalid", transport=httpx.MockTransport(dispatch)
        ) as http:
            app = MCP.from_openapi(spec, http, "submit")
            (tool,) = await app.list_tools()
            self.assertNotIn(
                "id", tool.inputSchema["properties"]["body"]["items"]["properties"]
            )
            self.assertNotIn(
                "draft",
                tool.outputSchema["properties"]["result"]["items"]["properties"],
            )
            data = {"title": "ok", "draft": "incoming"}
            async with app.client() as client:
                bad = await client.call_tool(
                    "submit", {"body": [{**data, "id": 3}]}, raise_on_error=False
                )
                self.assertTrue(bad.is_error)
                self.assertEqual(sent, [])
                reply = await client.call_tool("submit", {"body": [data]})
                self.assertEqual(sent, [[data]])
                self.assertEqual(
                    reply.structured_content, {"result": [{"id": 3, "title": "ok"}]}
                )
                self.assertNotIn("discard", reply.content[0].text)
                self.assertEqual(record["required"], ["id", "title", "draft"])
                for _ in range(2):
                    error = await client.call_tool(
                        "submit", {"body": [data]}, raise_on_error=False
                    )
                    self.assertTrue(error.is_error)
                    self.assertNotIn("discard", error.content[0].text)

    async def test_client_read_timeouts(self):
        import asyncio
        from datetime import timedelta

        from mcp.shared.exceptions import McpError

        from hug import MCP

        app = MCP("local")
        seen = []

        @app.tool
        async def pause(seconds: float) -> str:
            seen.append(seconds)
            await asyncio.sleep(seconds)
            return "done"

        with self.assertRaises(ValueError):
            app.client(timeout=0)
        with self.assertRaises(ValueError):
            app.client(timeout=1, read_timeout_seconds=timedelta(seconds=1))
        async with app.client(timeout=5) as client:
            with self.assertRaises(TypeError):
                await client.call_tool("pause", {"seconds": 0.1}, timeout=True)
            with self.assertRaises(McpError) as caught:
                await client.call_tool("pause", {"seconds": 0.15}, timeout=0.03)
            self.assertEqual(caught.exception.error.code, 408)
            self.assertIn("Outcome unknown", str(caught.exception))
        self.assertEqual(seen, [0.15])

    async def test_empty_discovery_and_log_levels(self):
        from unittest.mock import AsyncMock, patch

        from hug import MCP

        app = MCP(client_log_level="error")
        child = MCP()
        left = []
        right = []

        @child.tool
        async def report() -> None:
            await child.info("start")
            await child.error("failed")

        async def first(message):
            left.append(message.data["msg"])

        async def second(message):
            right.append(message.data["msg"])

        with self.assertRaises(ValueError):
            MCP(client_log_level="not-a-level")
        app.mount(child)
        async with (
            app.client(logging_callback=first) as a,
            app.client(logging_callback=second) as b,
        ):
            self.assertIsNone(a.initialize_result.capabilities.resources)
            self.assertEqual(await a.list_resources(), [])
            self.assertEqual(await a.list_resource_templates(), [])
            self.assertEqual(await a.list_prompts(), [])
            with (
                patch.object(
                    a.session,
                    "list_tools",
                    AsyncMock(side_effect=ValueError("advertised")),
                ),
                self.assertRaisesRegex(ValueError, "advertised"),
            ):
                await a.list_tools()
            await a.set_logging_level("info")
            self.assertEqual((await a.call_tool("report")).content, [])
            await b.call_tool("report")
        self.assertEqual(left, ["start", "failed"])
        self.assertEqual(right, ["failed"])

    async def test_public_input_and_render_diagnostics(self):
        from mcp.shared.exceptions import McpError

        from hug import MCP

        app = MCP()
        seen = []

        @app.tool
        def save(count: int) -> int:
            seen.append(count)
            return count

        @app.resource("message://fixed")
        def read() -> str:
            raise RuntimeError("sensitive text")

        @app.prompt
        def preview() -> str:
            raise ValueError("sensitive text")

        async with app.client() as client:
            with self.assertRaisesRegex(
                MCP.InvalidArguments, "Invalid count.*integer"
            ) as invalid:
                await client.call_tool("save", {"count": "private input"})
            self.assertNotIn("private input", str(invalid.exception))
            for operation, call in (
                ("reading resource", lambda: client.read_resource("message://fixed")),
                ("rendering prompt", lambda: client.get_prompt("preview")),
            ):
                with self.assertRaisesRegex(McpError, operation) as error:
                    await call()
                self.assertNotIn("sensitive", str(error.exception))
        self.assertEqual(seen, [])

    async def test_annotation_defaults_and_untyped_replies(self):
        from typing import Annotated

        from pydantic import Field

        from hug import MCP

        mcp = MCP()

        @mcp.tool
        def greet(
            title: Annotated[str, Field(default="Dr")],
            name: Annotated[str, "Contact name"],
        ) -> str:
            return f"{title} {name}"

        @mcp.tool(output_schema=None)
        def snapshot() -> MCP.Result:
            return MCP.Result(content=[], structured_content={"counter": 5})

        tool = await tool_named(mcp, "greet")
        self.assertEqual(tool.inputSchema["required"], ["name"])
        self.assertEqual(tool.inputSchema["properties"]["title"]["default"], "Dr")
        self.assertEqual(
            tool.inputSchema["properties"]["name"]["description"], "Contact name"
        )
        self.assertEqual(
            (await mcp.call_tool("greet", {"name": "River"})).data, "Dr River"
        )
        with self.assertRaises(TypeError):
            greet(name="River")
        self.assertIs(type((await mcp.call_tool("snapshot")).data), dict)

    async def test_import_free_visibility_flags(self):
        from contextlib import redirect_stdout
        from io import StringIO

        from hug._mcp_catalog import review_app

        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "inventory.py"
            script.write_text("""from hug import MCP
raise RuntimeError("preview must not import")
app=MCP()
@app.tool
def report(): pass
@app.tool(hidden=True,version=2)
def lookup(): pass
@app.resource("doc://item/{name}",hidden=True)
def item(name): pass
@app.prompt(hidden=True)
def ask(): pass
""")
            preview = StringIO()
            with redirect_stdout(preview):
                review_app(script, ()).show()
            self.assertIn("tool report <- report", preview.getvalue())
            self.assertIn("tool lookup@2 [hidden]", preview.getvalue())
            self.assertIn("resource doc://item/{name} [hidden]", preview.getvalue())
            self.assertIn("prompt ask [hidden]", preview.getvalue())
            script.write_text(
                script.read_text().replace("hidden=True", "hidden=flag()")
            )
            with self.assertRaisesRegex(ValueError, "literal boolean"):
                review_app(script, ())

    async def test_public_constraint_messages(self):
        from typing import Annotated, Literal

        from pydantic import Field

        from hug import MCP

        app = MCP()
        calls = []

        @app.tool
        def schedule(
            days: Annotated[int, Field(ge=1)], unit: Literal["weeks", "months"]
        ) -> None:
            calls.append((days, unit))

        for values, expected in [
            ({"days": 0, "unit": "weeks"}, "greater than or equal to 1"),
            ({"days": 1, "unit": "secret"}, "'weeks' or 'months'"),
            ({"days": 1}, "unit is missing"),
        ]:
            with self.assertRaisesRegex(MCP.InvalidArguments, expected) as error:
                await app.call_tool("schedule", values)
            self.assertNotIn("secret", str(error.exception))
        self.assertEqual(calls, [])

    async def test_unpublished_prompt_and_resource_reject_without_dispatch(self):
        from mcp import types
        from mcp.shared.exceptions import McpError

        from hug import MCP

        app = MCP()
        calls = []

        @app.prompt
        def greeting() -> str:
            return "hello"

        @app.resource("local://public")
        def public() -> str:
            return "available"

        @app.prompt(tags={"private"})
        def internal() -> str:
            calls.append("prompt")
            return "unpublished"

        @app.resource("local://internal", tags={"private"})
        def confidential() -> str:
            calls.append("resource")
            return "unpublished"

        app.disable(tags={"private"})
        async with app.client() as client:
            self.assertEqual(
                [p.name for p in await client.list_prompts()], ["greeting"]
            )
            self.assertEqual(
                [str(r.uri) for r in await client.list_resources()], ["local://public"]
            )
            for invoke, hidden, unknown in (
                (client.get_prompt, "internal", "missing"),
                (client.read_resource, "local://internal", "local://missing"),
            ):
                errors = []
                for key in (hidden, unknown):
                    with self.assertRaises(McpError) as caught:
                        await invoke(key)
                    self.assertEqual(caught.exception.error.code, types.INVALID_PARAMS)
                    errors.append(caught.exception.error.message)
                self.assertEqual(*errors)
            self.assertEqual(
                (await client.get_prompt("greeting")).messages[0].content.text, "hello"
            )
            self.assertEqual(
                (await client.read_resource("local://public"))[0].text, "available"
            )
        self.assertEqual(calls, [])

    async def test_invalid_inputs_use_protocol_errors_without_echoing_values(self):
        from mcp import types
        from mcp.shared.exceptions import McpError

        from hug import MCP

        app = MCP()
        calls = []

        @app.prompt
        def show(count: int, names: list[str]) -> str:
            calls.append(count)
            return str(names)

        @app.resource("index://item/{count}")
        def item(count: int) -> str:
            calls.append(count)
            return str(count)

        async with app.client() as client:
            for method, args, expected in (
                (
                    client.get_prompt,
                    ("show", {}),
                    "Missing required arguments: {'count', 'names'}",
                ),
                (
                    client.get_prompt,
                    ("show", {"count": "private", "names": []}),
                    "Could not convert argument",
                ),
                (
                    client.get_prompt,
                    ("show", {"count": 1, "names": "private"}),
                    "Expected JSON",
                ),
                (
                    client.read_resource,
                    ("index://item/private",),
                    "Invalid resource parameters",
                ),
            ):
                with self.assertRaises(McpError) as caught:
                    await method(*args)
                self.assertEqual(caught.exception.error.code, types.INVALID_PARAMS)
                self.assertIn(expected, caught.exception.error.message)
                self.assertNotIn("private", str(caught.exception))
            self.assertEqual(calls, [])
            await client.get_prompt("show", {"count": 1, "names": ["Ada"]})
            await client.read_resource("index://item/2")
        self.assertEqual(calls, [1, 2])

    async def test_mounted_component_menus_and_adapter_dispatch(self):
        import json

        from mcp.shared.exceptions import McpError

        from hug import MCP

        parent, child = MCP(), MCP()
        calls = []

        @child.resource("doc://one", hidden=True, tags={"extra"})
        def document() -> str:
            calls.append("fixed")
            return "entry"

        @child.resource("doc://items/{item}", hidden=True, tags={"extra"})
        def lookup(item: str) -> str:
            calls.append(item)
            return item

        @child.prompt(hidden=True, tags={"extra"})
        def question() -> str:
            calls.append("prompt")
            return "Continue?"

        @parent.prompt(hidden=True, tags={"extra"})
        def parent_only() -> str:
            raise AssertionError("other owner")

        @child.tool
        async def menu(action: str) -> str:
            if action == "show":
                await child.show(tags={"extra"})
            elif action == "hide":
                await child.hide(components={"template"})
            elif action == "tools":
                await child.show(components={"tool"})
            else:
                await child.reset()
            return action

        parent.mount(child, "shop")
        parent.as_tools("resources", "prompts")

        async def closed(client):
            self.assertEqual(await client.list_resources(), [])
            self.assertEqual(await client.list_resource_templates(), [])
            self.assertEqual(await client.list_prompts(), [])
            with self.assertRaises(McpError):
                await client.read_resource("doc://shop/one")
            with self.assertRaises(McpError):
                await client.read_resource("doc://shop/items/rose")
            with self.assertRaises(McpError):
                await client.get_prompt("shop_question")
            for kind in ("resources", "prompts"):
                self.assertEqual(
                    json.loads((await client.call_tool("list_" + kind)).data), []
                )
            with self.assertRaisesRegex(MCP.Error, "Unknown resource"):
                await client.call_tool("read_resource", {"uri": "doc://shop/one"})
            with self.assertRaisesRegex(MCP.Error, "Unknown prompt"):
                await client.call_tool("get_prompt", {"name": "shop_question"})

        async with parent.client() as first, parent.client() as second:
            await first.call_tool("shop_menu", {"action": "tools"})
            await closed(first)
            await first.call_tool("shop_menu", {"action": "show"})
            await closed(second)
            self.assertEqual(calls, [])
            self.assertEqual(
                [p.name for p in await first.list_prompts()], ["shop_question"]
            )
            self.assertEqual(len(await first.list_resources()), 1)
            self.assertEqual(len(await first.list_resource_templates()), 1)
            self.assertEqual(
                (
                    await first.call_tool("read_resource", {"uri": "doc://shop/one"})
                ).data,
                "entry",
            )
            await first.get_prompt("shop_question")
            await first.read_resource("doc://shop/items/rose")
            await first.call_tool("shop_menu", {"action": "hide"})
            self.assertEqual(await first.list_resource_templates(), [])
            self.assertEqual(len(await first.list_resources()), 1)
            with self.assertRaises(McpError):
                await first.read_resource("doc://shop/items/bad")
            await first.call_tool("shop_menu", {"action": "reset"})
            await closed(first)
        self.assertEqual(calls, ["fixed", "prompt", "rose"])

    async def test_nonfinite_result_diagnostic(self):
        from hug import MCP

        app = MCP()
        with self.assertRaisesRegex(ValueError, "onto itself"):
            app.mount(app)
        calls = []

        @app.tool
        def stats() -> dict[str, float]:
            calls.append("stats")
            return {"unpublished-field": float("nan")}

        @app.tool
        def private() -> int:
            raise ValueError("non-finite float from unpublished-field")

        async with app.client() as client:
            with self.assertRaisesRegex(MCP.Error, "non-finite float") as caught:
                await client.call_tool("stats")
            self.assertNotIsInstance(caught.exception, MCP.InvalidArguments)
            self.assertNotIn("unpublished-field", str(caught.exception))
            with self.assertRaisesRegex(MCP.Error, "Tool failed") as masked:
                await client.call_tool("private")
            self.assertNotIn("non-finite", str(masked.exception))
        self.assertEqual(calls, ["stats"])

    async def test_tool_deadlines_preserve_cleanup_and_direct_calls(self):
        import asyncio
        import time

        from hug import MCP

        app = MCP()
        events = []
        for invalid in (-1, True, "1", float("nan"), float("inf")):
            with self.assertRaisesRegex(ValueError, "timeout"):
                app.tool(timeout=invalid)(lambda: None)

        @app.tool(timeout=0)
        def disabled_by_deadline() -> int:
            events.append("direct")
            return 1

        @app.tool(timeout=0.01)
        def late_sync(value: int) -> int:
            time.sleep(0.03)
            events.append("finished")
            return value

        @app.tool(timeout=0.02)
        async def slow() -> str:
            try:
                await asyncio.sleep(5)
            finally:
                events.append("closed")
            return "late"

        @app.tool(timeout=5)
        async def upstream() -> str:
            raise TimeoutError("private upstream details")

        @app.tool(timeout=5)
        async def quick(value: int) -> int:
            return value

        async with app.client() as client:
            for name, args in (
                ("disabled_by_deadline", {}),
                ("late_sync", {"value": 2}),
                ("slow", {}),
            ):
                with self.assertRaisesRegex(MCP.Error, "timed out"):
                    await client.call_tool(name, args)
            self.assertEqual(events, ["finished", "closed"])
            result = await client.call_tool("upstream", raise_on_error=False)
            self.assertTrue(result.is_error)
            self.assertNotIn("timed out", result.content[0].text)
            self.assertNotIn("private", result.content[0].text)
            self.assertEqual((await client.call_tool("quick", {"value": 4})).data, 4)
        self.assertEqual(disabled_by_deadline(), 1)
        self.assertEqual(events[-1], "direct")

    async def test_tool_names_are_local_to_one_mount(self):
        from hug import MCP

        parent = MCP()
        child = MCP()

        @child.tool
        def find(value: int) -> int:
            return value

        @child.tool
        def lookup() -> str:
            return "found"

        for aliases in (
            {"lookup": "find"},
            {"unknown": "something"},
            {"find": "bad name"},
            {"find": "a", "lookup": "a"},
        ):
            with self.assertRaises(ValueError):
                parent.mount(child, tool_names=aliases)
            self.assertEqual(await parent.list_tools(), [])

        parent.mount(child, namespace="db", tool_names={"find": "get"})
        self.assertEqual((await parent.call_tool("db_get", {"value": 4})).data, 4)
        self.assertEqual((await child.call_tool("find", {"value": 2})).data, 2)
        with self.assertRaises(MCP.Error):
            await parent.call_tool("db_find", {"value": 4})

    async def test_deadlines_follow_mounted_version_selection(self):
        from hug import MCP

        child = MCP()
        parent = MCP()

        @child.tool(name="lookup", version=1, timeout=0)
        def old() -> int:
            return 1

        @child.tool(name="lookup", version=2)
        def current() -> int:
            return 2

        parent.mount(child, tool_names={"lookup": "find"})
        self.assertEqual((await parent.call_tool("find")).data, 2)
        with self.assertRaisesRegex(MCP.Error, "timed out"):
            await parent.versions("1").call_tool("find")
        self.assertEqual(old(), 1)

    async def test_view_requests_are_scoped_to_the_registration(self):
        from hug import MCP
        from hug.mcp_protocol import CSP, Permissions, View

        app = MCP()
        policy = CSP(resource_domains=["https://cdn.example.org"])
        frame = View(
            csp=policy,
            permissions=Permissions(clipboard_write={}),
            prefers_border=False,
        )

        @app.resource("ui://panel", view=frame)
        def panel() -> str:
            return "<p>Summary</p>"

        @app.tool(
            view=View(resource_uri="ui://panel", visibility=["app"]),
            meta={"label": "summary"},
        )
        def show() -> str:
            return "done"

        policy.resource_domains.clear()
        self.assertEqual(show(), "done")
        async with app.client() as client:
            (resource,) = await client.list_resources()
            self.assertEqual(
                resource.meta["ui"],
                {
                    "csp": {"resourceDomains": ["https://cdn.example.org"]},
                    "permissions": {"clipboardWrite": {}},
                    "prefersBorder": False,
                },
            )
            (tool,) = await client.list_tools()
            self.assertEqual(tool.meta["label"], "summary")
            self.assertEqual(
                tool.meta["ui"], {"resourceUri": "ui://panel", "visibility": ["app"]}
            )
            self.assertEqual((await client.call_tool("show")).data, "done")

        for invalid in ("https://example.org", "ui://{name}"):
            with self.assertRaises(ValueError):
                app.tool(name="invalid", view=View(resource_uri=invalid))(show)
        with self.assertRaises(ValueError):
            app.resource("data://panel", view=frame)
        with self.assertRaises(ValueError):
            app.resource("ui://panel", view=View(visibility=["model"]))
        with self.assertRaises(ValueError):
            app.tool(view={"visibility": ["unknown"]})(show)

    async def test_openapi_tagged_requests_are_checked_before_dispatch(self):
        import json
        from copy import deepcopy

        import httpx

        from hug import MCP

        source = {"$ref": "#/components/schemas/Shape"}
        shapes = {
            "Shape": {
                "type": "object",
                "properties": {"kind": {"type": "string"}},
                "required": ["kind"],
                "discriminator": {
                    "propertyName": "kind",
                    "mapping": {"circle": "Circle"},
                },
            }
        }
        for name, key in (("Circle", "radius"), ("Square", "width")):
            shapes[name] = {
                "allOf": [
                    source,
                    {
                        "type": "object",
                        "properties": {key: {"type": "number", "minimum": 0}},
                        "required": [key],
                    },
                ]
            }
        route = {
            "operationId": "draw",
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": source}},
            },
            "responses": {"200": {"description": "OK"}},
        }
        spec = {
            "openapi": "3.1.0",
            "components": {"schemas": shapes},
            "paths": {"/draw": {"post": route}},
        }
        original = deepcopy(spec)
        sent = []

        def handle(request):
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"accepted": True})

        async with httpx.AsyncClient(
            base_url="https://example.test", transport=httpx.MockTransport(handle)
        ) as upstream:
            app = MCP.from_openapi(spec, upstream, "draw")
            async with app.client() as client:
                (tool,) = await client.list_tools()
                schema = tool.inputSchema
                self.assertEqual(set(schema["properties"]), {"kind", "radius", "width"})
                self.assertEqual(len(schema["oneOf"]), 2)
                for body in (
                    {"kind": "circle"},
                    {"kind": "unknown", "radius": 3},
                    {"kind": "circle", "radius": -1},
                    {"kind": "circle", "radius": 3, "width": 5},
                ):
                    with self.assertRaises(MCP.Error):
                        await client.call_tool("draw", body)
                self.assertEqual(sent, [])
                await client.call_tool("draw", {"kind": "circle", "radius": 3})
                await client.call_tool("draw", {"kind": "Square", "width": 5})
                self.assertEqual(
                    sent,
                    [{"kind": "circle", "radius": 3}, {"kind": "Square", "width": 5}],
                )
        self.assertEqual(spec, original)

    async def test_client_ping_uses_an_open_session(self):
        from hug import MCP

        app = MCP()
        calls = []

        @app.tool
        def update() -> str:
            calls.append("update")
            return "ok"

        client = app.client()
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, "Connect"):
                await client.ping()
            async with client:
                self.assertTrue(await client.ping())
        self.assertEqual(calls, [])

    async def test_annotated_binary_resources_keep_bytes_and_media_type(self):
        from hug import MCP

        app = MCP()

        @app.resource("data://report")
        def report() -> bytes:
            return b"\x00\xff"

        @app.resource("data://item/{name}", mime_type="application/x-example")
        async def lookup(name: str) -> bytes:
            return name.encode()

        @app.resource("data://bad")
        def wrong() -> bytes:
            return "private detail"

        self.assertEqual(report(), b"\x00\xff")
        self.assertEqual(await lookup("raw"), b"raw")
        async with app.client() as client:
            (content,) = await client.read_resource("data://report")
            self.assertEqual(
                (content.mimeType, content.blob), ("application/octet-stream", "AP8=")
            )
            (item,) = await client.read_resource("data://item/raw")
            self.assertEqual(
                (item.mimeType, item.blob), ("application/x-example", "cmF3")
            )
            from mcp.shared.exceptions import McpError

            with self.assertRaises(McpError) as failure:
                await client.read_resource("data://bad")
            self.assertNotIn("private detail", str(failure.exception))

    async def test_file_template_dispatch_uses_the_advertised_address(self):
        from hug import MCP

        seen = []
        for namespace in ("code", "localhost"):
            child, middle, parent = MCP(), MCP(), MCP()
            seen.clear()

            @child.resource("file:///docs/{name}.txt")
            def render(name: str) -> str:
                seen.append(name)
                return name

            middle.mount(child, namespace=namespace)
            parent.mount(middle, namespace="outer")
            for server, prefix in ((middle, namespace), (parent, "outer/" + namespace)):
                async with server.client() as client:
                    (template,) = await client.list_resource_templates()
                    self.assertEqual(
                        template.uriTemplate, "file://" + prefix + "//docs/{name}.txt"
                    )
                    (item,) = await client.read_resource(
                        template.uriTemplate.replace("{name}", "intro")
                    )
                    self.assertEqual(item.text, "intro")
            self.assertEqual(seen, ["intro", "intro"])

            def collision() -> str:
                seen.append("wrong")
                return "collision"

            with self.assertRaisesRegex(ValueError, "Duplicate resource"):
                middle.resource(f"file://{namespace}/docs/intro.txt")(collision)
            self.assertEqual(await middle.list_resources(), [])
            self.assertEqual(seen, ["intro", "intro"])

    async def test_openapi_object_body_keeps_path_and_query_values_separate(self):
        import json

        import httpx

        from hug import MCP

        requests = []

        def send(request):
            requests.append(request)
            return httpx.Response(200, json={"ok": True})

        number = {"type": "integer"}
        fields = {"id": number, "page": number}
        body = {"type": "object", "properties": fields, "required": ["id"]}
        route = {
            "operationId": "edit",
            "parameters": [
                {"name": "id", "in": "path", "required": True, "schema": number},
                {"name": "page", "in": "query", "schema": number},
            ],
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": body}},
            },
            "responses": {"200": {"description": "OK"}},
        }
        spec = {"openapi": "3.1.0", "paths": {"/notes/{id}": {"post": route}}}
        async with httpx.AsyncClient(
            base_url="https://local.invalid", transport=httpx.MockTransport(send)
        ) as http:
            app = MCP.from_openapi(spec, http, "edit")
            (tool,) = await app.list_tools()
            self.assertEqual(set(tool.inputSchema["required"]), {"id", "id__path"})
            async with app.client() as client:
                for args in ({"id": 1}, {"id__path": 2}, {"id": 1, "id__path": "bad"}):
                    denied = await client.call_tool("edit", args, raise_on_error=False)
                    self.assertTrue(denied.is_error)
                self.assertEqual(requests, [])
                await client.call_tool(
                    "edit", {"id": 1, "id__path": 2, "page": 3, "page__query": 4}
                )
            (request,) = requests
            self.assertEqual(request.url.path, "/notes/2")
            self.assertEqual(dict(request.url.params), {"page": "4"})
            self.assertEqual(json.loads(request.content), {"id": 1, "page": 3})
            fields["id__path"] = number
            with self.assertRaisesRegex(ValueError, "distinct names"):
                MCP.from_openapi(spec, http, "edit")

    async def test_sequence_tool_results_are_checked_arrays(self):
        from collections.abc import Sequence
        from typing import Any

        from hug import MCP

        app = MCP()
        value = (1, 2)

        @app.tool
        def numbers() -> Sequence[int]:
            return value

        @app.tool
        def untyped() -> Sequence[Any]:
            return value

        self.assertIs(numbers(), value)
        tools = {t.name: t for t in await app.list_tools()}
        self.assertIsNone(tools["untyped"].outputSchema)
        self.assertEqual(
            tools["numbers"].outputSchema["properties"]["result"],
            {"type": "array", "items": {"type": "integer"}},
        )
        async with app.client() as client:
            for value in ((1, 2), [1, 2]):
                reply = await client.call_tool("numbers")
                self.assertEqual(reply.data, [1, 2])
            for value in ("12", [1, "hidden"], iter([1, 2]), [True]):
                reply = await client.call_tool("numbers", raise_on_error=False)
                self.assertTrue(reply.is_error)
                self.assertNotIn("hidden", str(reply.content))

    async def test_schemaless_objects_preserve_projection_and_text_only_opt_out(self):
        from hug import MCP

        def status() -> dict[str, str]:
            return {"name": "ready", "_private": "hidden"}

        app = MCP()
        app.tool(status, output_schema=False)
        app.tool(status, name="text", output_schema=None)

        @app.tool
        def plain():
            return status()

        self.assertEqual(status()["_private"], "hidden")
        parent = MCP()
        parent.mount(app, "service")
        for tool in await parent.list_tools():
            self.assertIsNone(tool.outputSchema)
        async with parent.client() as client:
            for name in ("status", "plain", "text"):
                reply = await client.call_tool("service_" + name)
                self.assertEqual(reply.content[0].text, '{"name":"ready"}')
                self.assertEqual(
                    reply.structured_content,
                    None if name == "text" else {"name": "ready"},
                )
                self.assertIsNone(reply.meta)
        with self.assertRaises(ValueError):
            app.tool(status, name="bad", output_schema=0)

    async def test_nullable_and_omittable_inputs_are_independent(self):
        from typing import Annotated

        from pydantic import Field

        from hug import MCP

        calls = []
        for strict in (True, False):
            calls.clear()
            app = MCP(strict_input_validation=strict)

            @app.tool
            def find(
                count: Annotated[int, Field(default=None)],
                offset: Annotated[int | None, Field(title="Start")] = None,
            ) -> str:
                calls.append((count, offset))
                return "ok"

            with self.assertRaises(TypeError):
                find()
            properties = (await tool_named(app, "find")).inputSchema["properties"]
            self.assertEqual(properties["count"], {"type": "integer"})
            self.assertEqual(
                properties["offset"],
                {
                    "title": "Start",
                    "anyOf": [{"type": "integer"}, {"type": "null"}],
                    "default": None,
                },
            )
            async with app.client() as client:
                await client.call_tool("find")
                await client.call_tool("find", {"count": 3, "offset": None})
                for args in ({"count": None}, {"offset": "bad"}):
                    reply = await client.call_tool("find", args, raise_on_error=False)
                    self.assertTrue(reply.is_error)
                if not strict:
                    await client.call_tool("find", {"offset": "2"})
            self.assertEqual(
                calls, [(None, None), (3, None)] + ([] if strict else [(None, 2)])
            )

    async def test_request_detection_and_negotiated_server_version(self):
        from hug import MCP

        for value in (True, False, [1], {"major": 1}):
            with self.assertRaises(TypeError):
                MCP(version=value)
        with self.assertRaises(ValueError):
            MCP(version=float("inf"))

        app = MCP(version=1.5)
        unrelated = MCP(version=42)
        self.assertEqual(unrelated.version, "42")

        @app.tool
        def where() -> str:
            if not app.in_request:
                return "local"
            if unrelated.in_request:
                raise AssertionError("unrelated app received request context")
            return app.request_id

        self.assertEqual(where(), "local")
        async with app.client() as client:
            self.assertEqual(client.initialize_result.serverInfo.version, "1.5")
            reply = await client.call_tool("where")
            self.assertTrue(reply.data)
            self.assertNotEqual(reply.data, "local")
            self.assertEqual(where(), "local")
        self.assertFalse(app.in_request)

    async def test_image_read_is_explicit_and_deferred(self):
        import base64
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from hug import MCP

        app = MCP()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "chart.JPG"

            @app.tool
            def chart() -> MCP.Image:
                return MCP.Image.read(path)

            (tool,) = await app.list_tools()
            self.assertEqual(tool.name, "chart")
            self.assertFalse(path.exists())
            with self.assertRaises(ValueError):
                MCP.Image.read(path.with_suffix(".txt"))
            with self.assertRaises(FileNotFoundError):
                chart()
            path.write_bytes(b"application-owned bytes")
            (image,) = (await app.call_tool("chart")).content
            self.assertEqual(image.mimeType, "image/jpeg")
            self.assertEqual(base64.b64decode(image.data), path.read_bytes())

    async def test_openapi_nested_pointer_and_closed_reference_boundaries(self):
        import json

        import httpx

        from hug import MCP

        sent = []

        def send(request):
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"id": 7, "draft": "internal"})

        base = {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "additionalProperties": False,
        }
        body = {
            "$ref": "#/components/schemas/Base",
            "properties": {"note": {"type": "string"}},
        }
        reply = {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "draft": {"$ref": "#/components/schemas/Item~1V1/properties/draft"},
            },
            "required": ["id", "draft"],
        }
        route = {
            "operationId": "edit",
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": body}},
            },
            "responses": {
                "200": {
                    "description": "ok",
                    "content": {"application/json": {"schema": reply}},
                }
            },
        }
        spec = {
            "openapi": "3.1.0",
            "paths": {"/items": {"post": route}},
            "components": {
                "schemas": {
                    "Base": base,
                    "Item/V1": {
                        "properties": {"draft": {"type": "string", "writeOnly": True}}
                    },
                }
            },
        }
        async with httpx.AsyncClient(
            base_url="https://local.invalid", transport=httpx.MockTransport(send)
        ) as http:
            app = MCP.from_openapi(spec, http, "edit")
            (tool,) = await app.list_tools()
            self.assertNotIn("draft", tool.outputSchema["properties"])
            self.assertEqual(tool.outputSchema["required"], ["id"])
            async with app.client() as client:
                denied = await client.call_tool(
                    "edit", {"body": {"note": "closed"}}, raise_on_error=False
                )
                self.assertTrue(denied.is_error)
                self.assertEqual(sent, [])
                result = await client.call_tool("edit", {"body": {"name": "n"}})
                self.assertEqual(result.structured_content, {"id": 7})
                self.assertNotIn("internal", str(result.content))
            base.pop("additionalProperties")
            base["patternProperties"] = {"^x-": {"type": "integer"}}
            app = MCP.from_openapi(spec, http, "edit")
            async with app.client() as client:
                denied = await client.call_tool(
                    "edit", {"body": {"x-code": "bad"}}, raise_on_error=False
                )
                self.assertTrue(denied.is_error)
                await client.call_tool("edit", {"body": {"note": "ok", "x-code": 1}})
            self.assertEqual(sent, [{"name": "n"}, {"note": "ok", "x-code": 1}])
            reply["properties"]["draft"]["$ref"] += "/missing"
            with self.assertRaisesRegex(ValueError, "existing local schema"):
                MCP.from_openapi(spec, http, "edit")

    async def test_openapi_explicit_route_selection_is_exact(self):
        import httpx

        from hug import MCP

        requests = []

        def dispatch(request):
            requests.append((request.method, request.url.path))
            return httpx.Response(200, json={"ok": True})

        route = {"responses": {"200": {"description": "OK"}}}
        spec = {
            "openapi": "3.1.0",
            "paths": {
                "/items": {"get": route, "post": route},
                "/other": {"get": route},
                "/items/": {"get": route},
            },
        }
        async with httpx.AsyncClient(
            base_url="https://local.invalid", transport=httpx.MockTransport(dispatch)
        ) as http:
            for target in ("get /items", "GET /missing", ("GET",)):
                with self.assertRaises(ValueError):
                    MCP.from_openapi(spec, http, target)
            with self.assertRaises(ValueError):
                MCP.from_openapi(spec, http, "GET /items", "GET /items/")
            spec["paths"]["/other"]["get"] = {**route, "operationId": "GET /items"}
            with self.assertRaisesRegex(ValueError, "unique"):
                MCP.from_openapi(spec, http, "GET /items")
            spec["paths"]["/other"]["get"] = route
            app = MCP.from_openapi(spec, http, "GET /items")
            self.assertEqual([t.name for t in await app.list_tools()], ["GET_items"])
            self.assertEqual(requests, [])
            async with app.client() as client:
                denied = await client.call_tool("POST_items", raise_on_error=False)
                self.assertTrue(denied.is_error)
                await client.call_tool("GET_items")
            self.assertEqual(requests, [("GET", "/items")])

    async def test_finite_generators_and_explicit_loop_dispatch(self):
        import asyncio
        import threading
        from collections.abc import AsyncIterator, Iterator

        from hug import MCP

        app = MCP()
        host = threading.get_ident()
        calls = []

        @app.tool
        def numbers() -> Iterator[int]:
            calls.append("entered")
            try:
                yield threading.get_ident()
            finally:
                calls.append("closed")

        @app.tool(run_in_thread=False)
        def same() -> int:
            return threading.get_ident()

        @app.tool(run_in_thread=False)
        async def check() -> int:
            await app.info("checking")
            return threading.get_ident()

        @app.tool
        async def pages() -> AsyncIterator[int]:
            await asyncio.sleep(0)
            yield threading.get_ident()

        @app.tool
        def broken() -> Iterator[int]:
            yield 1
            raise RuntimeError("private generator details")

        @app.tool
        def incorrect() -> Iterator[int]:
            yield "hidden"

        with self.assertRaisesRegex(ValueError, "timeout cannot be enforced"):
            app.tool(same, name="invalid", run_in_thread=False, timeout=0.1)
        with self.assertRaises(TypeError):
            app.tool(same, name="invalid", run_in_thread=0)
        parent = MCP()
        parent.mount(app, "test")
        tools = {t.name: t for t in await parent.list_tools()}
        self.assertEqual(
            tools["test_numbers"].outputSchema["properties"]["result"]["items"],
            {"type": "integer"},
        )
        self.assertEqual(calls, [])
        async with parent.client() as client:
            ids = (await client.call_tool("test_numbers")).data
            self.assertEqual(len(ids), 1)
            self.assertNotEqual(ids[0], host)
            self.assertEqual(calls, ["entered", "closed"])
            for name in ("test_same", "test_check"):
                self.assertEqual((await client.call_tool(name)).data, host)
            self.assertEqual((await client.call_tool("test_pages")).data, [host])
            for name in ("test_broken", "test_incorrect"):
                result = await client.call_tool(name, raise_on_error=False)
                self.assertTrue(result.is_error)
                self.assertIsNone(result.structured_content)
                self.assertNotIn("private generator details", str(result.content))
                self.assertNotIn("hidden", str(result.content))
        self.assertEqual(list(numbers()), [host])
        self.assertEqual([item async for item in pages()], [host])

    async def test_async_iteration_deadline_waits_for_cleanup(self):
        import asyncio
        from collections.abc import AsyncIterator

        from hug import MCP

        app = MCP()
        calls = []

        @app.tool(timeout=0.05)
        async def pages() -> AsyncIterator[str]:
            try:
                yield "first"
                await asyncio.sleep(10)
            finally:
                calls.append("closed")

        with self.assertRaisesRegex(MCP.Error, "timed out"):
            await app.call_tool("pages")
        self.assertEqual(calls, ["closed"])

    async def test_named_decorators_dispatch_and_preview(self):
        from hug import MCP
        from hug._mcp_catalog import review_app

        app = MCP()

        @app.tool("double", run_in_thread=False)
        def calculate(value: int) -> int:
            return 2 * value

        @app.prompt("intro")
        def welcome() -> str:
            return "Hi"

        for register in (app.tool, app.prompt):
            with self.assertRaisesRegex(TypeError, "Choose one public name"):
                register("first", name="second")
        self.assertEqual(calculate(4), 8)
        self.assertEqual(welcome(), "Hi")
        self.assertEqual((await app.call_tool("double", {"value": 5})).data, 10)
        self.assertEqual(
            (await app.render_prompt("intro")).messages[0].content.text, "Hi"
        )
        from contextlib import redirect_stdout
        from io import StringIO

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "labels.py"
            path.write_text("""from hug import MCP
raise RuntimeError("must not import")
app = MCP()
@app.tool("double", run_in_thread=False)
def calculate(value: int) -> int:
    return 2 * value
@app.prompt("intro")
def welcome() -> str:
    return "Hi"
""")
            preview = StringIO()
            with redirect_stdout(preview):
                review_app(path, ()).show()
            self.assertIn("tool double", preview.getvalue())
            self.assertIn("prompt intro", preview.getvalue())

    async def test_selected_form_fields_and_response_blocks(self):
        import base64
        import json
        from urllib.parse import parse_qs

        import httpx

        from hug import MCP

        requests = []
        replies = iter(
            [
                ("image/png", b"\x89PNG"),
                ("application/zip", b"PK\0"),
                ("text/plain", b"hello"),
            ]
        )

        def dispatch(request):
            requests.append(request)
            media_type, data = next(replies)
            return httpx.Response(
                200, content=data, headers={"content-type": media_type}
            )

        mime = "application/x-www-form-urlencoded"
        media = {
            "schema": {
                "type": "object",
                "properties": {
                    "labels": {"type": "array", "items": {"type": "string"}},
                    "enabled": {"type": "boolean"},
                    "rows": {"type": "array", "items": {"type": "object"}},
                    "tags": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["enabled"],
            },
            "encoding": {"tags": {"contentType": "application/json"}},
        }
        route = {
            "operationId": "export",
            "requestBody": {"required": True, "content": {mime: media}},
            "responses": {
                "200": {
                    "content": {
                        "application/json": {
                            "schema": {"type": "string", "format": "binary"}
                        }
                    }
                }
            },
        }
        spec = {"openapi": "3.1.0", "paths": {"/data": {"post": route}}}
        async with httpx.AsyncClient(
            base_url="https://local.invalid", transport=httpx.MockTransport(dispatch)
        ) as http:
            app = MCP.from_openapi(spec, http, "export")
            args = {
                "enabled": False,
                "labels": ["a+b", "ü &", ""],
                "rows": [{"v": None}],
                "tags": ["a", "b"],
            }
            async with app.client() as client:
                denied = await client.call_tool(
                    "export", {"enabled": []}, raise_on_error=False
                )
                self.assertTrue(denied.is_error)
                self.assertEqual(requests, [])
                (image,) = (await client.call_tool("export", args)).content
                self.assertEqual(base64.b64decode(image.data), b"\x89PNG")
                self.assertEqual(requests[0].headers["content-type"], mime)
                fields = parse_qs(requests[0].content.decode(), keep_blank_values=True)
                self.assertEqual(fields["labels"], args["labels"])
                self.assertEqual(fields["enabled"], ["false"])
                for key in ("rows", "tags"):
                    self.assertEqual(json.loads(fields[key][0]), args[key])
                (block,) = (await client.call_tool("export", args)).content
                self.assertEqual(str(block.resource.uri), "resource://openapi/export")
                self.assertEqual(base64.b64decode(block.resource.blob), b"PK\0")
                (text,) = (await client.call_tool("export", args)).content
                self.assertEqual(text.text, "hello")
            media["encoding"]["tags"] = {"style": "spaceDelimited"}
            with self.assertRaisesRegex(ValueError, "field encoding"):
                MCP.from_openapi(spec, http, "export")
            self.assertEqual(len(requests), 3)

    async def test_form_configuration_and_unavailable_client(self):
        from dataclasses import dataclass

        from hug import MCP

        app = MCP()
        effects = []

        @dataclass
        class Details:
            name: str

        @app.tool
        async def ask(kind: str) -> str:
            if kind == "structured":
                await app.elicit(
                    "private prompt", Details, response_title="private title"
                )
            elif kind == "empty":
                await app.elicit("private prompt", None)
            else:
                await app.elicit("private prompt")
            effects.append(kind)
            return "done"

        with self.assertRaisesRegex(TypeError, "requires a response_type"):
            await app.elicit("Any?", None)
        async with app.client() as client:
            for kind, hint in (
                ("structured", "response_title"),
                ("empty", "requires a response_type"),
                ("plain", "Elicitation not supported"),
            ):
                with self.assertRaisesRegex(MCP.Error, hint) as caught:
                    await client.call_tool("ask", {"kind": kind})
                self.assertNotIn("private", str(caught.exception))
        self.assertEqual(effects, [])

    async def test_completion_respects_session_catalog_and_never_dispatches_targets(
        self,
    ):
        import threading

        from mcp.shared.exceptions import McpError
        from mcp.types import Completion, PromptReference

        from hug import MCP
        from hug.mcp_protocol import _completion

        app = MCP()
        calls = []
        main_thread = threading.get_ident()

        @app.prompt
        def poem(theme: str, style: str = "") -> str:
            raise AssertionError("must not render a prompt")

        @app.resource("data://search{?q}", hidden=True, tags={"search"})
        def search(q: str = "") -> str:
            raise AssertionError("must not read a resource")

        @app.tool
        async def enable() -> None:
            await app.show(tags={"search"})

        @app.completion()
        def suggest(ref, argument, context):
            calls.append((argument.name, threading.get_ident()))
            if argument.value == "fail":
                raise RuntimeError("private")
            if isinstance(ref, PromptReference):
                return [context.arguments["style"] + argument.value]
            return Completion(values=[str(i) for i in range(120)], total=150)

        with self.assertRaises(ValueError):
            app.completion(suggest)
        with self.assertRaises(TypeError):
            _completion("bare")
        with self.assertRaises(ValueError):
            MCP().mount(app)

        async with app.client() as client:
            self.assertIsNotNone(client.initialize_result.capabilities.completions)
            arg = {"name": "theme", "value": "a"}
            field = {"name": "q", "value": ""}
            for name, data in (
                ("missing", arg),
                ("poem", field),
                ("data://search{?q}", field),
            ):
                self.assertEqual((await client.complete(name, data)).values, [])
            self.assertEqual(
                (await client.complete("poem", arg, {"extra": "b"})).values, []
            )
            self.assertEqual(calls, [])
            self.assertEqual(
                (await client.complete("poem", arg, {"style": "b"})).values, ["ba"]
            )
            await client.call_tool("enable")
            page = await client.complete("data://search{?q}", field)
            self.assertEqual(
                (len(page.values), page.total, page.hasMore), (100, 150, True)
            )
            with self.assertRaises(McpError) as error:
                await client.complete("poem", {"name": "theme", "value": "fail"})
            self.assertNotIn("private", str(error.exception))
        async with app.client() as client:
            self.assertEqual(
                (await client.complete("data://search{?q}", field)).values, []
            )
        self.assertEqual([key for key, _ in calls], ["theme", "q", "theme"])
        self.assertTrue(all(t != main_thread for _, t in calls))

    async def test_completion_is_static_and_explicit(self):
        import contextlib
        import io

        from hug import MCP
        from hug._mcp_catalog import review_app

        app = MCP()
        async with app.client() as client:
            self.assertIsNone(client.initialize_result.capabilities.completions)
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "app.py"
            source.write_text(
                "from hug import MCP\napp=MCP()\n@app.prompt\ndef ask(name:str)->str: return name\n@app.completion\nasync def suggest(ref, argument, context): return ['Ada']\nraise AssertionError()\n"
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                review_app(source, ()).show()
            self.assertIn("completion complete <- suggest", output.getvalue())

    async def test_typed_mapping_result_limits_public_fields(self):
        from typing import NotRequired, Required

        from typing_extensions import TypedDict

        from hug import MCP

        class Person(TypedDict, total=False):
            name: Required[str]
            count: NotRequired[int]
            _internal: "MissingPrivateType"  # noqa: F821 - private fields must stay unresolved.

        effects = []
        app = MCP()

        @app.tool
        def lookup(option: int) -> Person:
            effects.append(option)
            return [
                {"name": "Ada", "other": "private", "_internal": "never"},
                {"name": "Ada", "count": 2},
                {"name": "Ada", "count": True},
                {"count": 2},
            ][option]

        @app.tool
        async def person() -> Person:
            return {"name": "Ada"}

        async with app.client() as client:
            for item in await client.list_tools():
                schema = item.outputSchema
                self.assertEqual(set(schema["properties"]), {"name", "count"})
                self.assertEqual(schema["required"], ["name"])
            self.assertEqual(effects, [])
            for option, expected in enumerate(
                [{"name": "Ada"}, {"name": "Ada", "count": 2}]
            ):
                reply = await client.call_tool("lookup", {"option": option})
                self.assertEqual(reply.structured_content, expected)
                self.assertNotIn("private", str(reply.content))
            for option in (2, 3):
                reply = await client.call_tool(
                    "lookup", {"option": option}, raise_on_error=False
                )
                self.assertTrue(reply.is_error)
            self.assertEqual((await client.call_tool("person")).data.name, "Ada")
        self.assertEqual(effects, [0, 1, 2, 3])
        self.assertEqual(lookup(0)["other"], "private")

    async def test_server_description_is_public_per_session(self):
        import asyncio

        from mcp.types import Icon

        from hug import MCP

        with self.assertRaises(TypeError):
            MCP(description=42)

        async def inspect(description):
            icons = [Icon(src="https://example.invalid/icon.png")]
            app = MCP(
                "Demo",
                "Usage",
                description=description,
                icons=icons,
                version="1",
                website_url="https://example.invalid",
            )
            calls = []

            @app.tool
            def read() -> dict:
                calls.append(1)
                return {
                    "serverInfo": {},
                    "protocolVersion": "example",
                    "capabilities": {},
                }

            async with app.client() as client:
                result = client.initialize_result
                self.assertEqual(result.instructions, "Usage")
                info = result.model_dump(by_alias=True, exclude_none=True)["serverInfo"]
                self.assertEqual(info.get("description"), description)
                self.assertEqual("description" in info, description is not None)
                self.assertEqual(info["websiteUrl"], "https://example.invalid")
                self.assertEqual(result.serverInfo.icons, icons)
                self.assertEqual(calls, [])
                self.assertEqual(
                    (await client.call_tool("read")).data["serverInfo"], {}
                )
            self.assertEqual(calls, [1])

        await asyncio.gather(*(inspect(value) for value in ("検索 🌐", "", None)))

    async def test_published_resource_tool_preserves_bytes_and_visibility(self):
        from hug import MCP

        calls = []
        app = MCP()

        @app.resource("data://binary", mime_type="application/octet-stream")
        def binary() -> bytes:
            calls.append(1)
            return b"\x00\x01\x02\xff"

        @app.resource("data://hidden", tags={"private"})
        def hidden() -> bytes:
            raise AssertionError("must never invoke hidden resource")

        app.disable(tags={"private"})
        app.as_tools("resources")
        async with app.client() as client:
            for uri in ("data://hidden", "data://unknown"):
                with self.assertRaises(MCP.Error):
                    await client.call_tool("read_resource", {"uri": uri})
            self.assertFalse(calls)
            value = await client.call_tool("read_resource", {"uri": "data://binary"})
            self.assertEqual(value.data, "AAEC/w==")
            self.assertEqual(calls, [1])

    async def test_resource_tool_preserves_mixed_parts_without_metadata(self):
        import json

        from hug import MCP
        from hug.mcp_protocol import ResourceContent, ResourceResult

        app = MCP()

        @app.resource("data://mixed")
        def mixed() -> ResourceResult:
            return ResourceResult(
                [
                    ResourceContent(
                        "hello", mime_type="text/plain", meta={"key": "private"}
                    ),
                    ResourceContent(b"\xff", mime_type="application/octet-stream"),
                ]
            )

        app.as_tools("resources")
        async with app.client() as client:
            value = await client.call_tool("read_resource", {"uri": "data://mixed"})
            self.assertEqual(
                json.loads(value.data),
                [
                    {"content": "hello", "mime_type": "text/plain"},
                    {"content": "/w==", "mime_type": "application/octet-stream"},
                ],
            )

    async def test_indeterminate_progress_and_bound_method(self):
        from hug import MCP

        app = MCP()
        events = []
        for invalid in (-1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                await app.progress(invalid, total=None)

        class Reader:
            @classmethod
            async def scan(cls) -> str:
                await app.progress(42, total=None)
                return cls.__name__

        with self.assertRaisesRegex(TypeError, "classmethod"):
            app.tool(Reader.__dict__["scan"])
        app.tool(Reader.scan)

        async def record(value, total, message):
            events.append((value, total, message))

        async with app.client(progress_callback=record) as client:
            self.assertEqual((await client.call_tool("scan")).data, "Reader")
        self.assertEqual(events, [(42, None, None)])

    def test_mount_returns_host_for_chained_registration(self):
        from hug import MCP

        host, child = MCP("host"), MCP("child")
        self.assertIs(host.mount(child), host)
        with self.assertRaises(ValueError):
            child.mount(host)

    def test_prompt_classmethod_needs_binding(self):
        from hug import MCP

        app = MCP()

        class Entry:
            @classmethod
            def hello(cls) -> str:
                return cls.__name__

        with self.assertRaisesRegex(TypeError, "classmethod"):
            app.prompt(Entry.__dict__["hello"])
        app.prompt(Entry.hello)

    async def test_filtered_resource_does_not_fall_through_to_template(self):
        from mcp.shared.exceptions import McpError

        from hug import MCP

        child = MCP()
        calls = []

        @child.resource("resource://{name}")
        def generic(name: str) -> str:
            calls.append(name)
            return name

        @child.resource("resource://data", tags={"private"})
        def fixed() -> str:
            calls.append("fixed")
            return "not for this client"

        child.disable(tags={"private"})
        parent = MCP().mount(child, "group")
        host = MCP().mount(parent)
        host.as_tools("resources")
        for app, base in (
            (child, "resource://"),
            (parent, "resource://group/"),
            (host, "resource://group/"),
        ):
            async with app.client() as client:
                with self.assertRaisesRegex(McpError, "Unknown resource"):
                    await client.read_resource(base + "data")
                self.assertEqual(await client.list_resources(), [])
                self.assertEqual(
                    (await client.read_resource(base + "other"))[0].text, "other"
                )
        with self.assertRaises(MCP.Error):
            await host.call_tool("read_resource", {"uri": "resource://group/data"})
        self.assertEqual(calls, ["other"] * 3)

    async def test_partial_hides_bound_keywords_and_preserves_identity(self):
        from functools import partial

        from hug import MCP

        app = MCP()
        calls = []

        def add(x: int, y: int) -> int:
            """Add two numbers."""
            calls.append(y)
            return x + y

        ten = partial(add, y=10)
        self.assertIs(app.tool(ten), ten)
        self.assertNotIn("__name__", vars(ten))
        ten.keywords["y"] = 40
        async with app.client() as client:
            (tool,) = await client.list_tools()
            self.assertEqual(tool.description, "Add two numbers.")
            self.assertEqual(list(tool.inputSchema["properties"]), ["x"])
            with self.assertRaises(MCP.Error):
                await client.call_tool("add", {"x": 1, "y": 0})
            self.assertFalse(calls)
            self.assertEqual((await client.call_tool("add", {"x": 1})).data, 11)
        self.assertEqual(ten(2), 42)
        self.assertEqual(calls, [10, 40])


@unittest.skipUnless(importlib.util.find_spec("mcp"), "needs hug[mcp]")
class Bindings(unittest.IsolatedAsyncioTestCase):
    async def test_fixed_tuple_arity_before_dispatch(self):
        from hug import MCP

        calls = []
        for strict in (False, True):
            app = MCP(strict_input_validation=strict)
            calls.clear()

            @app.tool
            def pair(values: tuple[int, int]) -> int:
                calls.append(values)
                return sum(values)

            async with app.client() as client:
                schema = (await client.list_tools())[0].inputSchema["properties"][
                    "values"
                ]
                self.assertEqual((schema["minItems"], schema["maxItems"]), (2, 2))
                for value in ([2], [1, 2, 3], [1, "bad"]):
                    self.assertTrue(
                        (
                            await client.call_tool(
                                "pair", {"values": value}, raise_on_error=False
                            )
                        ).is_error
                    )
                self.assertEqual(
                    (await client.call_tool("pair", {"values": [1, 2]})).data, 3
                )
            self.assertEqual(calls, [(1, 2)])

    async def test_safe_render_failures(self):
        from mcp.shared.exceptions import McpError

        from hug import MCP

        app = MCP()

        @app.resource("docs://{slug}")
        def read(slug: str) -> str:
            if slug == "missing":
                raise MCP.Error("Document not found")
            raise MCP.Error("private\ninvalid")

        @app.prompt
        async def render() -> str:
            raise MCP.Error("Choose a topic")

        async with app.client() as client:
            with self.assertRaisesRegex(McpError, "Document not found"):
                await client.read_resource("docs://missing")
            with self.assertRaisesRegex(McpError, "Choose a topic"):
                await client.get_prompt("render")
            with self.assertRaisesRegex(McpError, "Error reading resource") as hidden:
                await client.read_resource("docs://private")
            self.assertNotIn("private", str(hidden.exception))

    async def test_registered_partial_docs(self):
        from functools import partial

        from hug import MCP

        def total(x: int, y: int) -> int:
            """Add inputs."""
            return x + y

        add = partial(total, y=2)
        add.__name__ = "add_two"
        add.__doc__ = (
            "Adjust input.\n\nArgs:\n    x: Public value.\n    y: Hidden note."
        )
        app = MCP()
        app.tool(add)
        (tool,) = await app.list_tools()
        self.assertEqual((tool.name, tool.description), ("add_two", "Adjust input."))
        self.assertEqual(
            tool.inputSchema["properties"],
            {"x": {"type": "integer", "description": "Public value."}},
        )
        self.assertEqual(add(5), 7)
        with self.assertLogs(
            "mcp.shared.tool_name_validation", level="WARNING"
        ) as messages:
            app.tool(total, name="bad name")
        self.assertEqual((await app.list_tools())[1].name, "bad name")
        self.assertIn("contains spaces", str(messages.output))
