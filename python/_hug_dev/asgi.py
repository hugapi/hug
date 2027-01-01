"""Optional, bounded asyncio ASGI adapter for explicitly registered APIs."""

import asyncio
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, asynccontextmanager
from contextvars import copy_context
from urllib.parse import quote, unquote

from . import _native
from ._client import TestClient
from ._registry import _HTTP, bindings
from .websockets import _COUNT, _open_session, _session_paths, _too_large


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
        and not (scope["type"] == "http" and target == prefix)
        and not target.startswith(prefix + "/")
    ):
        raise ValueError("Expected an unmounted local path.")
    return (target[len(prefix) :] or "/") + ("?" + query if query else "")


class _BodyFailure(Exception):
    def __init__(self, status):
        self.status = status


async def _chunks(receive, limit):
    size = events = empty = 0
    while True:
        event = await receive()
        if event["type"] == "http.disconnect":
            raise _BodyFailure(None)
        if event["type"] != "http.request":
            raise _BodyFailure(400)
        chunk = event.get("body", b"")
        size += len(chunk)
        if size > limit:
            raise _BodyFailure(413)
        if chunk:
            yield chunk
        if not event.get("more_body"):
            return
        empty = 0 if chunk else empty + 1
        if empty >= 1024:
            raise _BodyFailure(408)
        events += 1
        if events % 1024 == 0:
            await asyncio.sleep(0)


class StreamingUpload:
    """An ASGI POST protocol. Consume all chunks before returning None."""

    def __init__(self, consume, *, authorize, max_body_size=65536, timeout=10):
        from inspect import iscoroutinefunction

        if not iscoroutinefunction(consume) or not iscoroutinefunction(authorize):
            raise TypeError("Use async consume(chunks) and authorize(scope) functions.")
        if type(max_body_size) is not int or max_body_size <= 0:
            raise ValueError("Choose a positive byte limit.")
        if type(timeout) not in (int, float) or not 0 < timeout < float("inf"):
            raise ValueError("Choose a positive, finite timeout.")
        self.consume = consume
        self.authorize = authorize
        self.limit = max_body_size
        self.timeout = timeout

    async def __call__(self, scope, receive, send):
        from contextlib import aclosing

        if scope["method"] != "POST":
            return await _reply(send, 405, [(b"allow", b"POST")])
        complete = False

        async def read():
            nonlocal complete
            async for chunk in _chunks(receive, self.limit):
                yield chunk
            complete = True

        try:
            async with asyncio.timeout(self.timeout) as deadline:
                if await self.authorize(scope) is not True:
                    status = 403
                else:
                    async with aclosing(read()) as chunks:
                        result = await self.consume(chunks)
                    status = 204 if complete and result is None else 500
            if deadline.expired():
                status = 408
        except _BodyFailure as exc:
            if exc.status is None:
                return
            status = exc.status
        except TimeoutError:
            status = 408
        except Exception:  # noqa: BLE001 - never expose application failures to the client
            status = 500
        await _reply(send, status)


class _LifespanError(RuntimeError):
    """A public startup or shutdown failure, safe for the host log."""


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
        scheme="http",
        default_version=None,
        negotiation=None,
        concurrency=1,
        stream_concurrency=None,
        body_timeout=10,
    ):
        if type(body_timeout) not in (int, float) or not 0 < body_timeout < float(
            "inf"
        ):
            raise ValueError("Choose a positive, finite ASGI body_timeout in seconds.")
        self._body_timeout = body_timeout
        if type(concurrency) is not int or not 1 <= concurrency <= 8:
            raise ValueError("Choose ASGI concurrency from 1 to 8.")
        self._concurrency = concurrency
        if stream_concurrency is None:
            stream_concurrency = max(2, concurrency)
        if type(stream_concurrency) is not int or not 1 <= stream_concurrency <= 64:
            raise ValueError("Choose stream_concurrency from 1 to 64.")
        self._stream_concurrency = stream_concurrency
        self._negotiation = negotiation
        if prefix and not re.fullmatch(r"(/[a-zA-Z0-9_-]+)+", prefix):
            raise ValueError("Use an absolute mount prefix without a trailing slash.")
        self._prefix = prefix
        if scheme not in ("http", "https"):
            raise ValueError("Use scheme='http' or 'https'.")
        self._scheme = scheme
        from ._registry import _version_number

        self._default_version = (
            None if default_version is None else _version_number(default_version)
        )
        if not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", host):
            raise ValueError("Supply a host name with optional port, without a scheme.")
        self._host = host.lower().encode("ascii")
        self._origin = scheme.encode("ascii") + b"://" + self._host
        self._app = app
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
        self._session_paths = _session_paths(self._sockets)
        self._socket_tasks = set()
        if after_response is not None and not callable(after_response):
            raise TypeError("Supply an async after_response callback.")
        self._after = after_response
        self._pool = None
        self._ready = False
        self._pending = set()
        self._active = 0
        self._active_streams = 0

    async def _lifespan(self, receive, send):
        if (await receive())["type"] != "lifespan.startup" or self._pool is not None:
            raise RuntimeError("Expected one ASGI lifespan per application.")
        stage = "startup"
        try:
            async with self.lifespan():
                await send({"type": "lifespan.startup.complete"})
                stage = "shutdown"
                if (await receive())["type"] != "lifespan.shutdown":
                    raise RuntimeError("Expected ASGI shutdown.")
        except _LifespanError as exc:
            await send({"type": f"lifespan.{stage}.failed", "message": str(exc)})
            raise
        else:
            await send({"type": "lifespan.shutdown.complete"})

    @asynccontextmanager
    async def lifespan(self, app=None):
        """Manage this mounted child from a parent ASGI application's lifespan."""
        if self._pool is not None:
            raise RuntimeError("Expected one ASGI lifespan per application.")
        loop = asyncio.get_running_loop()
        self._streams = set()
        for route in bindings(self._app):
            if route.streaming:
                from .middleware import CORSMiddleware

                if self._negotiation or any(
                    type(hook.source) is not CORSMiddleware
                    for hook in vars(self._app).get("__hug_middleware__", ())
                ):
                    raise _LifespanError(
                        "Use stream paths without response negotiation or middleware other than CORS."
                    ) from None
                self._streams.add((route.http_kind, route.name))
            if not route.http:
                continue
            if route.kind not in (*_HTTP, "stream", "stream_post") or any(
                source == "header" and key.lower() in ("host", "origin")
                for source, key in route.inputs.values()
            ):
                raise _LifespanError(
                    "Select HTTP API routes without Host or Origin parameters."
                ) from None
        self._pool = ThreadPoolExecutor(max_workers=1)
        # Lifespan entry and exit always share one thread. Concurrent
        # dispatch requires explicit opt-in to thread-safe shared resources.
        self._requests = (
            self._pool
            if self._concurrency == 1
            else ThreadPoolExecutor(max_workers=self._concurrency)
        )
        self._stream_pool = ThreadPoolExecutor(max_workers=self._stream_concurrency)
        self._stream_pending = set()
        self._client = TestClient(
            self._app,
            default_version=self._default_version,
            negotiation=self._negotiation,
            _docs_prefix=self._prefix,
            _external_host=self._host.decode("ascii"),
        )
        cancelled = None
        try:
            try:
                await loop.run_in_executor(self._pool, self._client.__enter__)
            except Exception:  # noqa: BLE001 - keep resource details private
                raise _LifespanError("Hug API startup failed.") from None
            self._ready = True
            yield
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
                    for task in self._socket_tasks:
                        if not task.cancelling():
                            task.cancel()
                    await drain(set(self._socket_tasks))
                    await drain(self._pending | self._stream_pending)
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
        if not closed:
            raise _LifespanError("Hug API cleanup failed.")

    def _headers(self, scope, target):
        hosts, origins, pairs = [], [], []
        size = 0
        for index, (name, value) in enumerate(scope.get("headers", ())):
            size += len(name) + len(value)
            if index >= 100 or size > 16384:
                raise ValueError("Too many headers.")
            if not re.fullmatch(
                rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name
            ) or not re.fullmatch(rb"[\t -~]*", value):
                raise ValueError("Malformed HTTP header.")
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
            and origins != [self._origin]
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
        if origins and origins != [self._origin]:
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
            scheme = self._scheme.replace("http", "ws") if socket else self._scheme
            if scope.get("scheme", "ws" if socket else "http") != scheme:
                raise PermissionError
            target = _target(scope, self._prefix)
            headers = self._headers(scope, target)
            if target is None or len(target) > 8192:
                status = 414
            elif not self._ready:
                status = 503
            else:
                from ._compat import _route_rank

                streaming = not socket and any(
                    verb == scope["method"].lower()
                    and _route_rank(template, target.partition("?")[0])
                    for verb, template in self._streams
                )
                full = (
                    self._active_streams >= self._stream_concurrency
                    if streaming
                    else self._active >= 16
                )
                status = 503 if full else None
        except ValueError:
            status = 400
        except PermissionError:
            status = 403
        if status:
            if socket:
                return await send({"type": "websocket.close", "code": 1008})
            if status == 503:
                return await self._unavailable(scope, send)
            return await _reply(send, status)
        if streaming:
            self._active_streams += 1
        else:
            self._active += 1
        try:
            if socket:
                task = asyncio.create_task(
                    self._websocket(scope, receive, send, target)
                )
                self._socket_tasks.add(task)
                try:
                    await task
                finally:
                    self._socket_tasks.discard(task)
            elif protocol := self._protocols.get(target.partition("?")[0]):
                await protocol(scope, receive, send)
            else:
                await self._http(scope, receive, send, target, headers, streaming)
        finally:
            if streaming:
                self._active_streams -= 1
            else:
                self._active -= 1

    def _cors_headers(self, scope):
        from types import SimpleNamespace

        from ._local_calls import Request
        from .middleware import CORSMiddleware

        fields = {}
        origins = [v for k, v in scope.get("headers", ()) if k.lower() == b"origin"]
        if len(origins) == 1:
            request = Request(
                scope["path"], [("origin", origins[0].decode("ascii").lower())]
            )
            request.method = scope["method"]
            for hook in vars(self._app).get("__hug_middleware__", ()):
                if isinstance(hook.source, CORSMiddleware):
                    hook.source.process_response(
                        request, SimpleNamespace(headers=fields)
                    )
        return [(k.encode("ascii"), v.encode("ascii")) for k, v in fields.items()]

    async def _early(self, scope, send, status):
        await _reply(send, status, self._cors_headers(scope))

    async def _unavailable(self, scope, send):
        if telemetry := vars(self._app).get("__hug_telemetry__"):
            telemetry.unavailable(scope.get("method"), self._ready)
        await self._early(scope, send, 503)

    async def _http(self, scope, receive, send, target, headers, streaming):
        try:
            limit = self._client._body_limit(scope["method"], target, headers)
        except ValueError:
            return await _reply(send, 400)
        body = bytearray()
        try:
            async with asyncio.timeout(self._body_timeout):
                async for chunk in _chunks(receive, limit):
                    body.extend(chunk)
        except TimeoutError:
            return await self._early(scope, send, 408)
        except _BodyFailure as exc:
            if exc.status is None:
                return
            return await self._early(scope, send, exc.status)
        if not self._ready:
            return await self._unavailable(scope, send)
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
                    fields.extend(self._cors_headers(scope))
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

        pending = self._stream_pending if streaming else self._pending
        if len(pending) >= (self._stream_concurrency if streaming else 8):
            return await self._unavailable(scope, send)
        if streaming:
            watcher = asyncio.create_task(disconnected())
        pool = self._stream_pool if streaming else self._requests
        dispatch = self._client.request
        if telemetry := vars(self._app).get("__hug_telemetry__"):
            dispatch = telemetry.queued(dispatch)
        request = pool.submit(
            copy_context().run,
            dispatch,
            method,
            target,
            headers=headers,
            content=bytes(body),
            _emit=emit if streaming else None,
        )
        future = asyncio.wrap_future(request)
        pending.add(future)
        future.add_done_callback(pending.discard)
        try:
            response = await asyncio.shield(future)
        except asyncio.CancelledError:
            # Skip queued calls. Running callbacks cannot be interrupted.
            stopped = True
            request.cancel()
            future.add_done_callback(_observe)
            raise
        except Exception as exc:
            # Middleware can fail after a committed write. Never log its message,
            # request path, source lines or locals, which may contain private data.
            if stopped or not self._ready:
                return
            if started:
                raise
            tb = exc.__traceback__
            while tb and tb.tb_next:
                tb = tb.tb_next
            location = (
                f" in {tb.tb_frame.f_globals.get('__name__', '?')}.{tb.tb_frame.f_code.co_name} at line {tb.tb_lineno}"
                if tb
                else ""
            )
            print(
                f"Hug: {method} dispatch failed ({type(exc).__name__}){location}. Check effects before retrying.",
                file=sys.stderr,
            )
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

    async def _websocket(self, scope, receive, send, target):
        connect = self._sockets.get(scope["path"][len(self._prefix) :])
        code = 1008
        try:
            async with asyncio.timeout(60):
                if callable(connect):
                    handle = await connect(scope)
                    if handle is not None:
                        await send({"type": "websocket.accept"})
                        code = await _messages(handle, receive, send)
                else:
                    path = target.partition("?")[0]
                    for pattern, match in self._session_paths.items():
                        if (params := match(path)) is not None:
                            socket = await _open_session(
                                self._sockets[pattern], scope, params
                            )
                            if socket is not None:
                                await send({"type": "websocket.accept"})
                                code = await _duplex(socket, receive, send)
                            break
        except TimeoutError:
            code = 1001
        except Exception:
            async with asyncio.timeout(1):
                await send({"type": "websocket.close", "code": 1011})
            raise
        if code:
            async with asyncio.timeout(1):
                await send({"type": "websocket.close", "code": code})


def _observe(future):
    if not future.cancelled():
        future.exception()


async def _duplex(socket, receive, send):
    async def write(message):
        key = "text" if type(message) is str else "bytes"
        await send({"type": "websocket.send", key: message})

    # Keep watching for disconnect even when the application only pushes
    # updates. The inbox can hold at most one connection's input budget.
    async def read():
        for count in range(_COUNT + 1):
            event = await receive()
            if event["type"] == "websocket.disconnect":
                return None
            if count == _COUNT:
                return 1000
            text, binary = event.get("text"), event.get("bytes")
            if event["type"] != "websocket.receive" or not (
                (type(text) is str and binary is None)
                or (type(binary) is bytes and text is None)
            ):
                return 1003
            message = text if text is not None else binary
            if _too_large(message):
                return 1009
            socket._incoming.put_nowait(message)

    handler = asyncio.create_task(socket._run(write))
    reader = asyncio.create_task(read())
    try:
        done, _ = await asyncio.wait(
            (handler, reader), return_when=asyncio.FIRST_COMPLETED
        )
        return reader.result() if reader in done else handler.result()
    finally:
        for task in (handler, reader):
            if not task.done() and not task.cancelling():
                task.cancel()
        await asyncio.gather(handler, reader, return_exceptions=True)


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
