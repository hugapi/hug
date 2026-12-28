"""HOPE 317 regression at the boundary between live handles and public results."""

import asyncio
import inspect
import json
import sys
import tempfile
import unittest
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from typing import Any


@dataclass
class ShippingLabel:
    token: str
    _internal: str


@unittest.skipUnless(
    find_spec("hug") and find_spec("hug._objects"),
    "requires installed Hug object sessions",
)
class SessionProjection(unittest.TestCase):
    def test_live_references_have_no_public_result_shape(self):
        from hug._objects import Ref

        from hug._projection import ProjectionError, compile_result

        marker = "fictional-reference"
        ref = Ref(marker)
        for annotation, value in (
            (inspect.Signature.empty, ref),
            (Any, {"items": [ref]}),
            (Ref, ref),
            (list[Ref], [ref]),
        ):
            with self.subTest(annotation=annotation):
                with self.assertRaises(ProjectionError) as error:
                    compile_result(annotation)(value)
                self.assertNotIn(marker, str(error.exception))

    def test_ordinary_application_field_names_are_unchanged(self):
        from hug._projection import compile_result

        label = ShippingLabel("parcel-81", "private")
        for annotation in (inspect.Signature.empty, ShippingLabel):
            with self.subTest(annotation=annotation):
                self.assertEqual(
                    compile_result(annotation)(label), {"token": "parcel-81"}
                )


APP = """from pathlib import Path
from hug._objects import Ref

class Preview:
    def __repr__(self):
        Path("hook").touch()
        return "fictional-reference"

    @property
    def name(self):
        Path("hook").touch()
        return "fictional-reference"

def selected(kind: str):
    with Path("calls").open("a") as log:
        print(kind, file=log)
    if kind == "reference":
        return {"items": [Ref("fictional-reference")]}
    if kind == "preview":
        return Preview()
    return {"name": kind, "_hidden": "fictional-reference"}
"""


@unittest.skipUnless(
    find_spec("hug") and find_spec("hug._objects"),
    "requires installed Hug object sessions",
)
class PublicTransports(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "tools.py").write_text(APP)

    def check_calls(self):
        self.assertEqual(
            (self.root / "calls").read_text().splitlines(),
            ["reference", "preview", "parcel"],
        )
        self.assertFalse((self.root / "hook").exists())

    def test_selected_http_result_never_publishes_a_reference_or_calls_a_hook(self):
        from test_runtime import api_request, server

        with server(self.root, "tools.py:selected", api=True) as host:
            for kind in ("reference", "preview"):
                status, body = api_request(
                    host, "/selected", json.dumps({"kind": kind})
                )
                self.assertEqual(status, 500, body)
                self.assertNotIn(b"fictional-reference", body)
            status, body = api_request(host, "/selected", '{"kind":"parcel"}')
            self.assertEqual(status, 200, body)
            self.assertEqual(json.loads(body), {"name": "parcel"})
        self.check_calls()

    @unittest.skipUnless(find_spec("mcp"), "requires installed MCP SDK")
    def test_selected_mcp_result_never_publishes_a_reference_or_calls_a_hook(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def exercise():
            server = StdioServerParameters(
                command=sys.executable,
                args=["-I", "-m", "hug._mcp", "tools.py:selected"],
                cwd=self.root,
            )
            async with (
                asyncio.timeout(25),
                stdio_client(server) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                self.assertEqual(
                    [tool.name for tool in (await client.list_tools()).tools],
                    ["selected"],
                )
                for kind in ("reference", "preview"):
                    reply = await client.call_tool("selected", {"kind": kind})
                    self.assertTrue(reply.isError, reply)
                    self.assertNotIn("fictional-reference", str(reply))
                reply = await client.call_tool("selected", {"kind": "parcel"})
                self.assertFalse(reply.isError, reply)
                self.assertEqual(
                    reply.structuredContent, {"result": {"name": "parcel"}}
                )

        asyncio.run(exercise())
        self.check_calls()
