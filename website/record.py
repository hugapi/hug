"""Rebuild public demo fixtures from a trusted installed Hug wheel."""

import asyncio
import json
import shutil
import subprocess
import tempfile
from importlib.metadata import version
from pathlib import Path
from urllib.request import Request, urlopen

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent


def record(folder):
    assert version("hug") == "3.0.0a3"
    shutil.copy(ROOT / "shipping.py", folder / "app.py")
    for action in ("run", "serve", "ui", "web", "tui", "mcp"):
        preview = subprocess.check_output(
            ["hug", action, "app.py", "--preview"], cwd=folder
        )
        assert b"shipping" in preview
    rows = {}
    with subprocess.Popen(
        ["hug", "serve", "app.py"], cwd=folder, stdout=subprocess.PIPE, text=True
    ) as server:
        try:
            url = next(
                line.strip()
                for line in server.stdout
                if line.startswith("http://127.0.0.1:")
            )
            for weight in range(1, 21):
                args = {"weight": weight}
                cli = subprocess.check_output(
                    ["hug", "run", "app.py", "shipping", str(weight)],
                    cwd=folder,
                    text=True,
                ).strip()
                request = Request(
                    url + "shipping",
                    json.dumps(args).encode(),
                    {"Content-Type": "application/json"},
                )
                with urlopen(request, timeout=5) as response:
                    assert response.status == 200
                    http = response.read().decode()
                rows[weight] = [cli, http]
        finally:
            server.terminate()
    schema = asyncio.run(check_mcp(folder, rows))
    data = {"schema": schema, "rows": rows}
    (ROOT / "assets" / "samples.js").write_text(
        "const samples = " + json.dumps(data, indent=2) + ";\n"
    )


async def check_mcp(folder, rows):
    params = StdioServerParameters(command="hug", args=["mcp", "app.py"], cwd=folder)
    async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
        await client.initialize()
        (tool,) = (await client.list_tools()).tools
        assert tool.name == "shipping"
        for weight, (cli, http) in rows.items():
            args = {"weight": weight}
            result = await client.call_tool(tool.name, args)
            assert not result.isError
            mcp = result.content[0].text
            assert (
                float(cli) == float(http) == json.loads(mcp)["result"] == weight * 1.25
            )
            rows[weight] = [cli, http, mcp]
        return tool.inputSchema


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        record(Path(directory))
