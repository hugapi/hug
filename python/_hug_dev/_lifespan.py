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
    namespace = sys._getframe(1).f_globals
    register(function, namespace)
    namespace.setdefault("__hug_module_hooks__", []).append(function)
    return function


def register(function, namespace):
    if not (
        inspect.isgeneratorfunction(function) or inspect.isasyncgenfunction(function)
    ):
        raise TypeError("Use @hug.lifespan on a generator that yields once.")
    if shape(function).parameters:
        raise ValueError("A worker lifespan takes no parameters.")
    hooks = namespace.setdefault("__hug_lifespans__", [])
    if any(existing is function for existing in hooks):
        raise ValueError("Register each worker lifespan only once.")
    hooks.append(function)
    return function


def include(namespace, group):
    """Share each explicitly included HTTP hook once per application."""
    for hook in registered(group):
        hooks = namespace.setdefault("__hug_lifespans__", [])
        if all(previous is not hook for previous in hooks):
            hooks.append(hook)


def registered(module, *, http=True):
    # Group lifespans belong to HTTP mounts only. Module hooks surround
    # file applications across the six adapters.
    key = "__hug_lifespans__" if http else "__hug_module_hooks__"
    found = {id(hook): hook for hook in vars(module).get(key, ())}
    for item in getattr(module, "_items", ()) if http else ():
        # Only what a group inside offers over HTTP needs its resources.
        group = getattr(item, "group", None)
        if group and "http" not in item.hidden and group.entries("http"):
            found.update({id(hook): hook for hook in registered(group)})
    return tuple(found.values())


def _check(value):
    if value is not None:
        raise ValueError("Use a bare yield in a worker lifespan.")


def _provider_hook(steps, bridge):
    """Start only dependencies of selected routes, after explicit lifespan hooks."""
    values = {}

    @contextmanager
    def private():
        try:
            yield
        except Exception:  # noqa: BLE001 - do not disclose resource details
            raise RuntimeError(
                "Application provider startup or cleanup failed"
            ) from None
        finally:
            values.clear()

    def start():
        failure = None
        with private(), ExitStack() as stack:
            for step in steps:
                step.acquire(stack, values)
            bridge.application_values = values
            # Shut down normally as on the async path. A client assertion or
            # server error must not be masked by resource error redaction.
            try:
                yield
            except BaseException as error:  # noqa: BLE001 - re-raised after shutdown
                failure = error
        if failure is not None:
            raise failure

    async def start_async():
        with private():
            async with AsyncExitStack() as stack:
                for step in steps:
                    if step.asynchronous:
                        await step.acquire_async(stack, values)
                    else:
                        step.acquire(stack, values)
                bridge.application_values = values
                yield

    return start_async if any(step.asynchronous for step in steps) else start


@contextmanager
def resources(hooks, bridge):
    if steps := getattr(bridge, "application_providers", {}):
        hooks = (*hooks, _provider_hook(tuple(steps.values()), bridge))
    if not any(inspect.isasyncgenfunction(hook) for hook in hooks):
        with ExitStack() as stack:
            for hook in hooks:
                _check(stack.enter_context(contextmanager(hook)()))
            stack.callback(bridge.drain_background)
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
        try:
            yield
        finally:
            bridge.drain_background()
    finally:
        if not stop.done():
            stop.set_result(None)
        task.result()


def startup():
    """Run a module initializer during each worker lifespan."""
    namespace = sys._getframe(1).f_globals

    def declare(fn):
        from ._compat import _starting
        from ._local_calls import _supply

        if inspect.isgeneratorfunction(fn) or inspect.isasyncgenfunction(fn):
            raise TypeError("Use @hug.lifespan for a generator.")
        params = inspect.signature(fn).parameters
        if any(
            p.name != "api"
            and p.default is p.empty
            and p.kind not in (p.VAR_KEYWORD, p.VAR_POSITIONAL)
            for p in params.values()
        ):
            raise TypeError("A startup callback accepts api or no arguments.")

        def initialize():
            return (
                {"api": sys.modules[namespace["__name__"]]}
                if "api" in params
                or any(p.kind == p.VAR_KEYWORD for p in params.values())
                else {}
            )

        if inspect.iscoroutinefunction(fn):

            async def hook():
                token = _starting.set(True)
                try:
                    await fn(**initialize())
                finally:
                    _starting.reset(token)
                yield
        else:

            def hook():
                token = _starting.set(True)
                try:
                    _supply(fn, initialize())
                finally:
                    _starting.reset(token)
                yield

        register(hook, namespace)
        namespace.setdefault("__hug_module_hooks__", []).append(hook)
        return fn

    return declare
