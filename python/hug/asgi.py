"""Optional, bounded asyncio ASGI adapter for explicitly registered APIs."""

import asyncio
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from contextvars import copy_context
from urllib.parse import quote, unquote

from . import _native
from ._client import TestClient, application, check_served_validation
from ._registry import _HTTP, bindings


async def _reply(send, status, headers=(), body=b""):
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def _target(scope, prefix=""):
    path = scope["path"]
    raw = scope.get("raw_path")
    if any(
        len(value) > 8192
        for value in (path, raw or b"", scope.get("query_string", b""))
    ):
        return None
    target = quote(path, safe="/") if raw is None else raw.decode("ascii")
    query = scope.get("query_string", b"").decode("ascii")
    if (
        not path.startswith("/")
        or path.startswith("//")
        or not target.startswith("/")
        or not re.fullmatch(r"[!-~]+", target + query)
        or "?" in target
        or "#" in target + query
        or unquote(target, errors="strict") != path
        or scope.get("root_path", "") != prefix
        or prefix
        and not target.startswith(prefix + "/")
    ):
        raise ValueError("Expected an unmounted local path.")
    return target[len(prefix) :] + ("?" + query if query else "")


class Application:
    """Serve one Hug module or group per asyncio lifespan, behind an exact host."""

    def __init__(
        self,
        app,
        *,
        host: str,
        websockets=None,
        protocols=None,
        after_response=None,
        prefix="",
        default_version=None,
        negotiation=None,
        legacy_http=False,
        concurrency=1,
    ):
        if type(concurrency) is not int or not 1 <= concurrency <= 8:
            raise ValueError("Choose ASGI concurrency from 1 to 8.")
        self._concurrency = concurrency
        self._legacy_http = legacy_http
        self._negotiation = negotiation
        if prefix and not re.fullmatch(r"(/[a-zA-Z0-9_-]+)+", prefix):
            raise ValueError("Use an absolute mount prefix without a trailing slash.")
        self._prefix = prefix
        from ._registry import _version_number

        self._default_version = (
            None if default_version is None else _version_number(default_version)
        )
        if not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", host):
            raise ValueError("Supply a host name with optional port, without a scheme.")
        self._host = host.lower().encode("ascii")
        self._app = application(app)
        self._protocols = dict(protocols or {})
        for path, protocol in self._protocols.items():
            if not re.fullmatch(r"(/[a-zA-Z0-9_-]+)+", path) or not callable(protocol):
                raise ValueError("Map exact HTTP paths to ASGI applications.")
            if any(
                route.http
                and _native.route_conflict(path, "protocol", route.name, route.kind)
                for route in bindings(self._app)
            ):
                raise ValueError(f"Duplicate protocol path {path}")
        self._sockets = dict(websockets or {})
        for path, connect in self._sockets.items():
            if (
                not path.startswith("/")
                or path.startswith("//")
                or not callable(connect)
            ):
                raise ValueError("Map explicit WebSocket paths to connect functions.")
        if after_response is not None and not callable(after_response):
            raise TypeError("Supply an async after_response callback.")
        self._after = after_response
        self._pool = None
        self._ready = False
        self._pending = set()
        self._active = 0

    async def _lifespan(self, receive, send):
        if (await receive())["type"] != "lifespan.startup" or self._pool is not None:
            raise RuntimeError("Expected one ASGI lifespan per application.")
        loop = asyncio.get_running_loop()
        self._streams = set()
        for route in bindings(self._app):
            try:
                check_served_validation(route)
            except ValueError as exc:
                await send({"type": "lifespan.startup.failed", "message": str(exc)})
                return
            if route.kind == "stream":
                if (
                    "{" in route.name
                    or self._negotiation
                    or vars(self._app).get("__hug_middleware__")
                ):
                    await send(
                        {
                            "type": "lifespan.startup.failed",
                            "message": "Use fixed stream paths without response negotiation or middleware.",
                        }
                    )
                    return
                self._streams.add(route.name)
            if not route.http:
                continue
            if route.kind not in (*_HTTP, "stream") or any(
                source == "header" and key.lower() in ("host", "origin")
                for source, key in route.inputs.values()
            ):
                await send(
                    {
                        "type": "lifespan.startup.failed",
                        "message": "Select HTTP API routes without Host or Origin parameters.",
                    }
                )
                return
        self._pool = ThreadPoolExecutor(max_workers=1)
        # Lifespan entry and exit always share one thread. Concurrent
        # dispatch requires explicit opt-in to thread-safe shared resources.
        self._requests = (
            self._pool
            if self._concurrency == 1
            else ThreadPoolExecutor(max_workers=self._concurrency)
        )
        self._stream_pool = ThreadPoolExecutor(max_workers=2)
        self._stream_pending = set()
        self._client = TestClient(
            self._app,
            default_version=self._default_version,
            negotiation=self._negotiation,
            legacy_http=self._legacy_http,
        )
        cancelled = None
        try:
            try:
                await loop.run_in_executor(self._pool, self._client.__enter__)
            except Exception:  # noqa: BLE001 - keep resource details private
                await send(
                    {
                        "type": "lifespan.startup.failed",
                        "message": "Hug API startup failed.",
                    }
                )
                return
            self._ready = True
            await send({"type": "lifespan.startup.complete"})
            if (await receive())["type"] != "lifespan.shutdown":
                raise RuntimeError("Expected ASGI shutdown.")
        except asyncio.CancelledError as exc:
            cancelled = exc
            raise
        finally:
            self._ready = False

            # asyncio.wait leaves its inputs running on cancellation. A
            # separate cleanup task could itself be cancelled by Runner.
            shielded = False

            async def drain(pending):
                nonlocal cancelled, shielded
                while pending:
                    try:
                        _, pending = await asyncio.wait(pending)
                    except asyncio.CancelledError as exc:
                        if cancelled is None:
                            cancelled = exc
                        # AnyIO cancel scopes cancel again at every await.
                        # Shield only after observing the first cancellation.
                        if not shielded and "anyio" in sys.modules:
                            from anyio import CancelScope

                            scopes.enter_context(CancelScope(shield=True))
                            shielded = True
                        pending = {f for f in pending if not f.done()}

            try:
                with ExitStack() as scopes:
                    await drain(set(self._pending))
                    close = loop.run_in_executor(self._pool, self._client.close)
                    await drain({close})
                try:
                    close.result()
                    closed = True
                except Exception:  # noqa: BLE001 - keep resource details private
                    closed = False
                if cancelled is not None:
                    raise cancelled
            finally:
                self._stream_pool.shutdown(wait=False)
                if self._requests is not self._pool:
                    self._requests.shutdown(wait=False)
                self._pool.shutdown(wait=False)
                self._pool = None
        if closed:
            await send({"type": "lifespan.shutdown.complete"})
        else:
            await send(
                {
                    "type": "lifespan.shutdown.failed",
                    "message": "Hug API cleanup failed.",
                }
            )

    def _headers(self, scope, target):
        hosts, origins, pairs = [], [], []
        size = 0
        for index, (name, value) in enumerate(scope.get("headers", ())):
            size += len(name) + len(value)
            if index >= 100 or size > 16384:
                raise ValueError("Too many headers.")
            name = name.lower()
            if name == b"host":
                hosts.append(value.lower())
            elif name == b"origin":
                origins.append(value.lower())
            else:
                pairs.append((name.decode("ascii"), value.decode("ascii")))
        from .middleware import allowed

        if hosts != [self._host] or len(origins) > 1:
            raise PermissionError
        if (
            origins
            and origins != [b"http://" + self._host]
            and scope["type"] == "http"
            and (
                allowed(self._app, origins[0].decode("ascii"))
                or (
                    self._ready
                    and scope.get("method") == "GET"
                    and target is not None
                    and target.partition("?")[0] in self._client._public_cors
                )
            )
        ):
            pairs.append(("origin", origins[0].decode("ascii")))
            return pairs
        if origins and origins != [b"http://" + self._host]:
            raise PermissionError
        # The native in-process transport uses a fixed local authority.
        # Only translate after checking both external values above.
        if origins:
            pairs.append(("origin", "http://127.0.0.1:0"))
        return pairs

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        if kind == "lifespan":
            return await self._lifespan(receive, send)
        if kind not in ("http", "websocket"):
            raise ValueError("Unsupported ASGI scope.")
        socket = kind == "websocket"
        if socket and (await receive())["type"] != "websocket.connect":
            return
        try:
            scheme = "ws" if socket else "http"
            if scope.get("scheme", scheme) != scheme:
                raise PermissionError
            target = _target(scope, self._prefix)
            headers = self._headers(scope, target)
            if target is None or len(target) > 8192:
                status = 414
            elif not self._ready or self._active >= 16:
                status = 503
            else:
                status = None
        except ValueError:
            status = 400
        except PermissionError:
            status = 403
        if status:
            if socket:
                return await send({"type": "websocket.close", "code": 1008})
            return await _reply(send, status)
        self._active += 1
        try:
            if socket:
                await self._websocket(scope, receive, send)
            elif protocol := self._protocols.get(target.partition("?")[0]):
                await protocol(scope, receive, send)
            else:
                await self._http(scope, receive, send, target, headers)
        finally:
            self._active -= 1

    async def _http(self, scope, receive, send, target, headers):
        body = bytearray()
        deadline = asyncio.get_running_loop().time() + 10
        for _ in range(1024):
            try:
                async with asyncio.timeout_at(deadline):
                    event = await receive()
            except TimeoutError:
                return await _reply(send, 408)
            if event["type"] == "http.disconnect":
                return
            if event["type"] != "http.request":
                return await _reply(send, 400)
            chunk = event.get("body", b"")
            if len(body) + len(chunk) > 65536:
                return await _reply(send, 413)
            body.extend(chunk)
            if not event.get("more_body"):
                break
        else:
            return await _reply(send, 413)
        if not self._ready or len(self._pending) >= 8:
            return await _reply(send, 503)
        method = scope["method"]
        if not re.fullmatch("[A-Z]+", method):
            return await _reply(send, 400)
        loop = asyncio.get_running_loop()
        started = False
        stopped = False

        watcher = None

        async def disconnected():
            nonlocal stopped
            if (await receive())["type"] == "http.disconnect":
                stopped = True

        async def deliver(item):
            nonlocal started
            if stopped:
                raise BrokenPipeError
            async with asyncio.timeout(10):
                if isinstance(item, list):
                    started = True
                    fields = [(k.encode("ascii"), v.encode("latin1")) for k, v in item]
                    await send(
                        {
                            "type": "http.response.start",
                            "status": 200,
                            "headers": fields,
                        }
                    )
                else:
                    await send(
                        {"type": "http.response.body", "body": item, "more_body": True}
                    )

        def emit(item):
            if stopped or not self._ready:
                raise BrokenPipeError
            if item is None:
                return
            # Wait for downstream backpressure before polling the native stream.
            asyncio.run_coroutine_threadsafe(deliver(item), loop).result()

        streaming = scope["path"][len(self._prefix) :] in self._streams
        if streaming and len(self._stream_pending) >= 2:
            return await _reply(send, 503)
        if streaming:
            watcher = asyncio.create_task(disconnected())
        pool = self._stream_pool if streaming else self._requests
        request = pool.submit(
            copy_context().run,
            self._client.request,
            method,
            target,
            headers=headers,
            content=bytes(body),
            _emit=emit if streaming else None,
        )
        future = asyncio.wrap_future(request)
        if streaming:
            self._stream_pending.add(future)
            future.add_done_callback(self._stream_pending.discard)
        self._pending.add(future)
        future.add_done_callback(self._pending.discard)
        try:
            response = await asyncio.shield(future)
        except asyncio.CancelledError:
            # Skip queued calls. Running callbacks cannot be interrupted.
            stopped = True
            request.cancel()
            future.add_done_callback(_observe)
            raise
        except ValueError:
            return await _reply(send, 400)
        except OSError:
            if stopped or not self._ready:
                return
            if started:
                raise
            return await _reply(send, 500)
        finally:
            if watcher:
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)
        if stopped:
            return
        if started:
            await send({"type": "http.response.body", "body": b""})
            if self._after:
                async with asyncio.timeout(5):
                    await self._after(scope, 200)
            return
        fields = [
            (k.lower().encode("ascii"), v.encode("latin1"))
            for k, v in response.headers.raw_items()
        ]
        await _reply(send, response.status_code, fields, response.content)
        if self._after and 200 <= response.status_code < 300:
            async with asyncio.timeout(5):
                await self._after(scope, response.status_code)

    async def _websocket(self, scope, receive, send):
        connect = self._sockets.get(scope["path"])
        code = 1008
        try:
            async with asyncio.timeout(60):
                handle = await connect(scope) if connect else None
                if handle is not None:
                    await send({"type": "websocket.accept"})
                    code = await _messages(handle, receive, send)
        except TimeoutError:
            code = 1001
        except Exception:
            await send({"type": "websocket.close", "code": 1011})
            raise
        if code:
            await send({"type": "websocket.close", "code": code})


def _observe(future):
    if not future.cancelled():
        future.exception()


async def _messages(handle, receive, send):
    for _ in range(64):
        event = await receive()
        if event["type"] == "websocket.disconnect":
            return None
        text = event.get("text")
        if event["type"] != "websocket.receive" or not isinstance(text, str):
            return 1003
        if len(text) > 4096 or len(text.encode()) > 4096:
            return 1009
        reply = await handle(text)
        if reply is None:
            break
        if (
            not isinstance(reply, str)
            or len(reply) > 4096
            or len(reply.encode()) > 4096
        ):
            return 1011
        await send({"type": "websocket.send", "text": reply})
    return 1000
