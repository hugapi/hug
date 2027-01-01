"""Scalar contracts use the same Rust comparison in every Hug adapter."""

import inspect
import json
from collections.abc import Callable, Container
from dataclasses import dataclass, fields, is_dataclass
from datetime import UTC, datetime
from enum import Enum
from typing import Annotated, TypeVar, get_args, get_origin

from hug._errors import InputError

from ._signatures import _hide_default, shape
from ._unique import Unique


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


@dataclass(frozen=True, slots=True, eq=False)
class Duration:
    """Nonnegative count in the stated unit, passed to Python unchanged."""

    unit: str

    def __post_init__(self):
        if type(self.unit) is not str or self.unit not in ("seconds", "minutes"):
            raise ValueError("Choose seconds or minutes for a duration.")


def _external_bounds(metadata, name, patterns=None):
    """Translate the portable subset without importing optional libraries."""
    numeric, length = {}, {}

    def visit(hint):
        module, kind = type(hint).__module__, type(hint).__name__
        if module == "annotated_types":
            if kind in ("Gt", "Ge", "Lt", "Le"):
                key = kind.lower()
                limits, value = numeric, getattr(hint, key)
            elif kind in ("MinLen", "MaxLen"):
                key = kind[:3].lower()
                limits, value = length, getattr(hint, key + "_length")
            elif kind in ("Interval", "Len"):
                for child in hint:
                    visit(child)
                return
            elif kind == "Doc":
                return
            else:
                raise ValueError(
                    f"{name}: unsupported annotated_types constraint {kind}"
                )
            if key in limits:
                raise ValueError(f"{name}: duplicate {kind} constraint")
            limits[key] = value
        elif module == "pydantic.fields" and kind == "FieldInfo":
            if (
                hint.validation_alias is not None
                or hint.serialization_alias is not None
            ):
                raise ValueError(
                    f"{name}: Field aliases require a Pydantic model. "
                    "Use inputs= to rename a plain HTTP parameter."
                )
            for child in hint.metadata:
                visit(child)
        elif module == "pydantic.types" and kind == "StringConstraints":
            for child in hint:
                visit(child)
        elif (
            module == "pydantic.types"
            and kind == "AllowInfNan"
            and not hint.allow_inf_nan
        ):
            # Hug already rejects non-finite floats.
            return
        elif module.startswith("pydantic.") and module not in (
            "pydantic.functional_serializers",
            "pydantic.json_schema",
        ):
            if kind == "_PydanticGeneralMetadata":
                if patterns is not None and set(vars(hint)) == {"pattern"}:
                    if patterns or type(hint.pattern) is not str:
                        raise ValueError(f"{name}: use a single text pattern")
                    patterns.append(hint.pattern)
                    return
                kind = ", ".join(vars(hint))
            raise ValueError(f"{name}: unsupported Pydantic constraint {kind}")

    for hint in metadata:
        visit(hint)
    if numeric or length:
        if (
            numeric
            and length
            or any(isinstance(hint, (Range, Length, Duration)) for hint in metadata)
        ):
            raise ValueError(f"{name}: use one kind of scalar constraint")
        return (Range(**numeric) if numeric else Length(**length),)
    return metadata


def bounds(base, metadata, name, *, patterns=None):
    """Return a compiled scalar rule plus the immutable plan's wire description."""
    unique = [hint for hint in metadata if isinstance(hint, Unique)]
    if unique:
        if base is not str or len(unique) != 1:
            raise ValueError(f"{name}: declare Unique once on text")
        metadata = [hint for hint in metadata if not isinstance(hint, Unique)]
    metadata = _external_bounds(metadata, name, patterns if base is str else None)
    if any(isinstance(hint, Duration) for hint in metadata):
        if base is not int or len(metadata) != 1:
            raise ValueError(f"{name}: use Annotated[int, hug.Duration('minutes')]")
        metadata = (Range(ge=0),)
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


def normalize_optional(annotation):
    """Apply metadata to the non-null member of an optional value."""
    from types import NoneType, UnionType
    from typing import Union

    if get_origin(annotation) is Annotated:
        base, *metadata = get_args(annotation)
        members = get_args(base)
        if (
            get_origin(base) in (UnionType, Union)
            and len(members) == 2
            and NoneType in members
        ):
            inner = next(t for t in members if t is not NoneType)
            return Annotated[inner, *metadata] | None
    return annotation


def result_bounds(annotation):
    annotation = normalize_optional(annotation)
    if get_origin(annotation) is Annotated:
        base, *metadata = get_args(annotation)
        return bounds(base, metadata, "result")
    return None


def control(kind, choices):
    """Return the underlying scalar control and its accessible guidance."""
    if kind == "http_datetime":
        return "datetime", [], ""
    if kind in ("integers", "floats", "booleans"):
        return "strings", [], ""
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
        from ._local_calls import raw

        original = function
        function = raw(function)
        previous = vars(function).get("__hug_require__", ())
        function.__hug_require__ = (
            (predicate, tuple(params), field, message),
            *previous,
        )
        return original

    return declare


@dataclass(frozen=True, slots=True)
class _Dependency:
    source: str
    target: str
    op: str
    equals: str | None = None

    def __call__(self, **inputs):
        source, value = inputs[self.source], inputs[self.target]
        if self.op == "positive":
            if type(value) is not bool or type(source) is not int:
                raise TypeError("Expected a switch and an integer.")
            return not value or source > 0
        if self.op == "not_before":
            if value is None:
                return True
            if isinstance(source, datetime) and (source.utcoffset() is None) != (
                value.utcoffset() is None
            ):
                return False
            if isinstance(source, datetime) and source.utcoffset() is not None:
                # An aware pair may straddle a repeated local hour. Python
                # ignores fold when both operands use the same tzinfo.
                return value.astimezone(UTC) >= source.astimezone(UTC)
            return value >= source
        if isinstance(source, Enum):
            source = inspect.getattr_static(source, "_value_")
        active = source is True if self.op == "true" else source == self.equals
        return not active or (
            value is not None and (type(value) is not str or bool(value.strip()))
        )


def required_if(source: str, *, field: str, message: str, equals: str | None = None):
    """Require a value when a switch is on or a choice matches equals.

    A missing value or blank text fails. Zero and False are valid values.
    Use above @dataclass or a function. Direct Python calls stay unchanged.
    """
    if equals is not None and (
        type(equals) is not str
        or not equals
        or not equals.isprintable()
        or len(equals) > 128
    ):
        raise ValueError("Use a short, printable choice for equals.")
    return _dependency(
        _Dependency(source, field, "true" if equals is None else "equals", equals),
        message,
    )


def not_before(source: str, *, field: str, message: str):
    """Reject an earlier end date, time or datetime. A nullable end may be open."""
    return _dependency(_Dependency(source, field, "not_before"), message)


def requires_positive(source: str, *, field: str, message: str):
    """Only allow a switch to be enabled with a positive integer input.

    For example, @hug.requires_positive("minutes", field="alarm",
    message="Set a duration first.") above @dataclass or a form action.
    Direct Python calls remain unchanged.
    """
    return _dependency(_Dependency(source, field, "positive"), message)


def _dependency(predicate, message):
    source, field = predicate.source, predicate.target
    if (
        source == field
        or any(
            type(name) is not str
            or not name.isidentifier()
            or name.startswith("_")
            or _hide_default(name)
            for name in (source, field)
        )
        or type(message) is not str
        or not message.strip()
        or not message.isprintable()
        or len(message) > 512
    ):
        raise ValueError("Choose two distinct public fields and a short correction.")

    def declare(target):
        if isinstance(target, type) and is_dataclass(target):
            if not {f.name for f in fields(target) if f.init}.issuperset(
                (source, field)
            ):
                raise ValueError("Choose public constructor fields.")
        elif not inspect.isfunction(target):
            raise TypeError("Apply the rule above @dataclass or a function.")
        rule = (predicate, (source, field), field, message)
        from ._local_calls import raw

        function = raw(target)
        function.__hug_require__ = (rule, *vars(function).get("__hug_require__", ()))
        return target

    return declare


@dataclass(frozen=True, slots=True)
class RuleInput:
    """Only the type facts needed to check a fixed relationship."""

    kind: str
    choices: Container[str]
    default: object
    nullable: bool


def control_rules(function, records, descriptions):
    groups = [("", requirements(function))]
    groups.extend(
        (path + "." if path else "", rules) for path, _, _, rules, _ in records
    )
    if not any(rules for _, rules in groups):
        return {}, {}
    inputs = {
        name: RuleInput(kind, choices, default, nullable)
        for name, kind, choices, default, _, nullable, _ in descriptions
    }
    return rule_hints(groups, inputs)


def rule_hints(groups, inputs):
    """Check declarations and produce hints without invoking any predicate."""
    available, conditions = {}, {}
    for prefix, rules in groups:
        for predicate, _, field, message in rules:
            if not isinstance(predicate, _Dependency):
                continue
            source, target = prefix + predicate.source, prefix + field
            left, right = inputs.get(source), inputs.get(target)
            if not left or not right or left.nullable:
                raise ValueError(
                    f"{target}: choose an existing non-null trigger and a public target"
                )
            op = predicate.op
            hint = {"field": source, "op": op, "message": message}
            if target in conditions or target in available:
                raise ValueError(f"{target}: use one built-in dependency per field")
            if op == "positive":
                if (
                    left.kind not in ("int", "range_int")
                    or right.kind != "bool"
                    or right.default is not False
                    or right.nullable
                ):
                    raise ValueError(
                        f"{target}: use one positive dependency with an integer and a bool defaulting to False"
                    )
                available[target] = hint
                continue
            if op == "not_before":
                if (
                    left.kind not in ("date", "time", "datetime", "http_datetime")
                    or left.kind != right.kind
                ):
                    raise ValueError(
                        f"{target}: use the same date, time or datetime type as {source}"
                    )
            else:
                if op == "true" and left.kind != "bool":
                    raise ValueError(
                        f"{target}: use a boolean trigger or supply equals for a string choice"
                    )
                if op == "equals":
                    if left.kind != "str" or predicate.equals not in left.choices:
                        raise ValueError(
                            f"{target}: equals must match a declared string choice on {source}"
                        )
                    hint["equals"] = predicate.equals
                if not right.nullable and right.kind not in (
                    "str",
                    "length_str",
                    "textarea",
                ):
                    raise ValueError(
                        f"{target}: require a text field or a nullable scalar"
                    )
            conditions[target] = hint

    return available, conditions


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
    if inspect.ismethod(function):
        function = function.__func__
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
        if "." not in name
        and kind not in ("file", "strings", "integers", "floats", "booleans", "records")
    }
    if binding and (binding.kind == "page" or binding.streaming):
        raise ValueError("Use hug.require on an action or a scalar operation.")
    for _, names, field, _ in rules:
        if not allowed.issuperset(names):
            raise ValueError(f"{field}: bind hug.require to public scalar inputs")

    def check(inputs):
        evaluate(
            rules, lambda name: inputs.get(name, signature.parameters[name].default)
        )

    return check
