"""Record independent alternatives to shipping.py with the installed wheel."""

import asyncio
import difflib
import json
import subprocess
import tempfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).parent
BASE = (ROOT / "shipping.py").read_text()
LIMIT = """def shipping(weight: float):
    if weight > 15:
        return "Maximum 15 kg"
    return weight * 1.25
"""


def post(req):
    with urlopen(req, timeout=5) as response:
        return response.read().decode()


def serve(folder):
    return subprocess.Popen(
        ["hug", "serve", "app.py"], cwd=folder, stdout=subprocess.PIPE, text=True
    )


async def capture(folder, option="", fee=0):
    source = BASE
    if option == "limit":
        source = LIMIT
    elif option:
        source = f"""def shipping(weight: float, {option}: bool = False):
    return weight * 1.25 + ({fee} if {option} else 0)
"""
    (folder / "app.py").write_text(source)
    diff = list(
        difflib.unified_diff(BASE.splitlines(), source.splitlines(), lineterm="")
    )[3:]
    rows = {}
    params = StdioServerParameters(command="hug", args=["mcp", "app.py"], cwd=folder)
    async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
        await client.initialize()
        (tool,) = (await client.list_tools()).tools
        assert tool.name == "shipping"
        with serve(folder) as server:
            try:
                url = next(
                    s.strip()
                    for s in server.stdout
                    if s.startswith("http://127.0.0.1:")
                )
                spec = json.loads(await asyncio.to_thread(post, url + "openapi.json"))
                assert "post" in spec["paths"]["/shipping"]
                if option == "express":
                    assert (
                        tool.inputSchema["properties"]["express"]["type"] == "boolean"
                    )
                    assert "express" not in tool.inputSchema.get("required", [])
                    body = spec["paths"]["/shipping"]["post"]["requestBody"]
                    schema = body["content"]["application/json"]["schema"]
                    assert schema["required"] == ["weight"]
                    assert schema["properties"]["express"] == {
                        "type": "boolean",
                        "default": False,
                    }
                for weight in [*range(1, 21), "oops", 4]:
                    for enabled in (
                        [False, True] if fee and weight != "oops" else [False]
                    ):
                        args = {"weight": weight}
                        cmd = ["hug", "run", "app.py", "shipping", str(weight)]
                        if enabled:
                            args[option] = True
                            cmd.append("--" + option)
                        cli = await asyncio.to_thread(
                            subprocess.run,
                            cmd,
                            check=False,
                            cwd=folder,
                            capture_output=True,
                            text=True,
                        )
                        mcp = await client.call_tool(tool.name, args)
                        req = Request(
                            url + "shipping",
                            json.dumps(args).encode(),
                            {"Content-Type": "application/json"},
                        )
                        try:
                            http = await asyncio.to_thread(post, req)
                        except HTTPError as err:
                            assert (
                                weight == "oops"
                                and 400 <= err.code < 500
                                and cli.returncode
                                and mcp.isError
                            )
                            error = err.code
                            continue
                        assert (
                            not cli.returncode and not mcp.isError and weight != "oops"
                        )
                        wanted = (
                            "Maximum 15 kg"
                            if option == "limit" and weight > 15
                            else weight * 1.25 + fee * enabled
                        )
                        result = mcp.content[0].text
                        assert (
                            cli.stdout.strip() == str(wanted)
                            and json.loads(result)["result"] == wanted
                            and json.loads(http) == wanted
                        ), (cli, http, result, wanted)
                        rows[str(weight) + ("+" if enabled else "")] = [
                            cli.stdout.strip(),
                            http,
                            result,
                        ]
            finally:
                server.terminate()
    return {
        "source": source,
        "diff": diff,
        "schema": tool.inputSchema,
        "rows": rows,
        "invalidHttp": error,
    }


async def main():
    with tempfile.TemporaryDirectory() as directory:
        data = {
            key: await capture(Path(directory), key, fee)
            for key, fee in [
                ("", 0),
                ("express", 10),
                ("international", 18),
                ("limit", 0),
            ]
        }
    (ROOT / "assets/changes.js").write_text(
        "const captures = " + json.dumps(data, indent=2) + ";\n"
    )


if __name__ == "__main__":
    asyncio.run(main())
