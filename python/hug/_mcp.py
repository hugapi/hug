"""Local MCP transport for selected ordinary Python functions."""

import argparse
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path

from . import _native, _worker
from ._async import AsyncBridge
from ._effects import describe
from ._examples import examples
from ._execution import source
from ._signatures import _hide_default, signature
from ._snapshot import _shape
from ._surfaces import resolve, review


def _selection(target, tools, explicit=False):
    """Review source before importing. Never expand a directory to all its files."""
    path, separator, name = target.rpartition(":")
    if separator and path.endswith(".py"):
        path = Path(path)
    elif Path(target).is_dir():
        path, name = Path(target) / "tools.py", None
    elif target.endswith(".py"):
        path, name = Path(target), None
    else:
        try:
            path, name = source(target), target
        except ValueError:
            raise ValueError(
                "Select a unique public function or use FILE.py:NAME."
            ) from None
    if name is not None and tools:
        raise ValueError("Use --tool with a file or directory.")
    if not path.is_file() or path.is_symlink():
        raise ValueError("Select a Python source file or a directory with tools.py.")
    path = path.resolve()
    plan = review(path, "mcp", explicit)
    return path, plan.narrow([name] if name is not None else tools)


def _plan(fn, bridge):
    name = fn.__name__
    sig = signature(fn)
    with _worker.planning():
        plan = _worker._handler(fn, sig, "serve", None, bridge)
        _, _, result = _shape(sig.return_annotation, None)
    if any(_hide_default(field[0]) for field in plan[3]):
        raise ValueError(f"{name}: use a custom interface for sensitive fields.")
    operation = json.loads(_native.openapi_operation(plan, "post", "/", "{}", None))
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    from .types import schema_for

    for key, field in schema.get("properties", {}).items():
        if key in sig.parameters:
            field.update(schema_for(sig.parameters[key].annotation))
    samples = [dict(case.inputs) for case in examples(fn) if case.kind != "raises"]
    if samples:
        schema["examples"] = samples
    if managed := describe(fn):
        schema["x-hug-effects"] = managed
    return plan, schema, result


def _invoke(types, plan, arguments):
    def error(message):
        return types.CallToolResult(
            isError=True, content=[types.TextContent(type="text", text=message)]
        )

    if plan is None:
        return error("Unknown tool. List tools to see the selected names.")
    try:
        reply = json.loads(
            _native.invoke_json(plan, json.dumps(arguments, allow_nan=False))
        )
        if reply["status"] == "ok":
            data = {"result": reply["value"]}
            return types.CallToolResult(
                structuredContent=data,
                content=[types.TextContent(type="text", text=json.dumps(data))],
            )
        if reply["status"] == "incomplete":
            detail = reply["detail"]
            return types.CallToolResult(
                isError=True,
                structuredContent=detail,
                content=[types.TextContent(type="text", text=detail["error"])],
            )
        if reply["status"] == "busy":
            return error("The tool is busy and declined this call.")
        return error(
            " ".join(item["message"] for item in reply["errors"])
            or "Invalid arguments."
        )
    except (Exception, SystemExit):  # noqa: BLE001 - withhold application exception text
        return error("Tool failed. Check the outcome before trying again.")


def _serve(path, selected, *, library=None, project=None):
    try:
        import anyio
        from mcp import types
        from mcp.server import Server
        from mcp.server.stdio import stdio_server
    except ImportError:
        raise ValueError(
            "Install Hug with the mcp extra (hug[mcp]) in the project interpreter."
        ) from None

    # Keep even direct descriptor writes and subprocesses away from the wire.
    with (
        os.fdopen(os.dup(0), encoding="utf-8") as reader,
        os.fdopen(os.dup(1), "w", encoding="utf-8") as writer,
        open(os.devnull) as empty,
        AsyncBridge() as bridge,
    ):
        os.dup2(empty.fileno(), 0)
        os.dup2(2, 1)
        try:
            if project is not None:
                module, tools_selected = project.bind("mcp")
            else:
                module = _worker._load(path) if library is None else None
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - import exceptions may include application data
            raise ValueError(
                f"Cannot import {path.name} ({type(exc).__name__}). Check the project interpreter and imports."
            ) from None
        server = Server("hug", version=_native.version())
        plans = {}
        tools = []
        if project is not None:
            entries = [(name, _plan(fn, bridge)) for name, fn in tools_selected]
        elif library is not None:
            from ._library_service import plan as library_plan

            plan = library_plan(library, bridge)
            operation = json.loads(
                _native.openapi_operation(plan, "post", "/", "{}", None)
            )
            schema = operation["requestBody"]["content"]["application/json"]["schema"]
            entries = [(library[0].__name__, (plan, schema, {}))]
        else:
            entries = [
                (entry.name if entry else fn.__name__, _plan(fn, bridge))
                for fn, entry in resolve(module, selected)
            ]
        for name, (plan, schema, result) in entries:
            plans[name] = plan
            tools.append(
                types.Tool(
                    name=name,
                    description=plan[2] or name.replace("_", " ").capitalize(),
                    inputSchema=schema,
                    outputSchema={
                        "type": "object",
                        "properties": {"result": result},
                        "required": ["result"],
                        "additionalProperties": False,
                    },
                )
            )

        @server.list_tools()
        async def list_tools():
            return tools

        @server.call_tool(validate_input=False)
        async def call_tool(name, arguments):
            # Keep synchronous application code off the protocol event loop.
            async with lock:
                return await anyio.to_thread.run_sync(
                    _invoke, types, plans.get(name), arguments
                )

        async def run():
            async with stdio_server(
                anyio.wrap_file(reader), anyio.wrap_file(writer)
            ) as streams:
                await server.run(*streams, server.create_initialization_options())

        lock = anyio.Lock()
        with _worker.resources(
            _worker.registered(module, http=False) if module else (), bridge
        ):
            anyio.run(run)


def main():
    parser = argparse.ArgumentParser(prog="hug mcp", description=__doc__)
    parser.add_argument(
        "target", help="NAME, FILE.py:NAME, FILE.py or directory with tools.py"
    )
    parser.add_argument(
        "--tool", action="append", help="select a function (repeatable)"
    )
    parser.add_argument(
        "--preview", action="store_true", help="show proposed tools without importing"
    )
    parser.add_argument(
        "--explicit", action="store_true", help="require @hug.mcp registrations"
    )
    args = parser.parse_args()
    try:
        path, selected = _selection(args.target, args.tool, args.explicit)
        if args.preview and not selected.entries:
            with redirect_stdout(sys.stderr):
                selected.show()
            return 2
        selected.require_entries()
        if args.preview:
            selected.show()
            return 0
        _serve(path, selected)
    except (OSError, SyntaxError, ValueError) as exc:
        print(f"hug mcp: {exc}", file=sys.stderr)
        return 2
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - trusted import or SDK failure
        print(
            f"hug mcp: could not serve selected tools ({type(exc).__name__}).",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
