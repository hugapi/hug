"""Local MCP transport for explicitly selected ordinary Python functions."""

import argparse
import ast
import inspect
import json
import os
import sys
from pathlib import Path

from . import _native, _worker
from ._async import AsyncBridge
from ._examples import examples
from ._execution import source
from ._providers import is_provider
from ._registry import declarations as bindings
from ._signatures import _hide_default, signature
from ._snapshot import _shape


def _selection(target, tools):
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
    tree = ast.parse(path.read_bytes(), filename=str(path))
    exports = None
    functions = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.setdefault(node.name, []).append(node)
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
                if (
                    exports is not None
                    or not isinstance(node.value, (ast.List, ast.Tuple))
                    or not all(
                        isinstance(item, ast.Constant) and type(item.value) is str
                        for item in node.value.elts
                    )
                ):
                    raise ValueError("Use one literal list or tuple for __all__.")
                exports = [item.value for item in node.value.elts]

    names = [name] if name is not None else tools or exports
    if not names:
        raise ValueError("Select functions with --tool NAME or declare __all__.")
    if len(set(names)) != len(names):
        raise ValueError("Select each tool once.")
    selected = []
    for name in names:
        if (
            not name.isascii()
            or len(name) > 128
            or name.startswith("_")
            or len(functions.get(name, [])) != 1
            or (exports is not None and name not in exports)
        ):
            raise ValueError(f"Select one public local definition for {name!r}.")
        selected.append(functions[name][0])
    return path, selected


def _plan(module, node, bridge):
    name = node.name
    fn = vars(module).get(name)
    if (
        not inspect.isfunction(fn)
        or fn.__qualname__ != name
        or fn.__module__ != module.__name__
        or Path(fn.__code__.co_filename).resolve() != Path(module.__file__).resolve()
        or fn.__code__.co_firstlineno != (node.decorator_list or [node])[0].lineno
        or hasattr(fn, "__wrapped__")
        or hasattr(fn, "__signature__")
        or is_provider(bindings(module), fn)
        or _worker.registered(module)
    ):
        raise ValueError(
            f"{name}: choose a plain local function without providers or lifespan."
        )
    _worker._select(module, "serve", name)
    sig = signature(fn)
    with _worker.planning():
        plan = _worker._handler(fn, sig, "serve", None, bridge)
        _, _, result = _shape(sig.return_annotation, None)
    if any(_hide_default(field[0]) for field in plan[3]):
        raise ValueError(f"{name}: use a custom interface for sensitive fields.")
    operation = json.loads(_native.openapi_operation(plan, "post", "/", "{}", None))
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    samples = [dict(case.inputs) for case in examples(fn) if case.kind != "raises"]
    if samples:
        schema["examples"] = samples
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


def _serve(path, selected, *, library=None):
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
            module = _worker._load(path) if library is None else None
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - import exceptions may include application data
            raise ValueError(
                f"Cannot import {path.name} ({type(exc).__name__}). Check the project interpreter and imports."
            ) from None
        server = Server("hug", version=_native.version())
        plans = {}
        tools = []
        if library is not None:
            from ._library_service import plan as library_plan

            plan = library_plan(library, bridge)
            operation = json.loads(
                _native.openapi_operation(plan, "post", "/", "{}", None)
            )
            schema = operation["requestBody"]["content"]["application/json"]["schema"]
            entries = [(library[0].__name__, (plan, schema, {}))]
        else:
            entries = [(node.name, _plan(module, node, bridge)) for node in selected]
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
    args = parser.parse_args()
    try:
        path, selected = _selection(args.target, args.tool)
        if args.preview:
            for node in selected:
                print(f"{path.name}:{node.name} (line {node.lineno})")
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
