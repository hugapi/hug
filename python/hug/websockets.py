"""Explicit text WebSockets alongside a selected group on native loopback."""

from collections.abc import Awaitable, Callable, Mapping

from . import _native
from ._async import AsyncBridge
from ._client import _routes
from ._lifespan import registered, resources
from ._registry import Group

_Handler = Callable[[str], Awaitable[str | None]]
_Connect = Callable[[dict], Awaitable[_Handler | None]]


def _adapter(connect, bridge):
    async def open_session(path, query, headers):
        scope = {
            "type": "websocket",
            "scheme": "ws",
            "path": path,
            "raw_path": path.encode("ascii"),
            "root_path": "",
            "query_string": query.encode("ascii"),
            "headers": [(k.encode("ascii"), v.encode("ascii")) for k, v in headers],
        }
        handle = await connect(scope)
        if handle is None:
            return None
        if not callable(handle):
            raise TypeError("Return an async text handler or None.")

        async def reply(text):
            value = await handle(text)
            if value is not None and (
                type(value) is not str
                or len(value) > 4096
                or len(value.encode()) > 4096
            ):
                raise ValueError("Reply with at most 4096 UTF-8 bytes or None.")
            return value

        return lambda text: bridge(reply(text))

    return lambda path, query, headers: bridge(open_session(path, query, headers))


def serve(app: Group, *, websockets: Mapping[str, _Connect]) -> None:
    """Serve a group and exact WebSocket paths on loopback until Ctrl+C."""
    # CPython 3.11/3.12 identify the main thread on first import.
    import threading  # noqa: F401

    if not isinstance(app, Group):
        raise TypeError("Select a hug.Group for the native WebSocket server.")
    if not websockets or not all(callable(fn) for fn in websockets.values()):
        raise ValueError("Map fixed WebSocket paths to async connect functions.")
    with AsyncBridge() as bridge:
        routes = _routes(app, bridge)
        sockets = {path: _adapter(fn, bridge) for path, fn in websockets.items()}
        with resources(registered(app), bridge):
            try:
                _native.serve_websockets(routes, sockets)
            except KeyboardInterrupt:
                # The native listener has drained. Exit the group normally.
                return
