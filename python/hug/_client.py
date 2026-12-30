"""In-process tests of trusted applications on the native HTTP router."""

import json as _json
from contextlib import ExitStack
from dataclasses import dataclass
from email.message import Message
from urllib.parse import urlencode

_MISSING = object()


@dataclass(frozen=True)
class TestResponse:
    status_code: int
    headers: Message
    content: bytes

    @property
    def text(self):
        return self.content.decode(self.headers.get_content_charset() or "utf-8")

    def json(self):
        return _json.loads(self.content)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise ValueError(f"HTTP {self.status_code}")


def _migration_issue(entry, sig):
    """Reserve incompatible fixed routes. Never expose secrets as public fields."""
    from ._signatures import _sensitive

    if entry.kind not in ("post", "get") or "{" in entry.name:
        return None
    hints = [
        p.annotation for p in sig.parameters.values() if p.name not in entry.provide
    ]
    if any(
        _sensitive(name)
        and name not in entry.provide
        and not name.startswith("_")
        and not getattr(p.annotation, "directive", False)
        for name, p in sig.parameters.items()
    ):
        return "Use an explicit credential verifier instead of public secret inputs."
    from ._marshmallow import UnsupportedSchema, is_schema, plan

    for hint in hints:
        if is_schema(hint):
            try:
                plan(hint, output=False)
            except UnsupportedSchema as exc:
                return str(exc)
    return None


def check_served_validation(entry):
    if entry.raise_on_invalid:
        raise ValueError(
            f"{entry.name}: raise_on_invalid=True is for hug.test only. Omit it on served routes."
        )


def _header_lists(routes):
    """Only declared list-valued headers can be combined for middleware."""
    for kind, path, plan, *_ in routes:
        locations = getattr(plan[0], "__hug_http_inputs__", {})
        names = {
            locations[field][1].lower()
            for field, field_kind, *_ in plan[3]
            if field_kind in ("strings", "integers", "floats", "booleans")
            and field in locations
            and locations[field][0] == "header"
        }
        yield kind.upper(), path, names


def _combine_headers(request, pairs, routes):
    from ._compat import _route_rank

    _, allowed = max(
        (
            (rank, names)
            for method, path, names in routes
            if request.method == method and (rank := _route_rank(path, request.path))
        ),
        default=((), set()),
    )
    combined = {}
    for key, value in pairs:
        name = key.lower()
        if name in combined:
            if name not in allowed:
                return False
            value = combined[name] + ", " + value
        combined[name] = value
    request.headers = combined
    return True


def _preflight(app, request, operation, content):
    """Match the most specific registered path without invoking a handler."""
    from ._compat import _route_rank
    from ._registry import _HTTP, bindings
    from .middleware import CORSMiddleware

    policies = [
        hook.source
        for hook in vars(app).get("__hug_middleware__", ())
        if isinstance(hook.source, CORSMiddleware)
        and request.get_header("origin") in hook.source.origins
    ]
    asked = {
        name.strip().lower()
        for name in request.get_header("access-control-request-headers", "").split(",")
        if name.strip()
    }
    if (
        content
        or request.get_header("host", "127.0.0.1:0") != "127.0.0.1:0"
        or not policies
        or any(asked - policy.allow_headers for policy in policies)
    ):
        return TestResponse(403, Message(), b"")
    # A literal path of another method can shadow a capture. Match the
    # winning path first, then check the requested method on that path.
    best = ()
    methods = set()
    for entry in bindings(app):
        if not entry.http:
            continue
        rank = _route_rank(entry.name, request.path)
        if rank is None or rank < best:
            continue
        if rank > best:
            best = rank
            methods.clear()
        if entry.http_kind in _HTTP:
            methods.add(entry.http_kind.upper())
            if entry.auto_head and entry.kind == "get":
                methods.add("HEAD")
    if operation not in methods:
        return TestResponse(403, Message(), b"")
    if request._legacy is not None:
        response = TestResponse(200, Message(), b"")
        response.headers["content-type"] = "application/json"
        response.headers["Allow"] = ", ".join(sorted(methods | {"OPTIONS"}))
        operation = response.headers["Allow"]
    else:
        response = TestResponse(204, Message(), b"")
    response.headers["Access-Control-Allow-Methods"] = operation
    if asked:
        response.headers["Access-Control-Allow-Headers"] = ", ".join(sorted(asked))
    return response


def _migration_response(app, scheme, route, pairs, preflight, content):
    """Reject a reserved route without parsing its body or invoking user code."""
    import re

    from ._local import Request, _LegacyState
    from ._response import _TOKEN
    from .authentication import _Challenge, _credentials
    from .middleware import CORSMiddleware

    fields = Message()
    fields["content-type"] = "application/json; charset=utf-8"
    fields["cache-control"] = "no-store"
    # This precedes native binding. Keep the ASGI budget and allow HTAB
    # in field values, as the native parser does.
    if (
        len(pairs) > 100
        or any(not isinstance(v, str) for _, v in pairs)
        or sum(len(k) + len(v) for k, v in pairs) > 16384
        or any(
            not re.fullmatch(_TOKEN, k) or not re.fullmatch(r"[ -~\t]*", v)
            for k, v in pairs
        )
    ):
        return TestResponse(400, fields, b"")
    request = Request(route[1], pairs)
    request._legacy = _LegacyState()
    request.method = "OPTIONS" if preflight is not None else route[0]
    if len(request.headers) != len(pairs) or (
        scheme == "api_key" and "authorization" in request.headers
    ):
        return TestResponse(400, fields, b"")
    if request.get_header("host", "127.0.0.1:0") != "127.0.0.1:0":
        return TestResponse(403, fields, b"")
    # Apply only the built-in allowlist. Custom hooks and subclasses may
    # depend on application context and cannot run for a reserved route.
    origin = request.get_header("origin")
    cors = [
        hook.source
        for hook in vars(app).get("__hug_middleware__", ())
        if type(hook.source) is CORSMiddleware and origin in hook.source.origins
    ]
    if origin not in (None, "http://127.0.0.1:0") and not cors:
        return TestResponse(403, fields, b"")

    if preflight is not None:
        if not cors:
            return TestResponse(403, fields, b"")
        response = _preflight(app, request, preflight, content)
        if response.status_code == 200:
            CORSMiddleware.process_response(cors[0], request, response)
        return response

    response = TestResponse(
        501, fields, b'{"error":"This operation requires migration."}'
    )
    if scheme:
        try:
            _credentials(scheme, request)
        except _Challenge as error:
            failure, fields["www-authenticate"] = error.response()
            response = TestResponse(401, fields, _json.dumps(failure).encode())
    for hook in cors:
        CORSMiddleware.process_response(hook, request, response)
    return response


def _unavailable(*args, **kwargs):
    raise PermissionError("Route requires migration.")


def _routes(app, bridge, version_inputs=None):
    from . import _worker
    from ._registry import bindings
    from ._signatures import signature

    plans = []
    entries = bindings(app)
    destinations = tuple(e for e in entries if e.kind == "page")
    for entry in entries:
        if not entry.http:
            continue
        fn = entry.function
        sig = signature(fn, entry)
        issue = (
            _migration_issue(entry, sig)
            if getattr(bridge, "legacy_http", False)
            else None
        )
        if issue:
            if vars(app).get("__hug_docs__"):
                raise ValueError(f"{entry.name}: {issue}")
            from ._local import raw
            from .authentication import _first_scheme

            key = (entry.kind.upper(), entry.name)
            bridge.issues[key] = issue
            bridge.migration_auth[key] = _first_scheme(raw(fn), entry)
            # Keep the path in the native router for overlap, method and
            # fallback checks. Alternative spellings cannot reach the handler.
            plan = (_unavailable, fn.__name__, "Migration required", [])
        else:
            plan = _worker._handler(
                fn,
                sig,
                "dev",
                entry,
                bridge,
                destinations=destinations,
                telemetry=vars(app).get("__hug_telemetry__"),
            )
        if version_inputs is not None and entry.version is None:
            # A name alone cannot distinguish query controls from body,
            # path or directive inputs. Preserve the native binding source.
            query = ("query", "api_version") in entry.inputs.values() or (
                entry.kind in ("get", "head", "delete", "options", "stream", "page")
                and "{api_version}" not in entry.name
                and "api_version" not in entry.inputs
                and any(field[0] == "api_version" for field in plan[3])
            )
            header = any(
                source == "header" and key.lower() == "x-api-version"
                for source, key in entry.inputs.values()
            )
            if entry.unversioned_only and (query or header):
                raise ValueError("Keep API selectors out of versions=False operations.")
            version_inputs[entry.kind, entry.name] = (
                None if entry.unversioned_only else (query, header)
            )
            if entry.kind == "get" and entry.auto_head:
                version_inputs.setdefault(
                    ("head", entry.name), version_inputs["get", entry.name]
                )
        plans.append((entry, plan))
    return _worker._http_routes(app, plans, bridge)


def _query(params):
    pairs = params.items() if hasattr(params, "items") else params
    for key, value in pairs:
        for item in value if isinstance(value, (list, tuple)) else (value,):
            if item is not None:
                yield key, str(item).lower() if type(item) is bool else item


def _multipart(data, files):
    """Encode ordered test parts without an HTTP client dependency."""
    import secrets

    boundary = secrets.token_hex(24)
    body = bytearray()

    def parameter(value):
        if not isinstance(value, str) or not value.isprintable():
            raise ValueError("Use a printable multipart name.")
        return value.replace('"', "%22").replace("\\", "%5C")

    def part(name, value, filename=None, media=None):
        if hasattr(value, "read"):
            value = value.read()
        if isinstance(value, str):
            value = value.encode()
        if not isinstance(value, bytes):
            raise TypeError("Supply bytes, text or a readable file.")
        head = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{parameter(name)}"'
        )
        if filename is not None:
            head += f'; filename="{parameter(filename)}"'
        if media is not None:
            if (
                not isinstance(media, str)
                or not media.isascii()
                or not media.isprintable()
            ):
                raise ValueError("Use a printable ASCII multipart content type.")
            head += "\r\nContent-Type: " + media
        body.extend((head + "\r\n\r\n").encode())
        body.extend(value)
        body.extend(b"\r\n")

    for key, value in _query(data or ()):
        part(key, value if isinstance(value, bytes) else str(value))
    for key, value in files.items() if hasattr(files, "items") else files:
        if isinstance(value, tuple):
            if len(value) not in (2, 3):
                raise ValueError(
                    "Supply (filename, data) or (filename, data, content_type)."
                )
            filename, value, *mime = value
            media = mime[0] if mime else None
        else:
            from pathlib import Path

            filename = Path(str(getattr(value, "name", "upload"))).name
            media = None
        part(key, value, filename, media)
    body.extend(f"--{boundary}--\r\n".encode())
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def application(app):
    from ._compat import API

    return (app.module or app.group) if isinstance(app, API) else app


def _legacy_http(status, fields, body):
    """Format the public wire representation after projection and validation."""
    if (
        status in (301, 302, 303, 307, 308)
        and not body
        and "location" in fields
        and "content-type" not in fields
    ):
        fields["content-type"] = "application/json; charset=utf-8"
    if fields.get("content-type") not in (
        "application/json",
        "application/json; charset=utf-8",
    ):
        return body
    fields.replace_header("content-type", "application/json; charset=utf-8")
    if status != 400 or not body or fields.get("content-encoding"):
        return body
    try:
        result = _json.loads(body)
    except (ValueError, RecursionError):
        return body
    if type(result) is not dict or result.keys() != {"errors"}:
        return body
    errors = result["errors"]
    if not isinstance(errors, list) or not errors:
        return body
    messages = {}
    for issue in errors:
        if not isinstance(issue, dict) or issue.keys() != {"code", "field", "message"}:
            return body
        key = issue["field"]
        if (
            not isinstance(key, str)
            or not key
            or key in messages
            or not isinstance(issue["message"], str)
        ):
            return body
        messages[key] = issue["message"]
    del fields["content-length"]
    return _json.dumps({"errors": messages}, ensure_ascii=False).encode()


class TestClient:
    """Use as a context manager to start and close application resources."""

    __test__ = False

    def __init__(
        self,
        app,
        *,
        overrides=None,
        headers=None,
        default_version=None,
        negotiation=None,
        legacy_http=False,
        _docs_prefix="",
        _external_host=None,
    ):
        self._docs_prefix = _docs_prefix
        self._external_host = _external_host
        self.legacy_http = legacy_http
        self.negotiation = negotiation
        self.app = application(app)
        from ._registry import _version_number

        self.default_version = (
            None if default_version is None else _version_number(default_version)
        )
        self.overrides = dict(overrides or {})
        self.headers = dict(headers or {})
        self._stack = None
        self._router = None
        self._bridge = None
        self._caller_thread = False

    def __enter__(self):
        from . import _native
        from ._async import AsyncBridge
        from ._lifespan import registered, resources

        if self._stack is not None:
            raise RuntimeError("Client already started.")
        with ExitStack() as stack:
            bridge = stack.enter_context(AsyncBridge())
            bridge.in_process = True
            bridge.docs_prefix = self._docs_prefix
            bridge.external_host = self._external_host
            bridge.legacy_http = self.legacy_http
            bridge.raise_validation = self.legacy_http and self._caller_thread
            bridge.documents = set()
            bridge.issues = {}
            bridge.migration_auth = {}
            bridge.public_cors = set()
            bridge.public_cors_allowed = (
                not any(
                    vars(self.app).get(key)
                    for key in (
                        "__hug_middleware__",
                        "__hug_context_factory__",
                        "__hug_fallbacks__",
                    )
                )
                and self.negotiation is None
            )
            if self.legacy_http:
                from types import ModuleType

                if isinstance(self.app, ModuleType):
                    bridge.context_owner = self.app
            bridge.provider_overrides = self.overrides.copy()
            bridge.unused_overrides = {id(fn) for fn in self.overrides}
            from ._registry import bindings, with_automatic_heads

            entries = [
                e
                for e, _ in with_automatic_heads((e, None) for e in bindings(self.app))
            ]
            self._heads = tuple(
                (e.name, bool(e.auto_head)) for e in entries if e.kind == "head"
            )
            self._versioned = tuple(e for e in entries if e.version is not None)
            self._select_versions = bool(self._versioned) or any(
                e.unversioned_only for e in entries
            )
            version_inputs = {}
            routes = _routes(
                self.app, bridge, version_inputs if self._select_versions else None
            )
            if bridge.unused_overrides:
                names = ", ".join(
                    getattr(fn, "__name__", type(fn).__name__)
                    for fn in self.overrides
                    if id(fn) in bridge.unused_overrides
                )
                raise ValueError(
                    f"Unused TestClient overrides: {names}. Choose active providers or injected loaders."
                )
            self._version_prefixes = sorted(
                {e.version_prefix for e in self._versioned}, key=len, reverse=True
            )
            self._missing_router = None
            if self._select_versions:
                root = vars(self.app).get("__hug_fallbacks__", {}).get("/")
                if root and root[0] == "missing":
                    # Validate retired-version requests with the native router
                    # without making any live endpoint eligible for dispatch.
                    self._missing_router = _native.fixture_routes([])
                    stack.callback(self._missing_router.close)
                from ._registry import _METHODS

                self._ordinary = {
                    (method.lower(), e.name, version_inputs[e.kind, e.name])
                    for e in entries
                    if e.http and e.version is None
                    for method in _METHODS[e.kind]
                }
                self._ordinary.update(
                    ("get", name, (False, False))
                    for kind, name, *_ in routes
                    if kind in ("schema", "docs")
                )
            self._header_lists = (
                tuple(_header_lists(routes))
                if vars(self.app).get("__hug_middleware__")
                else ()
            )
            self._body_limits = (
                tuple(
                    (entry.http_kind, entry.name, entry.max_body_size)
                    for entry in entries
                    if entry.http_kind in ("post", "put", "patch")
                )
                if any(entry.max_body_size != 65536 for entry in entries)
                else ()
            )
            self._documents = frozenset(bridge.documents)
            from types import MappingProxyType

            self.legacy_issues = MappingProxyType(bridge.issues)
            self._public_cors = frozenset(bridge.public_cors)
            if self.legacy_issues:
                import warnings

                for (method, path), reason in self.legacy_issues.items():
                    warnings.warn(
                        f"{method} {path} unavailable in legacy HTTP. {reason}",
                        RuntimeWarning,
                        stacklevel=2,
                    )
            from ._registry import prepare_site

            router = _native.fixture_routes(
                routes,
                prepare_site(self.app),
                vars(self.app).get("__hug_assets__"),
                defer_cleanup=not vars(self.app).get("__hug_middleware__"),
            )
            stack.enter_context(resources(registered(self.app), bridge))
            self._bridge = bridge
            self._router = router
            self._stack = stack.pop_all()
        return self

    def __exit__(self, *exc):
        # Joining an active callback from itself would deadlock. On refusal
        # keep ownership so the caller can still drain and release resources.
        if self._router is not None:
            from threading import current_thread

            if current_thread() is self._bridge._thread:
                raise RuntimeError("Close the client outside its callbacks.")
            self._router.close()
        self._bridge = None
        stack, self._stack = self._stack, None
        self._router = None
        if stack:
            stack.__exit__(*exc)

    def close(self):
        self.__exit__(None, None, None)

    def _body_limit(self, method, target, headers):
        """Bound ASGI reads before dispatch. The matched native route enforces it again."""
        if not self._body_limits:
            return 65536
        from ._compat import _route_rank, version_path

        method = method.lower()
        if self._select_versions:
            target = version_path(
                target,
                headers,
                self.default_version,
                self._versioned,
                method,
                self._ordinary,
            )
            if not isinstance(target, str):
                return 65536
        path = target.partition("?")[0]
        return max(
            (
                (rank, limit)
                for verb, template, limit in self._body_limits
                if verb == method and (rank := _route_rank(template, path))
            ),
            default=((), 65536),
        )[1]

    def request(
        self,
        method,
        path,
        *,
        params=None,
        headers=None,
        cookies=None,
        json=_MISSING,
        data=None,
        files=None,
        content=None,
        _emit=None,
    ):
        if data is not None or files is not None:
            if content is not None or json is not _MISSING:
                raise ValueError("Choose data/files, json or content.")
            pairs = list(
                headers.items() if hasattr(headers, "items") else headers or ()
            )
            if any(k.lower() == "content-type" for k, _ in pairs):
                raise ValueError("Use content= for a custom Content-Type.")
            if files is not None:
                content, media = _multipart(data, files)
            else:
                content = urlencode(list(_query(data))).encode()
                media = "application/x-www-form-urlencoded"
            headers = [*pairs, ("Content-Type", media)]
        with ExitStack() as cleanup:
            return self._send(
                method, path, params, headers, cookies, json, content, _emit, cleanup
            )

    def _send(
        self, method, path, params, headers, cookies, json, content, _emit, cleanup
    ):
        if not path.startswith("/") or path.startswith("//") or "#" in path:
            raise ValueError("Use a local path without a fragment.")
        if params and (query := urlencode(list(_query(params)))):
            path += ("&" if "?" in path else "?") + query
        pairs = list(headers.items() if hasattr(headers, "items") else headers or ())
        keys = {key.lower() for key, _ in pairs}
        pairs.extend((k, v) for k, v in self.headers.items() if k.lower() not in keys)
        if cookies:
            pairs.append(("cookie", "; ".join(f"{k}={v}" for k, v in cookies.items())))
        if json is not _MISSING:
            if content is not None:
                raise ValueError("Supply either json or content.")
            content = _json.dumps(json, allow_nan=False)
            if not any(k.lower() == "content-type" for k, _ in pairs):
                pairs.append(("content-type", "application/json"))
        if isinstance(content, str):
            content = content.encode()
        router = self._router
        if router is None:
            self.__enter__()
            router = self._router
        from ._compat import fallback, version_path
        from ._local import Request
        from .input_format import decode

        def automatic_head(path):
            from ._compat import _route_rank

            return max(
                (
                    (rank, automatic)
                    for template, automatic in self._heads
                    if (rank := _route_rank(template, path))
                ),
                default=((), False),
            )[1]

        suffix = None
        if self.negotiation and method.upper() in ("GET", "HEAD"):
            route, sep, query = path.partition("?")
            base, dot, extension = route.rpartition(".")
            if (
                dot
                and extension in self.negotiation.suffixes
                and (method.upper() == "GET" or automatic_head(base))
            ):
                suffix = extension
                path = base + sep + query
        unavailable = None
        try:
            preflight = None
            if method.upper() == "OPTIONS":
                for key, value in pairs:
                    if key.lower() == "access-control-request-method":
                        if preflight is not None:
                            return TestResponse(400, Message(), b"")
                        preflight = value
                # A requested method alone does not make this a CORS request.
                if not any(key.lower() == "origin" for key, _ in pairs):
                    preflight = None
            if self._select_versions:
                selection = (preflight or method).lower()
                selected = version_path(
                    path,
                    pairs,
                    self.default_version,
                    self._versioned,
                    selection,
                    self._ordinary,
                )
                if isinstance(selected, int):
                    if (
                        self._missing_router is None
                        or selection != "get"
                        or method.upper() != "GET"
                        or content
                    ):
                        return TestResponse(404, Message(), b"")
                    unavailable = selected
                    router = self._missing_router
                elif selected is None:
                    return TestResponse(404, Message(), b"")
                else:
                    path = selected
            route = ((preflight or method).upper(), path.partition("?")[0])
            if unavailable is None and route in self.legacy_issues:
                return _migration_response(
                    self.app,
                    self._bridge.migration_auth[route],
                    route,
                    pairs,
                    preflight,
                    content,
                )
            content, pairs = decode(
                content or b"",
                pairs,
                self.app,
                method.lower(),
                path.partition("?")[0],
                documents=self._documents,
            )
        except ValueError:
            return TestResponse(400, Message(), b"")
        middleware = vars(self.app).get("__hug_middleware__", ())
        request = Request(path.partition("?")[0], pairs)
        request.method = method.upper()
        if self.legacy_http:
            from ._local import _LegacyState

            request._legacy = _LegacyState()
        public_cors = (
            unavailable is None
            and request.method == "GET"
            and request.path in self._public_cors
        )
        if public_cors:
            if (
                content
                or middleware
                or len(request.headers) != len(pairs)
                or request.headers.keys()
                & {"authorization", "cookie", "x-api-key", "proxy-authorization"}
            ):
                return TestResponse(403, Message(), b"")
            pairs = [(k, v) for k, v in pairs if k.lower() != "origin"]
        if (
            middleware
            and len(request.headers) != len(pairs)
            and not _combine_headers(request, pairs, self._header_lists)
        ):
            return TestResponse(400, Message(), b"")
        formatter = None
        if self.negotiation and (
            method.upper() == "GET"
            or method.upper() == "HEAD"
            and automatic_head(route[1])
        ):
            try:
                formatter = self.negotiation.select(
                    request.get_header("accept", "*/*"), suffix
                )
            except ValueError:
                return TestResponse(400, Message(), b"")
            if not formatter:
                return TestResponse(406, Message(), b"")
        invocation = None
        if middleware:
            from ._hooks import Invocation

            try:
                invocation = Invocation(request, middleware, cleanup)
            except PermissionError:
                return TestResponse(403, Message(), b"")
        from .middleware import allowed

        origins = [v for k, v in pairs if k.lower() == "origin"]
        if len(origins) == 1 and allowed(self.app, origins[0]):
            pairs = [(k, v) for k, v in pairs if k.lower() != "origin"]
            if preflight:
                from .middleware import CORSMiddleware

                response = _preflight(self.app, request, preflight, content)
                if response.status_code == 403:
                    return response
                for hook in middleware:
                    if isinstance(hook.source, CORSMiddleware):
                        hook.source.process_response(request, response)
                return response
        caller_thread = self._caller_thread
        if caller_thread:
            import asyncio

            try:
                asyncio.get_running_loop()
            except RuntimeError:
                pass
            else:
                caller_thread = False
        status, raw, body, missing, template = router.dispatch(
            method.upper(),
            path,
            pairs,
            content,
            _emit,
            request,
            caller_thread,
        )
        if missing and method.upper() == "GET" and not content:
            hosts = [v for k, v in pairs if k.lower() == "host"]
            if hosts not in ([], ["127.0.0.1:0"]) or [
                v for k, v in pairs if k.lower() == "origin"
            ] not in ([], ["http://127.0.0.1:0"]):
                return TestResponse(403, Message(), b"")
            try:
                result = fallback(
                    self.app,
                    path,
                    pairs,
                    self.default_version,
                    self._version_prefixes,
                    unavailable,
                    request,
                )
            except PermissionError:
                return TestResponse(403, Message(), b"")
            if result:
                status, raw, body = result
        fields = Message()
        for key, value in raw:
            fields[key] = value
        if public_cors and not missing and 200 <= status < 300:
            if any(
                name in fields
                for name in (
                    "set-cookie",
                    "access-control-allow-origin",
                    "access-control-allow-credentials",
                )
            ):
                raise ValueError(
                    "Do not combine wildcard CORS with cookies or additional CORS headers."
                )
            fields["access-control-allow-origin"] = "*"
        if self.legacy_http and request._legacy is not None:
            if status == 403 and request._legacy.challenge:
                failure, challenge = request._legacy.challenge
                status = 401
                body = (
                    b"" if method.upper() == "HEAD" else _json.dumps(failure).encode()
                )
                del fields["content-length"]
                del fields["content-type"]
                fields["content-type"] = "application/json"
                fields["www-authenticate"] = challenge
            elif (
                200 <= status < 300
                and request._legacy.basic_verified
                and "www-authenticate" not in fields
            ):
                fields["www-authenticate"] = ""
        response = TestResponse(status, fields, body)
        if (
            formatter
            and method.upper() == "HEAD"
            and status == 200
            and fields.get_content_type() == "application/json"
        ):
            del fields["content-length"]
            del fields["content-type"]
            fields["Content-Type"] = next(
                k for k, v in self.negotiation.formats.items() if v is formatter
            )
            fields["Vary"] = "Accept"
            formatter = None
        if (
            formatter
            and status == 200
            and fields.get_content_type() == "application/json"
        ):
            from ._response import Response

            encoded = formatter(response.json())
            if (
                type(encoded) is not Response
                or encoded.headers
                or encoded.status
                or encoded.background
            ):
                raise TypeError(
                    "Negotiated formatters must return a body and media type only."
                )
            from .output_format import _pretty_bytes, pretty_json

            if formatter is pretty_json:
                payload = _pretty_bytes(encoded.body)
            elif encoded.media_type == "application/json":
                payload = _json.dumps(encoded.body, allow_nan=False).encode()
            elif type(encoded.body) is str:
                payload = encoded.body.encode()
            elif type(encoded.body) is bytes:
                payload = encoded.body
            else:
                raise TypeError("Use text, bytes or JSON.")
            if len(payload) > 16 * 1024 * 1024:
                raise ValueError("Representation exceeds 16 MiB.")
            del fields["content-length"]
            del fields["content-type"]
            fields["Content-Type"] = encoded.media_type
            fields["Vary"] = "Accept"
            response = TestResponse(status, fields, payload)
        if self.legacy_http:
            response = TestResponse(
                status, fields, _legacy_http(status, fields, response.content)
            )
        if invocation is not None:
            invocation.finish(response, template)
        import re

        from ._response import _TOKEN

        if any(
            not re.fullmatch(_TOKEN, k) or not re.fullmatch(r"[ -~]*", v)
            for k, v in response.headers.raw_items()
        ):
            raise ValueError("Invalid response header.")
        if (
            self.legacy_http
            and self._caller_thread
            and status != 504
            and request._legacy is not None
            and request._legacy.validation is not None
        ):
            raise request._legacy.validation
        return response

    def get(self, path, **kwargs):
        return self.request("get", path, **kwargs)

    def post(self, path, **kwargs):
        return self.request("post", path, **kwargs)

    def put(self, path, **kwargs):
        return self.request("put", path, **kwargs)

    def patch(self, path, **kwargs):
        return self.request("patch", path, **kwargs)

    def delete(self, path, **kwargs):
        return self.request("delete", path, **kwargs)

    def head(self, path, **kwargs):
        return self.request("head", path, **kwargs)

    def options(self, path, **kwargs):
        return self.request("options", path, **kwargs)
