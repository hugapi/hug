"""Private arguments for registered HTTP operations. No implicit provider lookup."""

import inspect
from contextlib import AsyncExitStack, ExitStack
from dataclasses import dataclass, field

from . import _native


@dataclass(frozen=True, slots=True)
class Request:
    _authorization: str | None = field(repr=False)

    @property
    def authorization(self):
        return self._authorization


def partition(providers, *, async_route):
    """Keep blocking acquisition on the callback thread and preserve order."""
    blocking = {}
    asynchronous = {}
    for name, provider in providers.items():
        if inspect.isgeneratorfunction(provider) or inspect.isasyncgenfunction(
            provider
        ):
            raise TypeError(
                "Wrap a yielding provider with contextmanager or asynccontextmanager."
            )
        original = inspect.unwrap(provider)
        if (
            inspect.iscoroutinefunction(provider)
            or inspect.iscoroutinefunction(original)
            or inspect.isasyncgenfunction(original)
            or inspect.iscoroutinefunction(type(provider).__call__)
        ):
            if not async_route:
                raise TypeError(
                    "Use an async def JSON route with an async request provider."
                )
            asynchronous[name] = provider
        elif asynchronous:
            raise TypeError("List synchronous providers before async providers.")
        else:
            blocking[name] = provider
    return blocking, asynchronous


async def _scoped(handler, providers, request, context, kwargs):
    from ._async import begin_cleanup

    # The provider, application and cleanup share a task and ContextVars.
    async with AsyncExitStack() as resources:
        try:
            for name, provider in providers.items():
                value = provider(request)
                if inspect.isawaitable(value):
                    value = await value
                if hasattr(type(value), "__aenter__"):
                    value = await resources.enter_async_context(value)
                elif hasattr(type(value), "__enter__"):
                    raise TypeError(
                        "Use an async context manager for an async resource."
                    )
                kwargs[name] = value
            return await handler(*context, **kwargs)
        finally:
            begin_cleanup()
    raise PermissionError("Provider suppressed an application exception")


def identify(provider, authorization):
    try:
        actor = provider(Request(authorization))
    except PermissionError:
        raise
    except Exception:  # noqa: BLE001 - do not log credential-bearing failures
        raise RuntimeError("Page identity provider failed") from None
    if inspect.iscoroutine(actor):
        actor.close()
    if type(actor) is not str or not actor or actor == authorization:
        raise PermissionError("Expected a stable account name")
    return actor


def protected_form(handler):
    # The router verifies identity against the session before binding fields.
    def invoke(actor, /, **kwargs):
        if not actor:
            raise PermissionError
        return handler(_actor=actor, **kwargs)

    return invoke


def bind(handler, providers, *, page=False, asynchronous=None, bridge=None):
    if page:
        if providers and set(providers) != {"_actor"}:
            raise ValueError("Component pages accept one _actor provider")

        def build(authorization=None, /, **kwargs):
            if not providers:
                return None, handler(**kwargs)
            actor = identify(providers["_actor"], authorization)
            return actor, handler(_actor=actor, **kwargs)

        return build

    if not providers and not asynchronous:

        def plain(_authorization=None, /, *context, **kwargs):
            return handler(*context, **kwargs)

        return plain

    def invoke(authorization=None, /, *context, **kwargs):
        request = Request(authorization)
        try:
            return execute(request, context, kwargs)
        except (PermissionError, _native._BusyRefusal):
            raise
        except Exception:  # noqa: BLE001 - keep untrusted exception text out of logs
            raise RuntimeError("Protected operation failed") from None

    def execute(request, context, kwargs):
        with ExitStack() as resources:
            for name, provider in providers.items():
                value = provider(request)
                if inspect.isawaitable(value):
                    if inspect.iscoroutine(value):
                        value.close()
                    raise TypeError("Use a synchronous request provider")
                if hasattr(type(value), "__aenter__") or inspect.isasyncgen(value):
                    raise TypeError(
                        "Use an async def provider to acquire async resources."
                    )
                if hasattr(type(value), "__enter__") and hasattr(
                    type(value), "__exit__"
                ):
                    value = resources.enter_context(value)
                kwargs[name] = value
                # Acquisition can block beyond a deadline or disconnect. Check
                # after registering cleanup and before the next provider or call.
                if _native.cancelled():
                    from concurrent.futures import CancelledError

                    raise CancelledError
            if asynchronous:
                return bridge(_scoped(handler, asynchronous, request, context, kwargs))
            return handler(*context, **kwargs)
        # A resource must never turn a suppressed denial into success.
        raise PermissionError("Provider suppressed an application exception")

    return invoke
