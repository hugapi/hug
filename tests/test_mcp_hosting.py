"""Exercise explicit MCP applications over real local processes and sockets."""

import asyncio
import importlib.util
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from contextvars import ContextVar
from pathlib import Path


@asynccontextmanager
async def serving(asgi):
    """Run one loopback Uvicorn host and yield its MCP URL."""
    import socket

    import uvicorn

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(asgi(f"127.0.0.1:{port}"), log_level="critical")
        )
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("The host stopped during startup")
                    await asyncio.sleep(0.01)
            yield f"http://127.0.0.1:{port}/mcp"
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, 10)


@unittest.skipUnless(
    importlib.util.find_spec("mcp") and importlib.util.find_spec("uvicorn"),
    "Install the MCP extra and uvicorn",
)
class Hosting(unittest.IsolatedAsyncioTestCase):
    async def test_http_starts_resources_once_and_accepts_a_bearer_client(self):
        import httpx

        from hug import MCP, MCPClient

        events = []

        async def lifespan(app):
            events.append("start")
            yield {"visits": []}
            events.append("stop")

        app = MCP(lifespan=lifespan)

        @app.tool
        def visit() -> int:
            app.state["visits"].append(1)
            return len(app.state["visits"])

        async with serving(lambda host: app.http_app(host=host, bearer="demo")) as url:
            async with MCPClient(url, bearer="demo") as client:
                self.assertEqual((await client.call_tool("visit")).data, 1)
            async with (
                httpx.AsyncClient(headers={"Authorization": "Bearer demo"}) as http,
                MCPClient(url, http=http) as client,
            ):
                self.assertEqual((await client.call_tool("visit")).data, 2)
            # A failed credential never reaches the application.
            with self.assertRaises(BaseExceptionGroup):
                async with MCPClient(url, bearer="wrong"):
                    self.fail("Connected without a valid token")
            self.assertEqual(events, ["start"])
        self.assertEqual(events, ["start", "stop"])

    async def test_failed_http_startup_is_reported_to_the_host(self):
        from hug import MCP

        async def lifespan(app):
            raise RuntimeError("database offline")
            yield

        app = MCP(lifespan=lifespan)

        @app.tool
        def ping() -> str:
            return "ok"

        sent = []

        async def receive():
            return {"type": "lifespan.startup"}

        async def send(event):
            sent.append(event)

        with self.assertRaisesRegex(RuntimeError, "database offline"):
            await app.http_app(host="example", bearer="demo")(
                {"type": "lifespan"}, receive, send
            )
        self.assertEqual([e["type"] for e in sent], ["lifespan.startup.failed"])
        self.assertNotIn("database", str(sent))

    async def test_authorization_can_identify_the_caller_to_a_tool(self):
        from hug import MCP, MCPClient

        caller = ContextVar("caller")
        app = MCP()

        async def authorize(header):
            user = {"Bearer a": "Ada", "Bearer g": "Grace"}.get(header)
            caller.set(user)
            return user is not None

        @app.tool
        def direct() -> str:
            return caller.get()

        @app.tool
        async def awaited() -> str:
            return caller.get()

        async def ask(url, token):
            async with MCPClient(url, bearer=token) as client:
                return [
                    (await client.call_tool(name)).data
                    for name in ("direct", "awaited")
                ]

        async with serving(
            lambda host: app.http_app(host=host, authorize=authorize)
        ) as url:
            self.assertEqual(
                await asyncio.gather(ask(url, "a"), ask(url, "g")),
                [["Ada", "Ada"], ["Grace", "Grace"]],
            )

    async def test_sdk_command_passes_arguments_and_environment(self):
        from mcp import StdioServerParameters

        from hug import MCPClient

        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "server.py"
            script.write_text("""import os, sys
from hug import MCP
app = MCP()
@app.tool
def settings() -> list[str]:
    return [sys.argv[1], os.environ["REGION"]]
app.run()
""")
            command = StdioServerParameters(
                command=sys.executable,
                args=["-I", "-B", str(script), "--local"],
                env={"REGION": "west"},
            )
            async with MCPClient(command) as client:
                reply = await client.call_tool("settings")
                self.assertEqual(reply.data, ["--local", "west"])

    async def test_openapi_headers_stay_with_the_client(self):
        import httpx

        from hug import MCP

        def document(required):
            return {
                "openapi": "3.1.0",
                "info": {"title": "Items", "version": "1"},
                "paths": {
                    "/items": {
                        "get": {
                            "operationId": "items",
                            "parameters": [
                                {
                                    "name": "X-Region",
                                    "in": "header",
                                    "required": required,
                                    "schema": {"type": "string"},
                                }
                            ],
                            "responses": {"200": {"description": "ok"}},
                        }
                    }
                },
            }

        seen = []

        def upstream(request):
            seen.append(request.headers.get("x-region"))
            return httpx.Response(200, json={"ok": True})

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(upstream), base_url="https://example.invalid"
        ) as http:
            optional = MCP.from_openapi(document(False), http, "items")
            (tool,) = await optional.list_tools()
            self.assertEqual(tool.inputSchema["properties"], {})
            await optional.call_tool("items")
            with self.assertRaisesRegex(ValueError, "required header X-Region"):
                MCP.from_openapi(document(True), http, "items")
            http.headers["X-Region"] = "west"
            await MCP.from_openapi(document(True), http, "items").call_tool("items")
        self.assertEqual(seen, [None, "west"])


if __name__ == "__main__":
    unittest.main()
