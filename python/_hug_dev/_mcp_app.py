"""Explicit MCP applications. Import the optional SDK only when serving."""

import re
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache, partial, partialmethod
from inspect import isfunction
from typing import Any

from hug._group import _checks

from . import _mcp_uri
from ._local_calls import consent, stated

_LEVELS = (
    "debug",
    "info",
    "notice",
    "warning",
    "error",
    "critical",
    "alert",
    "emergency",
)

# The input that a tool gets when its function asks for a person's agreement.
AGREED = "confirm"
# What the function says it does, in the words that AI clients act on.
HINTS = {
    "read": {"readOnlyHint": True},
    "change": {"readOnlyHint": False, "destructiveHint": False},
    "delete": {"readOnlyHint": False, "destructiveHint": True},
}


def _hints(fn, given):
    given = dict(given or {})
    for name, value in HINTS.get(stated(fn)[0], {}).items():
        if given.setdefault(name, value) is not value:
            raise ValueError(f"{name} disagrees with hug.action.")
    return given or None


def _version_text(value):
    from datetime import date

    def numeric(match):
        return date.fromisoformat(match[0]).isoformat().replace("-", ".")

    return re.sub(r"(?<![\w.-])[0-9]{4}-[0-9]{2}-[0-9]{2}(?![\w.-])", numeric, value)


def _specifier(spec):
    from packaging.specifiers import SpecifierSet

    if type(spec) not in (int, str) or not str(spec).strip():
        raise ValueError("Use an exact version or PEP 440 specifier")
    value = _version_text(str(spec).strip())
    return SpecifierSet(value if value[0] in "<>=!~" else "==" + value)


def _order(version):
    from packaging.version import Version

    return Version(_version_text(version)), version


@dataclass(frozen=True)
class _Definition:
    fn: Any
    metadata: dict
    output: Any


def _selection(values):
    if values is None:
        return None
    if isinstance(values, str):
        raise TypeError("Use a collection of MCP selectors")
    selected = frozenset(values)
    if not all(isinstance(value, str) for value in selected):
        raise TypeError("Use strings for MCP selectors")
    return selected


def _scope(manager):
    """Adapt an explicitly supplied async generator, leaving ordinary factories intact."""
    from inspect import isasyncgenfunction

    return asynccontextmanager(manager) if isasyncgenfunction(manager) else manager


def _resource_name(key, namespace):
    if not namespace:
        return key
    if key.lower().startswith("file:///"):
        path = key.partition("://")[2]
        if "{" not in key:
            path = path.removeprefix("/")
        return f"file://{namespace}/{path}"
    return key.replace("://", f"://{namespace}/", 1)


def _handler_name(fn):
    from functools import partial

    return (
        getattr(fn, "__name__", fn.func.__name__)
        if isinstance(fn, partial)
        else fn.__name__
    )


def _bound_handler(fn):
    """Freeze a plain partial's selected arguments outside the public signature."""
    from functools import partial, update_wrapper

    if not isinstance(fn, partial):
        return fn
    from inspect import isfunction, ismethod

    from ._signatures import signature

    if (
        type(fn) is not partial
        or not (isfunction(fn.func) or ismethod(fn.func))
        or any(
            name.startswith("__hug")
            for source in (fn, fn.func)
            for name in vars(source)
        )
    ):
        raise TypeError("Bind a plain function or method without additional Hug policy")
    bound = partial(fn.func, *fn.args, **fn.keywords)
    sig = signature(bound)
    update_wrapper(bound, fn.func)
    for field in ("__name__", "__doc__"):
        if field in vars(fn):
            setattr(bound, field, vars(fn)[field])
    bound.__signature__ = sig.replace(
        parameters=[v for k, v in sig.parameters.items() if k not in bound.keywords]
    )
    return bound


def _file_route(uri):
    """Match the SDK's canonical authority without encoding template variables."""
    match = re.match(r"(?i)^file://([a-z0-9_-]+)//+", uri)
    if not match or "{" not in uri:
        return uri
    from pydantic import AnyUrl

    return str(AnyUrl(match[0])) + uri[match.end() :]


def _check_file_routes(existing, additions):
    """A normalized template must not accidentally select a fixed handler."""
    added = {uri for uri in additions if uri.lower().startswith("file://")}
    if not added:
        return
    aliases = {}
    fixed = []
    for uri in (*existing, *added):
        if not uri.lower().startswith("file://"):
            continue
        if "{" not in uri:
            fixed.append(uri)
        elif (route := _file_route(uri)) != uri:
            aliases[uri] = route
    if not aliases:
        return
    from pydantic import AnyUrl

    for uri in fixed:
        key = str(AnyUrl(uri))
        for template, route in aliases.items():
            if (uri in added or template in added) and _mcp_uri.match(
                key, route
            ) is not None:
                raise ValueError(
                    "Duplicate resource address after file URI normalization"
                )


def _decorator_name(fn, name):
    if isinstance(fn, str):
        if name is not None:
            raise TypeError(
                "Cannot specify both a name as first argument and as keyword argument. Choose one public name."
            )
        return None, fn
    return fn, name


def _dispatch(fn, sig, policy):
    """Materialize finite iterator replies inside the invocation and its deadline."""
    import inspect
    from collections.abc import AsyncGenerator, AsyncIterator, Generator, Iterator
    from functools import partial, wraps
    from typing import get_args, get_origin

    from anyio import from_thread

    run_in_thread, timeout = policy
    output = sig.return_annotation
    kind = get_origin(output) or output
    collect = kind in (Generator, Iterator, AsyncGenerator, AsyncIterator)
    asynchronous = inspect.isasyncgenfunction(fn) or inspect.iscoroutinefunction(fn)
    operation = fn
    if collect:

        def values(iterator):
            if not isinstance(iterator, Iterator):
                raise TypeError("Expected an iterator")
            return list(iterator)

        item = get_args(output)
        if any(t is not None and t is not type(None) for t in item[1:]):
            raise ValueError("Use an iterator without send or return values")
        sig = sig.replace(return_annotation=list[item[0]] if item else list)
        if asynchronous:

            @wraps(fn)
            async def gather(*args, **kwargs):
                result = fn(*args, **kwargs)
                if inspect.isawaitable(result):
                    result = await result
                if kind in (AsyncGenerator, AsyncIterator):
                    if not isinstance(result, AsyncIterator):
                        raise TypeError("Expected an async iterator")
                    return [value async for value in result]
                return values(result)

            operation = gather
        else:

            @wraps(fn)
            def gather_sync(*args, **kwargs):
                return values(fn(*args, **kwargs))

            operation = gather_sync
    if timeout is not None:
        operation = _timed(operation, timeout)
    if run_in_thread is False or (asynchronous and collect):
        submit = from_thread.run if asynchronous else from_thread.run_sync

        @wraps(fn)
        def on_loop(*args, **kwargs):
            return submit(partial(operation, *args, **kwargs))

        return on_loop, sig
    return operation, sig


def _timed(fn, seconds):
    """Enforce dispatch deadlines without abandoning a thread or changing direct calls."""
    import asyncio
    import inspect
    import time
    from functools import wraps

    if inspect.isgeneratorfunction(fn) or inspect.isasyncgenfunction(fn):
        raise ValueError("Set deadlines inside streaming tools")
    message = "Tool execution timed out. Check the outcome before trying again."

    if inspect.iscoroutinefunction(fn):

        @wraps(fn)
        async def run(*args, **kwargs):
            if not seconds:
                raise MCP.Error(message)
            limit = asyncio.timeout(seconds)
            try:
                async with limit:
                    result = await fn(*args, **kwargs)
            except TimeoutError:
                if not limit.expired():
                    raise
                raise MCP.Error(message) from None
            if limit.expired() or asyncio.get_running_loop().time() >= limit.when():
                raise MCP.Error(message)
            return result

        return run

    @wraps(fn)
    def wait(*args, **kwargs):
        if not seconds:
            raise MCP.Error(message)
        start = time.monotonic()
        result = fn(*args, **kwargs)
        if time.monotonic() - start >= seconds:
            raise MCP.Error(message)
        return result

    return wait


def _asking(name, text, plan, schema, convert):
    """Ask for a person's agreement beside the inputs, and only then call."""
    from ._mcp_inputs import _PrimitiveError

    if AGREED in schema.get("properties", {}):
        raise ValueError(f"{name}: {AGREED} is taken to ask a person.")
    about = f"Ask the person first, and set this only if they agree. {text}"
    shape = {"type": "boolean", "description": about}
    schema = {
        **schema,
        "properties": {**schema.get("properties", {}), AGREED: shape},
        "required": [*schema.get("required", ()), AGREED],
    }

    def agreed(values):
        values = dict(values)
        if values.pop(AGREED, None) is not True:
            raise _PrimitiveError(
                f"{text} Ask the person, and call again with {AGREED} set to true if "
                "they agree."
            )
        return convert(values) if convert else values

    handler = plan[0]

    def call(*args, **kwargs):
        asking = consent.set(lambda _: True)
        try:
            return handler(*args, **kwargs)
        finally:
            consent.reset(asking)

    call.__dict__.update(getattr(handler, "__dict__", {}))
    return (call, *plan[1:]), schema, agreed


class MCP:
    """Group ordinary functions into one local MCP server with an explicit catalog."""

    class Error(ValueError):
        """An explicit, public tool failure. Never include private values."""

    class InvalidArguments(Error):
        """Local input validation failed. Error metadata never authorizes a retry."""

    @dataclass(frozen=True)
    class Result:
        """Explicit public content, structured data and status for a tool call."""

        content: Any = None
        structured_content: Any = None
        meta: dict[str, Any] | None = None
        is_error: bool = False

        def __post_init__(self):
            if isinstance(self.content, list):
                from mcp.types import ContentBlock
                from pydantic import TypeAdapter

                adapter = TypeAdapter(list[ContentBlock])
                blocks = adapter.validate_python(self.content)
                object.__setattr__(
                    self,
                    "content",
                    adapter.dump_python(
                        blocks, mode="json", by_alias=True, exclude_none=True
                    ),
                )

    @dataclass(frozen=True, init=False)
    class Image:
        """Return an MCP image block from explicit image bytes."""

        data: str
        mime: str

        @classmethod
        def read(cls, path):
            """Read a trusted application-selected image when the handler runs."""
            from pathlib import Path

            path = Path(path)
            suffix = path.suffix.lower().removeprefix(".")
            if suffix == "jpg":
                suffix = "jpeg"
            if suffix not in ("png", "jpeg", "webp", "gif"):
                raise ValueError("Use a png, jpeg, webp or gif file")
            return cls(path.read_bytes(), suffix)

        def __init__(self, data: bytes, format: str):
            from base64 import b64encode

            if format not in ("png", "jpeg", "webp", "gif"):
                raise ValueError("Use png, jpeg, webp or gif")
            object.__setattr__(self, "data", b64encode(data).decode("ascii"))
            object.__setattr__(self, "mime", f"image/{format}")

    def __init__(
        self,
        name="hug",
        instructions=None,
        *,
        version=None,
        website_url=None,
        icons=None,
        lifespan=None,
        strict_input_validation=False,
        list_page_size=None,
        client_log_level="debug",
        dereference_schemas=False,
        requires=None,
    ):
        """requires guards everything in this application, as it does for hug.Group.

        It is a function without arguments that returns True to allow a call, or a
        list of them. Without it whoever can connect can use what is published.
        """
        if list_page_size is not None and (
            type(list_page_size) is not int or list_page_size < 1
        ):
            raise ValueError("list_page_size must be a positive integer")
        if client_log_level not in _LEVELS:
            raise ValueError("Expected an MCP logging level")
        self.client_log_level = client_log_level
        self.list_page_size = list_page_size
        self.dereference_schemas = dereference_schemas
        self.name = name
        self.instructions = instructions
        if version is not None:
            from math import isfinite

            if type(version) not in (str, int, float):
                raise TypeError(
                    f"Version must be a string or number, got {type(version).__name__}"
                )
            if type(version) is float and not isfinite(version):
                raise ValueError("Use a finite version number")
            version = str(version)
        self.version = version
        self.website_url = website_url
        self.icons = icons
        self.strict_input_validation = strict_input_validation
        self.requires = _checks(requires)
        # The checks of a single tool, resource or prompt, and of a mounted child.
        self._guards = {}
        self._lifespan = _scope(lifespan)
        self._owners = {}
        self._names = {}
        self._children = []
        self._metadata = {}
        self._versions = {}
        self._filters = []
        self._hidden = set()
        self._tools = {}
        self._outputs = {}
        self._dispatch_options = {}
        self._operations = {}
        self._adapters = set()
        self._resources = {}
        self._reserved_uris = set()
        self._prompts = {}
        self._completion = None
        self._current = ContextVar("mcp_request", default=None)

    @classmethod
    def from_openapi(cls, spec, client, *operations, validate_output=True):
        """Expose only selected public operations using the supplied async HTTP client."""
        from ._mcp_openapi import selected

        return selected(cls, spec, client, operations, validate_output)

    def versions(self, spec, *, include_unversioned=True, name=None):
        """Snapshot selected versions by PEP 440 range or exact version."""
        selected = self._published(_specifier(spec), include_unversioned)
        if name is not None:
            selected.name = name
        return selected

    def _component_meta(self, kind, name):
        metadata = self._metadata[kind, name]
        versions = self._versions.get((kind, name))
        if not versions:
            return metadata
        public = metadata.get("_meta", {})
        info = dict(public.get("hug", {}))
        info["versions"] = sorted(versions, key=_order, reverse=True)
        return {**metadata, "_meta": {**public, "hug": info}}

    @staticmethod
    def _reply_meta(metadata):
        """Keep discovery fields off individual resource and prompt replies."""
        return {k: v for k, v in (metadata or {}).items() if k != "hug"} or None

    def enable(
        self,
        *,
        tags=None,
        names=None,
        components=None,
        keys=None,
        version=None,
        only=False,
    ):
        """Include matching definitions in future catalogs. This grants no authority."""
        self._select(True, tags, names, components, keys, only, version)

    def disable(
        self, *, tags=None, names=None, components=None, keys=None, version=None
    ):
        """Hide matching definitions from future listings and dispatch tables."""
        self._select(False, tags, names, components, keys, False, version)

    def _select(self, enabled, tags, names, components, keys, only, version):
        kinds = _selection(components)
        if kinds and kinds - {"tool", "prompt", "resource", "template"}:
            raise ValueError("Unknown MCP component type")
        self._filters.append(
            (
                enabled,
                _selection(tags),
                _selection(names),
                kinds,
                _selection(keys),
                only,
                _specifier(version) if version is not None else None,
            )
        )

    def _published(self, spec=None, include_unversioned=True):
        """Freeze selection before planning. Never change a live dispatch table."""
        if not self._filters and spec is None:
            return self
        from copy import copy

        def visible(kind, name, metadata):
            component = "template" if kind == "resource" and "{" in name else kind
            info = metadata.get("_meta", {}).get("hug", {})
            key = f"{component}:{name}@{info.get('version', '')}"
            version = info.get("version")
            if spec is not None and not (
                _order(version)[0] in spec
                if version is not None
                else include_unversioned
            ):
                return False
            for enabled, tags, names, kinds, keys, only, matches in reversed(
                self._filters
            ):
                if (
                    (
                        matches is None
                        or (version is not None and _order(version)[0] in matches)
                    )
                    and (tags is None or not tags.isdisjoint(info.get("tags", ())))
                    and (names is None or name in names)
                    and (kinds is None or component in kinds)
                    and (keys is None or key in keys)
                ):
                    return enabled
                if only:
                    return False
            return True

        result = copy(self)
        result._children = self._children.copy()
        result._owners = self._owners.copy()
        result._names = self._names.copy()
        result._reserved_uris = self._reserved_uris.copy()
        result._operations = self._operations.copy()
        result._adapters = self._adapters.copy()
        result._filters = []
        result._versions = {}
        result._outputs = {}
        result._metadata = {}
        for kind in ("tool", "resource", "prompt"):
            attr = "_" + kind + "s"
            selected = {}
            setattr(result, attr, selected)
            for name, fn in getattr(self, attr).items():
                key = kind, name
                metadata = self._metadata[key]
                output = self._outputs.get(name, ...)
                if key in self._versions:
                    versions = {
                        v: d
                        for v, d in self._versions[key].items()
                        if visible(kind, name, d.metadata)
                    }
                    if not versions:
                        continue
                    result._versions[key] = versions
                    winner = versions[max(versions, key=_order)]
                    fn, metadata, output = winner.fn, winner.metadata, winner.output
                elif not visible(kind, name, metadata):
                    continue
                selected[name] = fn
                result._metadata[key] = metadata
                if kind == "tool" and output is not ...:
                    result._outputs[name] = output
        # A hidden literal must still outrank every matching template.
        result._reserved_uris.update(
            uri
            for uri in self._resources.keys() - result._resources.keys()
            if "{" not in uri
        )
        return result

    def as_tools(self, *kinds):
        """Explicitly share the visible resources or prompts with tool-only hosts."""
        from ._mcp_surfaces import adapters

        selected = adapters(self, kinds)
        if self._tools.keys() & selected.keys():
            raise ValueError("Duplicate tool name for MCP adapter")
        for fn in selected.values():
            self.tool(
                fn,
                annotations={"readOnlyHint": True}
                if fn.__name__.startswith("list_")
                else None,
            )
            self._adapters.add(fn)

    def completion(self, fn=None):
        """Offer public suggestions for listed prompt and resource template arguments."""
        if fn is None:
            return self.completion
        if not callable(fn):
            raise TypeError("Register a completion function")
        if self._completion is not None:
            raise ValueError("Register one completion handler per application")
        self._completion = fn
        return fn

    def mount(self, child, namespace=None, *, tool_names=None):
        """Snapshot a catalog after collision checks and return this host."""
        if child is self:
            raise ValueError("Cannot mount a server onto itself")
        if not isinstance(child, MCP) or self in child._children:
            raise ValueError("Mount a separate MCP application")
        if child._completion is not None:
            raise ValueError("Register completion on the host application")
        if (
            namespace is not None
            and namespace != ""
            and not re.fullmatch(r"[a-zA-Z0-9_-]+", namespace)
        ):
            raise ValueError("Use a single namespace identifier")
        if child._adapters:
            raise ValueError("Select tool adapters on the parent after mounting")
        published = child._published()
        if tool_names is None:
            tool_names = {}
        if not isinstance(tool_names, dict) or not all(
            isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_.-]+", name)
            for name in tool_names.values()
        ):
            raise ValueError("Supply a mapping to valid MCP tool names")
        if len(set(tool_names.values())) != len(tool_names):
            raise ValueError("Cannot mount tools with a duplicate target name")
        if tool_names.keys() - published._tools.keys():
            raise ValueError("Cannot rename an unknown child tool")
        additions = []
        pending = set()
        for kind, target, source in (
            ("tool", self._tools, published._tools),
            ("prompt", self._prompts, published._prompts),
            ("resource", self._resources, published._resources),
        ):
            for key, fn in source.items():
                label = tool_names.get(key, key) if kind == "tool" else key
                if namespace:
                    if kind != "resource":
                        label = f"{namespace}_{label}"
                    else:
                        label = _resource_name(key, namespace)
                if label in target or (kind, label) in pending:
                    raise ValueError(f"Duplicate {kind} {label}")
                pending.add((kind, label))
                additions.append((kind, target, key, label, fn))
        _check_file_routes(
            self._resources, (label for kind, label in pending if kind == "resource")
        )
        for kind, target, key, label, fn in additions:
            target[label] = fn
            self._hidden.update(
                (kind, label, v)
                for k, n, v in published._hidden
                if (k, n) == (kind, key)
            )
            if (kind, key) in published._versions:
                self._versions[kind, label] = published._versions[kind, key].copy()
            if kind == "tool":
                for v in published._versions.get((kind, key), (None,)):
                    if (key, v) in published._dispatch_options:
                        self._dispatch_options[label, v] = published._dispatch_options[
                            key, v
                        ]
            if kind == "tool" and key in published._outputs:
                self._outputs[label] = published._outputs[key]
            self._metadata[kind, label] = published._metadata[kind, key]
            guards = (*child.requires, *published._guards.get((kind, key), ()))
            if guards:
                self._guards[kind, label] = guards
            self._owners[kind, label] = child._owners.get((kind, key), child)
            self._names[kind, label] = child._names.get((kind, key), key)
        self._reserved_uris.update(
            _resource_name(uri, namespace) for uri in published._reserved_uris
        )
        for app in (child, *child._children):
            if app not in self._children:
                self._children.append(app)
        return self

    @property
    def state(self):
        """Value yielded by this application's lifespan for the active session."""
        current = self._current.get()
        if current is None:
            raise RuntimeError("Read state inside an MCP operation")
        return current[1].lifespan_context.get(self._current)

    def _lifecycle(self, bridge):
        import asyncio
        from concurrent.futures import Future
        from contextlib import AsyncExitStack

        from anyio import CancelScope

        @asynccontextmanager
        async def manage(server):
            # Keep startup, async handlers and cleanup on the application loop.
            # A single task owns entered context managers through shutdown.
            ready = Future()
            stopped = Future()

            async def hold():
                async with AsyncExitStack() as stack:
                    state = {}
                    for app in (self, *self._children):
                        state[app._current] = (
                            await stack.enter_async_context(app._lifespan(app))
                            if app._lifespan
                            else None
                        )
                    ready.set_result(state)
                    await asyncio.wrap_future(stopped)

            async def run():
                task = asyncio.ensure_future(hold())
                stop = asyncio.wrap_future(stopped)
                await asyncio.wait((task, stop), return_when=asyncio.FIRST_COMPLETED)
                if not ready.done():
                    # Nobody is waiting for this startup. Unwind what it opened.
                    task.cancel()
                await task

            owner = asyncio.wrap_future(bridge.submit(run()))
            started = asyncio.wrap_future(ready)
            try:
                await asyncio.wait(
                    (started, owner), return_when=asyncio.FIRST_COMPLETED
                )
                if owner.done():
                    owner.result()
                    raise RuntimeError("MCP application stopped during startup")
                yield started.result()
            finally:
                stopped.set_result(None)
                # A cancelled connection still finishes the application's cleanup.
                # AnyIO shields its own scopes. Outlast plain asyncio cancellation too.
                cancelled = None
                with CancelScope(shield=True):
                    while not owner.done():
                        try:
                            await asyncio.wait((owner,))
                        except asyncio.CancelledError as exc:
                            cancelled = exc
                failure = None if owner.cancelled() else owner.exception()
                if cancelled is not None:
                    raise cancelled from failure
                if failure is not None:
                    raise failure

        return manage

    @contextmanager
    def _request(self, portal, context, routes=None):
        from asyncio import get_running_loop

        token = self._current.set((portal, context, routes, get_running_loop()))
        try:
            yield
        finally:
            self._current.reset(token)

    async def with_context(self, callback):
        """Await callback(context) with the raw SDK request context and session."""
        import asyncio

        if not (current := self._current.get()):
            raise RuntimeError("Call this method inside an async MCP tool")
        portal, context, _, loop = current
        if asyncio.get_running_loop() is loop:
            return await callback(context)
        return await asyncio.wrap_future(portal.start_task_soon(callback, context))

    @property
    def in_request(self):
        """Whether this app has an active MCP request in the current context."""
        return self._current.get() is not None

    @property
    def request_id(self):
        """Identifier of the current MCP request, local to this connection."""
        current = self._current.get()
        if current is None:
            raise RuntimeError("Read request_id inside an MCP operation")
        return str(current[1].request_id)

    async def log(self, message, level="info", *, logger=None, extra=None):
        """Send a public text notification to this operation's caller."""
        if not isinstance(message, str):
            raise TypeError("Use a public text message")
        from ._projection import compile_result

        if level is None:
            level = "info"
        if level not in _LEVELS:
            raise ValueError("Expected an MCP logging level")
        data = {"msg": message, "extra": compile_result(Any)(extra)}
        current = self._current.get()
        threshold = (current[2] or {}).get("log_level") if current else None

        async def send(context):
            minimum = threshold(context.session) if threshold else self.client_log_level
            if _LEVELS.index(level) < _LEVELS.index(minimum):
                return
            await context.session.send_log_message(
                level, data, logger, context.request_id
            )

        await self.with_context(send)

    debug = partialmethod(log, level="debug")
    info = partialmethod(log, level="info")
    warning = partialmethod(log, level="warning")
    error = partialmethod(log, level="error")

    async def progress(self, fraction, message=None, *, total=1.0):
        """Send a public progress message to this tool's caller."""
        import math

        if not math.isfinite(fraction) or fraction < 0:
            raise ValueError("Use a finite nonnegative progress value")
        if total is not None and (
            not math.isfinite(total) or total <= 0 or fraction > total
        ):
            raise ValueError("Use progress from zero to the positive total")

        async def send(context):
            token = getattr(context.meta, "progressToken", None)
            if token is not None:
                await context.session.send_progress_notification(
                    token, fraction, total, message
                )

        await self.with_context(send)

    async def elicit(
        self,
        message,
        response_type=str,
        *,
        response_title=None,
        response_description=None,
    ):
        """Ask for non-sensitive input. Return an accept, decline or cancel response."""
        from mcp.server.elicitation import CancelledElicitation, DeclinedElicitation

        from ._mcp_elicitation import AcceptedElicitation, _FormError, form

        try:
            schema, decode = form(response_type, response_title, response_description)
        except _FormError as error:
            if self.in_request:
                raise self.Error(str(error)) from None
            raise

        async def ask(context):
            params = context.session.client_params
            capability = params.capabilities.elicitation if params else None
            if capability is None or (
                capability.form is None and capability.url is not None
            ):
                raise self.Error(
                    "Elicitation not supported. Use a client with form input enabled."
                )
            return await context.session.elicit_form(
                message=message,
                requestedSchema=schema,
                related_request_id=context.request_id,
            )

        result = await self.with_context(ask)
        if result.action == "decline":
            return DeclinedElicitation()
        if result.action == "cancel":
            return CancelledElicitation()
        if result.action != "accept" or result.content is None:
            raise ValueError("Expected a completed form")
        return AcceptedElicitation(decode(result.content))

    def _register(
        self,
        kind,
        catalog,
        registration,
        fn,
        *,
        title=None,
        description=None,
        tags=(),
        hidden=False,
        annotations=None,
        version=None,
        output=...,
        meta=None,
        requires=None,
        **fields,
    ):
        checks = _checks(requires)
        if isinstance(fn, classmethod):
            raise TypeError("Register a bound classmethod after defining the class")
        original = fn
        fn = _bound_handler(fn)
        name = fn.__name__ if registration is None else registration
        if not isinstance(name, str) or not name or not name.isprintable():
            raise ValueError(f"Invalid MCP registration: {name!r}")
        if isinstance(tags, str):
            raise TypeError("Supply a collection of tags")
        if type(hidden) is not bool:
            raise TypeError("hidden must be a boolean")
        key = kind, name
        versions = self._versions.get(key)
        if name in catalog:
            if key in self._owners:
                raise ValueError("Cannot override a mounted registration")
            if version is None and versions:
                raise ValueError(
                    "Cannot add an unversioned operation to a versioned name"
                )
            if version is not None and not versions:
                raise ValueError(
                    "Cannot add a versioned operation to an unversioned name"
                )
            if version is None or str(version) in versions:
                raise ValueError(f"Duplicate MCP registration: {name!r}")
        public = dict(meta or {})
        info = {}
        if "hug" in public:
            raise ValueError("Use version= or tags= for reserved metadata")
        if tags:
            info["tags"] = sorted(set(tags))
        if version is not None:
            if type(version) not in (str, int):
                raise ValueError("Use a string or integer MCP version")
            version = str(version)
            _order(version)
            info["version"] = version
        if info:
            public["hug"] = info
        data = {
            "title": title,
            "description": description,
            "annotations": annotations,
            "_meta": public or None,
            **fields,
        }
        metadata = {k: v for k, v in data.items() if v is not None}
        # Keep ordinary registration usable without the optional SDK. Its naming
        # recommendations are diagnostics, not a reason to change the wire name.
        if kind == "tool" and (
            len(name) > 128
            or name.startswith(("-", "."))
            or name.endswith(("-", "."))
            or not re.fullmatch(r"[A-Za-z0-9._-]+", name)
        ):
            from importlib.util import find_spec

            if find_spec("mcp") is not None:
                from mcp.shared.tool_name_validation import validate_and_warn_tool_name

                validate_and_warn_tool_name(name)
        target = original.func if isinstance(original, partial) else original
        if isfunction(target):
            from ._registry import _registered_network

            _registered_network[id(target)] = target
        if checks:
            # Versions share one name, so the checks of each guard all of them.
            self._guards[key] = (*self._guards.get(key, ()), *checks)
        if hidden:
            self._hidden.add((kind, name, version))
        if version is not None:
            versions = self._versions.setdefault(key, {})
            versions[version] = _Definition(fn, metadata, output)
            if max(versions, key=_order) != version:
                return fn
        self._metadata[key] = metadata
        catalog[name] = fn
        if kind == "tool":
            if output is ...:
                self._outputs.pop(name, None)
            else:
                self._outputs[name] = output
        return original

    def tool(
        self,
        fn=None,
        *,
        name=None,
        title=None,
        description=None,
        tags=(),
        icons=None,
        annotations=None,
        timeout=None,
        run_in_thread=None,
        hidden=False,
        output_schema=...,
        meta=None,
        version=None,
        requires=None,
    ):
        """Register a typed function and keep its direct Python behavior."""
        fn, name = _decorator_name(fn, name)

        def register(function):
            validator = output_schema
            if (
                output_schema is not ...
                and output_schema is not None
                and output_schema is not False
            ):
                from copy import deepcopy

                from jsonschema import Draft202012Validator
                from referencing import Registry

                if (
                    not isinstance(output_schema, dict)
                    or output_schema.get("type") != "object"
                ):
                    raise ValueError("Output schemas must represent object types")
                schema = deepcopy(output_schema)
                Draft202012Validator.check_schema(schema)
                validator = Draft202012Validator(schema, registry=Registry())
            import inspect
            import math

            if run_in_thread is not None and type(run_in_thread) is not bool:
                raise TypeError("Use a boolean for run_in_thread")
            if timeout is not None:
                if (
                    type(timeout) not in (float, int)
                    or timeout < 0
                    or not math.isfinite(timeout)
                ):
                    raise ValueError(
                        "Tool timeout must be a finite nonnegative number of seconds"
                    )
                if run_in_thread is False and not (
                    inspect.iscoroutinefunction(function)
                    or inspect.isasyncgenfunction(function)
                ):
                    raise ValueError(
                        "A timeout cannot be enforced on a synchronous loop-thread tool"
                    )
            self._register(
                "tool",
                self._tools,
                name,
                function,
                requires=requires,
                title=title,
                description=description,
                icons=icons,
                tags=tags,
                hidden=hidden,
                annotations=annotations,
                version=version,
                meta=meta,
                output=validator,
            )
            if timeout is not None or run_in_thread is not None:
                key = _handler_name(function) if name is None else name
                self._dispatch_options[
                    key, None if version is None else str(version)
                ] = (run_in_thread, timeout)
            return function

        return register if fn is None else register(fn)

    def resource(
        self,
        uri,
        *,
        name=None,
        title=None,
        description=None,
        tags=(),
        hidden=False,
        icons=None,
        mime_type=None,
        annotations=None,
        meta=None,
        version=None,
        requires=None,
    ):
        """Serve a fixed URI or an explicit path and query template."""

        if callable(uri):
            raise TypeError(
                "The @resource decorator was used incorrectly. Supply a URI, for example @app.resource('data://items')."
            )
        parts = _mcp_uri._parts(uri)

        def register(fn):
            from ._signatures import shape

            if not getattr(fn, "__hug_inject__", None):
                params = shape(fn).parameters
                required = {
                    name
                    for name, param in params.items()
                    if param.default is param.empty
                    and param.kind not in (param.VAR_KEYWORD, param.VAR_POSITIONAL)
                }
                extra = next(
                    (p for p in params.values() if p.kind == p.VAR_KEYWORD), None
                )
                _mcp_uri._check_parameters(
                    *parts, params, required, extra, allow_required_query=True
                )
            if uri.lower().startswith("file://") and uri not in self._resources:
                _check_file_routes(self._resources, [uri])
            self._register(
                "resource",
                self._resources,
                uri,
                fn,
                requires=requires,
                title=title,
                description=description,
                icons=icons,
                tags=tags,
                hidden=hidden,
                version=version,
                meta=meta,
                mimeType=mime_type,
                annotations=annotations,
                **({"name": name} if name is not None else {}),
            )
            return fn

        return register

    def prompt(
        self,
        fn=None,
        *,
        name=None,
        title=None,
        description=None,
        tags=(),
        hidden=False,
        icons=None,
        version=None,
        meta=None,
        requires=None,
    ):
        """Register a function returning prompt text, messages or a prompt reply."""
        if fn is None and callable(name):
            fn, name = name, None
        fn, name = _decorator_name(fn, name)

        def register(fn):
            return self._register(
                "prompt",
                self._prompts,
                name,
                fn,
                requires=requires,
                title=title,
                description=description,
                icons=icons,
                tags=tags,
                hidden=hidden,
                version=version,
                meta=meta,
            )

        return register if fn is None else register(fn)

    def http_app(self, *, host, authorize=None, bearer=None, path="/mcp", **options):
        """Create a stateless ASGI application with per-request authorization."""
        from types import ModuleType

        from .mcp_http import Application, _Bearer

        if bearer is not None:
            if authorize is not None:
                raise ValueError("Choose bearer or authorize")
            authorize = _Bearer(bearer)
        module = ModuleType("mcp")
        return Application(
            module, host=host, tools=self, authorize=authorize, path=path, **options
        )

    def run(
        self,
        *,
        transport="stdio",
        host="127.0.0.1",
        port=8000,
        authorize=None,
        bearer=None,
    ):
        """Serve over stdio, or opt into local HTTP with an authorization callback."""
        if transport == "http":
            if host not in ("127.0.0.1", "localhost"):
                raise ValueError("Use a local HTTP host")
            import uvicorn

            uvicorn.run(
                self.http_app(
                    host=f"{host}:{port}", authorize=authorize, bearer=bearer
                ),
                host=host,
                port=port,
            )
            return
        if transport != "stdio" or authorize is not None or bearer is not None:
            raise ValueError("Use stdio or HTTP with explicit authorization")

        from ._mcp import _serve

        _serve(None, None, app=self)

    def _entries(self, bridge):
        from ._mcp import _plan
        from ._mcp_inputs import compile_inputs

        for name, fn in self._tools.items():
            fields = {}
            info = self._metadata["tool", name].get("_meta", {}).get("hug", {})
            policy = self._dispatch_options.get(
                (name, info.get("version")), (None, None)
            )
            plan, schema, result = _plan(
                fn,
                bridge,
                dispatch=policy,
                inputs=fields,
            )
            owner = self._owners.get(("tool", name), self)
            convert = compile_inputs(
                schema,
                self.strict_input_validation or owner.strict_input_validation,
                fields,
            )
            # Keep metadata on the property shared by both alternatives.
            for field in schema.get("properties", {}).values():
                kinds = field.get("type")
                if (
                    isinstance(kinds, list)
                    and len(kinds) == 2
                    and "null" in kinds
                    and "anyOf" not in field
                ):
                    field["anyOf"] = [{"type": kind} for kind in field.pop("type")]
            if fn in owner._operations:
                schema, convert, result = owner._operations[fn]
            if agree := stated(fn)[1]:
                plan, schema, convert = _asking(name, agree, plan, schema, convert)
            yield name, (plan, schema, result, convert)

    @asynccontextmanager
    async def _local_server(self):
        from ._mcp import AsyncBridge, _server

        with AsyncBridge() as bridge:
            app = self._published()
            yield _server(app._entries(bridge), app=app, bridge=bridge)

    @asynccontextmanager
    async def _connection(self, **callbacks):
        import asyncio

        import anyio
        from mcp import ClientSession
        from mcp.server import NotificationOptions
        from mcp.shared.memory import create_client_server_memory_streams

        async with self._local_server() as server:
            # Async fixtures may exit from a different task. Keep both ends
            # of the SDK's cancellation scope in one owner task.
            ready = asyncio.get_running_loop().create_future()
            closed = asyncio.Event()

            async def connect():
                async with (
                    create_client_server_memory_streams() as (streams, remote),
                    anyio.create_task_group() as tasks,
                ):

                    async def serve():
                        await server.run(
                            *remote,
                            server.create_initialization_options(
                                NotificationOptions(tools_changed=True)
                            ),
                            raise_exceptions=raise_exceptions,
                        )

                    raise_exceptions = callbacks.pop("raise_exceptions", False)
                    tasks.start_soon(serve)
                    async with ClientSession(*streams, **callbacks) as client:
                        ready.set_result(client)
                        await closed.wait()
                    tasks.cancel_scope.cancel()

            owner = asyncio.create_task(connect())
            try:
                await asyncio.wait((owner, ready), return_when=asyncio.FIRST_COMPLETED)
                if owner.done():
                    owner.result()
                    raise RuntimeError("MCP connection closed during initialization")
                yield ready.result()
            finally:
                closed.set()
                if not ready.done():
                    owner.cancel()
                await owner

    def _catalog(self):
        """Plan an already imported app without starting its lifespan or any operation."""
        from ._mcp import AsyncBridge, _server

        if self._filters:
            return self._published()._catalog()
        catalog = {}
        with AsyncBridge() as bridge:
            _server(self._entries(bridge), app=self, bridge=bridge, catalog=catalog)
        # SDK listings advertise one dispatch target per name. Application
        # inspection additionally exposes dormant definitions for review.
        for (kind, name), versions in self._versions.items():
            active = max(versions, key=_order)
            for version, definition in versions.items():
                if version == active:
                    continue
                preview = MCP()
                getattr(preview, "_" + kind + "s")[name] = definition.fn
                preview._metadata[kind, name] = definition.metadata
                if definition.output is not ...:
                    preview._outputs[name] = definition.output
                for category, items in preview._catalog().items():
                    catalog[category].extend(items)
        for category, items in catalog.items():
            kind = category.removesuffix("s")
            for i, item in enumerate(items):
                info = (item.meta or {}).get("hug", {})
                version = info.get("version")
                label = getattr(item, "uri", getattr(item, "uriTemplate", item.name))
                items[i] = item.model_copy(
                    update={
                        "meta": item.meta or {},
                        "version": version,
                        "key": f"{kind}:{label}@{version or ''}",
                        "tags": set(info.get("tags", ())),
                    }
                )
        return catalog

    async def show(self, *, names=None, tags=None, keys=None, components=None):
        """Reveal matching published components on the calling connection only."""
        await self._session_components("show", names, tags, keys, components)

    async def hide(self, *, names=None, tags=None, keys=None, components=None):
        """Hide matching components from discovery and dispatch on this connection."""
        await self._session_components("hide", names, tags, keys, components)

    async def reset(self):
        """Restore this app's initial visibility on the calling connection."""
        await self._session_components("reset")

    async def _session_components(
        self, action, names=None, tags=None, keys=None, components=None
    ):
        current = self._current.get()
        if not current or current[2] is None:
            raise RuntimeError("Call this method inside an async MCP tool")
        if "session_components" not in current[2]:
            raise RuntimeError("Component visibility requires a stateful session")
        change = current[2]["session_components"]

        async def apply(context):
            return await change(
                context.session,
                self._current,
                action,
                _selection(names),
                _selection(tags),
                _selection(keys),
                _selection(components),
            )

        return await self.with_context(apply)

    async def list_tools(self):
        current = self._current.get()
        if current and current[2] and (listed := current[2].get("visible_tools")):
            return await self.with_context(
                lambda context: listed(context.session, self._current)
            )
        return self._catalog()["tools"]

    async def list_resources(self):
        return self._catalog()["resources"]

    async def list_resource_templates(self):
        return self._catalog()["templates"]

    async def list_prompts(self):
        return self._catalog()["prompts"]

    async def call_tool(self, name, arguments=None, *, raise_on_error=True):
        """Call one tool in a fresh in-memory session."""
        async with MCPClient(self) as client:
            return await client.call_tool(
                name, arguments, raise_on_error=raise_on_error
            )

    async def read_resource(self, uri):
        """Return the SDK resource result in a fresh in-memory session."""
        async with MCPClient(self) as client:
            return await client.session.read_resource(uri)

    async def render_prompt(self, name, arguments=None):
        """Render a prompt in a fresh in-memory session."""
        async with MCPClient(self) as client:
            return await client.get_prompt(name, arguments)

    def _page(self, request, items, model, field):
        from mcp import types
        from mcp.shared.exceptions import McpError

        size = self.list_page_size
        cursor = request.params.cursor if request.params else None
        start = 0
        if cursor is not None and (
            size is None
            or not re.fullmatch(r"[1-9][0-9]{0,18}", cursor)
            or (start := int(cursor)) >= len(items)
            or start % size
        ):
            raise McpError(types.ErrorData(code=-32602, message="Invalid page cursor"))
        end = start + size if size else len(items)
        return model(
            **{field: items[start:end]},
            nextCursor=str(end) if end < len(items) else None,
        )

    def _attach(self, server, lock, bridge, catalog, visibility, routes):
        import anyio
        from mcp import types
        from mcp.shared.exceptions import McpError

        from ._mcp import _invoke, _plan
        from ._mcp_inputs import compile_inputs
        from ._mcp_resources import ResourceContent, ResourceResult, _read
        from ._signatures import signature

        def text_plan(fn, kind, key):
            fields = {}
            plan, schema, result = _plan(
                fn,
                bridge,
                inputs=fields,
                resource=kind == "resource",
                prompt=kind == "prompt",
            )
            output = result.get("type")
            if kind == "resource":
                annotation = signature(fn).return_annotation
                if annotation is bytes:
                    output = "binary"
                elif annotation in (
                    ResourceResult,
                    ResourceContent,
                    list[ResourceContent],
                ):
                    output = "blocks"
            return (
                self._owners.get((kind, key), self),
                plan,
                output,
                compile_inputs(schema, False, fields),
            ), schema

        class ResourceLookupError(ValueError):
            pass

        def invalid(message):
            return McpError(types.ErrorData(code=types.INVALID_PARAMS, message=message))

        async def render(entry, arguments, operation):
            from functools import partial

            owner, plan, _, convert = entry
            async with lock, anyio.from_thread.BlockingPortal() as portal:
                with owner._request(portal, server.request_context, routes):
                    result = await anyio.to_thread.run_sync(
                        partial(_invoke, rendering=True),
                        types,
                        plan,
                        arguments,
                        False,
                        convert,
                    )
            if type(result) is MCP.Error:
                raise result
            # Raise after the portal closes so the SDK receives a useful
            # diagnostic instead of the task group's exception wrapper.
            if result.isError:
                if (result.meta or {}).get("hug/error") == "invalid_arguments":
                    if operation == "reading resource":
                        raise ResourceLookupError(
                            "Invalid resource parameters. Check the URI template."
                        )
                    raise invalid(
                        "Could not convert argument. Check the declared prompt types."
                    )
                raise ValueError(f"Error {operation}. Check arguments and server logs.")
            return result.structuredContent["result"]

        from pydantic import AnyUrl

        reserved = {str(AnyUrl(uri)) for uri in self._reserved_uris}
        fixed = {}
        resources = []
        templates = {}
        for uri, fn in self._resources.items():
            plan, schema = text_plan(fn, "resource", uri)
            path, query, names = _mcp_uri._parts(_file_route(uri))
            pattern = (
                tuple(p if isinstance(p, str) else p[1] for p in path),
                tuple(query),
            )
            lists = {
                k
                for k, v in schema.get("properties", {}).items()
                if v.get("type") == "array"
                or (isinstance(v.get("type"), list) and "array" in v["type"])
            }
            if (
                not set(schema.get("required", ()))
                <= names.keys()
                <= schema.get("properties", {}).keys()
            ):
                raise ValueError(f"{fn.__name__}: match URI placeholders to parameters")
            metadata = {
                "name": fn.__name__,
                "description": plan[1][2] or None,
                "mimeType": "application/octet-stream"
                if plan[2] == "binary"
                else (
                    None
                    if plan[2] == "blocks"
                    else "text/plain"
                    if plan[2] == "string"
                    else "application/json"
                ),
                **self._component_meta("resource", uri),
            }
            if names:
                if pattern in templates:
                    raise ValueError("Duplicate resource template")
                item = types.ResourceTemplate(uriTemplate=uri, **metadata)
                templates[pattern] = (lists, plan, item)
            else:
                item = types.Resource(uri=uri, **metadata)
                if str(item.uri) in fixed:
                    raise ValueError("Duplicate resource URI")
                fixed[str(item.uri)] = (plan, item)
                resources.append(item)
            visibility.add("template" if names else "resource", uri, item)

        held = {_mcp_uri.address(uri) for uri in (*fixed, *reserved)}

        def claims(template, uri):
            """Whether a fixed address owns this URI, however it is spelled."""
            if "#" not in template:
                uri = uri.partition("#")[0]
            if _mcp_uri.address(uri) in held:
                return True
            # Query fields cannot make a wildcard path a new address.
            return (
                "{" in re.sub(r"\{[?&][^{}]*\}", "", template).partition("?")[0]
                and _mcp_uri.address(uri.partition("?")[0]) in held
            )

        def visible(items):
            session = server.request_context.session
            return [item for item in items if visibility.visible(session, item)]

        listed = [t for _, _, t in templates.values()]
        if resources or templates:

            @server.list_resources()
            async def list_resources(request: types.ListResourcesRequest):
                return self._page(
                    request, visible(resources), types.ListResourcesResult, "resources"
                )

            # SDK 1's template decorator accepts no request, so use its low-level handler.

            async def list_templates(request):
                return types.ServerResult(
                    self._page(
                        request,
                        visible(listed),
                        types.ListResourceTemplatesResult,
                        "resourceTemplates",
                    )
                )

            server.request_handlers[types.ListResourceTemplatesRequest] = list_templates

            async def read_resource(uri):
                key = str(uri)
                plan, item = fixed.get(key, (None, None))
                args = {}
                if plan is None and key not in reserved:
                    for lists, candidate, template in templates.values():
                        if claims(template.uriTemplate, key):
                            continue
                        try:
                            bindings = _mcp_uri.match(
                                key,
                                _file_route(template.uriTemplate),
                                list_params=lists,
                            )
                        except ValueError:
                            raise ResourceLookupError("Unknown resource URI") from None
                        if bindings is not None:
                            if plan is not None:
                                raise ResourceLookupError("Ambiguous resource URI")
                            plan, item = candidate, template
                            args = bindings
                if plan is None or not visibility.visible(
                    server.request_context.session, item
                ):
                    raise ResourceLookupError("Unknown resource URI")
                import json

                value = await render(plan, args, "reading resource")
                metadata = self._reply_meta(item.meta)
                if plan[2] == "binary":
                    value["blocks"][0]["mimeType"] = item.mimeType
                if plan[2] in ("blocks", "binary"):
                    return _read(uri, value, metadata)
                text = (
                    value
                    if isinstance(value, str)
                    else json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                )
                return types.ReadResourceResult(
                    contents=[
                        types.TextResourceContents(
                            uri=uri, text=text, mimeType=item.mimeType, _meta=metadata
                        )
                    ],
                )

            async def handle_read(request):
                try:
                    return types.ServerResult(await read_resource(request.params.uri))
                except ResourceLookupError as error:
                    raise invalid(str(error)) from None

            server.request_handlers[types.ReadResourceRequest] = handle_read
        else:

            async def unavailable(request):
                raise invalid("Unknown resource URI")

            server.request_handlers[types.ReadResourceRequest] = unavailable

        prompts = []
        plans = {}
        for name, fn in self._prompts.items():
            plan, schema = text_plan(fn, "prompt", name)
            properties = schema.get("properties", {})
            order = dict.fromkeys([*(field[0] for field in plan[1][3]), *properties])
            plans[name] = (
                plan,
                properties,
                set(schema.get("required", ())),
                self._reply_meta(self._metadata["prompt", name].get("_meta")),
                self._metadata["prompt", name].get("description", plan[1][2] or None),
            )
            prompts.append(
                types.Prompt(
                    name=name,
                    **{
                        "description": plan[1][2] or None,
                        **self._component_meta("prompt", name),
                    },
                    arguments=[
                        types.PromptArgument(
                            name=key,
                            required=key in schema.get("required", ()),
                            title=properties[key].get("title"),
                            description=properties[key].get("description"),
                        )
                        for key in order
                        if key in properties
                    ],
                )
            )
            visibility.add("prompt", name, prompts[-1])
        if self._completion is not None and catalog is None:
            import inspect

            from .mcp_protocol import _completion

            handler = self._completion
            prompt_fields = {
                p.name: (p, {field.name for field in p.arguments or ()})
                for p in prompts
            }
            template_fields = {
                t.uriTemplate: (t, set(_mcp_uri._parts(t.uriTemplate)[2]))
                for t in listed
            }

            @server.completion()
            async def complete(ref, argument, context):
                if isinstance(ref, types.PromptReference):
                    entry = prompt_fields.get(ref.name)
                else:
                    entry = template_fields.get(ref.uri)
                if (
                    not entry
                    or argument.name not in entry[1]
                    or not visibility.visible(server.request_context.session, entry[0])
                ):
                    return None
                if (
                    context
                    and context.arguments
                    and context.arguments.keys() - entry[1]
                ):
                    return None
                try:
                    if inspect.iscoroutinefunction(handler):
                        result = await handler(ref, argument, context)
                    else:
                        result = await anyio.to_thread.run_sync(
                            handler, ref, argument, context
                        )
                        if inspect.isawaitable(result):
                            result = await result
                    return _completion(result)
                except Exception:  # noqa: BLE001 - withhold arbitrary application errors.
                    raise McpError(
                        types.ErrorData(
                            code=types.INTERNAL_ERROR, message="Completion failed."
                        )
                    ) from None

        if catalog is not None:
            catalog.update(
                resources=resources,
                templates=[t for _, _, t in templates.values()],
                prompts=prompts,
            )

        if prompts:

            @server.list_prompts()
            async def list_prompts(request: types.ListPromptsRequest):
                return self._page(
                    request, visible(prompts), types.ListPromptsResult, "prompts"
                )

            @server.get_prompt()
            async def get_prompt(name, arguments):
                if name not in plans or not visibility.allows(
                    server.request_context.session, name, "prompt"
                ):
                    raise invalid("Unknown prompt")
                import json

                entry, fields, required, metadata, description = plans[name]
                values = dict(arguments or {})
                missing = required - values.keys()
                if missing:
                    names = ", ".join(map(repr, sorted(missing)))
                    raise invalid(f"Missing required arguments: {{{names}}}")
                for key, value in values.items():
                    field = fields.get(key, {})
                    kind = field.get("type")
                    if kind is None and "anyOf" in field:
                        kind = [branch.get("type") for branch in field["anyOf"]]
                    if isinstance(kind, list) and len(kind) == 2 and "null" in kind:
                        kind = next((k for k in kind if k != "null"), None)
                        if value == "null" and kind != "string":
                            values[key] = None
                            continue
                    if kind in ("object", "array") and isinstance(value, str):
                        try:
                            values[key] = json.loads(value)
                        except ValueError:
                            raise invalid(
                                f"Could not convert argument {key}. Expected JSON."
                            ) from None
                reply = types.GetPromptResult.model_validate(
                    await render(entry, values, "rendering prompt"), by_name=True
                )
                if reply.description is None:
                    reply.description = description
                if metadata:
                    reply.meta = {**(reply.meta or {}), **metadata}
                return reply

        if self._adapters:
            from ._mcp_surfaces import routes as adapted

            routes.update(
                adapted(
                    lambda: visible(resources),
                    lambda: visible(listed),
                    lambda: visible(prompts),
                    read_resource if resources or templates else None,
                    get_prompt if prompts else None,
                )
            )


class _Record(dict):
    """Read projected fields without reconstructing domain models or running validators."""

    def __getattr__(self, key):
        if key.startswith("_") or key not in self:
            raise AttributeError(key)
        return self[key]


@lru_cache(maxsize=128)
def _record_type(fields):
    from dataclasses import make_dataclass

    return make_dataclass("MCPRecord", fields, frozen=True, slots=True)


def _closed_record(value, schema, root):
    # Only a complete, unambiguous set of public JSON fields defines a record.
    # Other objects keep ordinary map semantics, including arbitrary extra keys.
    from keyword import iskeyword

    if not 0 < len(value) <= 64 or not all(
        k.isascii()
        and k.isidentifier()
        and not k.startswith("_")
        and not iskeyword(k)
        and len(k) <= 128
        for k in value
    ):
        return None
    branches = (
        [schema]
        if schema.get("additionalProperties") is False and "properties" in schema
        else schema.get("anyOf")
    )
    if not isinstance(branches, list):
        return None
    matches = [
        branch["properties"]
        for branch in branches
        if isinstance(branch, dict)
        and isinstance(branch.get("properties"), dict)
        and branch["properties"].keys() == value.keys()
    ]
    if len(matches) != 1:
        return None
    props = matches[0]
    return _record_type(tuple(props))(
        **{k: _data(v, props[k], root) for k, v in value.items()}
    )


def _local_schema(schema, root):
    """Follow local references along the finite result, never external documents."""
    seen = set()
    while isinstance(schema, dict) and isinstance(ref := schema.get("$ref"), str):
        if ref in seen or len(seen) >= 32:
            break
        seen.add(ref)
        if ref == "#":
            target = root
        elif ref.startswith("#/$defs/") and isinstance(root.get("$defs"), dict):
            from ._mcp_openapi import _definition

            try:
                target = root["$defs"].get(_definition(ref))
            except ValueError:
                break
        else:
            break
        if not isinstance(target, dict):
            break
        siblings = {k: v for k, v in schema.items() if k != "$ref"}
        schema = {**target, **siblings}
        if isinstance(target.get("properties"), dict) and isinstance(
            siblings.get("properties"), dict
        ):
            schema["properties"] = {**target["properties"], **siblings["properties"]}
    return schema


@lru_cache(maxsize=1)
def _duration_adapter():
    from datetime import timedelta

    from pydantic import TypeAdapter

    return TypeAdapter(timedelta)


def _array_branch(branches, root):
    """Select one explicit array only if every other branch excludes arrays."""
    match = None
    for branch in branches:
        branch = _local_schema(branch, root)
        if branch is False:
            continue
        if not isinstance(branch, dict) or "$ref" in branch:
            return None
        kind = branch.get("type")
        if kind == "array" and match is None:
            match = branch
        elif kind not in ("object", "null", "string", "integer", "number", "boolean"):
            return None
    return match


def _data(value, schema, root):
    """Decode JSON values using inline declarations only. Never load referenced code."""
    schema = _local_schema(schema, root)
    if not isinstance(schema, dict):
        schema = {}
    # A nullable result has one non-null shape. Never guess among alternatives.
    branches = schema.get("anyOf")
    if (
        isinstance(value, (str, int, float))
        and isinstance(branches, list)
        and len(branches) == 2
        and {"type": "null"} in branches
        and schema.keys() <= {"anyOf", "title", "description", "default", "$defs"}
    ):
        branch = next((b for b in branches if b != {"type": "null"}), None)
        resolved = _local_schema(branch, root)
        if isinstance(resolved, dict):
            schema = resolved
    if isinstance(value, dict):
        if not value or not schema:
            return value
        if ("anyOf" in schema or schema.get("additionalProperties") is False) and (
            record := _closed_record(value, schema, root)
        ) is not None:
            return record
        props = schema.get("properties")
        props = props if isinstance(props, dict) else {}
        return _Record(
            (key, _data(item, props.get(key, schema.get("additionalProperties")), root))
            for key, item in value.items()
        )
    if isinstance(value, list):
        if isinstance(branches, list) and schema.keys() <= {
            "anyOf",
            "title",
            "description",
            "default",
            "$defs",
        }:
            schema = _array_branch(branches, root) or schema
        prefix = schema.get("prefixItems")
        if isinstance(prefix, list) and len(prefix) == len(value) == schema.get(
            "maxItems"
        ) == schema.get("minItems"):
            return tuple(
                _data(item, field, root)
                for item, field in zip(value, prefix, strict=True)
            )
        return [_data(item, schema.get("items"), root) for item in value]
    if type(value) in (int, float):
        choices = [schema["const"]] if "const" in schema else schema.get("enum")
        if isinstance(choices, list):
            for choice in choices:
                if type(choice) in (int, float) and value == choice:
                    return choice
    if isinstance(value, str):
        import datetime
        from uuid import UUID

        try:
            match schema.get("format"):
                case "date":
                    return datetime.date.fromisoformat(value)
                case "date-time":
                    return datetime.datetime.fromisoformat(value)
                case "time":
                    return datetime.time.fromisoformat(value)
                case "duration":
                    return _duration_adapter().validate_python(value)
                case "binary":
                    return value.encode("utf-8")
                case "uuid":
                    return UUID(value)
        except ValueError:
            # Format annotations alone do not require JSON Schema validation.
            return value
    return value


def _duration(timeout):
    """Accept seconds or an SDK timedelta without silently shadowing either."""
    from datetime import timedelta

    if isinstance(timeout, timedelta):
        duration = timeout
    elif type(timeout) in (int, float):
        duration = timedelta(seconds=timeout)
    else:
        raise TypeError("Expected timeout in seconds or a timedelta")
    if duration <= timedelta(0):
        raise ValueError("Expected a positive timeout")
    return duration


def _read_timeout(timeout, options):
    if "read_timeout_seconds" in options:
        raise ValueError("Choose timeout or read_timeout_seconds")
    options["read_timeout_seconds"] = _duration(timeout)


class MCPClient:
    """Connect to an MCP application, script Path, SDK stdio command or HTTP URL.

    Paths and StdioServerParameters start trusted local processes. For a URL,
    bearer= sends one token and http= accepts an HTTPX client you own.
    """

    def __init__(
        self,
        target,
        *,
        timeout=None,
        progress_callback=None,
        roots=None,
        sampling_handler=None,
        bearer=None,
        http=None,
        **callbacks,
    ):
        if (bearer is not None or http is not None) and not isinstance(target, str):
            raise ValueError("HTTP options require a server URL")
        if bearer is not None and http is not None:
            raise ValueError("Choose bearer or an http client with its own headers")
        self._progress_callback = progress_callback
        self.initialize_result = None
        self._target = target
        if timeout is not None:
            _read_timeout(timeout, callbacks)
        self._callbacks = callbacks
        self._http = http
        self._bearer = bearer
        self._sampling_handler = sampling_handler
        if sampling_handler is not None:
            if not callable(sampling_handler):
                raise TypeError("Expected a callable sampling handler")
            if "sampling_callback" in callbacks:
                raise ValueError("Choose sampling_handler or sampling_callback")
            callbacks["sampling_callback"] = self._sample
        if roots is not None:
            if "list_roots_callback" in callbacks:
                raise ValueError("Choose roots or list_roots_callback")
            self._roots = roots if callable(roots) else self._root_list(roots)
            callbacks["list_roots_callback"] = self._list_roots
        self.session = None
        self._schemas = None
        self._manager = None

    async def _sample(self, context, params):
        from inspect import isawaitable

        from mcp import types

        capabilities = self._callbacks.get("sampling_capabilities")
        wants_tools = params.tools is not None or params.toolChoice is not None
        wants_context = params.includeContext not in (None, "none")
        if (
            wants_tools
            and getattr(capabilities, "tools", None) is None
            or wants_context
            and getattr(capabilities, "context", None) is None
        ):
            return types.ErrorData(
                code=types.INVALID_REQUEST, message="Unsupported sampling capability"
            )
        try:
            result = self._sampling_handler(params.messages, params, context)
            if isawaitable(result):
                result = await result
            if type(result) is str:
                return types.CreateMessageResult(
                    role="assistant",
                    model="unspecified",
                    content=types.TextContent(type="text", text=result),
                )
            if type(result) is not types.CreateMessageResult:
                raise TypeError("Return text or a CreateMessageResult")
            return result
        except Exception:  # noqa: BLE001 - callback details are private
            return types.ErrorData(code=types.INTERNAL_ERROR, message="Sampling failed")

    @staticmethod
    def _root_list(items):
        import json

        from mcp.types import Root
        from pydantic import FileUrl

        if not isinstance(items, list):
            raise TypeError("Provide a list of file URIs or MCP roots")
        roots = []
        for item in items:
            if isinstance(item, (str, FileUrl)):
                roots.append(Root(uri=item))
            elif type(item) is Root:
                # Freeze explicitly supplied JSON metadata with the URI. A later
                # mutation of an SDK object must not expand what we advertise.
                meta = json.loads(json.dumps(item.meta, allow_nan=False))
                roots.append(Root(uri=item.uri, name=item.name, _meta=meta))
            else:
                raise TypeError("Expected a file URI or MCP root")
        return roots

    async def _list_roots(self, context):
        from inspect import isawaitable

        from mcp import types

        roots = self._roots
        try:
            if callable(roots):
                items = roots(context)
                if isawaitable(items):
                    items = await items
                roots = self._root_list(items)
            return types.ListRootsResult(roots=roots)
        except Exception:  # noqa: BLE001 - never send callback details to the server
            return types.ErrorData(
                code=types.INTERNAL_ERROR, message="Cannot list roots"
            )

    @asynccontextmanager
    async def _open(self):
        import sys
        from pathlib import Path

        from mcp import ClientSession, StdioServerParameters

        target = self._target
        if isinstance(target, MCP):
            async with target._connection(**self._callbacks) as session:
                yield session
            return
        if isinstance(target, Path):
            path = target.resolve(strict=True)
            if path.suffix != ".py" or not path.is_file():
                raise ValueError("Select a trusted Python server script")
            target = StdioServerParameters(
                command=sys.executable, args=["-I", "-B", "-X", "utf8", str(path)]
            )
        if isinstance(target, StdioServerParameters):
            from mcp.client.stdio import stdio_client

            async with (
                stdio_client(target) as (reader, writer),
                ClientSession(reader, writer, **self._callbacks) as session,
            ):
                yield session
            return
        if not isinstance(target, str):
            raise TypeError("Connect to an MCP app, script Path, command or URL")
        from contextlib import nullcontext

        from mcp.client.streamable_http import streamable_http_client
        from mcp.shared._httpx_utils import create_mcp_http_client

        # A supplied client stays open. It owns its credentials and TLS policy.
        owned = nullcontext(self._http)
        if self._bearer is not None:
            owned = create_mcp_http_client(
                headers={"Authorization": f"Bearer {self._bearer}"}
            )
        async with (
            owned as http,
            streamable_http_client(target, http_client=http) as (reader, writer, _),
            ClientSession(reader, writer, **self._callbacks) as session,
        ):
            yield session

    async def complete(self, ref, argument, context_arguments=None):
        """Complete a prompt name or literal URI template using the current session."""
        from mcp import types

        session = self._connected()
        if isinstance(ref, str):
            if "{" in ref:
                ref = types.ResourceTemplateReference(type="ref/resource", uri=ref)
            else:
                ref = types.PromptReference(type="ref/prompt", name=ref)
        result = await session.complete(ref, argument, context_arguments)
        return result.completion

    async def ping(self):
        """Check the active connection with an MCP ping request."""
        from mcp.types import EmptyResult

        return isinstance(await self._connected().send_ping(), EmptyResult)

    async def __aenter__(self):
        if self._manager is not None:
            raise RuntimeError("MCP client is already connected")
        self._manager = self._open()
        try:
            self.session = await self._manager.__aenter__()
        except BaseException:
            self._manager = None
            raise
        try:
            self.initialize_result = await self.session.initialize()
        except BaseException:
            await self.__aexit__(None, None, None)
            raise
        return self

    async def __aexit__(self, *exc):
        try:
            return await self._manager.__aexit__(*exc)
        finally:
            self.session = self._schemas = self._manager = None
            self.initialize_result = None

    def _connected(self):
        if self.session is None:
            raise RuntimeError("Connect the MCP client first")
        return self.session

    async def set_logging_level(self, level):
        """Request a minimum severity on this connection only."""
        return await self._connected().set_logging_level(level)

    async def _all(self, request, field):
        from mcp.types import PaginatedRequestParams

        # Absence of an advertised list capability is an empty catalog.
        # Never suppress errors for methods that were advertised.
        kind = "resources" if field == "resourceTemplates" else field
        if getattr(self.initialize_result.capabilities, kind) is None:
            return []
        items = []
        seen = set()
        params = None
        while True:
            page = await request(params=params)
            items.extend(getattr(page, field))
            cursor = page.nextCursor
            if cursor is None:
                return items
            if cursor in seen:
                raise RuntimeError("Repeated MCP pagination cursor")
            seen.add(cursor)
            params = PaginatedRequestParams(cursor=cursor)

    async def list_tools(self):
        tools = await self._all(self._connected().list_tools, "tools")
        self._schemas = {tool.name: tool.outputSchema or {} for tool in tools}
        return tools

    async def call_tool(
        self,
        name,
        arguments=None,
        *,
        raise_on_error=True,
        timeout=None,
        **options,
    ):
        from types import SimpleNamespace

        if self._schemas is None:
            await self.list_tools()
        if timeout is not None:
            _read_timeout(timeout, options)
        options.setdefault("progress_callback", self._progress_callback)
        from mcp.shared.exceptions import McpError

        try:
            reply = await self.session.call_tool(name, arguments, **options)
        except McpError as exc:
            # Only annotate an SDK read deadline, never an error returned by
            # the handler or a remote server with a coincidentally equal code.
            if exc.error.code != 408 or not isinstance(exc.__context__, TimeoutError):
                raise
            detail = exc.error.model_copy(
                update={
                    "message": f"Tool response timed out. Outcome unknown. {exc.error.message}"
                }
            )
            raise McpError(detail) from exc
        if reply.isError and raise_on_error:
            error = MCP.Error
            if (
                isinstance(self._target, MCP)
                and (reply.meta or {}).get("hug/error") == "invalid_arguments"
            ):
                error = MCP.InvalidArguments
            raise error(
                next(
                    (part.text for part in reply.content if part.type == "text"),
                    "Tool failed",
                )
            )
        value = reply.structuredContent
        root = schema = self._schemas.get(name, {})
        hints = (reply.meta or {}).get("fastmcp")
        wrapped = isinstance(hints, dict) and hints.get("wrap_result") is True
        if (
            not reply.isError
            and (schema.get("x-fastmcp-wrap-result") or (not schema and wrapped))
            and isinstance(value, dict)
            and value.keys() == {"result"}
        ):
            value = value["result"]
            schema = schema.get("properties", {}).get("result")
        return SimpleNamespace(
            meta=reply.meta,
            data=_data(value, schema, root),
            is_error=reply.isError,
            structured_content=reply.structuredContent,
            content=reply.content,
            raw=reply,
        )

    async def list_resources(self):
        return await self._all(self._connected().list_resources, "resources")

    async def list_resource_templates(self):
        return await self._all(
            self._connected().list_resource_templates, "resourceTemplates"
        )

    async def read_resource(self, uri):
        from pydantic import AnyUrl

        try:
            address = AnyUrl(uri)
        except ValueError:
            raise ValueError("Provided resource URI is invalid") from None
        return (await self._connected().read_resource(address)).contents

    async def list_prompts(self):
        return await self._all(self._connected().list_prompts, "prompts")

    @staticmethod
    def _prompt_scalar(value):
        """Serialize known scalars and explicitly declared public record fields."""
        from dataclasses import is_dataclass
        from datetime import date, datetime, time, timedelta
        from uuid import UUID

        from pydantic_core import PydanticSerializationError, to_jsonable_python

        if any(type(value) is kind for kind in (date, datetime, time, timedelta, UUID)):
            return to_jsonable_python(value)
        if is_dataclass(type(value)):
            from ._projection import ProjectionError, compile_result

            try:
                return compile_result(type(value))(value)
            except ProjectionError:
                raise PydanticSerializationError(
                    "Unable to serialize prompt argument"
                ) from None
        raise PydanticSerializationError("Unable to serialize prompt argument")

    async def get_prompt(self, name, arguments=None):
        import json

        if arguments is not None:
            arguments = {
                key: value
                if isinstance(value, str)
                else json.dumps(
                    value,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    allow_nan=False,
                    default=self._prompt_scalar,
                )
                for key, value in arguments.items()
            }
        return await self._connected().get_prompt(name, arguments)
