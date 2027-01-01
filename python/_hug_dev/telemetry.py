"""Opt-in OpenTelemetry spans for registered HTTP operations."""

import sys
from contextlib import AsyncExitStack, ExitStack, contextmanager, suppress
from contextvars import ContextVar
from time import perf_counter_ns, time_ns
from types import ModuleType

from ._providers import _Step
from ._registry import Group

_active = ContextVar("hug_http_trace", default=None)
_asgi_wait = ContextVar("hug_asgi_wait", default=None)


def instrument(app=None, *, tracer_provider=None, propagate=False):
    """Trace the entry module or selected group on its next HTTP startup.

    Supply a configured OpenTelemetry TracerProvider or use the application's
    global provider. Hug never installs a provider, exporter or propagator.
    """
    if app is not None and not isinstance(app, (ModuleType, Group)):
        raise TypeError("Instrument the module or hug.Group served over HTTP.")
    namespace = sys._getframe(1).f_globals if app is None else vars(app)
    if "__hug_telemetry__" in namespace:
        raise ValueError("Instrument this application only once.")
    try:
        from opentelemetry import trace
    except ImportError:
        raise ImportError(
            "Install opentelemetry-sdk in the application environment to trace HTTP."
        ) from None
    tracer = trace.get_tracer("hug.http", tracer_provider=tracer_provider)
    namespace["__hug_telemetry__"] = _Telemetry(tracer, propagate)


@contextmanager
def _stage(name):
    # Never pass a user exception to an SDK context manager. Even a handled
    # denial or redirect may carry sensitive text or a complete URL.
    tracer = _active.get()
    if tracer is None:
        yield
        return
    from opentelemetry import context, trace

    try:
        span = tracer.start_span(name)
        token = context.attach(trace.set_span_in_context(span))
    except Exception:  # noqa: BLE001 - Instrumentation must not retry or skip the operation.
        yield
        return
    try:
        yield
    except BaseException:
        with suppress(Exception):
            span.set_status(trace.StatusCode.ERROR)
        raise
    finally:
        with suppress(Exception):
            context.detach(token)
        with suppress(Exception):
            span.end()


class _Provider(_Step):
    def acquire(self, *args):
        with _stage("hug.provider"):
            super().acquire(*args)

    async def acquire_async(self, *args):
        with _stage("hug.provider"):
            await super().acquire_async(*args)


class _Cleanup(ExitStack):
    def __exit__(self, *exc):
        with _stage("hug.cleanup"):
            return super().__exit__(*exc)


class _AsyncCleanup(AsyncExitStack):
    async def __aexit__(self, *exc):
        with _stage("hug.cleanup"):
            return await super().__aexit__(*exc)


class _Telemetry:
    stage = staticmethod(_stage)
    step = _Provider
    stack = _Cleanup
    async_stack = _AsyncCleanup

    def __init__(self, tracer, propagate):
        self.propagate = propagate
        self.tracer = tracer

    def background(self, callback):
        # Retain only the span identity. The task still starts in an empty context.
        from opentelemetry import context, trace

        if _active.get() is None:
            return callback
        parent = trace.get_current_span().get_span_context()

        async def run():
            token = context.attach(
                trace.set_span_in_context(
                    trace.NonRecordingSpan(parent), context.Context()
                )
            )
            active = _active.set(self.tracer)
            try:
                with _stage("hug.background"):
                    await callback()
            finally:
                _active.reset(active)
                context.detach(token)

        return run

    def queued(self, dispatch):
        submitted = perf_counter_ns()

        def run(*args, **kwargs):
            token = _asgi_wait.set(perf_counter_ns() - submitted)
            try:
                return dispatch(*args, **kwargs)
            finally:
                _asgi_wait.reset(token)

        return run

    def unavailable(self, method, ready):
        # ASGI can reject work before routing. Never guess a template.
        with suppress(Exception):
            request = self.start(method, None, 0)
            request.finish(
                503, None, None, "asgi_capacity_refused" if ready else "not_ready"
            )

    def start(self, method, route, elapsed_ns, parent=None):
        from opentelemetry import context, trace

        if method not in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"):
            method = "_OTHER"
        attributes = {"http.request.method": method}
        if route is not None:
            attributes["http.route"] = route
        start = time_ns() - elapsed_ns
        incoming = context.Context()
        if self.propagate and parent:
            from opentelemetry.trace.propagation.tracecontext import (
                TraceContextTextMapPropagator,
            )

            incoming = TraceContextTextMapPropagator().extract(
                {"traceparent": parent}, context=incoming
            )
        span = self.tracer.start_span(
            f"{method} {route}" if route else method,
            kind=trace.SpanKind.SERVER,
            context=incoming,
            start_time=start,
            attributes=attributes,
        )
        return _Request(self.tracer, span, start)


class _Request:
    def __init__(self, tracer, span, start):
        self.tracer, self.span, self.start = tracer, span, start

    def enter(self):
        from opentelemetry import context, trace

        token = context.attach(trace.set_span_in_context(self.span, context.Context()))
        active = _active.set(self.tracer)

        def leave():
            _active.reset(active)
            context.detach(token)

        return leave

    def finish(self, status, elapsed_ns, wait_ns, outcome):
        from opentelemetry import trace

        try:
            if status is not None:
                self.span.set_attribute("http.response.status_code", status)
                if status >= 500:
                    self.span.set_status(trace.StatusCode.ERROR)
                    self.span.set_attribute("error.type", str(status))
            if wait_ns is not None:
                self.span.set_attribute("hug.queue_wait_ns", wait_ns)
            if (queued := _asgi_wait.get()) is not None:
                self.span.set_attribute("hug.asgi.queue_wait_ns", queued)
            self.span.set_attribute("hug.outcome", outcome or _outcome(status))
        finally:
            self.span.end(
                end_time=None if elapsed_ns is None else self.start + elapsed_ns
            )


def _outcome(status):
    if status is None:
        return "cancelled"
    if status == 503:
        return "unavailable"
    if status >= 500:
        return "error"
    if status in (401, 403):
        return "denied"
    if status >= 400:
        return "rejected"
    return "success"
