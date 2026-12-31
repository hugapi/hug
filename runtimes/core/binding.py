"""Closed scalar contracts for trusted, explicitly supplied functions."""

import inspect
import json
import sys
from typing import get_type_hints

from . import InputError

KINDS = {str: "string", bool: "boolean", int: "integer"}


def plain(function):
    if (
        not inspect.isfunction(function)
        or inspect.iscoroutinefunction(function)
        or inspect.isgeneratorfunction(function)
        or inspect.isasyncgenfunction(function)
        or hasattr(function, "__wrapped__")
        or any(key.startswith("__hug_") for key in vars(function))
    ):
        raise TypeError(
            "Supply a plain synchronous function. Use full Hug for policies."
        )
    for module in ("hug._argument", "hug_cli._argument"):
        declarations = sys.modules.get(module)
        if declarations and any(
            getattr(declarations, index, {}).get(id(function)) is function
            for index in ("_declared_cli", "_grouped_cli")
        ):
            raise TypeError("Run declared commands with their original policies.")


class Binding:
    def __init__(self, function):
        plain(function)
        hints = get_type_hints(function, include_extras=True)
        self.function = function
        self.types = {}
        self.output = hints.get("return")
        if self.output not in KINDS:
            raise TypeError("Declare a str, bool or int return type.")
        properties = {}
        required = []
        for name, param in inspect.signature(function).parameters.items():
            kind = hints.get(name)
            if (
                param.kind not in (param.POSITIONAL_OR_KEYWORD, param.KEYWORD_ONLY)
                or kind not in KINDS
                or name.startswith("_")
            ):
                raise TypeError(
                    f"{name}: use a public str, bool or int keyword. Use full Hug for complex bindings."
                )
            self.types[name] = kind
            properties[name] = {"type": KINDS[kind]}
            if param.default is param.empty:
                required.append(name)
            elif type(param.default) is not kind:
                raise TypeError(f"{name}: default does not match annotation")
            else:
                properties[name]["default"] = param.default
        self.schema = {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }

    def call(self, values, *, text=False):
        plain(self.function)
        if type(values) is not dict or values.keys() - self.types.keys():
            raise InputError("", "Expected an object with known fields.")
        for name in self.schema["required"]:
            if name not in values:
                raise InputError(name, "Required field.")
        inputs = {}
        for name, value in values.items():
            kind = self.types[name]
            if text and kind is not str:
                try:
                    value = json.loads(value)
                except ValueError:
                    value = None
            if type(value) is not kind:
                raise InputError(name, f"Expected {KINDS[kind]}.")
            inputs[name] = value
        result = self.function(**inputs)
        if type(result) is not self.output:
            raise TypeError("Unexpected return type.")
        return result
