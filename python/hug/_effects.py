"""Opt-in managed operations. Application code and ordinary I/O remain trusted."""

import inspect
import json
import math
import time
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from threading import Lock
from typing import get_type_hints
from weakref import WeakKeyDictionary, WeakSet

_KINDS = ("read", "write", "delete", "financial", "communication")
_handlers = ContextVar("hug handlers", default=())
_bounds = ContextVar("hug effects", default=None)
_scope = ContextVar("hug policy", default=None)
_operations = WeakSet()
_originals = WeakKeyDictionary()
# Set once around the entire disposable CLI worker, including imports and threads.
_session = None


class EffectError(RuntimeError):
    """A managed call could not be completed safely."""


def original(fn):
    return _originals.get(fn, fn) if inspect.isfunction(fn) else fn


def describe(fn):
    return [
        {"operation": op.identity, "kind": op.kind, "approval": op.approval}
        for op in getattr(fn, "__hug_effects__", ())
    ]


@contextmanager
def _bind(var, value):
    token = var.set(value)
    try:
        yield
    finally:
        var.reset(token)


@contextmanager
def handle(mapping=None, /, **named):
    """Override by operation object or unambiguous short name in this context."""
    bindings = dict(mapping or {})
    if any(op not in _operations for op in bindings):
        raise TypeError("Use managed operation objects as handler keys.")
    for name, handler in named.items():
        matches = [op for op in _operations if op.__name__ == name]
        if len(matches) != 1 or matches[0] in bindings:
            raise EffectError(f"Unknown or ambiguous {name}. Use callable keys.")
        bindings[matches[0]] = handler
    if not all(map(callable, bindings.values())):
        raise TypeError("Supply callable handlers.")
    with _bind(_handlers, (*_handlers.get(), bindings)):
        yield


def effects(*operations):
    """Limit calls, including nested helpers, to the declared operations."""
    if any(op not in _operations for op in operations):
        raise TypeError("Declare managed operations with @hug.effect().")
    allowed = frozenset(operations)

    def decorate(fn):
        if inspect.isgeneratorfunction(fn) or inspect.isasyncgenfunction(fn):
            raise TypeError("Declare effects on an eager function.")

        def enter():
            outer = _bounds.get()
            return _bind(_bounds, allowed if outer is None else allowed & outer)

        if inspect.iscoroutinefunction(fn):

            @wraps(fn)
            async def call(*args, **kwargs):
                with enter():
                    return await fn(*args, **kwargs)
        else:

            @wraps(fn)
            def call(*args, **kwargs):
                with enter():
                    return fn(*args, **kwargs)

        call.__hug_effects__ = operations
        _originals[call] = fn
        return call

    return decorate


def _handler(op):
    return next((m[op] for m in reversed(_handlers.get()) if op in m), op.default)


class Approval:
    """Process-local capability. Only a trusted application can issue one."""

    def __init__(self, binding, seconds):
        if not math.isfinite(seconds) or not 0 < seconds <= 300:
            raise ValueError("Use a lifetime of up to 300 seconds.")
        self._binding = binding
        self._until = time.monotonic() + seconds
        self._lock = Lock()

    def consume(self, binding):
        with self._lock:
            if self._binding != binding or time.monotonic() >= self._until:
                raise EffectError("Approval missing, changed, expired or already used.")
            self._binding = None


class Intent:
    def __init__(self, op, values, actor, destination, revision):
        self.operation = op.identity
        self.kind = op.kind
        self.actor = actor
        self.destination = destination
        self.revision = revision
        self.inputs = dict(values)
        self._binding = (
            op,
            id(_handler(op)),
            actor,
            destination,
            revision,
            _encode(values),
        )

    def approve(self, seconds=30):
        return Approval(self._binding, seconds)


def preview(operation, /, *, actor, destination, revision, inputs):
    """Validate a proposed operation without calling a handler or business body."""
    return Intent(operation, operation.bind(**inputs), actor, destination, revision)


@contextmanager
def effect_policy(*, actor, destination, revision, authorize, audit=None):
    """Authorize each actual intent. Return an Approval or deny with None."""
    if not all(type(v) is str and v for v in (actor, destination, revision)):
        raise ValueError("Supply trusted actor, destination and revision strings.")
    events = []
    with _bind(_scope, (actor, destination, revision, authorize, audit, events)):
        yield events


def _encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _check(value, expected):
    if type(value) is not expected or (expected is float and not math.isfinite(value)):
        raise EffectError(f"Expected {expected.__name__} for managed operation.")


@contextmanager
def _dispatch(op, args, kwargs):
    values = op.bind(*args, **kwargs)
    policy = _scope.get()
    session = _session
    event = {"operation": op.identity, "kind": op.kind}

    def emit(status):
        item = dict(event, status=status)
        if policy:
            policy[5].append(item.copy())
            if policy[4] is not None:
                policy[4](item)
        if session:
            session.report(item)

    emit("intent")
    status = "denied"
    try:
        bounds = _bounds.get()
        if bounds is not None and op not in bounds:
            raise EffectError(f"Undeclared effect {op.identity}.")
        handler = _handler(op)
        if session and session.mode != "record":
            handler = session.substitute(op, values)
        elif policy:
            intent = Intent(op, values, *policy[:3])
            grant = policy[3](intent)
            if type(grant) is not Approval:
                raise EffectError(f"Denied {op.identity}.")
            grant.consume(intent._binding)
        elif op.approval:
            raise EffectError(f"Trusted approval required for {op.identity}.")
        if handler is None:
            raise EffectError(
                f"Unhandled effect {op.identity}. Supply an explicit handler."
            )
        slot = session.begin(op, values) if session else None
        status = "uncertain"

        def complete(result):
            nonlocal status
            _check(result, op.result)
            if session:
                session.finish(slot, result)
            status = "completed"
            return result

        yield handler, complete
    finally:
        emit(status)


def effect(*, kind="write", default=None, simulate=None, approval=False, public=False):
    """Declare a scalar operation. Its stub body is never executed."""
    if kind not in _KINDS or type(approval) is not bool or type(public) is not bool:
        raise ValueError("Choose an effect kind and boolean approval/public flags.")
    for handler in (default, simulate):
        if handler is not None and not callable(handler):
            raise TypeError("Use callable handlers.")

    def decorate(fn):
        sig = inspect.signature(fn)
        hints = get_type_hints(fn)
        if any(
            p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD) for p in sig.parameters.values()
        ) or any(
            hints.get(name) not in (str, int, float, bool, type(None))
            for name in (*sig.parameters, "return")
        ):
            raise TypeError(
                "Annotate every effect input and result with a scalar type."
            )

        def bind(*args, **kwargs):
            bound = sig.bind(*args, **kwargs)
            bound.apply_defaults()
            for name, value in bound.arguments.items():
                _check(value, hints[name])
            return bound.arguments

        if inspect.iscoroutinefunction(fn):

            @wraps(fn)
            async def op(*args, **kwargs):
                with _dispatch(op, args, kwargs) as (handler, complete):
                    result = handler(*args, **kwargs)
                    return complete(
                        await result if inspect.isawaitable(result) else result
                    )
        else:

            @wraps(fn)
            def op(*args, **kwargs):
                with _dispatch(op, args, kwargs) as (handler, complete):
                    result = handler(*args, **kwargs)
                    if inspect.iscoroutine(result):
                        result.close()
                        raise EffectError(
                            "Use an async operation with an async handler."
                        )
                    return complete(result)

        module = fn.__module__
        if module in ("__main__", "_hug_target"):
            from pathlib import Path

            module = Path(fn.__code__.co_filename).stem
        op.identity = f"{module}.{fn.__qualname__}"
        op.kind, op.default, op.simulate = kind, default, simulate
        op.public, op.approval, op.bind, op.result = (
            public,
            approval,
            bind,
            hints["return"],
        )
        op.contract = {k: v.__name__ for k, v in hints.items()}
        op.__hug_effect__ = True
        _operations.add(op)
        return op

    return decorate
