"""Explicit module-level adapters over the public Group and TestClient contracts."""

import inspect
import json
import mimetypes
import re
import sys
from contextvars import ContextVar
from pathlib import Path
from urllib.parse import unquote, unquote_plus

from ._local import Request, call
from ._projection import compile_result
from ._registry import Group, _extend, _status_code, _versions, bindings
from ._response import FileResponse, _download

_starting = ContextVar("hug_starting", default=False)


def _middleware(namespace, hook, *, generator=False, response_function=False):
    if _starting.get():
        raise ValueError("Register middleware at module scope before startup.")
    if type(hook).__module__ == "falcon_require_https.middleware":
        raise TypeError(
            "Enforce HTTPS at the trusted proxy or ASGI boundary. Falcon RequireHTTPS trusts forwarded headers."
        )
    from ._hooks import Hook
    from .middleware import CORSMiddleware

    if isinstance(hook, CORSMiddleware) and any(
        isinstance(existing.source, CORSMiddleware)
        and hook.origins & existing.source.origins
        for existing in namespace.get("__hug_middleware__", ())
    ):
        raise ValueError("Register each origin with only one CORSMiddleware.")
    prepared = Hook(hook, generator=generator, response_function=response_function)
    namespace.setdefault("__hug_middleware__", []).append(prepared)


class API:
    def __init__(self, name):
        self.name = name
        self.module = sys.modules.get(name)
        self.group = Group(title=name, docs=False)
        self.http = self

    def add_middleware(self, middleware):
        if self.module is None:
            raise ValueError("Build API(__name__) in the declaring module.")
        _middleware(vars(self.module), middleware)

    def cli(self, argv=None):
        return self.group.main(argv)


class Object:
    def cli(self, fn):
        fn.__hug_method__ = ("cli", fn.__name__)
        return fn

    def get(self, path):
        def register(fn):
            fn.__hug_method__ = ("get", path)
            return fn

        return register

    def __call__(self, *, name, api, version="1.0"):
        def register(cls):
            if api.name != name:
                raise ValueError("Use the API name as the object name.")
            api.group.version = version
            instance = cls()
            for key, method in vars(cls).items():
                if spec := getattr(method, "__hug_method__", None):
                    kind, label = spec
                    getattr(api.group, kind)(label)(getattr(instance, key))
                    if kind == "cli":
                        method.__hug_object_group__ = api.group
                    if kind == "get" and api.module is not None:
                        _extend(vars(api.module), list(bindings(api.group)[-1:]))
            return cls

        return register


object_routes = Object()


def extend_api(*, prefix="", sub_command=None):
    from dataclasses import replace

    from ._registry import _prefix

    prefix = _prefix(prefix)
    namespace = sys._getframe(1).f_globals

    def include(fn):
        modules = tuple(fn())
        if any(
            vars(m).get("__hug_lifespans__")
            or vars(m).get("__hug_middleware__")
            or vars(m).get("__hug_fallbacks__")
            for m in modules
        ):
            raise ValueError(
                "Mount a Group to preserve application resources and middleware."
            )
        entries = [entry for m in modules for entry in bindings(m)]
        if sub_command is not None:
            child = Group(name=sub_command, docs=False)
            commands = [entry for entry in entries if entry.kind == "cli"]
            if not commands:
                raise ValueError("sub_command requires at least one CLI command.")
            child._add(commands)
        _extend(
            namespace,
            [
                replace(
                    entry,
                    name=prefix + entry.name,
                    context_parents=entry.context_parents
                    + (m.__name__, namespace["__name__"]),
                )
                if entry.http
                else entry
                for m in modules
                for entry in bindings(m)
                if sub_command is None or entry.kind != "cli"
            ]
            + (list(bindings(child)) if sub_command is not None else []),
        )
        return fn

    return include


def _route(kind, prefix):
    if not prefix.startswith("/") or "//" in prefix:
        raise ValueError("Choose an absolute local prefix.")

    def register(fn):
        routes = vars(sys.modules[fn.__module__]).setdefault("__hug_fallbacks__", {})
        if prefix in routes:
            raise ValueError("Duplicate fallback prefix.")
        routes[prefix] = (kind, fn)
        return fn

    return register


def _handler_versions(versions):
    selected = _versions(versions)
    if selected is None:
        return (None,)
    if len(set(selected)) != len(selected):
        raise ValueError("Choose distinct handler versions.")
    return selected


def not_found(*, versions=None):
    selected = _handler_versions(None if versions is any else versions)

    def register(fn):
        routes = vars(sys.modules[fn.__module__]).setdefault("__hug_fallbacks__", {})
        kind, handlers = routes.get("/", ("missing", {}))
        if kind != "missing" or handlers.keys() & set(selected):
            raise ValueError("Duplicate fallback prefix or version.")
        routes["/"] = (kind, handlers | dict.fromkeys(selected, fn))
        return fn

    return register


def sink(prefix):
    return _route("sink", prefix.rstrip("/") or "/")


def static(prefix):
    return _route("static", prefix.rstrip("/") or "/")


def fallback(app, path, pairs, default_version, prefixes, unavailable, source):

    routes = vars(app).get("__hug_fallbacks__", {})
    target = path
    path = unquote(path.partition("?")[0], errors="strict")
    for prefix in sorted(routes, key=len, reverse=True):
        kind, fn = routes[prefix]
        if unavailable is not None and kind != "missing":
            continue
        if prefix != "/" and not (path == prefix or path.startswith(prefix + "/")):
            continue
        if kind == "static":
            parts = path[len(prefix.rstrip("/")) + 1 :].split("/")
            if any(
                not part
                or part.startswith(".")
                or "\\" in part
                or ":" in part
                or "\x00" in part
                for part in parts
            ):
                return None
            for root in call(fn):
                root = Path(root).resolve(strict=True)
                source = root.joinpath(*parts).resolve()
                if source.is_relative_to(root) and source.is_file():
                    response = _download(FileResponse(source), 200)
                    media = (
                        mimetypes.guess_type(source)[0] or "application/octet-stream"
                    )
                    return (
                        200,
                        [
                            ("content-type", media),
                            ("x-content-type-options", "nosniff"),
                        ],
                        response.body,
                    )
            return None
        version = None
        if kind == "missing":
            handlers = fn
            if unavailable is not None:
                version = unavailable
            elif handlers.keys() != {None}:
                raw, _, query = target.partition("?")
                values, _, _ = _selectors(query, pairs)
                # A mount can itself contain a literal version-like segment.
                mount = next((p for p in prefixes if raw.startswith(p + "/")), "")
                segment = raw[len(mount) + 1 :].partition("/")[0]
                if re.fullmatch(r"v[0-9]+", segment):
                    values.append(segment[1:])
                if values:
                    try:
                        version = int(_selected_version(values))
                    except ValueError:
                        return 400, [], b""
                else:
                    version = default_version
            fn = handlers.get(version, handlers.get(None))
            if fn is None:
                return None
        params = inspect.signature(fn).parameters
        inputs = {}
        if "request" in params:
            request = Request(path, pairs, source)
            request.method = "GET"
            inputs["request"] = request
        if kind == "missing" and "api_version" in params:
            inputs["api_version"] = version
        value = call(fn, **inputs)
        public = compile_result(inspect.signature(fn).return_annotation)(value)
        body = json.dumps(public, allow_nan=False).encode()
        if len(body) > 65536:
            raise ValueError("Fallback response exceeds 64 KiB.")
        return (
            404 if kind == "missing" else 200,
            [("content-type", "application/json")],
            body,
        )
    return None


def _route_rank(template, path):
    """Prefer a literal segment over a capture at the same position."""
    parts = template.split("/")
    segments = path.split("/")
    if len(parts) != len(segments):
        return None
    rank = []
    for part, segment in zip(parts, segments):
        capture = part.startswith("{")
        if (capture and not segment) or (not capture and part != segment):
            return None
        rank.append(not capture)
    return tuple(rank)


def _selectors(query, pairs):
    values = [v for k, v in pairs if k.lower() == "x-api-version"]
    keep = []
    has_selector = False
    for pair in query.split("&"):
        key, _, value = pair.partition("=")
        if unquote_plus(key) == "api_version":
            has_selector = True
            values.append(unquote_plus(value))
        else:
            keep.append(pair)
    cleaned = "&".join(keep)
    suffix = "?" + cleaned if cleaned else ""
    return values, has_selector, suffix


def _selected_version(values):
    if len(set(values)) != 1 or not re.fullmatch("0|[1-9][0-9]{0,8}", values[0]):
        raise ValueError("Conflicting or invalid API versions.")
    return values[0]


def version_path(target, pairs, default, entries, method, ordinary) -> str | int | None:
    """Return the target, an unavailable version number or None for an unsafe rewrite."""
    path, _, query = target.partition("?")
    values, has_selector, suffix = _selectors(query, pairs)
    owner = "get" if method == "head" else method
    explicit = []
    implicit = []
    for entry in entries:
        if entry.kind not in (method, owner):
            continue
        prefix = entry.version_prefix
        if not path.startswith(prefix + "/"):
            continue
        tail = path[len(prefix) :]
        rank = _route_rank(prefix + entry.version_route, path)
        if rank is not None:
            implicit.append((entry, rank))
        segment, slash, rest = tail[1:].partition("/")
        if (
            slash
            and re.fullmatch(r"v[0-9]+", segment)
            and _route_rank(entry.version_route, "/" + rest) is not None
        ):
            explicit.append((entry, segment[1:]))

    def ordinary_owner(raw, minimum=()):
        # Only the winning template can disqualify an encoded spelling.
        # A less specific route may happen to contain the decoded value
        # as a literal in a later segment.
        decoded = unquote(raw)
        best = minimum
        chosen = None
        exact_method = False
        for verb, template, inputs in ordinary:
            if verb not in (method, owner):
                continue
            rank = _route_rank(template, decoded)
            if rank and (
                rank > best
                or (chosen and rank == best and verb == method and not exact_method)
            ):
                # HEAD falls back to GET only when no explicit HEAD owns
                # the same path. Registration or hash order cannot decide.
                chosen = (template, inputs)
                best = rank
                exact_method = verb == method
        if chosen and _route_rank(chosen[0], raw) is None:
            raise ValueError("Use the literal operation path.")
        return chosen

    def ordinary_target(winner, *, use_default=False):
        # A False registration accepts the bare route, never a requested
        # version. Numeric zero is a distinct, explicitly published URL.
        inputs = winner[1]
        if inputs is None:
            return (
                int(_selected_version(values)) if values and not use_default else target
            )
        return target if inputs[0] else path + suffix

    # A concrete versioned registration owns its URL even if a broader
    # capture in another group could consume it as an implicit spelling.
    if explicit:
        exact = [
            (_route_rank(entry.name, path), number)
            for entry, number in explicit
            if str(entry.version) == number
        ]
        winner = ordinary_owner(path, max(exact)[0] if exact else ())
        if winner:
            if winner[1] is None and not exact:
                # A broad unversioned-only capture must not turn a retired
                # version into a successful call. Keep literal vN paths.
                parts = winner[0].split("/")
                retired = [
                    number
                    for entry, number in explicit
                    if parts[len(entry.version_prefix.split("/"))].startswith("{")
                ]
                if retired:
                    return int(_selected_version(values + retired))
            return ordinary_target(winner)
        if exact:
            values.append(max(exact)[1])
        else:
            values.extend(number for _, number in explicit)
    elif not implicit:
        # No versioned operation competes here. An ordinary header is
        # application data and need not be a numeric API version.
        if not values:
            return target
        winner = ordinary_owner(path)
        return ordinary_target(winner) if winner else target
    elif values:
        winner = ordinary_owner(path, max(rank for _, rank in implicit))
        if winner:
            if winner[1] is None:
                return ordinary_target(winner)
            query_input, header_input = winner[1]
            if query_input:
                return target
            if header_input or not has_selector:
                return path + suffix
    use_default = not values and default is not None
    if use_default:
        values.append(str(default))
    if not values:
        return target
    _selected_version(values)
    if explicit:
        return path + suffix
    selected = [
        (entry, rank) for entry, rank in implicit if str(entry.version) == values[0]
    ]
    best = max(rank for _, rank in selected or implicit)
    winner = ordinary_owner(path, () if use_default and not selected else best)
    if winner:
        return ordinary_target(winner, use_default=use_default)
    if not selected:
        # An integer signals an unavailable version of a known operation.
        # Never dispatch the unversioned spelling to a sibling operation.
        return int(values[0])
    prefixes = {entry.version_prefix for entry, rank in selected if rank == best}
    if len(prefixes) != 1:
        raise ValueError("Ambiguous version mount. Use an explicit version path.")
    prefix = prefixes.pop()
    rewritten = prefix + "/v" + values[0] + path[len(prefix) :]
    index = len(prefix.split("/"))
    published_rank = best[:index] + (True,) + best[index:]
    # Do not redirect into a different operation, including a version
    # under a mount whose prefix itself looks like a version segment.
    if ordinary_owner(rewritten, published_rank):
        return None
    for entry in entries:
        if entry.kind in (method, owner) and entry.version_prefix != prefix:
            rank = _route_rank(entry.name, rewritten)
            if rank and rank > published_rank:
                return None
    return rewritten + suffix


def _exception_types(types, *, allow_empty=False):
    if not isinstance(types, (list, tuple)):
        types = (types,)
    if (
        (not types and not allow_empty)
        or len(types) > 100
        or not all(
            isinstance(cls, type) and issubclass(cls, Exception) for cls in types
        )
    ):
        raise ValueError("Choose up to 100 Exception classes.")
    if len(set(types)) != len(types):
        raise ValueError("Choose distinct Exception classes.")
    return tuple(types)


def exception(
    error=inspect.Parameter.empty,
    *,
    exceptions=inspect.Parameter.empty,
    exclude=(),
    versions=None,
    status=500,
):
    """Map application exceptions to a public failure on the selected HTTP versions."""
    if exceptions is not inspect.Parameter.empty:
        if error is not inspect.Parameter.empty:
            raise TypeError("Choose error or exceptions.")
        error = exceptions
    errors = _exception_types(Exception if error is inspect.Parameter.empty else error)
    excluded = _exception_types(exclude, allow_empty=True)
    selected = _handler_versions(versions)
    status = _status_code(status)
    if type(status) is not int or not 400 <= status <= 599:
        raise ValueError("Choose a failure status.")
    namespace = sys._getframe(1).f_globals

    def register(fn):
        table = namespace.setdefault("__hug_exceptions__", {})
        for version in selected:
            for cls in errors:
                if cls in table.get(version, {}):
                    raise ValueError(
                        f"Duplicate exception handler for {cls.__name__} at version {version}. Register each class only once per version."
                    )
        guidance = (
            "Use a synchronous HTTP exception handler with an inspectable signature. "
            "Accept no arguments, a required positional parameter named error, or a parameter named exception."
        )
        try:
            params = tuple(inspect.signature(fn).parameters.values())
        except (TypeError, ValueError):
            raise TypeError(guidance) from None
        if (
            inspect.iscoroutinefunction(fn)
            or inspect.iscoroutinefunction(fn.__call__)
            or len(params) > 1
        ):
            raise TypeError(guidance)
        if not params:

            def invoke(error):
                return fn()
        else:
            param = params[0]
            positional = param.kind in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
            # Never bind a private exception to a legacy request input.
            if (
                param.name == "exception"
                and param.kind == inspect.Parameter.KEYWORD_ONLY
            ):

                def invoke(error):
                    return fn(exception=error)
            elif positional and (
                param.name == "exception"
                or (param.name == "error" and param.default is inspect.Parameter.empty)
            ):
                invoke = fn
            else:
                raise TypeError(guidance)
        for version in selected:
            table.setdefault(version, {}).update(
                dict.fromkeys(errors, (status, invoke, excluded))
            )
        return fn

    return register


def _handler(table, error):
    from ._errors import Busy, InputError

    if isinstance(error, (PermissionError, Busy, InputError)):
        return None
    for cls in type(error).__mro__:
        if cls in table:
            status, fn, excluded = table[cls]
            if not isinstance(error, excluded):
                return status, fn
    return None


def handle_error(selected, error):
    from ._response import Response

    status, fn = selected
    value = fn(error)
    if inspect.isawaitable(value):
        if inspect.iscoroutine(value):
            value.close()
        raise TypeError("Use a synchronous HTTP exception handler.")
    return Response(value, status=status)


def _hook_namespace(api):
    from types import ModuleType

    if api is None:
        return sys._getframe(2).f_globals
    if isinstance(api, API):
        api = api.module
    if isinstance(api, str):
        api = sys.modules.get(api)
    if not isinstance(api, ModuleType):
        raise TypeError("Register middleware on a loaded module or its hug.API.")
    return vars(api)


def request_middleware(api=None):
    namespace = _hook_namespace(api)

    def register(fn):
        from types import SimpleNamespace

        _middleware(namespace, SimpleNamespace(process_request=fn))
        return fn

    return register


def response_middleware(api=None):
    namespace = _hook_namespace(api)

    def register(fn):
        from types import SimpleNamespace

        _middleware(
            namespace, SimpleNamespace(process_response=fn), response_function=True
        )
        return fn

    return register


def reqresp_middleware(api=None):
    namespace = _hook_namespace(api)

    def register(fn):
        _middleware(namespace, fn, generator=True)
        return fn

    return register


def middleware_class(api=None):
    namespace = _hook_namespace(api)

    def register(cls):
        if not isinstance(cls, type):
            raise TypeError("Decorate a middleware class.")
        _middleware(namespace, cls())
        return cls

    return register


def error_boundary(function, binding):
    """Only an exception from the application body can become a declared failure."""
    from functools import wraps

    from ._registry import _HTTP
    from ._response import compile_response

    stream = binding and binding.kind == "stream"
    if not binding or (not stream and binding.kind not in _HTTP):
        return None, None
    tables = getattr(function, "__globals__", {}).get("__hug_exceptions__", {})
    table = tables.get(binding.version, tables.get(None, {}))
    code = getattr(function, "__code__", None)

    def propagate(error):
        if stream:
            from ._errors import InputError

            if type(error) is not InputError:
                return False
            selected = True
        else:
            selected = _handler(table, error)
            if selected is None:
                return None
        frame = error.__traceback__
        while frame:
            if frame.tb_frame.f_code is code:
                return selected
            frame = frame.tb_next
        return False

    def wrap(handler):
        @wraps(handler)
        def respond(*args, **kwargs):
            try:
                return handler(*args, **kwargs)
            except Exception as error:
                selected = propagate(error)
                if not selected:
                    raise
                response = handle_error(selected, error)
                return compile_response(inspect.Signature.empty, None, None, None)(
                    response, (), {}
                )

        return respond

    return propagate, None if stream else wrap


def default_output_format(
    content_type="application/json",
    apply_globally=False,
    api=None,
    cli=False,
    http=True,
):
    """Set a module HTTP formatter before registering operations."""
    from .output_format import content_type as media

    if apply_globally or api is not None or cli or not http:
        raise ValueError(
            "Declare the default in its HTTP module. Use output= on individual commands."
        )
    namespace = sys._getframe(1).f_globals

    def register(fn):
        if (
            "__hug_output__" in namespace
            or namespace.get("__hug_bindings__")
            or namespace.get("__hug_group_entries__")
        ):
            raise ValueError("Declare a single HTTP output default before routes.")
        formatter = media(content_type)(fn)
        namespace["__hug_output__"] = formatter
        return formatter

    return register


def default_input_format(
    content_type="application/json", apply_globally=False, api=None
):
    """Register an explicit, module-scoped decoder for an additional request medium."""
    from ._response import validate_declarations

    validate_declarations(200, content_type, {})
    if (
        apply_globally
        or api is not None
        or ";" in content_type
        or content_type.lower()
        in (
            "application/json",
            "multipart/form-data",
            "application/x-www-form-urlencoded",
        )
    ):
        raise ValueError(
            "Use a distinct module-local media type. Built-in decoders cannot be replaced."
        )
    namespace = sys._getframe(1).f_globals

    def register(fn):
        table = namespace.setdefault("__hug_inputs__", {})
        if content_type.lower() in table or inspect.iscoroutinefunction(fn):
            raise ValueError("Choose one synchronous decoder per media type.")
        table[content_type.lower()] = fn
        return fn

    return register
