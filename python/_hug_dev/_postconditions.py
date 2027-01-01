"""Check an opt-in public result guarantee after a successful Hug invocation."""

import inspect
from collections.abc import Callable
from copy import deepcopy
from typing import TypeVar

from ._projection import ProjectionError
from ._signatures import _hide_default, shape

_F = TypeVar("_F", bound=Callable)


def ensure(predicate: Callable[..., bool]) -> Callable[[_F], _F]:
    """Check a public result and selected scalar inputs before returning success.

    The predicate takes a named result plus any public input names it needs.
    It receives a copy of the public projection, never the private return object.
    Direct Python calls are unchanged. Failure cannot undo a committed effect.
    """
    if (
        not inspect.isfunction(predicate)
        or inspect.iscoroutinefunction(predicate)
        or inspect.isgeneratorfunction(predicate)
        or inspect.isasyncgenfunction(predicate)
    ):
        raise TypeError("Use a synchronous Python function for hug.ensure.")
    parameters = shape(predicate).parameters
    if "result" not in parameters or any(
        name.startswith("_")
        or _hide_default(name)
        or param.kind not in (param.POSITIONAL_OR_KEYWORD, param.KEYWORD_ONLY)
        for name, param in parameters.items()
    ):
        raise ValueError("Name result and any public scalar inputs in hug.ensure.")
    names = tuple(name for name in parameters if name != "result")

    def declare(function: _F) -> _F:
        if not inspect.isfunction(function):
            raise TypeError("Apply hug.ensure to a Python function.")
        from ._local_calls import raw

        target = raw(function)
        target.__hug_ensure__ = ((predicate, names), *guarantees(target))
        return function

    return declare


def guarantees(function):
    if inspect.ismethod(function):
        function = function.__func__
    return (
        vars(function).get("__hug_ensure__", ()) if inspect.isfunction(function) else ()
    )


def postconditions(function, signature, fields, binding, converters):
    """Compile once. Each call snapshots just the explicitly reviewed inputs."""
    rules = guarantees(function)
    if not rules:
        return None
    if binding and (binding.kind == "page" or binding.streaming):
        raise ValueError("Use hug.ensure on a form action or non-streaming operation.")
    if "result" in signature.parameters:
        raise ValueError("Rename the input named result before using hug.ensure.")
    allowed = {
        name
        for name, kind, *_ in fields
        if "." not in name
        and kind not in ("file", "strings", "integers", "floats", "booleans", "records")
        and name not in converters
    }
    if any(not allowed.issuperset(names) for _, names in rules):
        raise ValueError(
            "Bind hug.ensure to result and public text, number or boolean inputs."
        )
    positional = {
        p.name: i
        for i, p in enumerate(signature.parameters.values())
        if p.kind == p.POSITIONAL_ONLY
    }

    def check(result, args, named):
        for predicate, names in rules:
            try:
                inputs = {
                    key: args[positional[key]]
                    if key in positional
                    else named.get(key, signature.parameters[key].default)
                    for key in names
                }
                # Projection emits only builtin scalars, lists and dictionaries.
                # Each rule sees the same data even if another mutates its copy.
                accepted = predicate(result=deepcopy(result), **inputs)
            except Exception:  # noqa: BLE001 - never misclassify a late refusal
                accepted = None
            if accepted is not True:
                reason = "failed" if accepted is False else "could not be checked"
                raise ProjectionError(
                    f"Output guarantee {reason} after the handler returned. "
                    "Result withheld. Check for saved changes before trying again."
                ) from None
        return result

    return check
