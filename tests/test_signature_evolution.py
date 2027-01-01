"""Run both versions of the greeting quickstart against an installed wheel."""

import asyncio
import importlib.util
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, request, server

GUIDE = Path(__file__).resolve().parents[1] / "docs/signature-evolution.md"


class SignatureEvolution(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.script = self.root / "file.py"
        self.before, self.after = re.findall(
            r"^```python\n(.*?)^```$",
            GUIDE.read_text(encoding="utf-8"),
            re.MULTILINE | re.DOTALL,
        )

    def revisions(self):
        for changed, source in [(False, self.before), (True, self.after)]:
            self.script.write_text(source, encoding="utf-8")
            yield changed

    def command(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, result)
        return result.stderr if status else result.stdout

    def test_source_review_and_calls(self):
        for changed in self.revisions():
            inspection = self.command("inspect", "greet", "--json")
            fields = json.loads(inspection)["fields"]
            self.assertEqual(
                [field["control"] for field in fields],
                ["text", "checkbox"] + (["select"] if changed else []),
            )
            self.assertEqual("style" in self.command("docs", "greet"), changed)
            help_text = self.command("run", "greet", "--help")
            self.assertEqual("--style" in help_text, changed)
            greet = runpy.run_path(str(self.script))["greet"]
            self.assertEqual(greet("Ada"), "Hello, Ada.")
            self.assertEqual(greet("Ada", True), "Hello, Ada!")
            self.assertEqual(self.command("run", "greet", "Ada"), "Hello, Ada.\n")
            excited = ("run", "greet", "Ada", "--excited")
            self.assertEqual(self.command(*excited), "Hello, Ada!\n")
            if not changed:
                (self.root / "before.json").write_text(inspection, encoding="utf-8")
                continue

            review = self.command(
                "review", "greet", "--against", "before.json", "--json"
            )
            (change,) = json.loads(review)["comparison"]["changes"]
            self.assertEqual((change["field"], change["kind"]), ("style", "added"))
            self.assertIn("optional", change["message"])
            self.assertIn('--style {friendly,formal} (default "friendly")', help_text)
            self.assertEqual(greet("Ada", True, style="formal"), "Good day, Ada!")
            self.assertIn(
                "style / invalid_choice",
                self.command(*excited, "--style", "casual", status=2),
            )
            self.assertEqual(
                self.command(*excited, "--style", "formal"), "Good day, Ada!\n"
            )

    def assert_inputs(self, schema, changed):
        self.assertEqual(schema["required"], ["name"])
        fields = schema["properties"]
        self.assertIs(fields["excited"]["default"], False)
        self.assertEqual("style" in fields, changed)
        if changed:
            self.assertEqual(fields["style"]["enum"], ["friendly", "formal"])
            self.assertEqual(fields["style"]["default"], "friendly")

    def test_json(self):
        for changed in self.revisions():
            with server(self.root, "greet", api=True) as host:
                status, raw = api_request(host, "/openapi.json")
                self.assertEqual(status, 200)
                post = json.loads(raw)["paths"]["/greet"]["post"]
                self.assert_inputs(
                    post["requestBody"]["content"]["application/json"]["schema"],
                    changed,
                )
                self.assertEqual(
                    api_request(host, "/greet", '{"name":"Ada"}'),
                    (200, b'"Hello, Ada."'),
                )
                if changed:
                    status, raw = api_request(
                        host, "/greet", '{"name":"Ada","style":"casual"}'
                    )
                    self.assertEqual(status, 400)
                    self.assertEqual(
                        json.loads(raw)["errors"][0]["code"], "invalid_choice"
                    )
                    body = '{"name":"Ada","excited":true,"style":"formal"}'
                    self.assertEqual(
                        api_request(host, "/greet", body), (200, b'"Good day, Ada!"')
                    )

    def test_html(self):
        for changed in self.revisions():
            with server(self.root, "greet") as host:
                status, cookie, page = request(host)
                self.assertEqual(status, 200)
                self.assertEqual('name="style"' in page, changed)
                token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
                values = {"_hug_csrf": token, "name": "Ada", "excited": "true"}
                if changed:
                    self.assertIn('<option value="friendly" selected>', page)
                    self.assertIn('<option value="formal">', page)
                    values["style"] = "formal"
                status, _, page = request(host, values, Cookie=cookie.split(";")[0])
                self.assertEqual(status, 200)
                expected = "Good day, Ada!" if changed else "Hello, Ada!"
                self.assertIn(f'<pre id="hug-result">{expected}</pre>', page)

    @unittest.skipUnless(sys.platform.startswith("linux"), "requires Linux PTY")
    def test_terminal(self):
        from test_tui_pty import Terminal

        tty = Terminal()
        for changed in self.revisions():
            with tty.launch("greet", self.script.read_text(encoding="utf-8")):
                tty.expect("Name")
                tty.send("\t\rAda\r\r")
                if changed:
                    tty.expect("Style")
                    # Choose formal, then Tab past Reset Style to Greet.
                    tty.send("\r\t\r\t\t")
                tty.send("\r")
                tty.expect("Good day, Ada!" if changed else "Hello, Ada!")
                tty.send("q")

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_mcp(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def exercise():
            for changed in self.revisions():
                params = StdioServerParameters(
                    command=str(HUG), args=["mcp", "greet"], cwd=self.root
                )
                async with (
                    asyncio.timeout(20),
                    stdio_client(params) as streams,
                    ClientSession(*streams) as client,
                ):
                    await client.initialize()
                    (tool,) = (await client.list_tools()).tools
                    self.assertEqual(tool.name, "greet")
                    self.assert_inputs(tool.inputSchema, changed)
                    result = await client.call_tool("greet", {"name": "Ada"})
                    self.assertEqual(
                        result.structuredContent, {"result": "Hello, Ada."}
                    )
                    if changed:
                        args = {"name": "Ada", "excited": True, "style": "formal"}
                        result = await client.call_tool("greet", args)
                        self.assertEqual(
                            result.structuredContent, {"result": "Good day, Ada!"}
                        )

        asyncio.run(exercise())
