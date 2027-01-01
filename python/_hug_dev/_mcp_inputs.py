"""Compile the explicit MCP application's JSON input policy once per tool."""

from typing import Annotated, Any, get_args, get_origin


def parameters(sig, *, resource=False):
    """Extract Pydantic field documentation and strict scalar constraints."""
    from copy import copy
    from datetime import datetime
    from uuid import UUID

    from pydantic.fields import FieldInfo
    from pydantic.types import Strict

    docs = {}
    strict = set()
    defaults = {}
    checks = {}
    omitted = {}
    lengths = {}
    params = []
    for name, param in sig.parameters.items():
        if isinstance(param.default, FieldInfo):
            param = param.replace(
                annotation=Annotated[param.annotation, param.default],
                default=param.empty,
            )
        # These primitives are parsed by the Python binding layer after native
        # validation. Distinguish malformed wire values from handler errors.
        if param.annotation is datetime:
            from ._models import parse_datetime

            checks[name] = (parse_datetime(name), "a valid datetime in ISO format")
        elif param.annotation is UUID:
            checks[name] = (UUID, "a valid UUID")
        elif param.annotation == (int | float):
            checks[name] = (float, "a valid number")
        if get_origin(param.annotation) is Annotated:
            base, *hints = get_args(param.annotation)
            kept = []
            for hint in hints:
                if isinstance(hint, str):
                    docs.setdefault(name, {}).setdefault("description", hint)
                if isinstance(hint, FieldInfo):
                    if param.default is param.empty and not hint.is_required():
                        if hint.default_factory is not None:
                            if (
                                hint.default_factory is not list
                                and hint.default_factory is not dict
                            ):
                                raise ValueError(
                                    "Use a plain default or construct it in the handler"
                                )
                            defaults[name] = [] if hint.default_factory is list else {}
                        else:
                            defaults[name] = hint.default
                    docs.setdefault(name, {}).update(
                        {
                            k: v
                            for k in ("title", "description")
                            if (v := getattr(hint, k)) is not None
                        }
                    )
                    hint = copy(hint)
                    if resource:
                        # The URI template explicitly names each Python parameter.
                        hint.alias = None
                        hint.validation_alias = None
                        hint.serialization_alias = None
                    for rule in hint.metadata:
                        if isinstance(rule, Strict) and rule.strict:
                            strict.add(name)
                    hint.metadata = [
                        rule for rule in hint.metadata if not isinstance(rule, Strict)
                    ]
                    if not hint.metadata and (
                        get_origin(base) is list
                        or (get_origin(base) is tuple and not hint.alias)
                    ):
                        continue
                if isinstance(hint, Strict):
                    if hint.strict:
                        strict.add(name)
                else:
                    kept.append(hint)
            if (
                not resource
                and defaults.get(name, ...) is None
                and base in (int, str, bool, float)
                and all(
                    isinstance(h, str) or (isinstance(h, FieldInfo) and not h.metadata)
                    for h in kept
                )
            ):
                # A Field default can be None even when callers must supply
                # a non-null value. Only the internal binding sees the union.
                omitted[name] = {
                    int: "integer",
                    str: "string",
                    bool: "boolean",
                    float: "number",
                }[base]
                base = base | None
            param = param.replace(annotation=Annotated[base, *kept] if kept else base)
        # Use the native item binder and tuple restoration for fixed, homogeneous
        # arrays too. Enforce their arity before dispatch in both validation modes.
        if get_origin(param.annotation) is tuple:
            items = get_args(param.annotation)
            if (
                items
                and items[0] in (int, float, bool, str)
                and all(t is items[0] for t in items)
            ):
                lengths[name] = len(items)
                docs.setdefault(name, {}).update(
                    minItems=len(items), maxItems=len(items)
                )
                param = param.replace(annotation=tuple[items[0], ...])
        if param.annotation is dict:
            param = param.replace(annotation=dict[str, Any])
        elif param.annotation == (dict | None):
            param = param.replace(annotation=dict[str, Any] | None)
        params.append(param)
    return (
        sig.replace(parameters=params),
        docs,
        {
            "lengths": lengths,
            "strict": strict,
            "defaults": defaults,
            "checks": checks,
            "omitted": omitted,
        },
    )


class _PrimitiveError(ValueError):
    """Only a declared public field name and a fixed primitive type hint."""


def compile_inputs(schema, strict, fields):
    """Only coerce primitive wire values. The Hug plan owns application validation."""
    defaults = fields["defaults"]
    if strict:
        from jsonschema import Draft202012Validator

        validator = Draft202012Validator(schema)

        def validate(values):
            if not validator.is_valid(values):
                raise ValueError("Invalid tool input")
            return defaults | values

        return validate

    from pydantic import TypeAdapter, WrapValidator

    from .types import _float

    def exact(value, read):
        # Pydantic would round a large whole number to a nearby float.
        result = read(value)
        return _float(value) if type(value) in (int, str) else result

    kinds = {
        "integer": int,
        "number": Annotated[float, WrapValidator(exact)],
        "boolean": bool,
    }
    hints = {
        "integer": "a valid integer",
        "number": "a valid number",
        "boolean": "a valid boolean",
        "array": "a valid list",
    }
    adapters = {}
    for name, item in schema.get("properties", {}).items():
        if name in fields["strict"]:
            continue
        kind = item.get("type")
        if isinstance(kind, list):
            kind = (
                next((t for t in kind if t != "null"), None)
                if len(kind) == 2 and "null" in kind
                else None
            )
        if kind in kinds:
            adapters[name] = TypeAdapter(kinds[kind]), hints[kind]
        elif (
            kind == "array"
            and isinstance(element := item.get("items", {}).get("type"), str)
            and element in kinds
        ):
            adapters[name] = TypeAdapter(list[kinds[element]]), hints[kind]

    def convert(values):
        for name, size in fields["lengths"].items():
            if name in values and (
                type(values[name]) is not list or len(values[name]) != size
            ):
                raise ValueError(f"Expected an array of length {size}")
        if any(name in values and values[name] is None for name in fields["omitted"]):
            raise ValueError("Expected a non-null argument")
        result = defaults | values
        for name, (check, hint) in fields["checks"].items():
            if isinstance(values.get(name), str):
                try:
                    check(values[name])
                except (TypeError, ValueError):
                    raise _PrimitiveError(
                        f"Invalid {name}: Input should be {hint}."
                    ) from None
        for name, (adapter, hint) in adapters.items():
            if values.get(name) is not None:
                try:
                    result[name] = adapter.validate_python(values[name])
                except ValueError:
                    raise _PrimitiveError(
                        f"Invalid {name}: Input should be {hint}."
                    ) from None
        return result

    return convert


def invalid_message(issue, schema, arguments):
    """Explain a native binding failure using only published constraints."""
    from operator import gt, lt

    name = issue["field"]
    prop = schema.get("properties", {}).get(name, {})
    if issue["code"] == "required":
        return f"{name} is missing and required."
    if issue["code"] == "invalid_choice":
        choices = prop.get("enum", [])
        if 1 < len(choices) <= 16 and all(type(x) in (str, int, bool) for x in choices):
            labels = list(map(repr, choices))
            return f"{name}: Input should be {', '.join(labels[:-1])} or {labels[-1]}."
    if issue["code"] == "outside_bounds":
        value = arguments.get(name)
        if type(value) in (int, float):
            for key, relation, violated in (
                ("minimum", "greater than or equal to", lt),
                ("maximum", "less than or equal to", gt),
            ):
                limit = prop.get(key)
                if type(limit) in (int, float) and violated(value, limit):
                    return f"{name}: Input should be {relation} {limit}."
    return issue["message"]
