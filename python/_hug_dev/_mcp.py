"""MCP tools for selected ordinary Python functions and their local stdio transport."""

import argparse
import json
import os
import re
import sys
from contextlib import contextmanager, redirect_stdout
from importlib import import_module
from pathlib import Path
from types import ModuleType

from hug._examples import wire
from hug._formats import declared_converter, formats, text_overrides

from . import _native, _worker
from ._async import AsyncBridge
from ._composition import _InjectionError, _reject_injection
from ._effects import describe
from ._example_runs import examples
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
    from ._mcp_catalog import review_app

    names = [name] if name is not None else tools
    app = review_app(path.resolve(), names)
    if app:
        if forced:
            raise ValueError("Use the MCP application without --script.")
        return path.resolve(), app
    if target.endswith(".py") and name is None:
        from ._scripts import file_plan

        plan = file_plan(path, "mcp", explicit, forced=forced)
    else:
        if forced:
            raise ValueError("Use --script with one .py file.")
        plan = review(path.resolve(), "mcp", explicit)
    path = path.resolve()
    return path, plan.narrow(names)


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


def _plan(
    fn,
    bridge,
    *,
    root=None,
    inputs=None,
    resource=False,
    prompt=False,
    dispatch=None,
):
    try:
        return _describe(
            fn,
            bridge,
            inputs=inputs,
            resource=resource,
            prompt=prompt,
            dispatch=dispatch,
        )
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
        # An object that can be called has its code on the class.
        code = getattr(fn, "__code__", None) or getattr(
            type(fn).__call__, "__code__", None
        )
        path = Path(code.co_filename if code else type(fn).__module__)
        location = (
            path.relative_to(root) if root and path.is_relative_to(root) else path.name
        )
        shown = getattr(fn, "__name__", type(fn).__name__)
        raise _RegistrationError(f"{location}:{shown}: {reason}") from None


def _json_schema(schema, refs=None):
    """Project generated OpenAPI annotations into MCP JSON Schema."""
    if not isinstance(schema, dict):
        return schema
    result = schema.copy()
    if refs and result.get("$ref") in refs:
        result["$ref"] = refs[result["$ref"]]
    if result.get("format") in ("int64", "double"):
        del result["format"]
    if result.get("required") == []:
        del result["required"]
    for key in ("items", "additionalProperties"):
        if key in result:
            result[key] = _json_schema(result[key], refs)
    for key in ("anyOf", "oneOf", "prefixItems"):
        if key in result:
            result[key] = [_json_schema(item, refs) for item in result[key]]
    if "properties" in result:
        result["properties"] = {
            k: _json_schema(v, refs) for k, v in result["properties"].items()
        }
    return result


def _mapping_result(fn, record):
    """Project a declared TypedDict without publishing arbitrary dictionary keys."""
    import inspect
    from functools import wraps
    from types import SimpleNamespace
    from typing import NotRequired, Required, get_args, get_origin, get_type_hints

    from ._projection import ProjectionError, compile_result

    fields = {
        name: hint
        for name, hint in record.__annotations__.items()
        if not name.startswith("_")
    }
    hints = get_type_hints(
        SimpleNamespace(__annotations__=fields),
        vars(sys.modules[record.__module__]),
        include_extras=True,
    )
    required = []
    checks = {}
    properties = {}
    for name, hint in hints.items():
        origin = get_origin(hint)
        if origin is Required or (
            origin is not NotRequired and name in record.__required_keys__
        ):
            required.append(name)
        if origin in (Required, NotRequired):
            hint = get_args(hint)[0]
        checks[name] = compile_result(hint, declared_local_datetime=True)
        _, _, properties[name] = _shape(
            hint, None, choices=True, for_openapi=True, mcp=True
        )

    def project(value):
        if type(value) is not dict or any(type(key) is not str for key in value):
            raise ProjectionError("Expected a dictionary with string keys")
        if any(name not in value for name in required):
            raise ProjectionError("Missing a required result field")
        return {
            name: check(value[name]) for name, check in checks.items() if name in value
        }

    if inspect.iscoroutinefunction(fn):

        @wraps(fn)
        async def render(*args, **kwargs):
            return project(await fn(*args, **kwargs))
    else:

        @wraps(fn)
        def render(*args, **kwargs):
            return project(fn(*args, **kwargs))

    return render, {"type": "object", "properties": properties, "required": required}


def _describe(fn, bridge, *, inputs=None, resource=False, prompt=False, dispatch=None):
    name = fn.__name__
    from ._registry import protected

    # A group in another module may own the protected binding. Its
    # providers and output restrictions are absent from the tool plan.
    if protected(fn):
        raise ValueError(
            f"{name}: cannot preserve binding policy. Register separate wrappers around a plain core."
        )
    sig = signature(fn)
    if dispatch is not None:
        from ._mcp_app import _dispatch

        fn, sig = _dispatch(fn, sig, dispatch)
    if inputs is not None and not resource and not prompt:
        for param in sig.parameters.values():
            if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
                variadic = "*args" if param.kind == param.VAR_POSITIONAL else "**kwargs"
                raise ValueError(
                    f"Functions with {variadic} are not supported as tools. Use functools.wraps on a forwarding decorator or declare named parameters."
                )
    if inputs is not None:
        from ._mcp_inputs import parameters

        sig, docs, options = parameters(sig, resource=resource)
        inputs.update(options)
    if resource:
        from ._mcp_resources import ResourceContent, ResourceResult, _project_resource

        if sig.return_annotation in (
            bytes,
            ResourceResult,
            ResourceContent,
            list[ResourceContent],
        ):
            fn = _project_resource(fn, sig.return_annotation)
            sig = sig.replace(return_annotation=dict)
    if prompt:
        from .mcp_protocol import _project_prompt

        fn = _project_prompt(fn)
        sig = sig.replace(return_annotation=dict)
    if inputs is not None and not resource and not prompt:
        from mcp.types import ResourceLink

        if sig.return_annotation is ResourceLink:
            from ._mcp_app import MCP
            from ._mcp_resources import _project_link

            fn = _project_link(fn)
            sig = sig.replace(return_annotation=MCP.Result)
    output = sig.return_annotation
    mapping = None
    from ._output_plan import schema as public_schema

    converted = (
        public_schema(fn, output, None, "mcp") if not resource and not prompt else None
    )
    if converted is None and inputs is not None and not resource and not prompt:
        from collections.abc import Sequence
        from typing import get_args, get_origin

        from typing_extensions import is_typeddict

        if is_typeddict(output):
            fn, mapping = _mapping_result(fn, output)
            output = dict
            sig = sig.replace(return_annotation=output)
        if (get_origin(output) or output) is Sequence:
            # A JSON array has one schema. Accept concrete lists and tuples
            # without traversing arbitrary iterable or string return values.
            args = get_args(output)
            if len(args) > 1:
                raise ValueError("Use Sequence[T] with one item type")
            output = list[args[0]] if args else list
            alternative = tuple[args[0], ...] if args else tuple
            sig = sig.replace(return_annotation=output | alternative)
    with _worker.planning():
        plan = _worker._handler(fn, sig, "mcp", None, bridge)
        if converted is not None:
            result = converted
        else:
            _, _, result = _shape(
                output, None, choices=True, for_openapi=True, mcp=inputs is not None
            )
            if output is dict:
                result = mapping or {"type": "object"}
            elif inputs is not None:
                from typing import get_args, get_origin

                if get_origin(output) is list and get_args(output) == (dict,):
                    result = {"type": "array", "items": {"type": "object"}}
    if any(_hide_default(field[0]) for field in plan[3]):
        raise ValueError(f"{name}: use a custom interface for sensitive fields.")
    operation = json.loads(_native.openapi_operation(plan, "post", "/", "{}", None))
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    _worker.describe_formats(plan[3], schema.get("properties", {}))
    if result and (text := getattr(plan[3], "result_help", None)):
        result = {**result, "description": text}
    if inputs is not None:
        for key, default in inputs["defaults"].items():
            if key in schema.get("required", ()):
                schema["required"].remove(key)
                if key in inputs["omitted"]:
                    schema["properties"][key]["type"] = inputs["omitted"][key]
                else:
                    schema["properties"][key]["default"] = default
        for key, metadata in docs.items():
            if key in schema.get("properties", {}):
                schema["properties"][key].update(metadata)
    samples = [
        {k: wire(v) for k, v in case.inputs.items()}
        for case in examples(fn)
        if case.kind != "raises"
    ]
    if samples:
        schema["examples"] = samples
    if managed := describe(fn):
        schema["x-hug-effects"] = managed
    if inputs is not None:
        return plan, _json_schema(schema), _json_schema(result)
    return plan, schema, result


def _invoke(
    types,
    plan,
    arguments,
    script=False,
    convert=None,
    input_schema=None,
    *,
    rendering=False,
):
    def error(message, *, invalid=False):
        return types.CallToolResult(
            isError=True,
            _meta={"hug/error": "invalid_arguments"} if invalid else None,
            content=[types.TextContent(type="text", text=message)],
        )

    if script and arguments:
        return error("Scripts accept no arguments.")
    if plan is None:
        return error("Unknown tool. List tools to see the selected names.")
    if convert:
        from ._mcp_inputs import _PrimitiveError

        try:
            arguments = convert(arguments)
        except _PrimitiveError as exc:
            return error(str(exc), invalid=True)
        except (TypeError, ValueError):
            return error(
                "Invalid tool arguments. Check required fields and types.", invalid=True
            )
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
        if input_schema and reply["status"] == "invalid":
            from ._mcp_inputs import invalid_message

            for issue in reply["errors"]:
                issue["message"] = invalid_message(issue, input_schema, arguments)
        detail = (
            " ".join(
                f"{item['field']}: {item['message']}"
                if reply["status"] == "correction" and len(reply["errors"]) > 1
                else item["message"]
                for item in reply["errors"]
            )
            or "Invalid arguments."
        )
        if convert and reply["status"] != "correction":
            detail = f"Input validation failed. {detail}"
        result = error(detail, invalid=reply["status"] == "invalid")
        if reply["status"] == "correction":
            result.structuredContent = {"errors": reply["errors"]}
        return result
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - withhold application exception text
        from hug._errors import _safe_message
        from hug._record import _NonFinite

        from ._mcp_app import MCP

        if type(exc) is _NonFinite:
            return error(
                "The tool returned a non-finite float. Check the outcome before trying again."
            )
        if type(exc) is MCP.Error and len(exc.args) == 1 and _safe_message(exc.args[0]):
            return MCP.Error(exc.args[0]) if rendering else error(exc.args[0])
        return error("Tool failed. Check the outcome before trying again.")


def _tool_title(name, metadata):
    if "title" in metadata:
        return metadata
    hints = metadata.get("annotations")
    title = (
        hints.get("title") if isinstance(hints, dict) else getattr(hints, "title", None)
    )
    return {
        **metadata,
        "title": title or name.replace("_", " ").replace("-", " ").title(),
    }


def _server(
    entries,
    *,
    progress=True,
    stateful=True,
    script=False,
    app=None,
    bridge=None,
    catalog=None,
):
    """Share the SDK tool catalog and serialized, checked execution across transports."""
    import anyio
    from mcp import types
    from mcp.server import Server

    server = Server(
        app.name if app else "hug",
        version=app.version if app and app.version is not None else _native.version(),
        icons=app.icons if app else None,
        website_url=app.website_url if app else None,
        instructions=app.instructions if app else None,
    )
    if app and (app._lifespan or app._children):
        server.lifespan = app._lifecycle(bridge)
    lock = anyio.Lock()
    plans = {}
    objects = set()
    images = set()
    custom = set()
    schemaless = {}
    tools = []
    for name, entry in entries:
        plan, schema, result, *extra = entry
        plans[name] = plan, extra[0] if extra else None, schema if extra else None
        annotation = signature(app._tools[name]).return_annotation if app else None
        if app and (annotation is app.Result or annotation is types.ResourceLink):
            custom.add(name)
            if app._tools[name] not in app._owners.get(("tool", name), app)._operations:
                result = None
        elif app and annotation is app.Image:
            images.add(name)
        elif app and result.get("type") == "object":
            objects.add(name)
        metadata = {"description": plan[2] or name.replace("_", " ").capitalize()}
        if app:
            tool_description = plan[2] or None
            if tool_description and "\n" in tool_description:
                from docstring_parser import parse

                parsed = parse(tool_description)
                if parsed.params:
                    tool_description = (
                        "\n\n".join(
                            filter(
                                None,
                                (parsed.short_description, parsed.long_description),
                            )
                        )
                        or None
                    )
                    properties = schema.get("properties", {})
                    for param in parsed.params:
                        if param.arg_name in properties and param.description:
                            properties[param.arg_name].setdefault(
                                "description", param.description
                            )
            metadata = {
                "description": tool_description,
                **app._component_meta("tool", name),
            }
            from ._mcp_app import _hints

            notes = _hints(app._tools[name], metadata.get("annotations"))
            if notes is not None:
                metadata["annotations"] = notes
            if catalog is None:
                metadata = _tool_title(name, metadata)
        if app and name in app._outputs:
            if name in images:
                raise ValueError("Use output_schema with ordinary tool results")
            validator = app._outputs[name]
            if validator is not None and validator is not False:
                objects.add(name)
                result = validator.schema
        if app:
            unconstrained = (
                not result
                or result.get("type") == "null"
                or (
                    result.get("type") == "array"
                    and result.get("items") == {}
                    and "prefixItems" not in result
                    and not text_overrides(app._tools[name])
                )
            )
            if unconstrained and declared_converter(
                annotation, formats(app._tools[name], "json", "mcp")
            ):
                # Even an array of Any is an explicit converter contract.
                unconstrained = False
            output = app._outputs.get(name, ...)
            if output is None or output is False or (output is ... and unconstrained):
                schemaless[name] = output is not None
        # Generated recursive models use OpenAPI components. Their definitions
        # belong at the JSON Schema document root, even for a wrapped list.
        definitions = {}
        if (
            app
            and name not in app._outputs
            and result
            and "x-hug-definitions" in result
        ):
            result = result.copy()
            models = result.pop("x-hug-definitions")
            refs = {f"#/components/schemas/{key}": f"#/$defs/{key}" for key in models}
            result = _json_schema(result, refs)
            definitions = {
                key: _json_schema(model, refs) for key, model in models.items()
            }
            if name in objects:
                result["$defs"] = definitions
        if app and app.dereference_schemas:
            from ._mcp_openapi import inline_schema

            schema = inline_schema(schema)
            if result and not definitions:
                result = inline_schema(result)
        tools.append(
            types.Tool(
                name=name,
                **metadata,
                inputSchema=schema,
                outputSchema=result
                if name in custom
                else None
                if name in images or name in schemaless
                else result
                if name in objects
                else {
                    **({"$defs": definitions} if definitions else {}),
                    **({"x-fastmcp-wrap-result": True} if app else {}),
                    "type": "object",
                    "properties": {"result": result},
                    "required": ["result"],
                    **({} if app else {"additionalProperties": False}),
                },
            )
        )

    if app:
        from ._mcp_visibility import Visibility

        visibility = Visibility(app, tools)

    @server.list_tools()
    async def list_tools(request: types.ListToolsRequest):
        # SDK 1 supplies None for an internal tool-cache refresh before a direct call.
        if app and request is not None:
            return app._page(
                request,
                visibility.listed(server.request_context.session),
                types.ListToolsResult,
                "tools",
            )
        return tools

    @server.call_tool(validate_input=False)
    async def call_tool(name, arguments):
        from contextlib import nullcontext

        # The resource or prompt acquires the dispatch lock itself.
        adapter = app is not None and app._tools.get(name) in app._adapters
        async with nullcontext() if adapter else lock:
            from concurrent.futures import CancelledError
            from threading import Event

            from .extensions import execution

            context = server.request_context
            token = getattr(context.meta, "progressToken", None)
            selected = (
                plans.get(name)
                if not app or visibility.allows(context.session, name)
                else None
            )
            if app and name in plans and not visibility.permitted(name):
                return types.CallToolResult(
                    isError=True,
                    _meta={"hug/error": "denied"},
                    content=[types.TextContent(type="text", text="Permission denied.")],
                )
            plan, convert, input_schema = selected or (None, None, None)
            args = (_invoke, types, plan, arguments, script, convert, input_schema)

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
                        from ._output_plan import mcp_text

                        human = []
                        token = mcp_text.set(human)
                        try:
                            with execution(report, stopped.is_set):
                                result = await anyio.to_thread.run_sync(*args)
                        finally:
                            mcp_text.reset(token)
                    finally:
                        group.cancel_scope.cancel()
                # The SDK already replied to a cancelled request.
                await anyio.lowlevel.checkpoint_if_cancelled()
                if app and not result.isError:
                    value = result.structuredContent["result"]
                    if name in custom:
                        structured = value["structured_content"]
                        content = value["content"]
                        validator = app._outputs.get(name) or None
                        if isinstance(content, str):
                            content = [types.TextContent(type="text", text=content)]
                        try:
                            if "hug/error" in (value["meta"] or {}):
                                raise ValueError("Reserved tool error metadata")
                            if content is None:
                                content = []
                            if not isinstance(content, list) or (
                                not content and structured is None
                            ):
                                raise ValueError("Missing content")
                            if (
                                not value["is_error"]
                                and validator is not None
                                and not validator.is_valid(structured)
                            ):
                                raise ValueError("Invalid structured content")
                            reply = types.CallToolResult(
                                content=content,
                                structuredContent=structured,
                                _meta=value["meta"],
                                isError=value["is_error"],
                            )
                            return reply
                        except ValueError:
                            return types.CallToolResult(
                                isError=True,
                                content=[
                                    types.TextContent(
                                        type="text", text="Invalid tool result"
                                    )
                                ],
                            )
                    if name in images:
                        return types.CallToolResult(
                            content=[
                                types.ImageContent(
                                    type="image",
                                    data=value["data"],
                                    mimeType=value["mime"],
                                )
                            ]
                        )
                    if name in schemaless:
                        # Text-only is explicit. Without a schema, projected
                        # objects can still travel without an artificial wrapper.
                        if not schemaless[name]:
                            result.structuredContent = None
                        elif type(value) is dict:
                            result.structuredContent = value
                        elif human:
                            # Keep the checked result when a label replaces JSON text.
                            result.meta = {"fastmcp": {"wrap_result": True}}
                        else:
                            result.structuredContent = None
                        if value is None:
                            result.content = []
                            return result
                    elif name in objects:
                        validator = app._outputs.get(name)
                        structured = (
                            {"result": value}
                            if validator is not None
                            and validator.schema.get("x-fastmcp-wrap-result") is True
                            else value
                        )
                        if validator is not None and not validator.is_valid(structured):
                            return types.CallToolResult(
                                isError=True,
                                content=[
                                    types.TextContent(
                                        type="text", text="Invalid structured content"
                                    )
                                ],
                            )
                        result.structuredContent = structured
                    else:
                        result.meta = {"fastmcp": {"wrap_result": True}}
                    if human:
                        value = human[0]
                    result.content[0].text = (
                        value
                        if isinstance(value, str)
                        else json.dumps(
                            value, ensure_ascii=False, separators=(",", ":")
                        )
                    )
                return result

            if not app and (not progress or token is None):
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
                    if (
                        active
                        and token is not None
                        and int(progress.fraction * 100) > last
                    ):
                        # An inherited background context can outlive the
                        # request. A closed portal has no observer.
                        try:
                            portal.call(notify, progress.fraction)
                        except (RuntimeError, CancelledError):
                            return

                try:
                    if app:
                        with app._owners.get(("tool", name), app)._request(
                            portal, context, routes
                        ):
                            return await invoke(report)
                    return await invoke(report)
                finally:
                    active = False

    if app:
        routes = {}
        app._attach(server, lock, bridge, catalog, visibility, routes)
        routes["log_level"] = lambda session: app.client_log_level
        routes["visible_tools"] = visibility.tools_for
        if stateful:
            from weakref import WeakKeyDictionary

            levels = WeakKeyDictionary()

            @server.set_logging_level()
            async def set_level(level):
                levels[server.request_context.session] = level

            routes["log_level"] = lambda session: levels.get(
                session, app.client_log_level
            )
            routes["session_components"] = visibility.change
    if catalog is not None:
        catalog["tools"] = tools
    return server


@contextmanager
def _isolate(reader, writer, empty, restore):
    sys.stdout.flush()
    try:
        os.dup2(empty.fileno(), 0)
        os.dup2(2, 1)
        yield
    finally:
        try:
            sys.stdout.flush()
        finally:
            if restore:
                os.dup2(reader.fileno(), 0)
                os.dup2(writer.fileno(), 1)


def _serve(path, selected, *, library=None, project=None, app=None):
    try:
        import anyio
        from mcp.server import NotificationOptions
        from mcp.server.stdio import stdio_server
    except ImportError:
        raise ValueError(
            "Install Hug with the mcp-sdk extra (hug[mcp-sdk]) in the project interpreter."
        ) from None

    # Keep even direct descriptor writes and subprocesses away from the wire.
    with (
        os.fdopen(os.dup(0), encoding="utf-8") as reader,
        os.fdopen(os.dup(1), "w", encoding="utf-8") as writer,
        open(os.devnull) as empty,
        _isolate(reader, writer, empty, app is not None),
        AsyncBridge() as bridge,
    ):
        try:
            if app is not None:
                module = None
            elif project is not None:
                module, tools_selected = project.bind("mcp")
            elif getattr(selected, "script", None):
                module = selected.script.module()
            else:
                module = _worker._load(path) if library is None else None
                from ._mcp_catalog import Catalog

                if isinstance(selected, Catalog):
                    app = selected.bind(module)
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
        if app is not None:
            app = app._published()
            entries = app._entries(bridge)
        elif project is not None:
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
        server = _server(
            entries,
            script=bool(getattr(selected, "script", None)),
            app=app,
            bridge=bridge,
        )

        async def run():
            async with stdio_server(
                anyio.wrap_file(reader), anyio.wrap_file(writer)
            ) as streams:
                await server.run(
                    *streams,
                    server.create_initialization_options(
                        NotificationOptions(tools_changed=app is not None)
                    ),
                )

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
        from ._mcp_catalog import Catalog

        if isinstance(selected, Catalog):
            if args.preview:
                selected.show()
            else:
                _serve(path, selected)
            return 0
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
