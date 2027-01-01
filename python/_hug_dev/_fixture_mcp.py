"""Exercise one selected tool through the SDK and a disposable stdio server."""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

from ._fixtures import AdapterFailure, _environment, _equal, _stage


async def _call(root, name, inputs, log):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server = StdioServerParameters(
        command=sys.executable,
        args=["-I", "-B", "-m", "hug._fixture_mcp", f"case.py:{name}"],
        cwd=root,
        env=_environment(root),
    )
    async with (
        asyncio.timeout(10),
        stdio_client(server, errlog=log) as streams,
        ClientSession(*streams) as client,
    ):
        await client.initialize()
        tools = await client.list_tools()
        if [tool.name for tool in tools.tools] != [name]:
            return None
        return await client.call_tool(name, inputs)


def run(source, name, case, stub, extensions):
    with (
        tempfile.TemporaryDirectory(prefix="hug fixture ") as root,
        open(os.devnull, "w") as log,
    ):
        _stage(root, source, stub, extensions)
        try:
            reply = asyncio.run(_call(root, name, case["mcp"], log))
        except TimeoutError:
            raise AdapterFailure("MCP timed out after 10 seconds") from None
        except Exception:  # noqa: BLE001 - SDK errors can include complete payloads
            raise AdapterFailure(
                "check MCP tool selection, startup and schema"
            ) from None
    if reply is None:
        raise AdapterFailure("MCP did not list the selected tool")
    if "error" in case:
        from ._fixtures import matches_errors

        return reply.isError and matches_errors(
            case, (reply.structuredContent or {}).get("errors", [])
        )
    if reply.isError:
        raise AdapterFailure("MCP tool returned an error")
    if not _equal(reply.structuredContent, {"result": case["expect"]}):
        raise AdapterFailure("MCP result differed from the example")
    return True


if __name__ == "__main__":
    # The SDK adds default inherited variables even with an explicit env.
    # Restore the same allowlist as other fixtures before loading the app.
    clean = _environment(str(Path.cwd()))
    os.environ.clear()
    os.environ.update(clean)
    from ._mcp import main

    sys.exit(main())
