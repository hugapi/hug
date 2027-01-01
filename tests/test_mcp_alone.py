"""The official client of MCP talks to the server of hug-mcp, without hug-dev's."""

import asyncio
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

SERVER = """
from dataclasses import dataclass
from _hug_mcp import MCP

app = MCP("shop", instructions="Be kind.", version="3")

@dataclass
class Item:
    sku: str
    count: int

@app.tool(annotations={"readOnlyHint": True})
def item(sku: str, count: int = 1) -> Item:
    '''Find an item.'''
    return Item(sku, count)

@app.tool()
def double(a: int) -> int:
    print("noise")
    return 2 * a

app.run()
"""


@unittest.skipUnless(find_spec("mcp") and find_spec("_hug_mcp"), "needs both")
class OfficialClient(unittest.TestCase):
    def test_a_conversation(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def talk(path):
            server = StdioServerParameters(command=sys.executable, args=["-I", path])
            async with (
                stdio_client(server) as streams,
                ClientSession(*streams) as client,
            ):
                about = await client.initialize()
                tools = (await client.list_tools()).tools
                await client.send_ping()
                # The client checks structured content against the output schema.
                return (
                    about,
                    tools,
                    [
                        await client.call_tool("item", {"sku": "a"}),
                        await client.call_tool("double", {"a": "21"}),
                        await client.call_tool("double", {"a": "x"}),
                        await client.call_tool("nope", {}),
                    ],
                )

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "shop.py")
            path.write_text(SERVER, "utf-8")
            about, tools, results = asyncio.run(talk(str(path)))
        self.assertEqual(
            (about.serverInfo.name, about.instructions), ("shop", "Be kind.")
        )
        self.assertEqual([tool.name for tool in tools], ["item", "double"])
        self.assertTrue(tools[0].annotations.readOnlyHint)
        self.assertEqual(results[0].structuredContent, {"sku": "a", "count": 1})
        self.assertEqual(results[1].structuredContent, {"result": 42})
        self.assertEqual([r.isError for r in results], [False, False, True, True])


if __name__ == "__main__":
    unittest.main()
