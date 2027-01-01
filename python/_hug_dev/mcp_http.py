"""Optional, stateless MCP over Streamable HTTP on Hug's local ASGI host."""

import inspect
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
from types import ModuleType

from . import _mcp
from ._async import AsyncBridge
from ._mcp_app import MCP
from ._surfaces import resolve, review
from .asgi import Application as ASGIApplication
from .asgi import _LifespanError, _reply


class _Bearer:
    """One explicitly configured local capability, never read from ambient state."""

    def __init__(self, token):
        import re

        if not isinstance(token, str) or not re.fullmatch(
            r"[A-Za-z0-9._~+/-]+=*", token
        ):
            raise ValueError("Supply a nonempty bearer token")
        self._token = token

    def __call__(self, header):
        from secrets import compare_digest

        scheme, _, value = (header or "").partition(" ")
        return scheme.lower() == "bearer" and compare_digest(value, self._token)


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
        tools: list[str] | tuple[str, ...] | MCP,
        authorize: Callable[[str | None], bool | Awaitable[bool]],
        path: str = "/mcp",
        **options,
    ):
        try:
            from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
        except ImportError:
            raise ValueError(
                "Install Hug with the mcp-sdk extra (hug[mcp-sdk])."
            ) from None

        if not callable(authorize):
            raise TypeError("Supply an application authorization callback for MCP.")
        if not isinstance(module, ModuleType) or (
            not isinstance(tools, MCP) and not vars(module).get("__file__")
        ):
            raise TypeError("Supply an imported Python module with @hug.mcp tools.")
        catalog = tools if isinstance(tools, MCP) else None
        if catalog is None and (
            not isinstance(tools, (list, tuple))
            or not tools
            or not all(isinstance(name, str) and name for name in tools)
        ):
            raise ValueError("Select a nonempty list or tuple of @hug.mcp tool names.")
        self._authorize = authorize
        self._app = ASGIApplication(
            module, host=host, protocols={path: self._request}, **options
        )
        self._bridge = AsyncBridge()
        if catalog is not None:
            catalog = catalog._published()
            entries = catalog._entries(self._bridge)
        else:
            selected = review(Path(module.__file__).resolve(), "mcp", explicit=True)
            entries = [
                (entry.name, _mcp._plan(fn, self._bridge))
                for fn, entry in resolve(module, selected.narrow(tools))
            ]
        self._server = _mcp._server(
            entries,
            progress=False,
            stateful=False,
            app=catalog,
            bridge=self._bridge,
        )
        self._manager = StreamableHTTPSessionManager(
            self._server,
            stateless=True,
            json_response=True,
            max_request_body_size=65536,
        )

    @asynccontextmanager
    async def lifespan(self, app=None):
        """Manage this mounted child from a parent ASGI application's lifespan."""
        async with self._app.lifespan():
            with self._bridge:
                # Stateless requests open their own SDK sessions. Start application
                # resources once for the host and lend the same state to each one.
                async with self._server.lifespan(self._server) as state:
                    self._server.lifespan = lambda _: nullcontext(state)
                    async with self._manager.run():
                        yield

    async def __call__(self, scope, receive, send):
        if scope["type"] != "lifespan":
            return await self._app(scope, receive, send)
        if (await receive())["type"] != "lifespan.startup":
            raise RuntimeError("Expected ASGI startup.")
        stage = "startup"
        try:
            async with self.lifespan():
                await send({"type": "lifespan.startup.complete"})
                stage = "shutdown"
                if (await receive())["type"] != "lifespan.shutdown":
                    raise RuntimeError("Expected ASGI shutdown.")
        except Exception as exc:
            message = (
                str(exc)
                if isinstance(exc, _LifespanError)
                else f"MCP application {stage} failed."
            )
            await send({"type": f"lifespan.{stage}.failed", "message": message})
            raise
        await send({"type": "lifespan.shutdown.complete"})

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
            if isinstance(self._authorize, _Bearer):
                return await _reply(send, 401, [(b"www-authenticate", b"Bearer")])
            return await _reply(send, 403)
        await self._manager.handle_request(scope, receive, send)
