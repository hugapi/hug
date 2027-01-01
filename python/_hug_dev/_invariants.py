"""Scalar contracts use the same Rust comparison in every Hug adapter."""

import inspect
import json
from collections.abc import Container
from dataclasses import dataclass
from typing import Annotated, get_args, get_origin

from hug._check import evaluate
from hug._rules import Dependency, Duration, Length, Range

from ._unique import Unique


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
        key: value
        for key in ("ge", "gt", "le", "lt", "min", "max")
        if (value := getattr(rule, key, None)) is not None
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
            if not isinstance(predicate, Dependency):
                continue
            source, target = prefix + predicate.source, prefix + field
            left, right = inputs.get(source), inputs.get(target)
            if not left or not right or left.nullable:
                raise ValueError(
                    f"{target}: choose an existing non-null trigger and a public target"
                )
            op = {"requires_positive": "positive", "not_before": "not_before"}.get(
                predicate.kind, "true" if predicate.equals is None else "equals"
            )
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
