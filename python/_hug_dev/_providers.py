"""Private arguments for registered HTTP operations. No implicit provider lookup."""

import inspect
from collections.abc import Callable
from contextlib import AsyncExitStack, ExitStack
from dataclasses import dataclass, field
from types import MappingProxyType

from . import _native
from ._signatures import shape


@dataclass(frozen=True, slots=True)
class Request:
    _authorization: str | None = field(repr=False)

    @property
    def authorization(self):
        return self._authorization

    def member_from_env(self, members: dict[str, str]) -> str:
        """Identify a member by a personal token for a small private trial.

        Map names to environment variable names. Generate each value with
        secrets.token_hex(32). Supply the exact token at sign-in. Missing,
        malformed or duplicate credentials deny the entire configuration.
        Check membership and permissions in the application on every call.
        """
        import os
        import re
        import secrets

        supplied = self.authorization
        if (
            type(members) is not dict
            or not members
            or type(supplied) is not str
            or not supplied.isascii()
        ):
            raise PermissionError
        matched = None
        seen = set()
        for name, key in members.items():
            if (
                type(name) is not str
                or not name.isprintable()
                or not name.strip()
                or type(key) is not str
                or not re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*", key)
            ):
                raise PermissionError
            token = os.environ.get(key, "")
            if (
                not re.fullmatch("(?:[0-9a-f]{2}){16,64}", token)
                or token in seen
                or token in members
            ):
                raise PermissionError
            seen.add(token)
            if secrets.compare_digest(supplied, token):
                matched = name
        if matched is None:
            raise PermissionError
        return matched


def provider(*, scope="invocation", provide=None):
    """Declare private dependencies and a lifetime without wrapping a callable."""
    if scope not in ("invocation", "request", "application"):
        raise ValueError("Choose invocation, request or application provider scope.")
    dependencies = dict(provide or {})
    if any(
        not isinstance(key, str) or not key.startswith("_") or not callable(fn)
        for key, fn in dependencies.items()
    ):
        raise ValueError("Bind dependencies to private parameters such as _db.")

    def declare(function):
        if not callable(function) or hasattr(function, "__hug_provider__"):
            raise TypeError("Declare each provider once on a callable.")
        function.__hug_provider__ = (scope, MappingProxyType(dependencies))
        return function

    return declare


def is_provider(entries, function):
    """Check transitive provider identity before selecting a standalone tool."""
    pending = [fn for entry in entries for fn in entry.provide.values()]
    seen = set()
    while pending:
        fn = pending.pop()
        if fn is function:
            return True
        if id(fn) not in seen:
            seen.add(id(fn))
            pending.extend(getattr(fn, "__hug_provider__", (None, {}))[1].values())
    return False


def _async(function):
    if inspect.isgeneratorfunction(function) or inspect.isasyncgenfunction(function):
        raise TypeError(
            "Wrap a yielding provider with contextmanager or asynccontextmanager."
        )
    original = inspect.unwrap(function)
    return (
        inspect.iscoroutinefunction(function)
        or inspect.iscoroutinefunction(original)
        or inspect.isasyncgenfunction(original)
        or inspect.iscoroutinefunction(type(function).__call__)
    )


@dataclass(eq=False, slots=True)
class _Step:
    function: Callable
    dependencies: dict
    asynchronous: bool

    def call(self, values, *args):
        return self.function(*args, **_arguments(self.dependencies, values))

    def acquire(self, resources, values, *args):
        value = self.call(values, *args)
        if inspect.isawaitable(value):
            if inspect.iscoroutine(value):
                value.close()
            raise TypeError("Use a synchronous provider")
        if hasattr(type(value), "__aenter__") or inspect.isasyncgen(value):
            raise TypeError("Use an async def provider to acquire async resources.")
        if hasattr(type(value), "__enter__") and hasattr(type(value), "__exit__"):
            value = resources.enter_context(value)
        values[self] = value

    async def acquire_async(self, resources, values, *args):
        value = self.call(values, *args)
        if inspect.isawaitable(value):
            value = await value
        if hasattr(type(value), "__aenter__"):
            value = await resources.enter_async_context(value)
        elif hasattr(type(value), "__enter__"):
            raise TypeError("Use an async context manager for an async resource.")
        values[self] = value


def _arguments(dependencies, values):
    return {name: values[step] for name, step in dependencies.items()}


def plan(providers, bridge, *, async_route, identity=False, telemetry=None):
    """Compile dependency-first steps without acquiring any resources."""
    overrides = getattr(bridge, "provider_overrides", {})
    if any(not callable(k) or not callable(v) for k, v in overrides.items()):
        raise TypeError("Override provider callables with callables.")
    replacements = {id(k): v for k, v in overrides.items()}
    application = getattr(bridge, "application_providers", {}).copy()
    request = {}
    active = {}
    blocking = []
    asynchronous = []

    def visit(name, original, *, startup=False):
        key = id(original)
        function = replacements.get(key, original)
        if key in replacements and hasattr(bridge, "unused_overrides"):
            bridge.unused_overrides.discard(key)
        scope, dependencies = getattr(original, "__hug_provider__", ("invocation", {}))
        if function is not original:
            scope, dependencies = getattr(function, "__hug_provider__", (scope, {}))
        if startup and scope != "application":
            raise TypeError(
                f"{name}: application providers need application dependencies."
            )
        if identity and (dependencies or scope == "application"):
            raise TypeError(
                "Use a simple request identity provider for pages and forms."
            )
        if key in active:
            path = " -> ".join((*active.values(), name))
            raise TypeError(f"Provider cycle: {path}")
        if scope == "application" and key in application:
            return application[key]
        if scope == "request" and key in request:
            return request[key]

        startup = scope == "application"
        signature = shape(function)
        for field_name in dependencies:
            parameter = signature.parameters.get(field_name)
            if parameter is None or parameter.kind not in (
                parameter.POSITIONAL_OR_KEYWORD,
                parameter.KEYWORD_ONLY,
            ):
                raise TypeError(f"{field_name}: expected a private keyword parameter")
        args = () if startup else (object(),)
        try:
            signature.bind(*args, **dependencies)
        except TypeError as exc:
            contract = (
                "no request argument" if startup else "a positional request argument"
            )
            raise TypeError(f"Provider {name} expects {contract}: {exc}") from exc
        active[key] = name
        inputs = {
            field: visit(field, fn, startup=startup)
            for field, fn in dependencies.items()
        }
        del active[key]
        factory = telemetry.step if telemetry and not startup else _Step
        step = factory(function, inputs, _async(function))
        if startup:
            application[key] = step
            return step
        if scope == "request":
            request[key] = step
        if step.asynchronous and not async_route:
            raise TypeError(
                "Use a JSON route or an async stream with an async request provider."
            )
        # The first async acquisition opens a task. Keep all subsequent
        # steps in dependency order so cleanup can unwind that exact order.
        if step.asynchronous or asynchronous:
            asynchronous.append(step)
        else:
            blocking.append(step)
        return step

    roots = {name: visit(name, fn) for name, fn in providers.items()}
    if application and bridge is not None:
        bridge.application_providers = application
    return roots, blocking, asynchronous


async def _scoped(handler, steps, roots, values, request, context, kwargs, stack_type):
    import asyncio

    from ._async import begin_cleanup, run_blocking

    # The provider, application and cleanup share a task and ContextVars.
    async with stack_type() as resources:
        try:
            for step in steps:
                if step.asynchronous:
                    await step.acquire_async(resources, values, request)
                else:
                    stack = ExitStack()

                    async def release(*exc, stack=stack):
                        return await run_blocking(stack.__exit__, *exc)

                    # Register before awaiting acquisition. A disconnect
                    # could arrive after __enter__ but before we resume.
                    resources.push_async_exit(release)
                    await run_blocking(step.acquire, stack, values, request)
                # A provider may finish acquisition after catching cancellation.
                # Release it before any downstream provider or write can start.
                if asyncio.current_task().cancelling():
                    raise asyncio.CancelledError
            kwargs.update(_arguments(roots, values))
            return await handler(*context, **kwargs)
        finally:
            begin_cleanup()
    raise PermissionError("Provider suppressed an application exception")


def identify(provider, authorization):
    from ._effects import reading

    try:
        with reading():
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


def bind(
    handler,
    roots,
    blocking,
    asynchronous,
    bridge,
    *,
    page=False,
    propagate=None,
    telemetry=None,
):
    if page:
        if roots and set(roots) != {"_actor"}:
            raise ValueError("Component pages accept one _actor provider")

        def build(authorization=None, /, **kwargs):
            if not roots:
                return None, handler(**kwargs)
            actor = identify(roots["_actor"].function, authorization)
            return actor, handler(_actor=actor, **kwargs)

        return build

    if not roots:

        def plain(_authorization=None, /, *context, **kwargs):
            return handler(*context, **kwargs)

        return plain

    def invoke(authorization=None, /, *context, **kwargs):
        request = Request(authorization)
        try:
            return execute(request, context, kwargs)
        except (PermissionError, _native._BusyRefusal):
            raise
        except Exception as exc:
            if propagate and propagate(exc):
                raise
            raise RuntimeError("Protected operation failed") from None

    stack = telemetry.stack if telemetry and blocking else ExitStack
    async_stack = telemetry.async_stack if telemetry else AsyncExitStack

    def execute(request, context, kwargs):
        values = getattr(bridge, "application_values", {}).copy()
        with stack() as resources:
            for step in blocking:
                step.acquire(resources, values, request)
                # Acquisition can block beyond a deadline or disconnect. Check
                # after registering cleanup and before the next provider or call.
                if _native.cancelled():
                    from concurrent.futures import CancelledError

                    raise CancelledError
            if asynchronous:
                return bridge(
                    _scoped(
                        handler,
                        asynchronous,
                        roots,
                        values,
                        request,
                        context,
                        kwargs,
                        async_stack,
                    ),
                    mixed=True,
                )
            kwargs.update(_arguments(roots, values))
            return handler(*context, **kwargs)
        # A resource must never turn a suppressed denial into success.
        raise PermissionError("Provider suppressed an application exception")

    return invoke
