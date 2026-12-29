"""Explicit streaming generators. Keep projection and cleanup inside request scope."""

import inspect
from collections.abc import AsyncIterator, Iterator
from contextlib import aclosing, closing
from typing import get_args, get_origin

from ._async import begin_cleanup
from ._projection import compile_result


def item_type(annotation):
    args = get_args(annotation)
    if get_origin(annotation) not in (Iterator, AsyncIterator) or len(args) != 1:
        raise TypeError("Declare Iterator[T] or AsyncIterator[T] for a stream.")
    return args[0]


def streaming(function, annotation, include, call, bridge, scoped):
    project = compile_result(item_type(annotation), include=include)
    if get_origin(annotation) is Iterator:
        if not inspect.isgeneratorfunction(function):
            raise TypeError("Use a generator function for Iterator[T].")

        def produce(emit, /, **kwargs):
            with closing(call(**kwargs)) as rows:
                for row in rows:
                    emit(project(row))

        return produce

    if not inspect.isasyncgenfunction(function):
        raise TypeError("Use an async generator function for AsyncIterator[T].")

    async def consume(emit, /, **kwargs):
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
