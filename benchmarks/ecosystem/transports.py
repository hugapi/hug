"""Isolated worker for a single reviewed call. Never launch a renderer."""

import asyncio
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path

HUG = str(Path(sys.executable).with_name("hug"))
GRANTS = ["--expose-library", "--trust-library"]


def arguments(fields, values, schema=None):
    """Bind frozen positions once, then follow each transport's advertised types."""
    result = {}
    index = 0
    for field in fields:
        if index == len(values):
            break
        kind = field["kind"]
        if kind == "VAR_POSITIONAL":
            value = values[index:]
            index = len(values)
        elif kind in ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD"):
            value = values[index]
            index += 1
        else:
            continue
        key = field["name"]
        types = "string" if schema is None else schema["properties"][key].get("type")
        if (
            types == "string"
            or (isinstance(types, list) and set(types) == {"string", "null"})
        ) and not isinstance(value, str):
            value = json.dumps(value)
        result[key] = value
    if index != len(values):
        raise ValueError("Too many positional arguments for default form.")
    return result


def explorer(send, name, values):
    opened = send({"action": "open"})["explorer"]
    module, symbol = opened["module"], opened["symbol"]
    if not opened["external"] or f"{module}.{symbol}" != name:
        raise ValueError("Unexpected explorer selection.")
    data = send({"action": "describe", "module": module})
    form = next((f for f in data.get("symbols", []) if f["name"] == symbol), None)
    if not form or form["reason"]:
        raise ValueError(
            (form or data).get("reason") or data.get("error") or "Missing form."
        )
    inputs = arguments(form["parameters"], values)
    reply = send(
        {
            "action": "run",
            "module": module,
            "symbol": symbol,
            "values": inputs,
            "trust": True,
        }
    )
    if "error" in reply:
        raise ValueError(reply["error"])
    if type(reply.get("truncated")) is not bool or not isinstance(
        reply.get("display"), str
    ):
        raise ValueError("Missing explorer display or truncation flag.")
    return {
        "output": reply["result"],
        "truncated": reply["truncated"],
        "inputs": inputs,
    }


def native(name, values):
    from hug._explorer import Explorer
    from hug._flutter_explorer import _Session

    session = _Session(Explorer(name))
    return explorer(session.respond, name, values)


@contextmanager
def listener(*args):
    with (
        tempfile.TemporaryFile() as errors,
        subprocess.Popen(
            args, stdout=subprocess.PIPE, stderr=errors, stdin=subprocess.DEVNULL
        ) as child,
    ):
        try:
            for line in child.stdout:
                url = re.fullmatch(
                    rb"http://(127\.0\.0\.1:\d+)/(?:#([a-f0-9]+))?", line.strip()
                )
                if url:
                    yield url[1].decode(), (url[2] or b"").decode()
                    return
            errors.seek(0)
            raise ValueError(
                errors.read().decode(errors="replace").strip() or "No listener."
            )
        finally:
            child.terminate()


def request(host, path, body=None, **headers):
    conn = HTTPConnection(host, timeout=20)
    try:
        if body is None:
            conn.request("GET", path)
        else:
            conn.request(
                "POST",
                path,
                json.dumps(body),
                {"Content-Type": "application/json", **headers},
            )
        reply = conn.getresponse()
        data = reply.read()
        if reply.status != 200:
            raise ValueError(f"HTTP {reply.status} {data[:250]!r}")
        return json.loads(data)
    finally:
        conn.close()


def web(name, values):
    launch = "import sys; from hug._flutter_explorer import launch; sys.exit(launch(True, sys.argv[1], ['--no-open']))"
    with listener(sys.executable, "-IB", "-c", launch, name) as (host, token):
        if not token:
            raise ValueError("No web session token.")
        headers = {"Origin": "http://" + host, "X-Hug-Session": token}
        return explorer(
            lambda msg: request(host, "/session", msg, **headers), name, values
        )


def service_inputs(name, values, schema):
    from hug._library_cli import describe

    return arguments(describe(name)[1]["parameters"], values, schema)


def http(name, values):
    with listener(HUG, "serve", name, *GRANTS) as (host, _):
        paths = request(host, "/openapi.json")["paths"]
        path = "/" + name.split(".")[-1].replace("_", "-")
        if list(paths) != [path]:
            raise ValueError("Unexpected HTTP selection.")
        content = paths[path]["post"]["requestBody"]["content"]
        inputs = service_inputs(name, values, content["application/json"]["schema"])
        return {"output": request(host, path, inputs), "inputs": inputs}


async def mcp(name, values):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=HUG, args=["mcp", name, *GRANTS], env=dict(os.environ)
    )
    with tempfile.TemporaryFile(mode="w+") as errors:
        try:
            async with (
                stdio_client(params, errlog=errors) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                tools = (await client.list_tools()).tools
                if [tool.name for tool in tools] != [name.split(".")[-1]]:
                    raise ValueError("Unexpected MCP selection.")
                tool = tools[0]
                inputs = service_inputs(name, values, tool.inputSchema)
                reply = await client.call_tool(tool.name, inputs)
                if reply.isError:
                    raise ValueError(str(reply.content))
                return {"output": reply.structuredContent["result"], "inputs": inputs}
        except ExceptionGroup as exc:
            errors.seek(0)
            while isinstance(exc, ExceptionGroup):
                exc = exc.exceptions[0]
            raise ValueError(errors.read().strip() or str(exc)) from exc


if __name__ == "__main__":
    # Never accept arbitrary trusted calls via the worker entry point.
    manifest = runpy.run_path(str(Path(__file__).with_name("audit.py")))["targets"]()
    (name,) = sys.argv[1:]
    values = next((group[name] for group in manifest.values() if name in group), None)
    if values is None:
        groups = runpy.run_path(str(Path(__file__).with_name("holdout.py")))["cases"](
            name
        )
        values = next(
            (group[name][0] for group in groups.values() if name in group), None
        )
    if values is None:
        sys.exit("Target outside the reviewed manifest.")
    for key, probe in [
        ("native_session", native),
        ("web_session", web),
        ("http", http),
        ("mcp_call", lambda n, v: asyncio.run(mcp(n, v))),
    ]:
        try:
            result = probe(name, values)
        except Exception as exc:  # noqa: BLE001 - retain independent transport failures
            result = {"error": f"{type(exc).__name__}: {exc}"[:500]}
        print(json.dumps([key, result]), flush=True)
