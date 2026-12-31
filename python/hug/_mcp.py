"""MCP tools for selected ordinary Python functions and their local stdio transport."""

import argparse
import json
import os
import re
import sys
from contextlib import redirect_stdout
from importlib import import_module
from pathlib import Path
from types import ModuleType

from . import _native, _worker
from ._async import AsyncBridge
from ._composition import _InjectionError, _reject_injection
from ._effects import describe
from ._examples import examples, wire_value
from ._execution import source
from ._signatures import _hide_default, signature
from ._snapshot import _shape
from ._surfaces import resolve, review


def _selection(target, tools, explicit=False, forced=False):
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
            path, name = source(target, nested=True), target
        except ValueError:
            raise ValueError(
                "Select a unique public function or use FILE.py:NAME."
            ) from None
    if name is not None and tools:
        raise ValueError("Use --tool with a file or directory.")
    if not path.is_file() or path.is_symlink():
        raise ValueError("Select a Python source file or a directory with tools.py.")
    if target.endswith(".py") and name is None:
        from ._scripts import file_plan

        plan = file_plan(path, "mcp", explicit, forced=forced)
    else:
        if forced:
            raise ValueError("Use --script with one .py file.")
        plan = review(path.resolve(), "mcp", explicit)
    path = path.resolve()
    return path, plan.narrow([name] if name is not None else tools)


class _RegistrationError(ValueError):
    """Safe diagnostics only, never include application exception text."""


class ExtensionTools:
    """Bind the reviewed subset through the normal project MCP planner."""

    def __init__(self, distribution, names, explicit):
        from .extensions import Kind, hook_source, select

        self.tools = []
        for hook in select(Kind.MCP, distribution, tuple(names or ())):
            path = hook_source(hook)
            plan = review(path, "mcp", explicit)
            _, attr = hook.target.split(":")
            matches = [entry for entry in plan.entries if entry.source == attr]
            if len(matches) != 1 or matches[0].origin:
                raise ValueError(f"{hook.name}: select a single local MCP definition")
            self.tools.append((hook, plan.narrow([matches[0].name])))

    def show(self):
        for hook, plan in self.tools:
            print(f"  tool {hook.name} <- {hook.target}")
            plan.show()

    def bind(self, surface):
        project = ModuleType("hug_extension")
        lifespans = []
        selected = []
        for hook, plan in self.tools:
            module = import_module(hook.target.split(":")[0])
            if Path(module.__file__).resolve() != plan.path:
                raise ValueError("Extension module does not match its distribution")
            try:
                ((fn, _),) = resolve(module, plan)
            except ValueError:
                raise _RegistrationError(
                    f"Cannot reconcile MCP registration for {hook.name}. Review the dynamic declarations."
                ) from None
            selected.append((hook.name, fn))
            for handler in _worker.registered(module, http=False):
                if handler not in lifespans:
                    lifespans.append(handler)
        vars(project)["__hug_module_hooks__"] = lifespans
        return project, selected


def _plan(fn, bridge, *, root=None):
    try:
        return _describe(fn, bridge)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - withhold application exceptions
        # An annotation or default can run application code during planning.
        # Only relay diagnostics raised at known framework sites.
        tb = exc.__traceback__
        while tb.tb_next:
            tb = tb.tb_next
        from ._enums import Choices
        from ._signatures import (
            _MissingAnnotation,
            _runtime_signature,
            require_shared_args,
        )

        reason = "Check annotations, defaults and registration. Use a typed wrapper for unsupported inputs."
        if (
            type(exc) is ValueError
            and tb.tb_frame.f_code
            in (
                _describe.__code__,
                _worker._fields.__code__,
                require_shared_args.__code__,
                Choices.__init__.__code__,
            )
            or (
                type(exc) in (ValueError, _worker.ProjectionError)
                and re.fullmatch(
                    r"[a-zA-Z_]\w*(?:\.\w+|\[\])*: (?:secret values require a custom interface|"
                    r"unresolved stub input\. Correct the stub or use a typed wrapper\.|"
                    r"choose a supported Python type such as \w+: str|"
                    r"use a plain dataclass, list, dict or scalar|cannot resolve annotation)",
                    str(exc),
                )
                and tb.tb_frame.f_globals.get("__name__")
                in ("hug._records", "hug._worker", "hug._projection")
            )
        ) or (
            type(exc) is _MissingAnnotation
            and tb.tb_frame.f_code is _runtime_signature.__code__
        ):
            reason = str(exc)
        path = Path(fn.__code__.co_filename)
        location = (
            path.relative_to(root) if root and path.is_relative_to(root) else path.name
        )
        raise _RegistrationError(f"{location}:{fn.__name__}: {reason}") from None


def _describe(fn, bridge):
    name = fn.__name__
    # A group in another module may own the protected binding. Its
    # providers and output restrictions are absent from the tool plan.
    if getattr(fn, "__hug_provider_inputs__", False) or getattr(
        fn, "__hug_protected__", False
    ):
        raise ValueError(
            f"{name}: cannot preserve binding policy. Register separate wrappers around a plain core."
        )
    sig = signature(fn)
    with _worker.planning():
        plan = _worker._handler(fn, sig, "mcp", None, bridge)
        _, _, result = _shape(sig.return_annotation, None, choices=True)
    if any(_hide_default(field[0]) for field in plan[3]):
        raise ValueError(f"{name}: use a custom interface for sensitive fields.")
    operation = json.loads(_native.openapi_operation(plan, "post", "/", "{}", None))
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    _worker.describe_formats(plan[3], schema.get("properties", {}))
    samples = [
        {k: wire_value(v) for k, v in case.inputs.items()}
        for case in examples(fn)
        if case.kind != "raises"
    ]
    if samples:
        schema["examples"] = samples
    if managed := describe(fn):
        schema["x-hug-effects"] = managed
    return plan, schema, result


def _invoke(types, plan, arguments, script=False):
    def error(message):
        return types.CallToolResult(
            isError=True, content=[types.TextContent(type="text", text=message)]
        )

    if script and arguments:
        return error("Scripts accept no arguments.")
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
                content=[
                    types.TextContent(
                        type="text", text=reply["value"] if script else json.dumps(data)
                    )
                ],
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
        result = error(
            " ".join(
                f"{item['field']}: {item['message']}"
                if reply["status"] == "correction" and len(reply["errors"]) > 1
                else item["message"]
                for item in reply["errors"]
            )
            or "Invalid arguments."
        )
        if reply["status"] == "correction":
            result.structuredContent = {"errors": reply["errors"]}
        return result
    except (Exception, SystemExit):  # noqa: BLE001 - withhold application exception text
        return error("Tool failed. Check the outcome before trying again.")


def _server(entries, *, progress=True, script=False):
    """Share the SDK tool catalog and serialized, checked execution across transports."""
    import anyio
    from mcp import types
    from mcp.server import Server

    server = Server("hug", version=_native.version())
    lock = anyio.Lock()
    plans = {}
    tools = []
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
            from concurrent.futures import CancelledError
            from threading import Event

            from .extensions import execution

            context = server.request_context
            token = getattr(context.meta, "progressToken", None)
            args = (_invoke, types, plans.get(name), arguments, script)

            async def invoke(report):
                stopped = Event()

                async def observe_cancel():
                    try:
                        await anyio.sleep_forever()
                    finally:
                        # Normal task-group shutdown closes the observer,
                        # but does not cancel a successful tool's context.
                        if not group.cancel_scope.cancel_called:
                            stopped.set()

                # Never abandon an application thread or release the lock
                # while it may still write. The sibling sees cancellation
                # while run_sync shields the call and its cleanup.
                async with anyio.create_task_group() as group:
                    group.start_soon(observe_cancel)
                    try:
                        with execution(report, stopped.is_set):
                            result = await anyio.to_thread.run_sync(*args)
                    finally:
                        group.cancel_scope.cancel()
                # The SDK already replied to a cancelled request.
                await anyio.lowlevel.checkpoint_if_cancelled()
                return result

            if not progress or token is None:
                return await invoke(lambda progress: None)

            # Async handlers use a separate application loop. Route both
            # kinds through the MCP session's own event loop. Only send
            # increasing fractions, at most once per percent bucket.
            last = -1
            active = True

            async def notify(fraction):
                nonlocal last, active
                bucket = int(fraction * 100)
                if not active or bucket <= last:
                    return
                last = bucket
                try:
                    with anyio.fail_after(1):
                        await context.session.send_progress_notification(
                            token, fraction, 1.0
                        )
                except Exception:  # noqa: BLE001 - a lost observer cannot invalidate a write
                    active = False

            async with anyio.from_thread.BlockingPortal() as portal:

                def report(progress):
                    if active and int(progress.fraction * 100) > last:
                        # An inherited background context can outlive the
                        # request. A closed portal has no observer.
                        try:
                            portal.call(notify, progress.fraction)
                        except (RuntimeError, CancelledError):
                            return

                try:
                    return await invoke(report)
                finally:
                    active = False

    return server


def _serve(path, selected, *, library=None, project=None):
    try:
        import anyio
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
            elif selected and selected.script:
                module = selected.script.module()
            else:
                module = _worker._load(path) if library is None else None
        except _RegistrationError:
            raise
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - import exceptions may include application data
            if type(exc) is _InjectionError:
                tb = exc.__traceback__
                while tb.tb_next:
                    tb = tb.tb_next
                if tb.tb_frame.f_code is _reject_injection.__code__:
                    raise _RegistrationError(exc.correction) from None
            raise ValueError(
                f"Cannot import {path.name} ({type(exc).__name__}). Check the project interpreter and imports."
            ) from None
        if project is not None:
            entries = [
                (name, _plan(fn, bridge, root=path)) for name, fn in tools_selected
            ]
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
        server = _server(entries, script=bool(selected and selected.script))

        async def run():
            async with stdio_server(
                anyio.wrap_file(reader), anyio.wrap_file(writer)
            ) as streams:
                await server.run(*streams, server.create_initialization_options())

        with _worker.resources(
            _worker.registered(module, http=False) if module else (), bridge
        ):
            anyio.run(run)


def main():
    parser = argparse.ArgumentParser(
        prog="hug mcp", description=__doc__, allow_abbrev=False
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument(
        "--extension", help="select MCP tools from a trusted distribution"
    )
    target.add_argument(
        "target",
        nargs="?",
        help="NAME, FILE.py:NAME, FILE.py or directory with tools.py",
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
    parser.add_argument("--script", action="store_true")
    args = parser.parse_args()
    if args.script and args.extension:
        parser.error("Use --script with a file.")
    try:
        if args.extension is not None:
            project = ExtensionTools(args.extension, args.tool, args.explicit)
            if args.preview:
                project.show()
            else:
                _serve(Path(args.extension), None, project=project)
            return 0
        path, selected = _selection(args.target, args.tool, args.explicit, args.script)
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
