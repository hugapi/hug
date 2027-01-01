"""Exercise Streamable HTTP through the optional SDK without opening a socket."""

import asyncio
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import hug
from hug.mcp_http import Application

SDK = importlib.util.find_spec("mcp") is not None
APP = '''from dataclasses import dataclass
import hug

events = []

@hug.lifespan
def started():
    events.append("start")
    yield
    events.append("stop")

@hug.get("/health")
def health() -> bool:
    return True

@dataclass
class Quote:
    cost: float
    _internal: str = "never export"

@hug.mcp("quote")
async def shipping(weight: float, *, _factor=1.25) -> Quote:
    """Calculate delivery cost."""
    events.append(weight)
    if weight < 0:
        raise RuntimeError("never export")
    return Quote(weight * _factor)

@hug.mcp()
def unselected() -> str:
    events.append("wrong")
    return "never export"

def helper():
    raise AssertionError

def actor(request):
    raise AssertionError

@hug.mcp()
@hug.post("/pay", provide={"_actor": actor})
def pay(amount: int, *, _actor=None):
    raise AssertionError
'''


class OptionalDependency(unittest.TestCase):
    def test_missing_sdk(self):
        with (
            patch.dict(sys.modules, {"mcp.server.streamable_http_manager": None}),
            self.assertRaisesRegex(ValueError, r"hug\[mcp-sdk\]"),
        ):
            Application(None, host="example", tools=["quote"], authorize=bool)


@unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
class MCPHTTP(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = root / "shipping.py"
        source.write_text(APP)
        spec = importlib.util.spec_from_file_location("_mcp_http_shipping", source)
        self.module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = self.module
        self.addCleanup(sys.modules.pop, spec.name)
        spec.loader.exec_module(self.module)

    def app(self, tools=("quote",), authorize=bool, **kwargs):
        return Application(
            self.module, host="example", tools=tools, authorize=authorize, **kwargs
        )

    def test_selection_is_required_and_cannot_drop_policy(self):
        for tools in ([], None, "quote", ["quote", "quote"], ["helper"], ["shipping"]):
            with self.subTest(tools=tools), self.assertRaises(ValueError):
                self.app(tools)
        with self.assertRaisesRegex(ValueError, "binding policy"):
            self.app(["pay"])
        with self.assertRaisesRegex(TypeError, "authorization"):
            self.app(authorize=None)
        with self.assertRaisesRegex(ValueError, "Duplicate protocol path"):
            self.app(path="/health")
        # A different module can attach a protected group to this function.
        group = hug.Group(provide={"_factor": self.module.actor})
        with patch.object(
            sys.modules[__name__], "__hug_group_entries__", [], create=True
        ):
            group.get("/cost")(self.module.shipping)
        with self.assertRaisesRegex(ValueError, "binding policy"):
            self.app()
        self.assertEqual(self.module.events, [])

    async def client(self, app):
        import httpx

        incoming, outgoing = asyncio.Queue(), asyncio.Queue()
        task = asyncio.create_task(
            app({"type": "lifespan"}, incoming.get, outgoing.put)
        )
        await incoming.put({"type": "lifespan.startup"})
        self.assertEqual(
            await asyncio.wait_for(outgoing.get(), 5),
            {"type": "lifespan.startup.complete"},
        )

        async def stop():
            await incoming.put({"type": "lifespan.shutdown"})
            await asyncio.wait_for(task, 5)
            self.assertEqual(
                outgoing.get_nowait(), {"type": "lifespan.shutdown.complete"}
            )
            self.assertEqual(self.module.events[-1], "stop")

        self.addAsyncCleanup(stop)
        return await self.enterAsyncContext(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://example"
            )
        )

    async def test_sdk(self):
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        checks = []

        async def authorize(header):
            checks.append(header)
            return header == "Bearer demo"

        http = await self.client(self.app(authorize=authorize))
        self.assertTrue((await http.get("/health")).json())
        self.assertEqual(checks, [])
        http.headers["Authorization"] = "Bearer demo"
        async with (
            asyncio.timeout(10),
            streamable_http_client("http://example/mcp", http_client=http) as (
                read,
                write,
                session_id,
            ),
            ClientSession(read, write) as client,
        ):
            await client.initialize()
            self.assertIsNone(session_id())
            (tool,) = (await client.list_tools()).tools
            self.assertEqual(tool.name, "quote")
            self.assertEqual(tool.description, "Calculate delivery cost.")
            self.assertEqual(set(tool.inputSchema["properties"]), {"weight"})
            self.assertNotIn("_internal", str(tool.outputSchema))
            for name, inputs in (
                ("unselected", {}),
                ("quote", {"weight": "ten"}),
                ("quote", {"weight": 10, "_factor": 500}),
            ):
                self.assertTrue((await client.call_tool(name, inputs)).isError)
            self.assertEqual(self.module.events, ["start"])
            reply = await client.call_tool("quote", {"weight": 10})
            self.assertFalse(reply.isError)
            self.assertEqual(reply.structuredContent, {"result": {"cost": 12.5}})
            self.assertEqual(json.loads(reply.content[0].text), reply.structuredContent)
            error = await client.call_tool("quote", {"weight": -1})
            self.assertTrue(error.isError)
            self.assertNotIn("never export", str(error))
            self.assertEqual(self.module.events, ["start", 10, -1])
        # Initialization, initialized notification, list, and five calls.
        self.assertGreaterEqual(len(checks), 8)
        self.assertEqual(set(checks), {"Bearer demo"})

    async def test_revocation_after_listing(self):
        allowed = True
        http = await self.client(self.app(authorize=lambda _: allowed))
        http.headers["Accept"] = "application/json, text/event-stream"
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        reply = await http.post("/mcp", json=request)
        self.assertEqual(reply.status_code, 200)
        self.assertIn("quote", reply.text)
        allowed = False
        request.update(
            id=2,
            method="tools/call",
            params={"name": "quote", "arguments": {"weight": 10}},
        )
        denied = await http.post("/mcp", json=request)
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.module.events, ["start"])

    async def test_http_boundary(self):
        def authorize(header):
            if header == "denied":
                raise PermissionError("never export")
            if header == "failure":
                raise RuntimeError("never export")
            if header == "truthy":
                return "yes"
            return header == "demo"

        http = await self.client(self.app(authorize=authorize, path="/tools"))
        call = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "quote", "arguments": {"weight": 1}},
        }
        http.headers["Accept"] = "application/json"
        self.assertEqual((await http.post("/mcp", json=call)).status_code, 404)
        self.assertEqual((await http.get("/tools")).status_code, 405)
        for headers, status in (
            ({}, 403),
            ({"authorization": "truthy"}, 403),
            ({"authorization": "denied"}, 403),
            ({"authorization": "failure"}, 500),
            ([("authorization", "demo"), ("authorization", "demo")], 403),
            ({"host": "other", "authorization": "demo"}, 403),
            ({"origin": "http://other", "authorization": "demo"}, 403),
        ):
            with self.subTest(headers=headers):
                response = await http.post("/tools", json=call, headers=headers)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.content, b"")
        http.headers["Authorization"] = "demo"
        response = await http.post("/tools", content=b" " * 65537)
        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.module.events, ["start"])
