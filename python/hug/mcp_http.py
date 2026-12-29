"""Optional, stateless MCP over Streamable HTTP on Hug's local ASGI host."""

import inspect
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack
from pathlib import Path
from types import ModuleType

from . import _mcp
from ._async import AsyncBridge
from ._surfaces import resolve, review
from .asgi import Application as ASGIApplication
from .asgi import _reply


class Application:
    """Serve one trusted module's HTTP routes and an explicit subset of its MCP tools.

    The required authorize callback receives the single Authorization header
    or None on every MCP POST. Only True permits the request. Use one instance
    per ASGI lifespan and drain requests before sending shutdown.
    """

    def __init__(
        self,
        module: ModuleType,
        *,
        host: str,
        tools: list[str] | tuple[str, ...],
        authorize: Callable[[str | None], bool | Awaitable[bool]],
        path: str = "/mcp",
        **options,
    ):
        try:
            from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
        except ImportError:
            raise ValueError("Install Hug with the mcp extra (hug[mcp]).") from None

        if not callable(authorize):
            raise TypeError("Supply an application authorization callback for MCP.")
        if not isinstance(module, ModuleType) or not vars(module).get("__file__"):
            raise TypeError("Supply an imported Python module with @hug.mcp tools.")
        if (
            not isinstance(tools, (list, tuple))
            or not tools
            or not all(isinstance(name, str) and name for name in tools)
        ):
            raise ValueError("Select a nonempty list or tuple of @hug.mcp tool names.")
        self._authorize = authorize
        self._app = ASGIApplication(
            module, host=host, protocols={path: self._request}, **options
        )
        selected = review(Path(module.__file__).resolve(), "mcp", explicit=True)
        self._bridge = AsyncBridge()
        entries = [
            (entry.name, _mcp._plan(fn, self._bridge))
            for fn, entry in resolve(module, selected.narrow(tools))
        ]
        self._manager = StreamableHTTPSessionManager(
            _mcp._server(entries, progress=False),
            stateless=True,
            json_response=True,
            max_request_body_size=65536,
        )

    async def __call__(self, scope, receive, send):
        if scope["type"] != "lifespan":
            return await self._app(scope, receive, send)

        async with AsyncExitStack() as stack:
            stack.enter_context(self._bridge)
            await stack.enter_async_context(self._manager.run())

            async def lifecycle():
                event = await receive()
                if event["type"] == "lifespan.shutdown":
                    # Stop SDK tasks before Hug releases module resources.
                    await stack.aclose()
                return event

            await self._app(scope, lifecycle, send)

    async def _request(self, scope, receive, send):
        if scope["method"] != "POST":
            return await _reply(send, 405, [(b"allow", b"POST")])
        credentials = [
            value
            for key, value in scope.get("headers", ())
            if key.lower() == b"authorization"
        ]
        if len(credentials) > 1:
            return await _reply(send, 403)
        try:
            allowed = self._authorize(
                credentials[0].decode("ascii") if credentials else None
            )
            if inspect.isawaitable(allowed):
                allowed = await allowed
        except PermissionError:
            allowed = False
        except (Exception, SystemExit):  # noqa: BLE001 - never return verifier details
            return await _reply(send, 500)
        if allowed is not True:
            return await _reply(send, 403)
        await self._manager.handle_request(scope, receive, send)
