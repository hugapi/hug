"""Exercise real local transports and separate, deliberately narrow grants."""

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, server


class LibraryService(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def cli(self, *args, status=2):
        result = subprocess.run(
            [HUG, *args],
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            cwd=self.root,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        return result.stdout if not status else result.stderr

    def test_review_is_not_a_grant(self):
        for command in ("mcp", "serve"):
            self.assertIn("--expose-library", self.cli(command, "statistics.mean"))
            self.assertIn(
                "JSON text", self.cli(command, "statistics.mean", "--preview", status=0)
            )
            self.assertIn(
                "Browse only", self.cli(command, "os.system", "--expose-library")
            )
        (self.root / "statistics.py").write_text("raise AssertionError\n")
        self.assertIn("shadows", self.cli("mcp", "statistics.mean", "--expose-library"))

    def test_http(self):
        with server(
            self.root, "statistics.mean", api=True, api_options=["--expose-library"]
        ) as host:
            self.assertEqual(
                api_request(host, "/mean", '{"data":"[10,20,30]"}'), (200, b"20")
            )
            self.assertEqual(api_request(host, "/mean", "{}")[0], 400)
            self.assertEqual(api_request(host, "/median", "{}")[0], 404)
            self.assertEqual(
                api_request(
                    host, "/mean", '{"data":"[1]"}', Origin="https://foreign.test"
                )[0],
                403,
            )
            schema = json.loads(api_request(host, "/openapi.json")[1])
            self.assertEqual(set(schema["paths"]), {"/mean"})

    @unittest.skipUnless(importlib.util.find_spec("idna"), "needs idna")
    def test_external(self):
        self.assertIn(
            "--trust-library", self.cli("serve", "idna.encode", "--expose-library")
        )
        with server(
            self.root,
            "idna.encode",
            api=True,
            api_options=["--expose-library", "--trust-library"],
        ) as host:
            self.assertEqual(
                api_request(host, "/encode", '{"s":"example.org"}'),
                (200, b"\"b'example.org'\""),
            )

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "needs hug[mcp]")
    def test_mcp(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def exercise(target, tool, inputs, expected, flags):
            params = StdioServerParameters(
                command=str(HUG),
                args=["mcp", target, "--expose-library", *flags],
                cwd=self.root,
                env={"HUG_PYTHON": sys.executable},
            )
            async with (
                asyncio.timeout(20),
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                self.assertEqual(
                    [t.name for t in (await client.list_tools()).tools], [tool]
                )
                reply = await client.call_tool(tool, inputs)
                self.assertFalse(reply.isError, reply)
                self.assertEqual(reply.structuredContent, {"result": expected})
                self.assertTrue((await client.call_tool(tool, {})).isError)
                self.assertTrue((await client.call_tool("other", inputs)).isError)

        asyncio.run(exercise("statistics.mean", "mean", {"data": "[10,20,30]"}, 20, []))
        if importlib.util.find_spec("idna"):
            asyncio.run(
                exercise(
                    "idna.encode",
                    "encode",
                    {"s": "example.org"},
                    "b'example.org'",
                    ["--trust-library"],
                )
            )

    def test_option_order(self):
        self.assertIn("number", self.cli("inspect", "--types", "math.sqrt", status=0))
        for command in ("mcp", "serve"):
            self.assertEqual(
                self.cli(command, "--preview", "statistics.mean", status=0),
                self.cli(command, "statistics.mean", "--preview", status=0),
            )
