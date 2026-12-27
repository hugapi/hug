"""Scalar contracts use the same Rust comparison in every Hug adapter."""

import inspect
import json
from collections.abc import Callable
from dataclasses import dataclass, fields, is_dataclass
from typing import Annotated, TypeVar, get_args, get_origin

from ._errors import InputError
from ._signatures import _hide_default, shape


@dataclass(frozen=True, slots=True, kw_only=True, eq=False)
class Range:
    """Bounds on a finite number. Use ge/le for inclusive and gt/lt for exclusive."""

    ge: int | float | None = None
    gt: int | float | None = None
    le: int | float | None = None
    lt: int | float | None = None


@dataclass(frozen=True, slots=True, kw_only=True, eq=False)
class Length:
    """Inclusive bounds in Unicode code points. Spaces count."""

    min: int | None = None
    max: int | None = None


def bounds(base, metadata, name):
    """Return a compiled scalar rule plus the immutable plan's wire description."""
    rules = [hint for hint in metadata if isinstance(hint, (Range, Length))]
    if not rules:
        return None
    from . import _native

    rule = rules[0]
    if len(metadata) != 1 or (
        (base is not str) if isinstance(rule, Length) else (base not in (int, float))
    ):
        raise ValueError(
            f"{name}: use just one Range with int or float, or one Length with str"
        )
    limits = {
        key.name: value
        for key in fields(rule)
        if (value := getattr(rule, key.name)) is not None
    }
    if any(
        type(value) is int and not -(2**63) <= value < 2**63
        for value in limits.values()
    ):
        raise ValueError(f"{name}: choose signed 64-bit integer bounds")
    if not all(type(value) in (float, int) for value in limits.values()):
        raise ValueError(f"{name}: use numeric bounds")
    try:
        encoded = json.dumps(limits, allow_nan=False)
        compiled = _native.ScalarRule(base.__name__, encoded)
    except (ValueError, OverflowError) as error:
        raise ValueError(f"{name}: {error}") from None
    kind = "length_str" if base is str else f"range_{base.__name__}"
    return compiled, kind, [encoded, f"Must be {compiled.requirement()}."]


def result_bounds(annotation):
    if get_origin(annotation) is Annotated:
        base, *metadata = get_args(annotation)
        return bounds(base, metadata, "result")
    return None


def control(kind, choices):
    """Return the underlying scalar control and its accessible guidance."""
    if kind in ("range_int", "range_float", "length_str"):
        return kind.split("_")[1], [], choices[1]
    return kind, choices, ""


_F = TypeVar("_F", bound=Callable)


def require(
    predicate: Callable[..., bool], *, field: str, message: str
) -> Callable[[_F], _F]:
    """Check public inputs on a Hug action or put the rule above @dataclass.

    Use a synchronous predicate with the same parameter names as the inputs it
    needs. False rejects the named field with the supplied public correction.
    A record rule applies on form, CLI and HTTP input and separately on store
    inserts and updates. Direct Python calls and constructors stay unchanged.
    Return a bool and keep application effects out of these checks.
    """
    if (
        not inspect.isfunction(predicate)
        or inspect.iscoroutinefunction(predicate)
        or inspect.isgeneratorfunction(predicate)
        or inspect.isasyncgenfunction(predicate)
    ):
        raise TypeError("Use a synchronous Python function for hug.require.")
    params = shape(predicate).parameters
    if (
        field not in params
        or any(
            name.startswith("_")
            or _hide_default(name)
            or param.kind not in (param.POSITIONAL_OR_KEYWORD, param.KEYWORD_ONLY)
            for name, param in params.items()
        )
        or type(message) is not str
        or not message.strip()
        or not message.isprintable()
        or len(message) > 512
    ):
        raise ValueError(
            "Use named public inputs, a field among them and a short public message."
        )

    def declare(function: _F) -> _F:
        if isinstance(function, type) and is_dataclass(function):
            if not {f.name for f in fields(function) if f.init}.issuperset(params):
                raise ValueError("Use public constructor fields for a record rule.")
        elif not inspect.isfunction(function):
            raise TypeError(
                "Apply hug.require to a Python function or above @dataclass."
            )
        previous = vars(function).get("__hug_require__", ())
        function.__hug_require__ = (
            (predicate, tuple(params), field, message),
            *previous,
        )
        return function

    return declare


class PreconditionError(RuntimeError):
    """The implementation could not evaluate an authored predicate."""


def record_requirements(cls, scalar_fields):
    """Include inherited declarations once, even for multiple inheritance."""
    rules = tuple(
        rule
        for owner in reversed(cls.__mro__)
        for rule in vars(owner).get("__hug_require__", ())
    )
    for _, names, field, _ in rules:
        if not scalar_fields.issuperset(names):
            raise ValueError(f"{field}: bind hug.require to public scalar fields")
    return rules


def evaluate(rules, read, prefix=""):
    """Only the declared False answer can publish a field correction."""
    for predicate, names, field, message in rules:
        try:
            accepted = predicate(**{name: read(name) for name in names})
        except Exception:  # noqa: BLE001 - private failures are never public corrections
            raise PreconditionError("Precondition could not be checked.") from None
        if type(accepted) is not bool:
            raise PreconditionError("A precondition must return a bool.")
        if not accepted:
            raise InputError(prefix + field, message)


def requirements(function):
    return (
        vars(function).get("__hug_require__", ())
        if inspect.isfunction(function)
        else ()
    )


def preconditions(function, signature, descriptions, binding):
    rules = requirements(function)
    if not rules:
        return None
    allowed = {
        name
        for name, kind, *_ in descriptions
        if "." not in name and kind not in ("file", "strings")
    }
    if binding and binding.kind in ("page", "stream"):
        raise ValueError("Use hug.require on an action or a scalar operation.")
    for _, names, field, _ in rules:
        if not allowed.issuperset(names):
            raise ValueError(f"{field}: bind hug.require to public scalar inputs")

    def check(inputs):
        evaluate(
            rules, lambda name: inputs.get(name, signature.parameters[name].default)
        )

    return check
