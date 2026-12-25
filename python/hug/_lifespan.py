"""One resource scope per registered development worker."""

import inspect
import sys
from collections.abc import Callable
from contextlib import AsyncExitStack, ExitStack, asynccontextmanager, contextmanager
from typing import TypeVar

from ._signatures import shape

_F = TypeVar("_F", bound=Callable)


def lifespan(function: _F) -> _F:
    """Register a generator that yields once between startup and shutdown."""
    if not (
        inspect.isgeneratorfunction(function) or inspect.isasyncgenfunction(function)
    ):
        raise TypeError("Use @hug.lifespan on a generator that yields once.")
    if shape(function).parameters:
        raise ValueError("A worker lifespan takes no parameters.")
    hooks = sys._getframe(1).f_globals.setdefault("__hug_lifespans__", [])
    if any(existing is function for existing in hooks):
        raise ValueError("Register each worker lifespan only once.")
    hooks.append(function)
    return function


def registered(module):
    return tuple(vars(module).get("__hug_lifespans__", ()))


def _check(value):
    if value is not None:
        raise ValueError("Use a bare yield in a worker lifespan.")


@contextmanager
def resources(hooks, bridge):
    if not any(inspect.isasyncgenfunction(hook) for hook in hooks):
        with ExitStack() as stack:
            for hook in hooks:
                _check(stack.enter_context(contextmanager(hook)()))
            yield
        return

    # Keep async enter and exit in the same task, including when a later
    # hook fails to start. The native server stays on the worker thread.
    import asyncio
    from concurrent.futures import FIRST_COMPLETED, Future, wait

    ready = Future()
    stop = Future()

    async def session():
        async with AsyncExitStack() as stack:
            for hook in hooks:
                if inspect.isasyncgenfunction(hook):
                    _check(await stack.enter_async_context(asynccontextmanager(hook)()))
                else:
                    _check(stack.enter_context(contextmanager(hook)()))
            ready.set_result(None)
            await asyncio.wrap_future(stop)

    task = bridge.submit(session())
    try:
        wait([ready, task], return_when=FIRST_COMPLETED)
        if task.done():
            task.result()
            raise RuntimeError("Worker startup ended before readiness.")
        yield
    finally:
        if not stop.done():
            stop.set_result(None)
        task.result()
