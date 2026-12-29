"""Small destination adapters. Requests execute once, without redirect following."""

import inspect
import json
import socket
from http.client import HTTPConnection, HTTPSConnection
from io import BytesIO
from typing import NamedTuple
from urllib.parse import quote, urlencode, urlsplit

from ._client import TestClient, _query

_LIMIT = 16 * 1024 * 1024


class Response(NamedTuple):
    data: object
    status_code: int | None
    headers: object


class ServiceError(Exception):
    def __init__(self, response):
        super().__init__(f"Service returned {response.status_code}")
        self.response = response


class Service:
    def __init__(self, *, version=None, headers=None, raise_on=(500,)):
        if version is not None and (type(version) is not int or version < 0):
            raise ValueError("Choose a nonnegative integer version.")
        self.version = version
        self.headers = dict(headers or {})
        self.raise_on = (raise_on,) if type(raise_on) is int else tuple(raise_on)

    def request(self, method, url, url_params=None, headers=None, **params):
        method = method.upper()
        path = "/" + url.lstrip("/")
        for key, value in (url_params or {}).items():
            marker = "{" + key + "}"
            if marker not in path or str(value) in (".", ".."):
                raise ValueError("Invalid path parameter.")
            path = path.replace(marker, quote(str(value), safe=""))
        if any(c in path for c in "{}?#") or ".." in path.split("/"):
            raise ValueError("Use an operation path and separate parameters.")
        if self.version is not None:
            path = f"/v{self.version}" + path
        fields = {**self.headers, **(headers or {})}
        content = None
        if method in ("POST", "PATCH", "PUT"):
            content = json.dumps(params, allow_nan=False).encode()
            fields.setdefault("Content-Type", "application/json")
        elif params:
            path += "?" + urlencode(list(_query(params)))
        status, meta, body = self._send(method, path, fields, content)
        media = meta.get_content_type()
        if body and (media == "application/json" or media.endswith("+json")):
            body = json.loads(body)
        elif media.startswith("text/"):
            body = body.decode(meta.get_content_charset() or "utf-8")
        response = Response(body, status, meta)
        if status in self.raise_on:
            raise ServiceError(response)
        return response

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

    def operation(self, description, name):
        """Compile one scalar operation from a trusted Hug OpenAPI description."""
        matches = [
            (path, method, op)
            for path, methods in description["paths"].items()
            for method, op in methods.items()
            if isinstance(op, dict) and op.get("operationId") == name
        ]
        if len(matches) != 1:
            raise ValueError("Choose one described operation.")
        path, method, op = matches[0]
        fields = {}
        paths = set()
        for p in op.get("parameters", ()):
            if p["in"] not in ("path", "query"):
                raise ValueError(
                    "Supply credentials separately. Only path and query fields are supported."
                )
            if p["in"] == "path":
                paths.add(p["name"])
            fields[p["name"]] = (p["schema"], p.get("required", False))
        if "requestBody" in op:
            schema = op["requestBody"]["content"]["application/json"]["schema"]
            if set(fields) != paths:
                raise ValueError("Mixed query and body inputs need an explicit client.")
            for key, spec in schema["properties"].items():
                fields[key] = (spec, key in schema.get("required", ()))
        parameters = []
        for key, (spec, required) in fields.items():
            kind = {
                "integer": int,
                "string": str,
                "boolean": bool,
                "number": float,
            }.get(spec.get("type"))
            if kind is None or key in (
                "headers",
                "url_params",
                "url",
                "method",
                "self",
            ):
                raise ValueError("Use an explicit client for this field.")
            parameters.append(
                inspect.Parameter(
                    key,
                    inspect.Parameter.KEYWORD_ONLY,
                    annotation=kind,
                    default=inspect.Parameter.empty
                    if required
                    else spec.get("default", None),
                )
            )
        sig = inspect.Signature(parameters)

        def invoke(**kwargs):
            sig.bind(**kwargs)
            for key, value in kwargs.items():
                if type(value) is not sig.parameters[key].annotation:
                    raise TypeError(f"Invalid type for {key}")
            return self.request(
                method, path, url_params={k: kwargs.pop(k) for k in paths}, **kwargs
            )

        invoke.__signature__ = sig
        invoke.__name__ = name
        return invoke


class Local(Service):
    def __init__(self, api, **options):
        super().__init__(**options)
        self.client = TestClient(api)

    def __enter__(self):
        self.client.__enter__()
        return self

    def __exit__(self, *exc):
        self.client.__exit__(*exc)

    def _send(self, method, path, headers, content):
        if self.client._stack is None:
            with self:
                return self._send(method, path, headers, content)
        r = self.client.request(method, path, headers=headers, content=content)
        return r.status_code, r.headers, r.content


class HTTP(Service):
    def __init__(self, endpoint, *, timeout=10, **options):
        super().__init__(**options)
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
        self.timeout = timeout

    def _send(self, method, path, headers, content):
        connection = (
            HTTPSConnection if self.url.scheme == "https" else HTTPConnection
        )(self.url.hostname, self.url.port, timeout=self.timeout)
        try:
            connection.request(
                method, self.url.path.rstrip("/") + path, body=content, headers=headers
            )
            r = connection.getresponse()
            data = r.read(_LIMIT + 1)
            if len(data) > _LIMIT:
                raise ValueError("Response exceeds 16 MiB.")
            return r.status, r.headers, data
        finally:
            connection.close()


class Socket:
    def __init__(self, connect_to, proto="tcp", *, timeout=10):
        if proto not in ("tcp", "udp"):
            raise ValueError("Use tcp or udp.")
        self.address, self.proto, self.timeout = connect_to, proto, timeout

    def request(self, message, *, timeout=None):
        data = message.encode() if isinstance(message, str) else message
        if len(data) > _LIMIT:
            raise ValueError("Message exceeds 16 MiB.")
        with socket.socket(
            type=socket.SOCK_STREAM if self.proto == "tcp" else socket.SOCK_DGRAM
        ) as stream:
            stream.settimeout(self.timeout if timeout is None else timeout)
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

    def __init__(self, session):
        self.session = session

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
