"""Optional mcp>=1.30,<2 SDK client comparison. The standalone server needs only hug-mcp."""

import argparse
import asyncio
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

FUNCTION = """
def double(value: int) -> int:
    if value < 0:
        raise ValueError("private")
    return value * 2
"""


async def compare(python):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "tools.py").write_text(FUNCTION)
        standalone = (
            FUNCTION
            + "\nfrom hug_mcp import serve\nserve(double, authorize=lambda: True)"
        )
        for executable, args in (
            (python, ["-I", "-c", standalone]),
            (sys.executable, ["-I", "-m", "hug._mcp", "tools.py:double"]),
        ):
            server = StdioServerParameters(command=executable, args=args, cwd=root)
            async with (
                asyncio.timeout(30),
                stdio_client(server) as streams,
                ClientSession(*streams) as client,
            ):
                result = await client.initialize()
                print(result.serverInfo.name, result.protocolVersion)
                tools = (await client.list_tools()).tools
                assert [tool.name for tool in tools] == ["double"]
                assert tools[0].inputSchema["properties"]["value"]["type"] == "integer"
                for args, valid in [
                    ({"value": 21}, True),
                    ({}, False),
                    ({"value": -1}, False),
                ]:
                    reply = await client.call_tool("double", args)
                    assert reply.isError is not valid, reply
                    assert "private" not in str(reply.content)
                    if valid:
                        assert "42" in str(reply.content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("python", help="Absolute interpreter with hug-mcp installed")
    asyncio.run(compare(parser.parse_args().python))
