"""Scalar contracts use the same Rust comparison in every Hug adapter."""

import inspect

from hug._check import evaluate

from ._record_rules import (
    RuleInput,
    rule_hints,
)


def control(kind, choices):
    """Return the underlying scalar control and its accessible guidance."""
    if kind == "http_datetime":
        return "datetime", [], ""
    if kind in ("integers", "floats", "booleans"):
        return "strings", [], ""
    if kind in ("range_int", "range_float", "length_str"):
        return kind.split("_")[1], [], choices[1]
    return kind, choices, ""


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
