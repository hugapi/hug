"""Explicit streaming generators. Keep projection and cleanup inside request scope."""

import inspect
from collections.abc import AsyncIterator, Iterator
from contextlib import aclosing, closing
from dataclasses import dataclass
from typing import Generic, TypeVar, get_args, get_origin

from ._projection import ProjectionError, compile_result

_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class ServerSentEvent(Generic[_T]):
    """Publish projected JSON with optional public SSE fields. Retry is in ms."""

    data: _T
    event: str | None = None
    id: str | None = None
    retry: int | None = None


def item_type(annotation):
    args = get_args(annotation)
    if get_origin(annotation) not in (Iterator, AsyncIterator) or len(args) != 1:
        raise TypeError("Declare Iterator[T] or AsyncIterator[T] for a stream.")
    return args[0]


def has_event_fields(annotation):
    return get_origin(item_type(annotation)) is ServerSentEvent


def _projection(annotation, binding):
    item = item_type(annotation)
    if binding.stream_format == "binary":
        if item is not bytes or binding.include is not None:
            raise TypeError(
                "Declare Iterator[bytes] or AsyncIterator[bytes] without include "
                "for format='binary'."
            )

        def chunk(value):
            if type(value) is not bytes or not value:
                raise ProjectionError("Yield nonempty bytes for a binary stream.")
            return value

        return chunk
    if get_origin(item) is ServerSentEvent:
        if binding.stream_format != "sse":
            raise TypeError("Use format='sse' for ServerSentEvent[T].")
        project = compile_result(
            get_args(item)[0], include=binding.include, local_datetime=True
        )

        def event(value):
            if type(value) is not ServerSentEvent:
                raise ProjectionError("Yield a ServerSentEvent.")
            for field in (value.event, value.id):
                if field is not None and (
                    type(field) is not str or any(c in field for c in "\r\n\0")
                ):
                    raise ProjectionError("Use single-line SSE fields without NUL.")
            if value.retry is not None and (
                type(value.retry) is not int or not 0 <= value.retry <= 2**31 - 1
            ):
                raise ProjectionError("Use a nonnegative 32-bit retry in milliseconds.")
            return project(value.data), value.event, value.id, value.retry

        return event
    if item is ServerSentEvent:
        raise TypeError("Declare the data type with ServerSentEvent[T].")
    if item is bytes:
        raise TypeError("Use format='binary' to stream bytes.")
    return compile_result(item, include=binding.include, local_datetime=True)


def streaming(function, annotation, binding, call, bridge, scoped, telemetry=None):
    from contextlib import nullcontext

    def stage():
        return telemetry.stage("hug.stream") if telemetry else nullcontext()

    from ._async import begin_cleanup

    project = _projection(annotation, binding)
    if get_origin(annotation) is Iterator:
        if not inspect.isgeneratorfunction(function):
            raise TypeError("Use a generator function for Iterator[T].")

        def produce(emit, /, **kwargs):
            with stage(), closing(call(**kwargs)) as rows:
                for row in rows:
                    emit(project(row))

        return produce

    if not inspect.isasyncgenfunction(function):
        raise TypeError("Use an async generator function for AsyncIterator[T].")

    async def consume(emit, /, **kwargs):
        with stage():
            await produce_rows(emit, **kwargs)

    async def produce_rows(emit, /, **kwargs):
        import asyncio

        async with aclosing(call(**kwargs)) as rows:
            try:
                count = 0
                async for row in rows:
                    item = project(row)
                    if not emit.try_emit(item):
                        # Yield once to the consumer before scheduling a
                        # blocking wait on a saturated queue.
                        await asyncio.sleep(0)
                        if not emit.try_emit(item):
                            await asyncio.to_thread(emit, item)
                    count += 1
                    if count % 64 == 0:
                        # A generator need not await between yields.
                        await asyncio.sleep(0)
            finally:
                begin_cleanup()

    if scoped:
        return consume

    def produce_async(emit, /, **kwargs):
        return bridge(consume(emit, **kwargs))

    return produce_async
