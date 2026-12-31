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
        done = self.preview(source + "app.disable(names={'find'})\n")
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
        # Without explicit file tools, never fall back to every public function.
        done = self.preview(source.replace("@hug.mcp()\n", ""))
        self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
