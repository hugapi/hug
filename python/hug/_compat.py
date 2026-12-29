"""Explicit module-level adapters over the public Group and TestClient contracts."""

import inspect
import json
import mimetypes
import re
import sys
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode

from ._local import Request, call
from ._projection import compile_result
from ._registry import Group, _extend, bindings
from ._response import FileResponse, _download


class API:
    def __init__(self, name):
        self.name = name
        self.module = sys.modules.get(name)
        self.group = Group(title=name, docs=False)
        self.http = self

    def add_middleware(self, middleware):
        if self.module is None:
            raise ValueError("Build API(__name__) in the declaring module.")
        vars(self.module).setdefault("__hug_middleware__", []).append(middleware)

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
            return cls

        return register


object_routes = Object()


def extend_api():
    namespace = sys._getframe(1).f_globals

    def include(fn):
        modules = tuple(fn())
        if any(
            vars(m).get("__hug_lifespans__") or vars(m).get("__hug_middleware__")
            for m in modules
        ):
            raise ValueError(
                "Mount a Group to preserve application resources and middleware."
            )
        _extend(namespace, [entry for m in modules for entry in bindings(m)])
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


def not_found():
    return _route("missing", "/")


def sink(prefix):
    return _route("sink", prefix.rstrip("/"))


def static(prefix):
    return _route("static", prefix.rstrip("/"))


def fallback(app, path, pairs):
    routes = vars(app).get("__hug_fallbacks__", {})
    path = unquote(path.partition("?")[0], errors="strict")
    for prefix in sorted(routes, key=len, reverse=True):
        kind, fn = routes[prefix]
        if prefix != "/" and not (path == prefix or path.startswith(prefix + "/")):
            continue
        if kind == "static":
            parts = path[len(prefix) + 1 :].split("/")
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
        params = inspect.signature(fn).parameters
        value = call(
            fn, **({"request": Request(path, pairs)} if "request" in params else {})
        )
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


def version_path(target, pairs, default=None):
    path, _, query = target.partition("?")
    params = parse_qsl(query, keep_blank_values=True, max_num_fields=256)
    values = [v for k, v in pairs if k.lower() == "x-api-version"]
    values.extend(v for k, v in params if k == "api_version")
    match = re.match(r"^/v([0-9]+)(?:/|$)", path)
    if match:
        values.append(match[1])
    if not values and default is not None:
        values.append(str(default))
    if not values:
        return target
    if len(set(values)) != 1 or not re.fullmatch("[0-9]{1,9}", values[0]):
        raise ValueError("Conflicting or invalid API versions.")
    query = urlencode([(k, v) for k, v in params if k != "api_version"])
    return (path if match else "/v" + values[0] + path) + ("?" + query if query else "")


def exception(error, *, status=500):
    """Map one application exception type to an explicit public HTTP failure."""
    if not issubclass(error, Exception) or not 400 <= status <= 599:
        raise ValueError("Choose an Exception and a failure status.")
    namespace = sys._getframe(1).f_globals

    def register(fn):
        table = namespace.setdefault("__hug_exceptions__", {})
        if error in table:
            raise ValueError("Duplicate exception handler.")
        table[error] = (status, fn)
        return fn

    return register


def handle_error(function, error):
    from ._errors import Busy, InputError
    from ._response import Response

    if isinstance(error, (PermissionError, Busy, InputError)):
        raise error
    table = getattr(function, "__globals__", {}).get("__hug_exceptions__", {})
    for cls in type(error).__mro__:
        if cls in table:
            status, fn = table[cls]
            value = fn(error)
            if inspect.isawaitable(value):
                if inspect.iscoroutine(value):
                    value.close()
                raise TypeError("Use a synchronous HTTP exception handler.")
            return Response(value, status=status)
    raise error


def request_middleware():
    namespace = sys._getframe(1).f_globals

    def register(fn):
        from types import SimpleNamespace

        namespace.setdefault("__hug_middleware__", []).append(
            SimpleNamespace(process_request=fn)
        )
        return fn

    return register


def response_middleware():
    namespace = sys._getframe(1).f_globals

    def register(fn):
        from types import SimpleNamespace

        namespace.setdefault("__hug_middleware__", []).append(
            SimpleNamespace(process_response=fn)
        )
        return fn

    return register
