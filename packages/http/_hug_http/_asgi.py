"""Serve a group on an ASGI server, behind the exact host that it is meant for."""

import asyncio
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from contextvars import copy_context
from typing import Any
from urllib.parse import quote, unquote

import hug

from ._app import App

_NAME = re.compile(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_VALUE = re.compile(rb"[\t -~]*")


class _Stop(Exception):
    """End a request with this status, or in silence when the caller left."""

    def __init__(self, status=None):
        self.status = status


class Application:
    """Serve one group for one lifespan.

    Functions run on threads, one at a time unless concurrency allows more. A
    request for another host or origin is refused.
    """

    def __init__(
        self,
        app: "hug.Group",
        *,
        host: str,
        prefix: str = "",
        scheme: str = "http",
        concurrency: int = 1,
        body_timeout: float = 10,
    ) -> None:
        if not isinstance(app, hug.Group):
            raise TypeError("Use a hug.Group. Modules with @hug.get need hug-dev.")
        if type(body_timeout) not in (int, float) or not 0 < body_timeout < float(
            "inf"
        ):
            raise ValueError("Choose a positive, finite ASGI body_timeout in seconds.")
        if type(concurrency) is not int or not 1 <= concurrency <= 8:
            raise ValueError("Choose ASGI concurrency from 1 to 8.")
        if prefix and not re.fullmatch(r"(/[a-zA-Z0-9_-]+)+", prefix):
            raise ValueError("Use an absolute mount prefix without a trailing slash.")
        if scheme not in ("http", "https"):
            raise ValueError("Use scheme='http' or 'https'.")
        if not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", host):
            raise ValueError("Supply a host name with optional port, without a scheme.")
        self._group, self._prefix, self._scheme = app, prefix, scheme
        self._host = host.lower().encode("ascii")
        self._origin = scheme.encode("ascii") + b"://" + self._host
        self._concurrency, self._body_timeout = concurrency, body_timeout
        self._ready: App | None = None
        self._pool: ThreadPoolExecutor | None = None
        self._pending: set[asyncio.Future[Any]] = set()

    @asynccontextmanager
    async def lifespan(self, app: Any = None) -> Any:
        """For a parent application that mounts this one."""
        if self._pool is not None:
            raise RuntimeError("Expected one ASGI lifespan per application.")
        self._pool = ThreadPoolExecutor(self._concurrency, "hug-http")
        try:
            self._ready = App(self._group, self._prefix)
            yield
        finally:
            self._ready = None
            while self._pending:  # Let each function that runs come to its end.
                await asyncio.wait(self._pending)
            self._pool.shutdown(wait=False)
            self._pool = None

    async def _lifespan(self, receive, send):
        await receive()
        stage = "startup"
        try:
            async with self.lifespan():
                await send({"type": "lifespan.startup.complete"})
                stage = "shutdown"
                await receive()
        except Exception as error:
            # A mistake in a route is the author's, and names it.
            await send({"type": f"lifespan.{stage}.failed", "message": str(error)})
            raise
        await send({"type": "lifespan.shutdown.complete"})

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "lifespan":
            return await self._lifespan(receive, send)
        if scope["type"] == "websocket":
            await receive()
            return await send({"type": "websocket.close", "code": 1008})
        if scope["type"] != "http":
            raise ValueError("Unsupported ASGI scope.")
        try:
            status, headers, body = await self._answer(scope, receive)
        except _Stop as stop:
            if stop.status is None:
                return None
            status, headers, body = stop.status, [], b""
        fields = [(name.encode(), value.encode("latin1")) for name, value in headers]
        await send({"type": "http.response.start", "status": status, "headers": fields})
        await send({"type": "http.response.body", "body": body})
        return None

    async def _answer(self, scope, receive):
        if scope.get("scheme", "http") != self._scheme:
            raise _Stop(403)
        target, headers = self._target(scope), self._headers(scope)
        method = scope["method"]
        if not re.fullmatch("[A-Z]+", method):
            raise _Stop(400)
        ready = self._ready
        if ready is None or len(self._pending) >= 8:
            raise _Stop(503)
        try:
            async with asyncio.timeout(self._body_timeout):
                body = await _read(receive, ready.limit(method, target))
        except TimeoutError:
            raise _Stop(408) from None
        if self._ready is None or len(self._pending) >= 8:
            raise _Stop(503)
        loop = asyncio.get_running_loop()
        call = copy_context().run, ready.answer, method, target, headers, body
        running = loop.run_in_executor(self._pool, *call)
        self._pending.add(running)
        running.add_done_callback(self._pending.discard)
        # A caller that leaves does not stop a function that may have changed data.
        return await asyncio.shield(running)

    def _target(self, scope):
        """The local path and query, when both spellings of the path agree."""
        path, raw = scope["path"], scope.get("raw_path")
        query, prefix = scope.get("query_string", b""), self._prefix
        if any(len(part) > 8192 for part in (path, raw or b"", query)):
            raise _Stop(414)
        try:
            target = quote(path, safe="/") if raw is None else raw.decode("ascii")
            text = query.decode("ascii")
            same = unquote(target, errors="strict") == path
        except UnicodeDecodeError:
            raise _Stop(400) from None
        if (
            not same
            or not path.startswith("/")
            or path.startswith("//")
            or not re.fullmatch(r"[!-~]+", target + text)
            or "?" in target
            or "#" in target + text
            or scope.get("root_path", "") != prefix
            or (prefix and target != prefix and not target.startswith(prefix + "/"))
        ):
            raise _Stop(400)
        local = (target[len(prefix) :] or "/") + ("?" + text if text else "")
        if len(local) > 8192:
            raise _Stop(414)
        return local

    def _headers(self, scope):
        pairs, hosts, origins, size = [], [], [], 0
        for index, (name, value) in enumerate(scope.get("headers", ())):
            size += len(name) + len(value)
            if index >= 100 or size > 16384:
                raise _Stop(400)
            if not _NAME.fullmatch(name) or not _VALUE.fullmatch(value):
                raise _Stop(400)
            known = {b"host": hosts, b"origin": origins}.get(name.lower())
            if known is not None:
                known.append(value.lower())
            else:
                pairs.append((name.decode(), value.decode()))
        if hosts != [self._host] or origins not in ([], [self._origin]):
            raise _Stop(403)
        return pairs


async def _read(receive, limit):
    body, empty = bytearray(), 0
    while True:
        event = await receive()
        if event["type"] == "http.disconnect":
            raise _Stop
        if event["type"] != "http.request":
            raise _Stop(400)
        part = event.get("body", b"")
        body += part
        if len(body) > limit:
            raise _Stop(413)
        if not event.get("more_body"):
            return bytes(body)
        empty = 0 if part else empty + 1
        if empty >= 1024:
            raise _Stop(408)
