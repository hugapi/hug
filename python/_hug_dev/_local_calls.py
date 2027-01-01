"""Explicit managed Python calls with ordinary Python argument binding."""

import inspect
import sys
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from functools import partial, wraps

from hug._check import evaluate
from hug._errors import NotConfirmed

from ._invariants import requirements
from ._marshmallow import UnsupportedSchema, local_dump
from ._marshmallow import is_schema as marshmallow_schema
from ._signatures import require_shared_args, signature
from .exceptions import InvalidTypeData
from .types import MarshmallowReturnSchema, _alias_type, _convert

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


def layers(fn):
    """A callable and everything that it wraps, whoever wrote the wrapper.

    A mark can stand on any of these, so nobody has to copy it outward.
    """
    seen = []
    while fn is not None and all(fn is not known for known in seen):
        seen.append(fn)
        fn = getattr(fn, "__wrapped__", None)
    return seen


def function_checks(fn):
    """The function's own checks, which come with it on every interface.

    The check of a group, or of one entry in it, stays on that entry.
    """
    return _distinct(c for f in layers(fn) for c in getattr(f, "__hug_checks__", ()))


def _distinct(checks):
    found = []
    for check in checks:
        if all(check is not seen for seen in found):
            found.append(check)
    return tuple(found)


def stated(fn):
    """What hug.action says about a function: the kind and what to agree to."""
    found = (getattr(f, "__hug_action__", None) for f in layers(fn))
    return next((said for said in found if said), ("", ""))


NO_QUESTION = "A page, form or stream cannot ask hug.action(confirm=)."
_ask = ContextVar("hug_ask", default=None)


@contextmanager
def asking(ask):
    """How the interface of the next call asks a person. Without it nobody can agree.

    The call takes it at its start, so a call that it makes cannot use it.
    """
    token = _ask.set(ask)
    try:
        yield
    finally:
        _ask.reset(token)


def provider_inputs(fn):
    """The names that only a provider may give, wherever they were declared."""
    marked = (getattr(f, "__hug_provider_inputs__", ()) for f in layers(fn))
    return frozenset(name for names in marked for name in names)


def add_checks(fn, checks):
    target = getattr(fn, "__func__", fn)
    try:
        target.__hug_checks__ = _distinct((*function_checks(target), *checks))
    except AttributeError:  # A built-in, or an object with slots or frozen.
        raise TypeError(
            "Use a Python function for a check, or give it to a group."
        ) from None


def raw(fn):
    target = getattr(fn, "__func__", fn)
    original = getattr(target, "__hug_local__", None)
    if (
        not inspect.isfunction(target)
        or original is None
        or target.__wrapped__ is not original  # functools.wraps copied the name.
    ):
        return fn
    return original.__get__(fn.__self__) if inspect.ismethod(fn) else original


def directive_hint(parameter):
    """Resolve implicit timers and explicitly annotated invocation values."""
    if parameter.name == "hug_timer" and parameter.annotation is parameter.empty:
        from .directives import Timer

        return Timer
    if parameter.name == "hug_api_version" and parameter.annotation is parameter.empty:
        from .directives import api_version

        return api_version
    return parameter.annotation


def _supply(fn, values, *args):
    try:
        params = inspect.signature(fn).parameters
    except ValueError:  # A built-in may not say what it takes.
        params = {}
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


def _record_plan(hint):
    from hug import prepare

    def take(record: hint):  # type: ignore[valid-type]
        return record

    plan = prepare(take)
    if any(plan.markers.values()):
        raise TypeError("Unsupported JSON record field.")
    return plan


def json_parameters(fn):
    """Refuse inputs the JSON adapter cannot validate, including saved calls."""
    from typing import get_args, get_origin

    from hug._inputs import record_type
    from hug._meaning import File

    def check(hint, aliases=()):
        # Local conversion expands aliases at every level. Inspect their targets
        # before conversion can call a record constructor or bytes().
        if isinstance(hint, File):
            raise TypeError("File uploads cannot travel as JSON.")
        if record_type(hint):
            raise TypeError("Declare each record as a named input.")
        if isinstance(hint, _alias_type):
            if hint in aliases or len(aliases) >= 15:
                raise TypeError(
                    "Use a nonrecursive type alias with fewer than 16 layers."
                )
            check(hint.__value__, (*aliases, hint))
        # Parcel[str] carries the record class in its origin, not its arguments.
        origin = get_origin(hint)
        if origin is not None and origin is not hint:
            check(origin, aliases)
        for arg in get_args(hint):
            check(arg, aliases)

    sig = signature(fn)
    for parameter in sig.parameters.values():
        hint = parameter.annotation
        if record_type(hint) and parameter.kind not in (
            parameter.VAR_POSITIONAL,
            parameter.VAR_KEYWORD,
        ):
            _record_plan(hint)
        else:
            check(hint)
    return sig


def validate_call(function: Callable, /, *args, **kwargs) -> None:
    """Check a trusted Python call's shape without running its handler or loaders.

    Values may still be unresolved. Conversion and authorization run at
    invocation. Static inspection must never call this runtime helper.
    """
    fn = raw(function)
    sig = json_parameters(fn)
    mapping, directives = (
        getattr(function, "__hug_local_binding__", ({}, False))
        if fn is not function
        else ({}, True)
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


def _convert_argument(
    parameter, value, context, cache, errors, public, raise_on_invalid
):
    hint = parameter.annotation

    def convert(item, issues, key):
        try:
            if _strict.get():
                from hug._inputs import record_type

                if record_type(hint):
                    if type(item) is not dict:
                        raise TypeError("Expected a record object.")
                    plan = _record_plan(hint)
                    return plan.call(plan.flatten({"record": item}), "json")
            return _convert(hint, item, context, cache, local=True)
        except UnsupportedSchema:
            raise
        except Exception as error:
            if raise_on_invalid:
                raise
            if isinstance(error, InvalidTypeData):
                issues[key] = error.reasons or str(error)
            else:
                issues[key] = error.args[0] if error.args else str(error)

    if parameter.kind not in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD):
        return convert(value, errors, public)
    if hint is parameter.empty:
        return value
    if len(value) > 4096:
        message = (
            "Expected at most 4096 entries"
            if parameter.kind == parameter.VAR_KEYWORD
            else "Expected at most 4096 items"
        )
        if raise_on_invalid:
            raise ValueError(message)
        errors[public] = message
        return
    issues = {}
    if parameter.kind == parameter.VAR_POSITIONAL:
        result = tuple(convert(item, issues, index) for index, item in enumerate(value))
    else:
        result = {key: convert(item, issues, key) for key, item in value.items()}
    if issues:
        errors[public] = issues
    return result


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
    if provider_inputs(fn):
        raise PermissionError("Use hug.use.Local for routes with providers.")
    sig = composed_signature or signature(fn)
    require_shared_args(fn, sig)
    if directives and any(
        p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
        and getattr(p.annotation, "directive", False)
        for p in sig.parameters.values()
    ):
        raise TypeError(
            "Declare directives on named parameters, not variadic arguments."
        )
    result_hint = sig.return_annotation
    if (
        transform is None
        and result_hint is not sig.empty
        and _protocol_target.get()[0] is not fn
    ):
        from typing import Any, get_origin

        from ._schema import is_schema

        if marshmallow_schema(result_hint):
            transform = result_hint
        elif not is_schema(result_hint) and hasattr(result_hint, "dump"):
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
            for check in function_checks(fn):
                answer = _supply(
                    check,
                    {
                        "request": None,
                        "response": None,
                        "context": context,
                        "module": module,
                    },
                )
                if not answer:
                    raise PermissionError("A check must return True to allow the call.")
                if answer is not True:
                    if _strict.get():
                        raise PermissionError("Managed requirement denied")
                    outcome["lacks_requirement"] = answer
                    yield None, answer, output
                    return
            errors = {}
            converters = {}
            for name, p in sig.parameters.items():
                public = aliases.get(name, name)
                if (
                    p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
                    and name not in bound.arguments
                ):
                    continue
                hint = directive_hint(p) if directives else p.annotation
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
                    bound.arguments[name] = _convert_argument(
                        p,
                        bound.arguments[name],
                        context,
                        converters,
                        errors,
                        public,
                        raise_on_invalid,
                    )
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
                if marshmallow_schema(on_invalid):
                    invalid = local_dump(on_invalid, context)(invalid)
                elif on_invalid:
                    invalid = on_invalid(invalid)
                outcome["errors"] = invalid
                yield (
                    None,
                    invalid,
                    output_invalid if output_invalid is not None else output,
                )
                return

            from ._postconditions import guarantees, postconditions

            rules = requirements(fn)
            has_guarantees = bool(guarantees(fn))
            if rules or has_guarantees:
                # Rules see the function's effective defaults, including () and
                # {} for variadics. Keep the actual caller's omissions intact.
                inputs = inspect.BoundArguments(sig, bound.arguments.copy())
                inputs.apply_defaults()
                evaluate(rules, inputs.arguments.__getitem__)

            if type(transform) is MarshmallowReturnSchema:
                from ._marshmallow import with_context

                transform = MarshmallowReturnSchema(
                    with_context(transform.schema, context, output=True)
                )
            if marshmallow_schema(transform):
                transform = local_dump(transform, context)
            if has_guarantees:
                from ._projection import compile_result

                ensure = postconditions(
                    fn, sig, [(n, "scalar") for n in sig.parameters], None, {}
                )
                project = compile_result(sig.return_annotation)
                step = transform

                def transform(value):
                    # BoundArguments.args also contains positional-or-keyword
                    # values. Rules need the full name mapping even for those.
                    ensure(project(value), inputs.args, inputs.arguments)
                    return step(value) if step else value

            yield bound, transform, output
    except BaseException as exc:
        outcome["exception"] = exc
        raise
    finally:
        if delete:
            _supply(delete, outcome, context)


def managed(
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
    """Check a Python call the way Hug 2 did, with directives and hooks.

    Text becomes the annotated type, and bad input returns an errors mapping.
    hug.local is the plain choice: it raises and converts nothing unasked.
    """
    options = locals().copy()
    if not all(callable(check) for check in hooks(requires)):
        raise TypeError("Use callable requirements.")
    if options.pop("skip_directives") is not None:
        options["directives"] = not skip_directives
    options["map_params"] = dict(map_params or {})

    def decorate(fn):
        if isinstance(fn, partial):
            raise TypeError(
                "Apply @hug.managed() before functools.partial, or use hug.call on the partial."
            )
        if type(fn) in (classmethod, staticmethod):
            return type(fn)(decorate(fn.__func__))
        if raw(fn) is not fn:
            raise TypeError("Use one @hug.managed() per function.")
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
            if any(
                parameters[name].kind
                in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)
                for name in mapping.values()
            ):
                raise ValueError(
                    "Use map_params for named parameters only. A variadic parameter cannot be renamed."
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
            from ._registry import protected

            if protected(fn):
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
        wrapper.__hug_local__ = fn
        wrapper.__hug_local_binding__ = mapping, options["directives"]
        wrapper.raw = fn
        return wrapper

    return decorate


def call(fn, /, *args, **kwargs):
    if isinstance(fn, partial):
        if type(fn) is not partial or any(
            name.startswith("__hug_") or name == "__signature__" for name in vars(fn)
        ):
            raise TypeError(
                "Use a plain functools.partial and declare policy on its original function."
            )
        # Let Python combine prefilled values, overrides and placeholders.
        # Bind and check the full signature once, on the original operation.
        return partial(call, fn.func, *fn.args, **fn.keywords)(*args, **kwargs)
    if raw(fn) is fn:  # Also when functools.wraps copied the marks of another.
        fn = managed()(fn)
    return fn(*args, **kwargs)


class Request:
    def __init__(self, path, headers, source=None):
        self.path = path
        self.context = source.context if source else {}
        self.env = source.env if source else {}
        self.output_target = getattr(source, "output_target", None)
        self.headers = {key.lower(): value for key, value in headers}

    def get_header(self, name, default=None):
        return self.headers.get(name.lower(), default)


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


def guard(
    handler,
    fn,
    binding,
    injections,
    *,
    owner=None,
    codec_context=None,
):
    """Apply the same requirements before any provider or handler runs."""
    from ._output_plan import http_choice, negotiation
    from ._registry import _HTTP
    from .authentication import AGREED, _Challenge, _checks, _Unconfirmed

    negotiate, dynamic_media = negotiation(binding) or (None, False)
    checks = tuple(_checks(fn, binding))
    kind, agree = stated(fn)

    def check_action():
        if stated(fn) != (kind, agree):
            raise RuntimeError("The action changed after the operation was prepared.")

    if binding and binding.http:
        method = (binding.http_kind or "get").upper()
        if kind in ("change", "delete") and method in ("GET", "HEAD", "OPTIONS"):
            raise ValueError(
                f"{method} may be repeated or sent ahead by a browser. Use POST, PUT, "
                f"PATCH or DELETE for a function that says it {kind}s something."
            )
        if agree and (binding.streaming or binding.http_kind not in _HTTP):
            raise ValueError(NO_QUESTION)
    module = sys.modules.get(fn.__module__)
    context_module = http_context_owner(fn, binding, owner)
    http_hooks = context_module is not None
    if not http_hooks:
        context_module = module
    if (
        not checks
        and not negotiate
        and not injections
        and not http_hooks
        and not agree
        and codec_context is None
    ):
        if not binding or not binding.http:
            return handler

        @wraps(handler)
        def unchanged(*args, **kwargs):
            check_action()
            return handler(*args, **kwargs)

        return unchanged
    api_key = any(getattr(check, "scheme", None) == "api_key" for check in checks)
    if api_key and (
        len(checks) != 1 or binding is None or not binding.http or binding.provide
    ):
        raise ValueError("Use API key authentication alone on an HTTP operation.")

    def checked(authorization=None, /, *args, **kwargs):
        if binding and binding.http:
            # A stream also receives its native emitter after the request.
            request = http_request(args[:3])
            args = args[3:]
        else:
            request = None
        ask = _ask.get()
        if ask is not None:
            _ask.set(None)
        try:
            with authorized(request, ask=ask) as context:
                if negotiate:
                    try:
                        accept = None
                        if request.output_target:
                            allowed = (
                                negotiate.formats.get(request.output_target, dict),
                                dict,
                            )
                        else:
                            accept = request.get_header("accept", "*/*")
                            allowed = negotiate._choices(accept)
                    except ValueError:
                        return 400, [], "bytes", b""
                    if not allowed and not dynamic_media:
                        return 406, [], "bytes", b""
                    token = http_choice.set((allowed, accept))
                    try:
                        return execute(context, request, authorization, args, kwargs)
                    finally:
                        http_choice.reset(token)
                return execute(context, request, authorization, args, kwargs)
        except _Challenge as error:
            if not binding or binding.http_kind not in _HTTP:
                raise
            return error.response()

    def http_request(args):
        if len(args) != 3:
            raise PermissionError("HTTP requirements need request metadata.")
        path, fields, source = args
        request = Request(path, fields, source)
        request.method = binding.http_kind.upper()
        return request

    @contextmanager
    def authorized(request, issues=None, ask=None):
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
                    outcome = {"exception": exc}
                    if issues is not None and exc is None:
                        outcome["errors"] = dict(issues)
                    _supply(delete, outcome, context)

                stack.push(release)
            require(context, request)
            check_action()
            if agree:
                confirmed(request, ask)
            yield context

    def confirmed(request, ask):
        """Ask after the checks, so a refused caller learns nothing."""
        if request is not None:
            if request.get_header(AGREED, "").lower() != "yes":
                raise _Unconfirmed(agree)
            return
        if ask is None or ask(agree) is not True:
            raise NotConfirmed(agree)

    def check_active(request):
        if request is not None:
            from . import _native

            if _native.cancelled():
                from concurrent.futures import CancelledError

                raise CancelledError

    def require(context, request):
        check_active(request)
        for check in checks:
            try:
                answer = _supply(
                    check,
                    {
                        "request": request,
                        "response": None,
                        "context": context,
                        "module": module,
                    },
                )
            except PermissionError:
                raise
            except Exception:
                # Verifier exceptions can contain credential material. Keep
                # tracebacks for handler errors outside the requirement phase.
                if request is None:
                    raise
                raise RuntimeError("HTTP requirement failed.") from None
            if answer is not True:
                raise PermissionError("A check must return True to allow the call.")
            check_active(request)

    def execute(context, request, authorization, args, kwargs):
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
                check_active(request)
            if codec_context is not None:
                directives.callback(codec_context.reset, codec_context.set(context))
            return handler(authorization, *args, **kwargs)

    if binding and binding.http_kind in _HTTP and (checks or http_hooks or agree):

        def check_invalid(path, fields, context, issues):
            # Native field rejection must still pass the same requirements.
            # Never construct directives, providers or the handler for this path.
            request = http_request((path, fields, context))
            try:
                with authorized(request, issues):
                    pass
            except _Challenge as error:
                return error.response()

        checked.__hug_check_invalid__ = check_invalid
    checked.__hug_request__ = True
    if negotiate and not (
        checks or injections or http_hooks or agree or codec_context is not None
    ):
        checked.__hug_accept_only__ = True
    if api_key:
        checked.__hug_api_key__ = True
    return checked
