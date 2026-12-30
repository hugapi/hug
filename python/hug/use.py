"""Small destination adapters. Requests execute once, without redirect following."""

import inspect
import json
import socket
import sys
from copy import copy
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from io import BytesIO
from pathlib import Path
from types import ModuleType
from typing import NamedTuple
from urllib.parse import quote, urlencode, urlsplit

from ._client import TestClient, _query
from ._contracts import install

_LIMIT = 16 * 1024 * 1024


class Response(NamedTuple):
    data: object
    status_code: int | None
    headers: object


class OutcomeUnknown(RuntimeError):
    """Transmission began but no dependable result arrived. Do not retry blindly."""


class ServiceError(Exception):
    def __init__(self, response):
        super().__init__(f"Service returned {response.status_code}")
        self.response = response


def _timeout(value):
    limits = value if isinstance(value, tuple) else (value, value)
    if len(limits) != 2 or any(
        type(t) not in (int, float) or not 0 < t <= 300 for t in limits
    ):
        raise ValueError(
            "Select a timeout up to 300 seconds or a (connect, read) pair."
        )
    return value


class Service:
    def __init__(self, *, version=None, headers=None, raise_on=(500,), timeout=10):
        from ._registry import _version_number

        if version is not None and not isinstance(version, int):
            raise ValueError("Choose a nonnegative integer version.")
        self.version = None if version is None else _version_number(version)
        self.timeout = _timeout(timeout)
        self.headers = dict(headers or {})
        self.raise_on = (raise_on,) if type(raise_on) is int else tuple(raise_on)

    def request(
        self,
        method,
        url,
        url_params=None,
        headers=None,
        *,
        timeout=None,
        fields=None,
        query_params=None,
        **params,
    ):
        """Local calls accept the same timeout options but run synchronously."""
        client = self
        if timeout is not None:
            client = copy(self)
            client.timeout = _timeout(timeout)
        if fields is not None:
            if params.keys() & fields.keys():
                raise ValueError("Supply each field once.")
            params.update(fields)
        return client._request(
            method,
            url,
            url_params,
            headers,
            params,
            self.version,
            query_params=query_params,
        )

    def _request(
        self,
        method,
        url,
        url_params,
        headers,
        params,
        version,
        whole=None,
        *,
        query_params=None,
    ):
        method = method.upper()
        path = "/" + url.lstrip("/")
        for key, value in (url_params or {}).items():
            marker = "{" + key + "}"
            if marker not in path or str(value) in (".", ".."):
                raise ValueError("Invalid path parameter.")
            path = path.replace(marker, quote(str(value), safe=""))
        if any(c in path for c in "{}?#") or ".." in path.split("/"):
            raise ValueError("Use an operation path and separate parameters.")
        if version is not None:
            path = f"/v{version}" + path
        fields = {**self.headers, **(headers or {})}
        content = None
        if query_params:
            if method not in ("POST", "PATCH", "PUT"):
                raise ValueError("Pass query fields directly on a bodyless request.")
            if params.keys() & query_params.keys():
                raise ValueError("Supply each field once.")
            if encoded := urlencode(list(_query(query_params))):
                path += "?" + encoded
        if method in ("POST", "PATCH", "PUT"):
            if whole is None or whole in params:
                value = params if whole is None else params[whole]
                content = json.dumps(value, allow_nan=False).encode()
                fields.setdefault("Content-Type", "application/json")
        elif params and (encoded := urlencode(list(_query(params)))):
            path += "?" + encoded
        status, meta, body = self._send(method, path, fields, content)
        media = meta.get_content_type() if "content-type" in meta else ""
        if body and (media == "application/json" or media.endswith("+json")):
            body = json.loads(body)
        elif media.startswith("text/"):
            body = body.decode(meta.get_content_charset() or "utf-8")
        response = Response(body, status, meta)
        if status in self.raise_on:
            raise ServiceError(response)
        return response

    def _send(self, method, path, headers, content):
        raise NotImplementedError

    def _invoke(self, op, values):
        whole = op.verify_http(self._describe())
        return self._submit(op.method, op.path, values, whole, op.query_fields)

    def _submit(self, method, route, values, whole=None, query_fields=()):
        # This exact path was checked against the destination description.
        # Its version segment can follow one or more group prefixes.
        path = route
        params = {
            key: values.pop(key) for key in tuple(values) if "{" + key + "}" in path
        }
        if any(
            str(v) in ("", ".", "..") or any(c in str(v) for c in "/\\%")
            for v in params.values()
        ):
            raise ValueError("Invalid path parameter.")
        query = (
            {key: values.pop(key) for key in query_fields if key in values}
            if method in ("post", "put", "patch")
            else None
        )
        try:
            return self._request(
                method, path, params, None, values, None, whole, query_params=query
            )
        except (OSError, ValueError, LookupError, HTTPException) as exc:
            raise OutcomeUnknown(
                "Check the destination before trying again. No automatic retry."
            ) from exc

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)

    def put(self, url, **kwargs):
        return self.request("PUT", url, **kwargs)

    def patch(self, url, **kwargs):
        return self.request("PATCH", url, **kwargs)

    def delete(self, url, **kwargs):
        return self.request("DELETE", url, **kwargs)

    def head(self, url, **kwargs):
        return self.request("HEAD", url, **kwargs)

    def options(self, url, **kwargs):
        return self.request("OPTIONS", url, **kwargs)

    def operation(self, description, name):
        """Compile one operation from a trusted Hug OpenAPI description."""
        matches = [
            (path, method, op)
            for path, methods in description["paths"].items()
            for method, op in methods.items()
            if isinstance(op, dict) and op.get("operationId") == name
        ]
        if len(matches) != 1:
            raise ValueError("Choose one described operation.")
        path, method, op = matches[0]
        from ._contracts import _LISTS, _matches, _wire, described_input, http_fields
        from ._registry import UNSET
        from ._signatures import _hide_default

        if self.version is not None:
            from ._contracts import check_version

            check_version(path, op, self.version)
        schema = http_fields(method, path, op)

        def fingerprint(document):
            current = document.get("paths", {}).get(path, {}).get(method)
            if current is None:
                raise ValueError("Destination operation changed.")
            http_fields(method, path, current)
            return json.dumps(
                [current, document.get("components", {})],
                sort_keys=True,
                allow_nan=False,
            )

        expected = fingerprint(description)

        query = method in ("get", "delete")
        query_fields = {
            p["name"] for p in op.get("parameters", ()) if p["in"] == "query"
        }

        def input_type(spec, query):
            if type(spec) is not dict or (
                spec.get("type") == "array" and type(spec.get("items")) is not dict
            ):
                raise ValueError("Expected a described field with a supported schema.")
            if type(spec.get("type")) is list:
                return described_input(spec)
            if not query and (
                spec.get("type") == "object"
                or (
                    spec.get("type") == "array"
                    and spec.get("items", {}).get("type") == "object"
                )
            ):
                return described_input(spec, model_input=True)
            if spec.get("type") == "array":
                for option in _LISTS:
                    if _matches(option, spec, query=query):
                        return option
                raise ValueError("Expected a bounded list of scalar items.")
            kind = {
                "integer": int,
                "string": str,
                "boolean": bool,
                "number": float,
            }.get(spec.get("type"))
            if kind is None:
                raise ValueError("Use a scalar client description.")
            return kind

        parameters = []
        for key, spec in schema["properties"].items():
            if (
                key.startswith("_")
                or _hide_default(key)
                or key in ("headers", "url_params", "url", "method", "self")
            ):
                raise ValueError("Use an explicit client for this field.")

            annotation = input_type(spec, query or key in query_fields)
            default = inspect.Parameter.empty
            if key not in schema["required"]:
                patch_body = method == "patch" and key not in query_fields
                default = spec.get("default", UNSET if patch_body else None)
                if key in query_fields and default is None:
                    annotation = annotation | None
            parameters.append(
                inspect.Parameter(
                    key,
                    inspect.Parameter.KEYWORD_ONLY,
                    annotation=annotation,
                    default=default,
                )
            )
        sig = inspect.Signature(parameters, return_annotation=Response)

        def invoke(**kwargs):
            sig.bind(**kwargs)
            for key, value in list(kwargs.items()):
                if (value is UNSET and sig.parameters[key].default is UNSET) or (
                    key in query_fields
                    and value is None
                    and sig.parameters[key].default is None
                ):
                    del kwargs[key]
                    continue
                kwargs[key] = _wire(
                    sig.parameters[key].annotation,
                    value,
                    key,
                    query=query or key in query_fields,
                )
                choices = schema["properties"][key].get("enum")
                if choices is not None and value not in choices:
                    raise ValueError(f"Invalid choice for {key}.")
            if fingerprint(self._describe()) != expected:
                raise ValueError("Destination operation changed.")
            return self._submit(
                method,
                path,
                kwargs,
                op.get("requestBody", {}).get("x-hug-parameter"),
                query_fields,
            )

        invoke.__signature__ = sig
        invoke.__name__ = name
        invoke.__doc__ = op.get("description", "")
        return invoke


class Local(Service):
    def __init__(self, api, *, interface=None, **options):
        super().__init__(**options)
        from threading import RLock

        self._lock = RLock()
        if isinstance(api, str):
            api = sys.modules[api]
        self.client = TestClient(api)
        self._discover = interface is None
        install(self, interface, self.version, http=True)

    def __getattr__(self, name):
        from ._registry import bindings

        if (
            name.startswith("_")
            or not self._discover
            or not any(
                e.http and e.function.__name__ == name
                for e in bindings(self.client.app)
            )
        ):
            raise AttributeError(name)
        with self._lock:
            if name not in vars(self):
                install(self, self.client.app, self.version, http=True, requested=name)
        if name not in vars(self):
            raise AttributeError(name)
        return vars(self)[name]

    def _describe(self):
        from ._openapi import openapi
        from ._registry import bindings
        from ._worker import _check_transport

        _check_transport(self.client.app, bindings(self.client.app), in_process=True)
        return openapi(self.client.app)

    def __enter__(self):
        with self._lock:
            self.client.__enter__()
        return self

    def __exit__(self, *exc):
        with self._lock:
            self.client.__exit__(*exc)

    def _send(self, method, path, headers, content):
        with self._lock:
            if self.client._stack is None:
                with self:
                    return self._send(method, path, headers, content)
            r = self.client.request(method, path, headers=headers, content=content)
            return r.status_code, r.headers, r.content


class HTTP(Service):
    def __init__(
        self,
        endpoint,
        *,
        timeout=10,
        interface=None,
        description="/openapi.json",
        **options,
    ):
        super().__init__(timeout=timeout, **options)
        self.url = urlsplit(endpoint)
        if (
            self.url.scheme not in ("http", "https")
            or not self.url.hostname
            or self.url.username is not None
            or self.url.query
            or self.url.fragment
        ):
            raise ValueError(
                "Use an HTTP(S) base URL without credentials, query or fragment."
            )
        self.description = description
        install(self, interface, self.version, http=True)

    def _describe(self):
        if isinstance(self.description, dict):
            return self.description
        if not self.description.startswith("/") or self.description.startswith("//"):
            raise ValueError("Supply a local OpenAPI path.")
        status, _, body = self._send("GET", self.description, self.headers, None)
        if status != 200:
            raise ValueError(
                "Destination did not expose its OpenAPI contract. Supply HTTP(description=document) for a trusted snapshot."
            )
        return json.loads(body)

    def _send(self, method, path, headers, content):
        connect, read = (
            self.timeout
            if isinstance(self.timeout, tuple)
            else (self.timeout, self.timeout)
        )
        connection = (
            HTTPSConnection if self.url.scheme == "https" else HTTPConnection
        )(self.url.hostname, self.url.port, timeout=connect)
        try:
            connection.request(
                method, self.url.path.rstrip("/") + path, body=content, headers=headers
            )
            if connect != read and connection.sock is not None:
                connection.sock.settimeout(read)
            r = connection.getresponse()
            data = r.read(_LIMIT + 1)
            if len(data) > _LIMIT:
                raise ValueError("Response exceeds 16 MiB.")
            return r.status, r.headers, data
        finally:
            connection.close()


class Socket:
    def __init__(
        self, connect_to, proto=None, *, timeout=None, interface=None, pool=None
    ):
        if isinstance(connect_to, (str, Path, dict)):
            if proto is not None or timeout is not None or pool is not None:
                raise ValueError(
                    "Hug execution sockets have a fixed protocol and timeout."
                )
            self.endpoints = connect_to
            self._discover = interface is None
            install(self, interface)
            return
        if interface is not None:
            raise ValueError("Typed operations need a Hug execution socket.")
        proto = "tcp" if proto is None else proto
        timeout = 10 if timeout is None else timeout
        if proto not in ("tcp", "udp"):
            raise ValueError("Use tcp or udp.")
        from threading import BoundedSemaphore

        if pool is not None and (type(pool) is not int or not 0 <= pool <= 256):
            raise ValueError("Choose a socket pool size from 0 through 256.")
        self._slots = BoundedSemaphore(pool or 1) if pool is not None else None
        self.address, self.proto, self.timeout = (
            connect_to,
            proto,
            self._timeout(timeout),
        )

    @staticmethod
    def _timeout(seconds):
        if type(seconds) not in (int, float) or not 0 < seconds <= 300:
            raise ValueError(
                "Choose a socket timeout above zero and at most 300 seconds."
            )
        return seconds

    def settimeout(self, timeout):
        if hasattr(self, "endpoints"):
            raise ValueError("Hug execution sockets have a fixed timeout.")
        self.timeout = self._timeout(timeout)

    def __getattr__(self, name):
        if (
            name.startswith("_")
            or not name.isidentifier()
            or not vars(self).get("_discover")
        ):
            raise AttributeError(name)
        from ._contracts import from_execution

        service = Execution(name, on=self._endpoint(name), remote_only=True)
        method = from_execution(self, service.contract)
        setattr(self, name, method)
        return method

    def _endpoint(self, name):
        endpoint = self.endpoints
        if isinstance(endpoint, dict):
            if name not in endpoint:
                raise ValueError("Missing execution socket for " + name)
            endpoint = endpoint[name]
        elif Path(endpoint).is_dir():
            endpoint = Path(endpoint) / (name + ".sock")
        return endpoint

    def _invoke(self, op, values):
        return _execute(op, values, on=self._endpoint(op.name))

    def request(self, message, *, timeout=None):
        if hasattr(self, "endpoints"):
            raise TypeError("Use typed methods on Hug execution sockets.")
        data = message.encode() if isinstance(message, str) else message
        if len(data) > _LIMIT:
            raise ValueError("Message exceeds 16 MiB.")
        seconds = self.timeout if timeout is None else self._timeout(timeout)
        if self._slots is None:
            return self._exchange(data, seconds)
        if not self._slots.acquire(timeout=seconds):
            raise TimeoutError("Socket pool full. No message sent.")
        try:
            return self._exchange(data, seconds)
        finally:
            self._slots.release()

    def _exchange(self, data, seconds):
        with socket.socket(
            type=socket.SOCK_STREAM if self.proto == "tcp" else socket.SOCK_DGRAM
        ) as stream:
            stream.settimeout(seconds)
            stream.connect(self.address)
            stream.sendall(data)
            if self.proto == "udp":
                result = stream.recv(65536)
            else:
                stream.shutdown(socket.SHUT_WR)
                with stream.makefile("rb") as reader:
                    result = reader.read(_LIMIT + 1)
            if len(result) > _LIMIT:
                raise ValueError("Response exceeds 16 MiB.")
            return Response(BytesIO(result), None, None)


class MCP:
    """Wrap an initialized MCP SDK ClientSession."""

    def __init__(self, session, *, interface=None, config=None, timeout=15):
        if isinstance(session, str):
            settings = _settings(session, config, "mcp")
            self.script = settings.pop("script")
            if interface is None:
                interface = settings.pop("interface", None)
            else:
                settings.pop("interface", None)
            if settings or interface is None:
                raise ValueError("Select an MCP script and interface.")
            if not 0 < timeout <= 300:
                raise ValueError("Choose a finite MCP timeout.")
            self.timeout = timeout
            install(self, interface)
        else:
            if interface is not None or config is not None or timeout != 15:
                raise ValueError(
                    "Use a named MCP server for synchronous typed methods."
                )
            self.session = session

    def _invoke(self, op, values):
        import asyncio

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self._call(op, values))
        raise RuntimeError(
            "Call synchronous MCP clients outside the event loop or use asyncio.to_thread."
        )

    async def _call(self, op, values):
        import asyncio

        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        server = StdioServerParameters(
            command=sys.executable, args=["-I", "-m", "hug._mcp", str(self.script)]
        )
        sent = False
        try:
            async with (
                asyncio.timeout(self.timeout),
                stdio_client(server) as streams,
                ClientSession(*streams) as session,
            ):
                await session.initialize()
                tools = [
                    t for t in (await session.list_tools()).tools if t.name == op.name
                ]
                if len(tools) != 1:
                    raise ValueError("Missing or ambiguous MCP operation.")
                tool = tools[0]
                op.verify(tool.inputSchema, tool.outputSchema["properties"]["result"])
                sent = True
                return await MCP(session).request(op.name, **values)
        except Exception as exc:
            if sent:
                raise OutcomeUnknown(
                    "MCP call interrupted. Check effects before retrying."
                ) from exc
            raise ValueError(f"Could not verify MCP contract for {op.name}.") from exc

    async def request(self, name, /, **arguments):
        result = await self.session.call_tool(name, arguments=arguments)
        if result.isError:
            return Response(result.content, 400, {})
        data = result.structuredContent
        return Response(
            data["result"]
            if isinstance(data, dict) and set(data) == {"result"}
            else data
            if data is not None
            else result.content,
            200,
            {},
        )


class Execution:
    """Use a reviewed Hug execution destination without importing the selected application."""

    def __init__(
        self,
        name,
        *,
        on=None,
        aws=False,
        account=None,
        profile=None,
        region=None,
        function=None,
        remote_only=False,
    ):
        from pathlib import Path
        from types import SimpleNamespace

        from ._destination import connect

        if (on is None) == (not aws):
            raise ValueError("Choose exactly one of on= or aws=True.")
        self.name = name
        options = SimpleNamespace(
            on=Path(on) if on is not None else None,
            aws=aws,
            account=account,
            profile=profile,
            region=region,
            function=function,
            remote_only=remote_only,
        )
        self.plan, _, description = connect(options, name)
        self.contract = description["contract"]

    def get(self, url, **values):
        from . import _native

        if url not in (self.name, "/" + self.name):
            raise ValueError("Use the reviewed operation name.")
        result = json.loads(
            _native.invoke_json(self.plan, json.dumps(values, allow_nan=False))
        )
        if result["status"] == "ok":
            return Response(result["value"], 200, {})
        if result["status"] in ("invalid", "correction"):
            return Response(result.get("errors"), 400, {})
        raise ServiceError(
            Response(None, 503 if result["status"] == "busy" else 500, {})
        )


def _execute(op, values, **options):
    from ._contracts import _ARRAYS, _choice, _model, _nullable, _record
    from ._execution import digest, encode

    if (
        _choice(op.sig.return_annotation)
        or _record(op.sig.return_annotation)
        or _nullable(op.sig.return_annotation) is not None
        or op.sig.return_annotation in _ARRAYS
        or any(
            _choice(p.annotation)
            or _model(p.annotation)
            or _record(p.annotation)
            or _nullable(p.annotation) is not None
            or p.annotation in _ARRAYS
            for p in op.sig.parameters.values()
        )
    ):
        raise ValueError("Execution destinations require scalar contracts.")
    service = Execution(op.name, remote_only=True, **options)
    fields = [
        [
            name,
            p.annotation.__name__,
            [],
            None if p.default is p.empty else p.default,
            p.kind == p.KEYWORD_ONLY,
            False,
            p.default is p.empty,
        ]
        for name, p in op.sig.parameters.items()
    ]
    if service.contract["fields"] != fields or service.contract["result"] != digest(
        encode(op.sig.return_annotation.__name__)
    ):
        raise ValueError(f"{op.name}: execution contract changed")
    try:
        return service.get(op.name, **values)
    except RuntimeError as exc:
        raise OutcomeUnknown("Check execution outcome before retrying.") from exc


def _settings(name, config, kind=None):
    import os
    import tomllib

    path = Path(
        config
        if config is not None
        else os.environ.get("HUG_SERVICES", Path.home() / ".config/hug/services.toml")
    )
    with path.open("rb") as stream:
        settings = tomllib.load(stream)["services"][name]
    if kind and settings.pop("transport") != kind:
        raise ValueError(f"{name}: expected {kind} destination")
    for key in ("interface", "script", "socket"):
        if key in settings:
            settings[key] = path.parent / settings[key]
    return settings


class AWS:
    def __init__(self, name, *, config=None, interface=None):
        settings = _settings(name, config, "aws")
        contract = settings.pop("interface", None)
        self.functions = settings.pop("functions")
        if set(settings) - {"account", "region", "profile"}:
            raise ValueError("Unknown AWS setting.")
        self.settings = settings
        if interface is None and contract is None:
            raise ValueError("Select an AWS interface.")
        install(self, interface if interface is not None else contract)

    def _invoke(self, op, values):
        if op.name not in self.functions:
            raise ValueError("Missing AWS function mapping.")
        return _execute(
            op, values, aws=True, function=self.functions[op.name], **self.settings
        )


class _ExtensionClient:
    """Expose only the reviewed service operations, through ordinary Hug clients."""

    def __init__(self, interface, settings):
        from .extensions import Kind, select

        distribution = settings.pop("distribution", None)
        backend = settings.pop("backend", None)
        contract = settings.pop("contract", None)
        validator = settings.pop("config_hook", None)
        options = settings.pop("options", {})
        version = settings.pop("version", None)
        if (
            settings
            or not isinstance(distribution, str)
            or not isinstance(backend, str)
            or not isinstance(options, dict)
            or version is not None
            and (type(version) is not int or version < 0)
            or contract is not None
            and not isinstance(contract, str)
            or validator is not None
            and not isinstance(validator, str)
            or (interface is None) == (contract is None)
        ):
            raise ValueError(
                "Select a distribution, backend and exactly one interface or contract"
            )

        # Resolve all names before importing any extension. Never fall back to
        # project code or forward ambient HTTP credentials.
        (factory,) = select(Kind.BACKEND, distribution, (backend,))
        schema = (
            select(Kind.CONFIG, distribution, (validator,))[0]
            if validator is not None
            else None
        )
        if contract is not None:
            interface = select(Kind.INTERFACE, distribution, (contract,))[0].load()
        install(self, interface, version)
        if schema is not None:
            options = schema.load()(**options)
            if not isinstance(options, dict):
                raise TypeError("A service config hook must return keyword options")
        client = factory.load()(**options)
        if not (
            isinstance(client, (Local, HTTP))
            and client.version == version
            or version is None
            and (
                isinstance(client, AWS)
                or isinstance(client, Socket)
                and "endpoints" in vars(client)
                or isinstance(client, MCP)
                and "script" in vars(client)
            )
        ):
            raise TypeError(
                "A backend must return a typed Hug client with the selected version"
            )
        self._client = client

    def __enter__(self):
        if isinstance(self._client, Local):
            self._client.__enter__()
        return self

    def __exit__(self, *exc):
        if isinstance(self._client, Local):
            self._client.__exit__(*exc)

    def _invoke(self, op, values):
        return self._client._invoke(op, values)


def connect(name, *, config=None, interface=None, headers=None):
    """Read a trusted named service. Never infer or retry another transport."""
    settings = _settings(name, config)
    transport = settings.pop("transport")
    if headers is not None and transport not in ("local", "http"):
        raise ValueError("This destination does not accept HTTP credentials.")
    if transport in ("mcp", "aws"):
        return (MCP if transport == "mcp" else AWS)(
            name, config=config, interface=interface
        )
    contract = settings.pop("interface", None)
    if interface is None:
        interface = contract
    if transport == "extension":
        return _ExtensionClient(interface, settings)
    if transport == "local":
        from importlib import import_module

        module = import_module(settings.pop("module"))
        app = getattr(module, settings.pop("group")) if "group" in settings else module
        return Local(app, interface=interface, headers=headers, **settings)
    if transport == "http":
        return HTTP(
            settings.pop("url"), interface=interface, headers=headers, **settings
        )
    if transport == "socket":
        return Socket(settings.pop("socket"), interface=interface, **settings)
    raise ValueError(f"Unsupported service transport {transport!r}.")


class _Services(ModuleType):
    __call__ = staticmethod(connect)


sys.modules[__name__].__class__ = _Services


def bind_contract(client, interface, send):
    """Attach validated module or stub methods to a single-attempt transport."""
    if not callable(send) or interface is None:
        raise TypeError("Supply a transport callback and a public contract")
    client._invoke = send
    before = set(vars(client))
    install(client, interface)
    return frozenset(vars(client)) - before


def __getattr__(name):
    if name and name[0].isupper():
        from .extensions import Kind, resolve

        try:
            return resolve(Kind.TRANSPORT, name)
        except LookupError as error:
            raise AttributeError(str(error)) from None
    raise AttributeError(name)
