"""Check what an MCP application withholds, cleans up and refuses to guess."""

import asyncio
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import hug


@unittest.skipUnless(importlib.util.find_spec("mcp"), "Install the MCP extra")
class Boundaries(unittest.IsolatedAsyncioTestCase):
    async def test_fragment_cannot_reach_a_withheld_address(self):
        from mcp.shared.exceptions import McpError

        for withhold in ("disable", "hidden"):
            app = hug.MCP()
            app.resource("data://secret", hidden=withhold == "hidden")(lambda: "fixed")

            @app.resource("data://{name}")
            def other(name: str) -> str:
                return f"template {name}"

            if withhold == "disable":
                app.disable(names={"data://secret"})
            for uri in ("data://secret", "data://secret#x"):
                with self.subTest(withhold, uri=uri), self.assertRaises(McpError):
                    await app.read_resource(uri)
            reply = await app.read_resource("data://open#x")
            self.assertEqual(reply.contents[0].text, "template open")

    async def test_other_spellings_cannot_reach_a_withheld_address(self):
        from mcp.shared.exceptions import McpError

        app = hug.MCP()
        app.resource("data://items/secret", hidden=True)(lambda: "fixed")
        app.resource("http://example.com", hidden=True)(lambda: "fixed")
        app.resource("data://pages")(lambda: "all pages")

        @app.resource("data://items/{name}{?q}")
        def item(name: str, q: str = "") -> str:
            return f"template {name} {q}"

        @app.resource("data://items/{name}?sort={sort}")
        def ordered(name: str, sort: str) -> str:
            return f"ordered {name} {sort}"

        @app.resource("http://{host}")
        def site(host: str) -> str:
            return host

        @app.resource("data://pages{?size}")
        def pages(size: int = 1) -> str:
            return f"size {size}"

        app.as_tools("resources")
        for uri in (
            "data://items/%73ecret",
            "data://items/secret?",
            "data://items/secret?q=1",
            "data://items/secret?sort=up",
            "data://items/%73ecret?q=1#x",
            "http://example.com",
        ):
            with self.subTest(uri):
                with self.assertRaises(McpError):
                    await app.read_resource(uri)
                reply = await app.call_tool(
                    "read_resource", {"uri": uri}, raise_on_error=False
                )
                self.assertTrue(reply.is_error)
        for uri, text in (
            ("data://items/open?q=1", "template open 1"),
            # Both of these addresses were written out by the application.
            ("data://pages", "all pages"),
            ("data://pages?size=2", "size 2"),
        ):
            reply = await app.read_resource(uri)
            self.assertEqual(reply.contents[0].text, text)

    async def test_malformed_address_is_only_unknown(self):
        from mcp.shared.exceptions import McpError

        app = hug.MCP()

        @app.resource("x://{a*}-{b*}-{c*}-{d*}-END")
        def parts(a: str, b: str, c: str, d: str) -> str:
            return a

        for uri in ("x://%FF", "x://" + "-".join("a" * 60) + "-NOPE"):
            with self.assertRaises(McpError) as failure:
                await app.read_resource(uri)
            self.assertEqual(str(failure.exception), "Unknown resource URI")

    async def test_content_block_keeps_only_declared_model_fields(self):
        from pydantic import BaseModel, ConfigDict, computed_field

        from hug.mcp_protocol import ResourceContent

        class Entry(BaseModel):
            model_config = ConfigDict(extra="allow")
            public: str

            @computed_field
            @property
            def internal(self) -> str:
                raise AssertionError("A computed field ran")

        block = ResourceContent(Entry(public="hi", token="private"))
        self.assertEqual(block.content, '{"public":"hi"}')

    async def test_cancelled_connection_finishes_cleanup(self):
        events = []
        opened = asyncio.Event()

        async def lifespan(app):
            try:
                yield
            finally:
                events.append("closing")
                await asyncio.sleep(0.05)
                events.append("closed")

        app = hug.MCP(lifespan=lifespan)

        @app.tool
        def ping() -> str:
            return "ok"

        async def hold():
            async with hug.MCPClient(app):
                opened.set()
                await asyncio.Event().wait()

        task = asyncio.create_task(hold())
        await opened.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(events, ["closing", "closed"])

    async def test_cancelled_startup_stops_and_unwinds(self):
        import time

        events = []
        entered = asyncio.Event()
        loop = asyncio.get_running_loop()

        async def lifespan(app):
            try:
                loop.call_soon_threadsafe(entered.set)
                await asyncio.sleep(30)
                yield
            finally:
                events.append("unwound")

        async def hold():
            async with hug.MCPClient(hug.MCP(lifespan=lifespan)):
                self.fail("Connected before startup finished")

        task = asyncio.create_task(hold())
        await entered.wait()
        began = time.monotonic()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertLess(time.monotonic() - began, 10)
        self.assertEqual(events, ["unwound"])

    async def test_cleanup_outlasts_repeated_cancellation(self):
        events = []
        opened = asyncio.Event()
        closing = asyncio.Event()
        loop = asyncio.get_running_loop()

        async def lifespan(app):
            yield
            loop.call_soon_threadsafe(closing.set)
            await asyncio.sleep(0.1)
            events.append("closed")

        app = hug.MCP(lifespan=lifespan)

        async def hold():
            async with app._local_server() as server, server.lifespan(server):
                opened.set()
                await asyncio.Event().wait()

        task = asyncio.create_task(hold())
        await opened.wait()
        task.cancel()
        await closing.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(events, ["closed"])

    async def test_adapters_relay_public_failures(self):
        app = hug.MCP()

        @app.resource("book://dune")
        def dune() -> str:
            raise hug.MCP.Error("Out of stock")

        @app.prompt
        def ask(topic: str) -> str:
            return topic

        app.as_tools("resources", "prompts")
        for name, arguments, expected in (
            ("read_resource", {"uri": "book://dune"}, "Out of stock"),
            ("get_prompt", {"name": "ask"}, "Missing required arguments: {'topic'}"),
        ):
            reply = await app.call_tool(name, arguments, raise_on_error=False)
            self.assertTrue(reply.is_error)
            self.assertEqual(reply.content[0].text, expected)

    async def test_mounted_child_uses_its_own_names(self):
        host, child = hug.MCP(), hug.MCP()

        @child.tool(hidden=True)
        def secret() -> int:
            return 1

        @child.tool
        async def unlock() -> list[str]:
            await child.show(names={"secret"})
            return [tool.name for tool in await child.list_tools()]

        host.mount(child, "kid")
        reply = await host.call_tool("kid_unlock")
        self.assertEqual(sorted(reply.data), ["kid_secret", "kid_unlock"])

    async def test_openapi_replies_match_the_published_contract(self):
        import httpx

        schema = {
            "type": "object",
            "properties": {"count": {"type": "integer"}},
            "required": ["count"],
            "additionalProperties": False,
        }
        content = {"application/json": {"schema": schema}}
        spec = {
            "openapi": "3.1.0",
            "info": {"title": "Stock", "version": "1"},
            "paths": {
                "/stock": {
                    "get": {
                        "operationId": "stock",
                        "responses": {"200": {"description": "ok", "content": content}},
                    }
                }
            },
        }
        replies = iter(['{"count": 2}', '{"token": "private"}', "plain"])
        transport = httpx.MockTransport(
            lambda _: httpx.Response(200, text=next(replies))
        )
        async with httpx.AsyncClient(
            transport=transport, base_url="https://example.invalid"
        ) as http:
            app = hug.MCP.from_openapi(spec, http, "stock")
            self.assertEqual(
                (await app.call_tool("stock")).structured_content, {"count": 2}
            )
            for _ in range(2):
                reply = await app.call_tool("stock", raise_on_error=False)
                self.assertTrue(reply.is_error)
                self.assertIn("does not match its schema", reply.content[0].text)
                self.assertNotIn("private", str(reply.raw))

    async def test_openapi_accepts_replies_its_document_allows(self):
        import httpx

        def record(**properties):
            return {
                "type": "object",
                "properties": properties,
                "required": list(properties),
            }

        text = {"type": "string"}
        cases = (
            (
                "3.0.3",
                record(note={**text, "nullable": True}),
                '{"note": null}',
                {"note": None},
            ),
            (
                "3.0.3",
                record(kind={**text, "enum": ["a"], "nullable": True}),
                '{"kind": null}',
                {"kind": None},
            ),
            (
                "3.0.3",
                record(n={"type": "integer", "minimum": 0, "exclusiveMinimum": True}),
                '{"n": 1}',
                {"n": 1},
            ),
            ("3.1.0", record(_id=text, name=text), '{"_id": "x", "name": "Ada"}', None),
            ("3.1.0", {"type": "integer"}, "42", {"result": 42}),
        )
        for version, schema, body, expected in cases:
            content = {"application/json": {"schema": schema}}
            spec = {
                "openapi": version,
                "info": {"title": "Demo", "version": "1"},
                "paths": {
                    "/x": {
                        "get": {
                            "operationId": "x",
                            "responses": {
                                "200": {"description": "ok", "content": content}
                            },
                        }
                    }
                },
            }
            transport = httpx.MockTransport(
                lambda _, body=body: httpx.Response(200, text=body)
            )
            async with httpx.AsyncClient(
                transport=transport, base_url="https://example.invalid"
            ) as http:
                app = hug.MCP.from_openapi(spec, http, "x")
                permissive = hug.MCP.from_openapi(
                    spec, http, "x", validate_output=False
                )
                with self.subTest(body, validate=False):
                    self.assertFalse((await permissive.call_tool("x")).is_error)
                with self.subTest(body):
                    reply = await app.call_tool("x")
                    self.assertEqual(
                        reply.structured_content, expected or {"name": "Ada"}
                    )
                    (tool,) = await app.list_tools()
                    self.assertNotIn("_id", str(tool.outputSchema))

    async def test_handlers_share_the_callers_menu(self):
        app = hug.MCP()

        @app.tool(hidden=True)
        def internal() -> int:
            return 1

        @app.resource("info://tools")
        async def menu() -> list[str]:
            return [tool.name for tool in await app.list_tools()]

        @app.prompt
        def plan(data: dict | None = None) -> str:
            return str(data)

        self.assertEqual(
            (await app.read_resource("info://tools")).contents[0].text, "[]"
        )
        for sent, seen in (('{"a": 1}', "{'a': 1}"), ("null", "None")):
            reply = await app.render_prompt("plan", {"data": sent})
            self.assertEqual(reply.messages[0].content.text, seen)

    async def test_raw_context_reaches_the_clients_model_and_folders(self):
        from mcp.types import SamplingMessage, TextContent

        app = hug.MCP()

        @app.tool
        async def ask() -> list[str]:
            async def callback(context):
                question = TextContent(type="text", text="Why?")
                answer = await context.session.create_message(
                    [SamplingMessage(role="user", content=question)], max_tokens=20
                )
                folders = await context.session.list_roots()
                return [answer.content.text, str(folders.roots[0].uri)]

            return await app.with_context(callback)

        async with hug.MCPClient(
            app,
            roots=["file:///work"],
            sampling_handler=lambda messages, params, context: "Because",
        ) as client:
            reply = await client.call_tool("ask")
        self.assertEqual(reply.data, ["Because", "file:///work"])

    async def test_http_lifespan_mounts_and_reports_shutdown_failure(self):
        import httpx
        from starlette.applications import Starlette
        from starlette.routing import Mount

        events = []

        async def lifespan(app):
            events.append("start")
            yield
            events.append("stop")
            raise RuntimeError("private detail")

        app = hug.MCP(lifespan=lifespan)

        @app.tool(hidden=True)
        def internal() -> int:
            return 1

        @app.tool
        async def menu() -> list[str]:
            return [tool.name for tool in await app.list_tools()]

        def hosted(**options):
            return app.http_app(host="test", bearer="demo", **options)

        child = hosted(prefix="/ai")
        parent = Starlette(routes=[Mount("/ai", app=child)], lifespan=child.lifespan)
        with self.assertRaisesRegex(RuntimeError, "private detail"):
            async with (
                parent.router.lifespan_context(parent),
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=parent),
                    headers={"Authorization": "Bearer demo"},
                ) as http,
                hug.MCPClient("http://test/ai/mcp", http=http) as client,
            ):
                self.assertEqual((await client.call_tool("menu")).data, ["menu"])
        self.assertEqual(events, ["start", "stop"])

        sent = []
        received = iter(["lifespan.startup", "lifespan.shutdown"])

        async def receive():
            return {"type": next(received)}

        async def send(event):
            sent.append(event)

        with self.assertRaisesRegex(RuntimeError, "private detail"):
            await hosted()({"type": "lifespan"}, receive, send)
        self.assertEqual(
            [event["type"] for event in sent],
            ["lifespan.startup.complete", "lifespan.shutdown.failed"],
        )
        self.assertNotIn("private", str(sent))


class Review(unittest.TestCase):
    def preview(self, source, *args):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "app.py").write_text(source)
            return subprocess.run(
                [sys.executable, "-I", "-m", "hug._mcp", "app.py", "--preview", *args],
                capture_output=True,
                check=False,
                cwd=directory,
                text=True,
                timeout=30,
            )

    def test_documented_metadata_and_runtime_selection(self):
        source = """from hug import MCP
app = MCP()
@app.tool(icons=[])
def find() -> int: return 1
"""
        done = self.preview(source)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("tool find <- find", done.stdout)
        for change in ("app.disable(names={'find'})", "if True: app.mount(MCP())"):
            done = self.preview(f"{source}{change}\n")
            self.assertEqual(done.returncode, 2)
            self.assertIn("Run the file directly", done.stderr)

    def test_unused_application_keeps_explicit_file_tools(self):
        source = """import hug
unused = hug.MCP()
@hug.mcp()
def find() -> int: return 1
def helper(): pass
"""
        done = self.preview(source)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("find", done.stdout)
        self.assertIn("excluded helper", done.stdout)
        aliased = source.replace("import hug", "from hug import MCP, mcp")
        done = self.preview(aliased.replace("hug.", ""))
        self.assertEqual(done.returncode, 0, done.stderr)
        # Without explicit file tools, never fall back to every public function.
        done = self.preview(source.replace("@hug.mcp()\n", ""))
        self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
