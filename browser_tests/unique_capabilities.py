"""Run from a copy of Ledger with the plugin, httpx and hug[mcp] installed."""

import asyncio
import runpy
import subprocess
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from starlette.testclient import TestClient

from hug.asgi import Application


def local_hosts():
    path = Path("capabilities.py")
    routes = runpy.run_path(str(path))["routes"]
    with TestClient(
        Application(routes, host="localhost"), base_url="http://localhost"
    ) as client:
        response = client.post("/api/badge", json={"currency": "USD"})
        assert response.status_code == 200 and "Journal • USD" in response.text, (
            response.status_code,
            response.text,
        )
        assert client.post("/api/badge", json={}).status_code in (400, 422)
    cli = subprocess.check_output(
        ["hug", "run", str(path), "print_badge", "USD"], text=True
    )
    assert "Journal • USD" in cli, cli


async def main():
    path = Path("capabilities.py")
    command = StdioServerParameters(
        command="hug",
        args=["mcp", str(path), "--explicit"],
        cwd=Path.cwd(),
        env={"HUG_PYTHON": sys.executable},
    )
    async with (
        asyncio.timeout(30),
        stdio_client(command) as streams,
        ClientSession(*streams) as client,
    ):
        await client.initialize()
        assert [t.name for t in (await client.list_tools()).tools] == ["journal_badge"]
        answer = await client.call_tool("journal_badge", {"currency": "USD"})
        assert not answer.isError and answer.structuredContent == {
            "result": "Journal • USD"
        }, answer
        assert (await client.call_tool("journal_badge", {"currency": 123})).isError
    print("Installed CLI, ASGI and MCP capabilities passed")


if __name__ == "__main__":
    local_hosts()
    asyncio.run(main())
