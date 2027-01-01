"""hug.MCP. hug-dev and hug-mcp alone must pass the same tests."""

import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

import hug

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

ALONE = hug._dev is None
SERVER = """
import os, subprocess, sys
import hug
app = hug.MCP("shop", version="3")

@app.tool()
def add(a: int) -> int:
    print("noise")
    subprocess.run([sys.executable, "-c", "print('more noise')"], check=True)
    return a + len(sys.stdin.read()) + 1

app.run()
"""


def calls(app, use):
    async def main():
        async with hug.MCPClient(app) as client:
            return await use(client)

    return asyncio.run(main())


@unittest.skipUnless(ALONE or find_spec("mcp"), "hug-dev needs the SDK")
class Contract(unittest.TestCase):
    maxDiff = None

    def test_every_answer(self):
        """Tools, results and refusals, as recorded from the full package."""
        import mcp_contract

        wanted = json.loads(mcp_contract.ANSWERS.read_text("utf-8"))
        found = json.loads(json.dumps(asyncio.run(mcp_contract.record())))
        self.assertEqual(found["tools"], wanted["tools"])
        self.assertEqual(len(found["calls"]), len(wanted["calls"]))
        for got, call in zip(found["calls"], wanted["calls"], strict=True):
            with self.subTest(call=str(call[:2])[:80]):
                self.assertEqual(got, call)


@unittest.skipUnless(ALONE or find_spec("mcp"), "hug-dev needs the SDK")
class Tools(unittest.TestCase):
    def test_strict_arguments(self):
        app = hug.MCP("strict", strict_input_validation=True)

        @app.tool
        def take(a: int, b: list[bool] | None = None) -> str:
            return repr((a, b))

        for given, fine in (
            ({"a": 1}, True),
            ({"a": 1, "b": [True]}, True),
            ({"a": 1, "b": None}, True),
            ({"a": "1"}, False),
            ({"a": True}, False),
            ({"a": 1, "b": ["yes"]}, False),
            ({"a": 1, "b": True}, False),
        ):
            got = calls(
                app, lambda c, g=given: c.call_tool("take", g, raise_on_error=False)
            )
            self.assertEqual(got.is_error, not fine, given)

    def test_errors_say_whether_the_function_ran(self):
        app = hug.MCP("errors")

        @app.tool("fail")
        def broken(a: int) -> int:
            raise RuntimeError("private")

        with self.assertRaises(hug.MCP.InvalidArguments):
            calls(app, lambda c: c.call_tool("fail", {"a": "x"}))
        with self.assertRaises(hug.MCP.Error) as caught:
            calls(app, lambda c: c.call_tool("fail", {"a": 1}))
        self.assertNotIsInstance(caught.exception, hug.MCP.InvalidArguments)
        self.assertNotIn("private", str(caught.exception))

    def test_mistakes(self):
        def secret(password: str) -> int:
            return 1

        def odd() -> object: ...

        for function in (secret, odd):
            app = hug.MCP("mistakes")
            app.tool()(function)
            with self.assertRaises((TypeError, ValueError)) as caught:
                calls(app, lambda c: c.list_tools())
            self.assertIn(function.__name__, str(caught.exception))
        app = hug.MCP("twice")
        app.tool()(secret)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            app.tool()(secret)

    @unittest.skipUnless(find_spec("_hug_cli"), "needs hug-cli")
    def test_a_command_shares_the_function(self):
        from typing import Annotated

        def show(a: Annotated[int, hug.Option("-a", help="Much.")] = 1) -> int:
            return a

        app = hug.MCP("shared")
        if ALONE:
            app.tool()(show)
            self.assertEqual(
                calls(app, lambda c: c.call_tool("show", {"a": 3})).data, 3
            )

    def test_a_process(self):
        """Nothing that the application prints reaches the client."""
        asked = [
            {"id": 1, "method": "ping"},
            {
                "id": 2,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "x", "version": "1"},
                },
            },
            {"method": "notifications/initialized"},
            {"id": 3, "method": "tools/list"},
            {
                "id": 4,
                "method": "tools/call",
                "params": {"name": "add", "arguments": {"a": 1}},
            },
            {
                "id": 6,
                "method": "tools/call",
                "params": {"name": "add", "arguments": {"a": "\ud800"}},
            },
            {"id": "five", "method": "nothing/known"},
        ]
        lines = [json.dumps({"jsonrpc": "2.0"} | message) for message in asked]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "shop.py")
            path.write_text(SERVER, "utf-8")
            with subprocess.Popen(
                [sys.executable, "-I", path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
            ) as process:
                found = {}
                for message, line in zip(asked, lines, strict=True):
                    if ALONE or message.get("id") not in (1, 6, "five"):
                        process.stdin.write(line + "\n")
                        process.stdin.flush()
                        if "id" in message:
                            reply = json.loads(process.stdout.readline())
                            found[reply["id"]] = reply
                if ALONE:
                    process.stdin.write(
                        '{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"add","arguments":{"confirm":false,"confirm":true}}}\n'
                    )
                    process.stdin.flush()
                    self.assertEqual(
                        json.loads(process.stdout.readline())["error"]["code"], -32700
                    )
                process.stdin.close()
                self.assertEqual(process.wait(20), 0)
        self.assertEqual(found[2]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(found[2]["result"]["serverInfo"]["version"], "3")
        self.assertEqual(found[3]["result"]["tools"][0]["name"], "add")
        self.assertEqual(found[4]["result"]["structuredContent"], {"result": 2})
        if ALONE:
            # The SDK gives no result for this, and neither runs the tool.
            self.assertTrue(found[6]["result"]["isError"])
            self.assertEqual(found["five"]["error"]["code"], -32601)


@unittest.skipUnless(ALONE and find_spec("_hug_mcp"), "needs hug-mcp alone")
class Alone(unittest.TestCase):
    def test_what_needs_hug_dev(self):
        """It is never left out in silence."""
        app = hug.MCP("more")
        for use in (
            lambda: app.resource("x://y"),
            lambda: app.prompt,
            lambda: app.tool(timeout=3),
            lambda: app.run(transport="http"),
            lambda: hug.MCP("x", lifespan=print),
            lambda: hug.MCP.Image,
            lambda: hug.MCPClient("https://example.com"),
        ):
            with self.assertRaisesRegex(ImportError, r"hug\[mcp-sdk\]"):
                use()
        self.assertFalse(hasattr(app, "tols"))

    def test_malformed_messages(self):
        from _hug_mcp._server import Session

        session = Session(hug.MCP("raw"))

        def ask(**message):
            return session.answer({"jsonrpc": "2.0"} | message)

        self.assertEqual(ask(id=1, method="tools/list")["error"]["code"], -32602)
        begun = ask(id=1, method="initialize", params={"protocolVersion": "1999"})
        self.assertEqual(begun["result"]["protocolVersion"], "2025-11-25")
        for message, code in (
            ({"id": None, "method": "ping"}, -32600),
            ({"id": 1.5, "method": "ping"}, -32600),
            ({"id": 1, "method": 5}, -32600),
            ({"id": 1, "method": "ping", "params": []}, -32602),
            ({"id": 1, "method": "tools/call", "params": {}}, -32602),
            (
                {
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "x", "arguments": []},
                },
                -32602,
            ),
        ):
            self.assertEqual(ask(**message)["error"]["code"], code, message)
        for message in ([], 5, None, {"id": 1}):
            self.assertEqual(session.answer(message)["error"]["code"], -32600)
        self.assertIsNone(ask(id=1, result={}))
        self.assertIsNone(ask(method="notifications/cancelled"))

    def test_it_brings_nothing_else(self):
        source = (
            "import sys, hug\napp = hug.MCP('x')\napp.tool()(len)\n"
            "print([m for m in sys.modules if m.startswith('_hug') or m == 'asyncio'])\n"
        )
        done = subprocess.run(
            [sys.executable, "-I", "-c", source],
            capture_output=True,
            text=True,
            check=True,
        )
        parts = {name for name in eval(done.stdout) if "." in name}
        # The core asks each package for its folder, which loads no part of it.
        self.assertEqual({name.partition(".")[0] for name in parts}, {"_hug_mcp"})


if __name__ == "__main__":
    unittest.main()
