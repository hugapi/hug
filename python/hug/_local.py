"""Explicit managed Python calls with ordinary Python argument binding."""

import inspect
import sys
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from functools import wraps

from ._invariants import evaluate, requirements
from ._signatures import require_shared_args, signature
from .types import convert

_protocol_target = ContextVar("protocol projection owner", default=(None, None))


@contextmanager
def protocol_projection(fn, private):
    """Leave the selected handler's result intact for its protocol serializer."""
    token = _protocol_target.set((fn, private))
    try:
        yield
    finally:
        _protocol_target.reset(token)


_strict = ContextVar("strict local invocation", default=False)


@contextmanager
def strict_invocation():
    """Keep denials distinct from values through nested local decorators."""
    token = _strict.set(True)
    try:
        yield
    finally:
        _strict.reset(token)


def _hook(name):
    def register():
        namespace = sys._getframe(1).f_globals

        def declare(fn):
            namespace[name] = fn
            return fn

        return declare

    return register


context_factory = _hook("__hug_context_factory__")
delete_context = _hook("__hug_delete_context__")


def hooks(value):
    return (
        ()
        if value is None
        else tuple(value)
        if isinstance(value, (tuple, list))
        else (value,)
    )


def add_checks(fn, checks):
    target = getattr(fn, "__func__", fn)
    distinct = []
    for check in (*getattr(target, "__hug_checks__", ()), *checks):
        if all(check is not seen for seen in distinct):
            distinct.append(check)
    target.__hug_checks__ = tuple(distinct)


def raw(fn):
    target = getattr(fn, "__func__", fn)
    if (
        not inspect.isfunction(target)
        or getattr(target, "__hug_local__", None) is not target
    ):
        return fn
    original = target.__wrapped__
    return original.__get__(fn.__self__) if inspect.ismethod(fn) else original


def directive_hint(parameter):
    """Resolve implicit timers and explicitly annotated invocation values."""
    if parameter.name == "hug_timer" and parameter.annotation is parameter.empty:
        from .directives import Timer

        return Timer
    return parameter.annotation


def _supply(fn, values, *args):
    params = inspect.signature(fn).parameters
    if not any(p.kind == p.VAR_KEYWORD for p in params.values()):
        values = {k: v for k, v in values.items() if k in params}
    result = fn(*args, **values)
    if inspect.isawaitable(result):
        if inspect.iscoroutine(result):
            result.close()
        raise TypeError("Use synchronous directives and requirements.")
    return result


def _bind(sig, args, kwargs, map_params):
    named = {}
    for k, v in kwargs.items():
        name = map_params.get(k, k)
        if name in named:
            raise TypeError(f"Multiple values for {name}")
        named[name] = v
    return sig.bind_partial(*args, **named)


def validate_call(function: Callable, /, *args, **kwargs) -> None:
    """Check a trusted Python call's shape without running its handler or loaders.

    Values may still be unresolved. Conversion and authorization run at
    invocation. Static inspection must never call this runtime helper.
    """
    fn = raw(function)
    sig = signature(fn)
    mapping, directives = (
        function.__hug_local_binding__ if fn is not function else ({}, True)
    )
    if hasattr(sig, "plan"):
        if mapping:
            raise ValueError("Use hug.bind aliases for composed inputs.")
        sig, kwargs, _ = sig.plan.local_inputs(args, kwargs, check_values=False)
        args = ()
    bound = _bind(sig, args, kwargs, mapping)
    for name, p in sig.parameters.items():
        if (
            name not in bound.arguments
            and p.default is p.empty
            and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
            and not (directives and getattr(directive_hint(p), "directive", False))
        ):
            raise TypeError(f"Missing required argument {name!r}")


@contextmanager
def _invocation(
    fn,
    args,
    kwargs,
    *,
    composed_signature=None,
    directives,
    validate,
    version,
    requires,
    transform,
    output,
    on_invalid,
    output_invalid,
    raise_on_invalid,
    map_params,
):
    if getattr(fn, "__hug_provider_inputs__", False):
        raise PermissionError("Use hug.use.Local for routes with providers.")
    sig = composed_signature or signature(fn)
    require_shared_args(fn, sig)
    result_hint = sig.return_annotation
    if (
        transform is None
        and result_hint is not sig.empty
        and _protocol_target.get()[0] is not fn
    ):
        from typing import Any, get_origin

        from ._schema import is_schema

        if not is_schema(result_hint) and hasattr(result_hint, "dump"):
            transform = result_hint.dump
        elif (
            result_hint is not Any
            and not get_origin(result_hint)
            and callable(result_hint)
            and (
                not isinstance(result_hint, type)
                or result_hint in (int, str, float, bool)
            )
        ):
            transform = result_hint
    aliases = {internal: public for public, internal in map_params.items()}
    bound = _bind(sig, args, kwargs, map_params)
    module = sys.modules.get(fn.__module__) or inspect.getmodule(fn)
    if module is None:
        raise ValueError("Load the declaring module before managed invocation.")
    factory = vars(module).get("__hug_context_factory__")
    delete = vars(module).get("__hug_delete_context__")
    info = {"api": module, "api_version": version, "interface": fn}
    context = _supply(factory, info) if factory else {}
    info.update(context=context)
    outcome = {}
    try:
        with ExitStack() as stack:
            for check in getattr(fn, "__hug_checks__", ()):
                denied = _supply(
                    check,
                    {
                        "request": None,
                        "response": None,
                        "context": context,
                        "module": module,
                    },
                )
                if denied is False:
                    raise PermissionError
                if denied and denied is not True:
                    if _strict.get():
                        raise PermissionError("Managed requirement denied")
                    outcome["lacks_requirement"] = denied
                    yield None, denied, output
                    return
            errors = {}
            for name, p in sig.parameters.items():
                public = aliases.get(name, name)
                hint = directive_hint(p) if directives else p.annotation
                if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
                    continue
                if getattr(hint, "directive", False):
                    if directives and name not in bound.arguments:
                        value = _supply(
                            hint, info, *(() if p.default is p.empty else (p.default,))
                        )
                        bound.arguments[name] = value
                        if hasattr(value, "cleanup"):

                            def cleanup(kind, exc, tb, obj=value):
                                obj.cleanup(exception=exc)

                            stack.push(cleanup)
                elif validate and name in bound.arguments:
                    try:
                        bound.arguments[name] = convert(
                            hint, bound.arguments[name], context
                        )
                    except Exception as error:
                        if raise_on_invalid:
                            raise
                        errors[public] = error.args[0] if error.args else str(error)
                if validate and name not in bound.arguments and p.default is p.empty:
                    errors[public] = f"Required parameter '{public}' not supplied"
            if not errors and callable(validate):
                if aliases:
                    public_values = {
                        aliases.get(k, k): v for k, v in bound.arguments.items()
                    }
                    errors = validate(public_values)
                    if not errors:
                        bound.arguments = {
                            map_params.get(k, k): v for k, v in public_values.items()
                        }
                        sig.bind(*bound.args, **bound.kwargs)
                else:
                    errors = validate(bound.arguments)
            if errors:
                if _strict.get():
                    raise ValueError("Invalid managed inputs")
                invalid = {"errors": errors}
                if on_invalid:
                    invalid = on_invalid(invalid)
                outcome["errors"] = invalid
                yield (
                    None,
                    invalid,
                    output_invalid if output_invalid is not None else output,
                )
                return
            evaluate(
                requirements(fn),
                lambda k: bound.arguments.get(k, sig.parameters[k].default),
            )
            from ._postconditions import guarantees, postconditions

            if guarantees(fn):
                from ._projection import compile_result

                ensure = postconditions(
                    fn, sig, [(n, "scalar") for n in sig.parameters], None, {}
                )
                project = compile_result(sig.return_annotation)
                step = transform

                def transform(value):
                    ensure(project(value), bound.args, bound.kwargs)
                    return step(value) if step else value

            yield bound, transform, output
    except BaseException as exc:
        outcome["exception"] = exc
        raise
    finally:
        if delete:
            _supply(delete, outcome, context)


def local(
    *,
    skip_directives=None,
    directives=True,
    validate=True,
    version=None,
    requires=None,
    transform=None,
    output=None,
    on_invalid=None,
    output_invalid=None,
    raise_on_invalid=False,
    map_params=None,
):
    options = locals().copy()
    if not all(callable(check) for check in hooks(requires)):
        raise TypeError("Use callable requirements.")
    if options.pop("skip_directives") is not None:
        options["directives"] = not skip_directives
    options["map_params"] = dict(map_params or {})

    def decorate(fn):
        if raw(fn) is not fn:
            raise TypeError("Use one @hug.local() per function.")
        mapping = options["map_params"]
        if mapping:
            parameters = signature(fn).parameters
            if len(set(mapping.values())) != len(mapping) or any(
                not isinstance(alias, str)
                or not alias.isidentifier()
                or target not in parameters
                or alias in parameters
                and alias != target
                for alias, target in mapping.items()
            ):
                raise ValueError(
                    "Use one distinct public alias per declared parameter."
                )
        if transform is not None and on_invalid is None:
            options["on_invalid"] = transform

        def prepare(args, kwargs):
            if not getattr(fn, "__hug_inject__", None):
                return (
                    _invocation(fn, args, kwargs, **options),
                    fn,
                    inspect.iscoroutinefunction(fn),
                )
            from ._composition import Plan

            if getattr(fn, "__hug_provider_inputs__", False) or getattr(
                fn, "__hug_protected__", False
            ):
                raise PermissionError(
                    "Use the registered adapter to enforce its policies."
                )
            if not validate:
                raise ValueError("Composed inputs require validation.")
            plan = Plan(fn)
            if options["map_params"]:
                raise ValueError("Use hug.bind aliases for composed inputs.")
            target, private = _protocol_target.get()
            if target is fn and private:
                # The protocol has already acquired these exact values. Bind
                # only the expanded signature, never local object shortcuts.
                if private.keys() != {
                    k for k in plan.fields if k.startswith("_")
                } or any(
                    k not in kwargs or kwargs[k] is not value
                    for k, value in private.items()
                ):
                    raise PermissionError("Private provider binding changed")
                sig = plan.signature
                named = sig.bind(*args, **kwargs).arguments
                supplied = {}
            else:
                sig, named, supplied = plan.local_inputs(args, kwargs)

            def execute(**values):
                return plan.invoke(values, supplied)

            return (
                _invocation(fn, (), named, composed_signature=sig, **options),
                execute,
                plan.async_call,
            )

        async def asynchronous(context, execute):
            with context as (bound, step, formatter):
                if bound is None:
                    value = step
                else:
                    value = await execute(*bound.args, **bound.kwargs)
                    if step:
                        value = step(value)
            return formatter(value) if formatter else value

        if inspect.iscoroutinefunction(fn):

            @wraps(fn)
            async def wrapper(*args, **kwargs):
                context, execute, _ = prepare(args, kwargs)
                return await asynchronous(context, execute)
        else:

            @wraps(fn)
            def wrapper(*args, **kwargs):
                context, execute, is_async = prepare(args, kwargs)
                if is_async:
                    return asynchronous(context, execute)
                with context as (bound, step, formatter):
                    if bound is None:
                        value = step
                    else:
                        value = execute(*bound.args, **bound.kwargs)
                        if step:
                            value = step(value)
                return formatter(value) if formatter else value

        if requires is not None:
            add_checks(fn, hooks(requires))
        wrapper.__hug_local__ = wrapper
        wrapper.__hug_local_binding__ = mapping, options["directives"]
        wrapper.raw = fn
        return wrapper

    return decorate


def call(fn, /, *args, **kwargs):
    return (local()(fn) if raw(fn) is fn else fn)(*args, **kwargs)


class Request:
    def __init__(self, path, headers):
        self.path = path
        self.env = {}
        self.context = {}
        self.headers = {key.lower(): value for key, value in headers}

    def get_header(self, name, default=None):
        return self.headers.get(name.lower(), default)


class _LegacyContext(dict):
    """Per-request metadata stays out of the application mapping."""

    challenge = None
    basic_verified = False
    validation = None


def http_context_owner(fn, binding, owner):
    from ._registry import _HTTP

    module = sys.modules.get(fn.__module__)
    hooks = ("__hug_context_factory__", "__hug_delete_context__")
    if binding and binding.http:
        declaring = sys.modules.get(binding.declaring_namespace.get("__name__"))
        parents = (sys.modules.get(name) for name in binding.context_parents)
        owners = {
            m
            for m in (module, declaring, *parents, owner)
            if m and any(name in vars(m) for name in hooks)
        }
        if owners and binding.kind not in _HTTP:
            raise ValueError(
                "Streams, pages and HTTP forms cannot use module context hooks. Separate the route and use provide= for its lifetime."
            )
        if len(owners) > 1:
            raise ValueError("Choose one context owner when extending an API.")
        if owners:
            return owners.pop()
    return None


def guard(handler, fn, binding, injections, *, owner=None, codec_context=None):
    """Apply the same requirements before any provider or handler runs."""
    checks = getattr(fn, "__hug_checks__", ())
    module = sys.modules.get(fn.__module__)
    context_module = http_context_owner(fn, binding, owner)
    http_hooks = context_module is not None
    if not http_hooks:
        context_module = module
    raise_invalid = getattr(binding, "raise_on_invalid", False)
    if (
        not checks
        and not injections
        and not http_hooks
        and codec_context is None
        and not raise_invalid
    ):
        return handler
    api_key = any(getattr(check, "scheme", None) == "api_key" for check in checks)
    if api_key and (
        len(checks) != 1 or binding is None or not binding.http or binding.provide
    ):
        raise ValueError("Use API key authentication alone on an HTTP operation.")

    def checked(authorization=None, /, *args, **kwargs):
        if binding and binding.http:
            if len(args) != 3:
                raise PermissionError("HTTP requirements need request metadata.")
            path, fields, context = args
            args = ()
            request = Request(path, fields)
            request.method = binding.kind.upper()
            if context is not None:
                request.context = context
        else:
            request = None
        factory = (
            vars(context_module).get("__hug_context_factory__")
            if context_module
            else None
        )
        delete = (
            vars(context_module).get("__hug_delete_context__")
            if context_module
            else None
        )
        context = (
            _supply(
                factory,
                {
                    "api": context_module,
                    "api_version": getattr(binding, "version", None),
                    "interface": fn,
                },
            )
            if factory
            else request.context
            if request
            else {}
        )
        with ExitStack() as stack:
            if delete:

                def release(kind, exc, tb):
                    _supply(delete, {"exception": exc}, context)

                stack.push(release)
            return execute(context, request, authorization, args, kwargs)

    def execute(context, request, authorization, args, kwargs):
        from .authentication import _Challenge

        legacy = request is not None and isinstance(request.context, _LegacyContext)
        for check in checks:
            try:
                denied = _supply(
                    check,
                    {
                        "request": request,
                        "response": None,
                        "context": context,
                        "module": module,
                    },
                )
            except _Challenge as error:
                if legacy:
                    request.context.challenge = error.response()
                raise
            if legacy and getattr(check, "scheme", None) == "basic":
                request.context.basic_verified = True
            if denied is False or (denied and denied is not True):
                raise PermissionError
        with ExitStack() as directives:
            for p in injections:
                info = {
                    "api": module,
                    "api_version": getattr(binding, "version", None),
                    "interface": fn,
                    "request": request,
                    "context": context,
                }
                value = _supply(
                    p.annotation, info, *(() if p.default is p.empty else (p.default,))
                )
                kwargs[p.name] = value
                if hasattr(value, "cleanup"):

                    def cleanup(kind, exc, tb, obj=value):
                        obj.cleanup(exception=exc)

                    directives.push(cleanup)
            if codec_context is not None:
                directives.callback(codec_context.reset, codec_context.set(context))
            if raise_invalid:
                from ._errors import InputError
                from ._projection import ProjectionError

                if not legacy:
                    raise PermissionError("Validation exceptions require hug.test.")
                try:
                    return handler(authorization, *args, **kwargs)
                except (InputError, ProjectionError) as error:
                    request.context.validation = getattr(error, "_hug_validation", None)
                    raise
            return handler(authorization, *args, **kwargs)

    checked.__hug_request__ = True
    if api_key:
        checked.__hug_api_key__ = True
    return checked
