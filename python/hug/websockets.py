"""Explicit text callbacks and full-duplex WebSocket sessions."""

import asyncio
import inspect
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from urllib.parse import unquote

from . import _native
from ._async import AsyncBridge
from ._client import _routes
from ._lifespan import registered, resources
from ._registry import Group

_Handler = Callable[[str], Awaitable[str | None]]
_Connect = Callable[[dict], Awaitable[_Handler | None]]
_COUNT = 64
_LIMIT = 4096


@dataclass(frozen=True)
class Session:
    """Run one async handler per accepted socket, optionally checking its scope."""

    handler: Callable[..., Awaitable[None]]
    check: Callable[[dict], Awaitable[bool]] | None = None


class _MessageLimit(Exception):
    """The next read or write would exceed the connection budget."""


def _too_large(value):
    return len(value) > _LIMIT or (type(value) is str and len(value.encode()) > _LIMIT)


class WebSocket:
    """A session's accepted connection. Return from the handler to close it."""

    def __init__(self, scope, handler, params):
        self.scope = scope
        self._handler = handler
        self._params = params
        self._incoming = asyncio.Queue(_COUNT)
        self._reading = asyncio.Lock()
        self._writing = asyncio.Lock()
        self._sent = self._received = 0
        self._send = None

    async def send(self, message: str | bytes) -> None:
        """Send one text or binary message, waiting for the transport."""
        if type(message) not in (str, bytes):
            raise TypeError("Send a str or bytes WebSocket message.")
        if _too_large(message):
            raise ValueError("Send at most 4096 bytes per WebSocket message.")
        async with self._writing:
            if self._send is None:
                raise ConnectionError("WebSocket closed.")
            if self._sent == _COUNT:
                raise _MessageLimit
            self._sent += 1
            await self._send(message)

    async def receive(self) -> str | bytes:
        """Wait for a peer message. A disconnect cancels the session."""
        async with self._reading:
            if self._send is None:
                raise ConnectionError("WebSocket closed.")
            if self._received == _COUNT:
                raise _MessageLimit
            message = await self._incoming.get()
            self._received += 1
            return message

    async def _run(self, send):
        self._send = send
        try:
            if await self._handler(self, **self._params) is not None:
                raise TypeError("Use await socket.send(message) and return None.")
        except* _MessageLimit:
            # A send or receive may run in the handler's TaskGroup.
            pass
        finally:
            self._send = None
        return 1000


def _session_paths(sockets, *, native=False):
    paths = {}
    for path, endpoint in sockets.items():
        if (
            not isinstance(path, str)
            or not path.startswith("/")
            or path.startswith("//")
            or not (isinstance(endpoint, Session) or callable(endpoint))
        ):
            raise ValueError(
                "Map explicit WebSocket paths to connect functions or sessions."
            )
        if not isinstance(endpoint, Session):
            # ASGI text callbacks retain exact, decoded string matching.
            # Axum would interpret a placeholder as a dynamic route.
            if native and "{" in path:
                raise ValueError("Use Session for WebSocket paths with parameters.")
            continue
        if not inspect.iscoroutinefunction(endpoint.handler):
            raise TypeError("Use an async WebSocket session handler.")
        if endpoint.check is not None and not inspect.iscoroutinefunction(
            endpoint.check
        ):
            raise TypeError("Supply an async WebSocket connection check.")
        signature = inspect.signature(endpoint.handler)
        params = list(signature.parameters.values())
        if not params or params[0].kind not in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            raise TypeError("Accept the WebSocket as the first positional argument.")
        fields = []
        for param in params[1:]:
            if (
                param.kind not in (param.POSITIONAL_OR_KEYWORD, param.KEYWORD_ONLY)
                or param.default is not param.empty
                or param.annotation
                not in (str, int, float, bool, "str", "int", "float", "bool")
            ):
                raise TypeError(
                    f"{param.name}: declare a required str, int, float or bool path parameter."
                )
            kind = (
                param.annotation
                if isinstance(param.annotation, str)
                else param.annotation.__name__
            )
            fields.append((param.name, kind, [], None, True, False, True))
        paths[path] = _native.WebSocketPath(path, fields)
        for other in sockets:
            if other != path and _native.route_conflict(
                path, "websocket", other, "websocket"
            ):
                raise ValueError(f"WebSocket path {path} conflicts with {other}.")
    return paths


async def _open_session(endpoint, scope, params):
    scope = dict(scope, path_params=params.copy())
    if endpoint.check is not None:
        try:
            if await endpoint.check(scope) is not True:
                return None
        except PermissionError:
            return None
    return WebSocket(scope, endpoint.handler, params)


def _adapter(connect, bridge, match):
    async def open_session(path, query, headers):
        if match is not None and (params := match(path)) is None:
            return None
        scope = {
            "type": "websocket",
            "scheme": "ws",
            "path": unquote(path, errors="strict"),
            "raw_path": path.encode("ascii"),
            "root_path": "",
            "query_string": query.encode("ascii"),
            "headers": [(k.encode("ascii"), v.encode("ascii")) for k, v in headers],
        }
        if match is not None:
            socket = await _open_session(connect, scope, params)
            if socket is None:
                return None
            loop = asyncio.get_running_loop()

            def feed(message):
                loop.call_soon_threadsafe(socket._incoming.put_nowait, message)

            def run(write):
                async def send(message):
                    sent = asyncio.Event()
                    write(message, lambda: loop.call_soon_threadsafe(sent.set))
                    await sent.wait()

                return bridge(socket._run(send))

            return run, feed
        handle = await connect(scope)
        if handle is None:
            return None
        if not callable(handle):
            raise TypeError("Return an async text handler or None.")

        async def reply(text):
            value = await handle(text)
            if value is not None and (type(value) is not str or _too_large(value)):
                raise ValueError("Reply with at most 4096 UTF-8 bytes or None.")
            return value

        return (lambda text: bridge(reply(text))), None

    return lambda path, query, headers: bridge(open_session(path, query, headers))


def serve(app: Group, *, websockets: Mapping[str, _Connect | Session]) -> None:
    """Serve a group and explicit WebSocket routes on loopback until Ctrl+C."""
    # CPython 3.11/3.12 identify the main thread on first import.
    import threading  # noqa: F401

    if not isinstance(app, Group):
        raise TypeError("Select a hug.Group for the native WebSocket server.")
    if not websockets:
        raise ValueError("Map WebSocket paths to async connect functions or sessions.")
    paths = _session_paths(websockets, native=True)
    with AsyncBridge() as bridge:
        routes = _routes(app, bridge)
        sockets = {
            path: _adapter(fn, bridge, paths.get(path))
            for path, fn in websockets.items()
        }
        with resources(registered(app), bridge):
            try:
                _native.serve_websockets(routes, sockets)
            except KeyboardInterrupt:
                # The native listener has drained. Exit the group normally.
                return
