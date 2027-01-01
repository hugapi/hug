"""JSON Schema for what a function takes and gives, as HTTP and MCP publish it."""

import dataclasses
import types
import typing
from collections.abc import Sequence
from datetime import date, datetime, time
from enum import Enum
from pathlib import Path

from ._meaning import Page
from ._public import dictionary_fields, fields, is_dictionary

_TYPES = {
    "str": {"type": "string"},
    "path": {"type": "string"},
    "int": {"type": "integer", "format": "int64"},
    "float": {"type": "number", "format": "double"},
    "bool": {"type": "boolean"},
    "date": {"type": "string", "format": "date"},
    "time": {
        "type": "string",
        "pattern": r"^([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9](\.[0-9]{1,3})?)?$",
    },
    "datetime": {
        "type": "string",
        "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T([01][0-9]|2[0-3]):[0-9]{2}(:[0-9]{2}([.][0-9]{1,6})?)?(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])?$",
    },
}
_LOCAL = "^[0-9]{4}-[0-9]{2}-[0-9]{2}T" + _TYPES["time"]["pattern"][1:]
# A result has the full text of Python, which these patterns do not cover.
_MOMENTS = {
    time: "Local wall time without an offset",
    datetime: "ISO datetime with optional UTC offset",
}
_RESULTS = {
    bool: "bool",
    int: "int",
    float: "float",
    str: "str",
    date: "date",
    time: "time",
    datetime: "datetime",
    Path: "path",
}
_LIMITS = {
    "ge": "minimum",
    "gt": "exclusiveMinimum",
    "le": "maximum",
    "lt": "exclusiveMaximum",
    "min": "minLength",
    "max": "maxLength",
}


def entry(item):
    """One input. A default that JSON cannot hold is left out."""
    found = dict(_TYPES[item["kind"]])
    if item.get("local"):
        found["pattern"] = _LOCAL
    if item.get("choices"):
        found["enum"] = list(item["choices"])
    for name, value in (item.get("limits") or {}).items():
        found[_LIMITS[name]] = value
    if item.get("format") == "email":
        found["format"] = "email"
    if item.get("format") == "nonempty":
        found["pattern"] = r"\S"
    if "item_help" in item:
        found["description"] = item["item_help"]
    if item.get("many"):
        found = {"type": "array", "items": found, "maxItems": 128}
    if item.get("nullable"):
        found["type"] = [found["type"], "null"]
        if "enum" in found:
            found["enum"].append(None)
    if "help" in item:
        found["description"] = item["help"]
    if "default" in item:
        found["default"] = item["default"]
    return found


def entries(inputs, whole=""):
    """An object with each input. A record is an object inside it.

    whole names the one record that the object is itself.
    """
    shapes, needed = {}, []
    start = whole + "." if whole else ""
    for name, item in inputs.items():
        if not name.startswith(start):
            continue
        first, dot, _ = name[len(start) :].partition(".")
        if first in shapes:
            continue
        shapes[first] = entries(inputs, start + first) if dot else entry(item)
        if dot or item["required"]:
            needed.append(first)
    return {
        "type": "object",
        "properties": shapes,
        "required": needed,
        "additionalProperties": False,
    }


def result(hint, around=(), *, converters=None, semantic=False, moment_formats=False):
    return _result(hint, around, converters or {}, semantic, moment_formats)


def _result(hint, around, converters, semantic, moment_formats):
    """The public shape of a result, which is what the caller gets to see."""
    from ._meaning import _Content, _Image

    if hint is None:
        hint = type(None)

    def child(part, parents=around):
        return _result(part, parents, converters, semantic, moment_formats)

    if isinstance(hint, type) and (
        issubclass(hint, _Image) or semantic and issubclass(hint, _Content)
    ):
        return {"type": "string"}
    if isinstance(hint, type) and hint in converters:
        if hint in around:
            raise TypeError("Recursive output conversion.")
        return _result(
            converters[hint][1], (*around, hint), converters, True, moment_formats
        )
    if type(hint).__name__ == "TypeAliasType":
        return child(hint.__value__)
    if typing.get_origin(hint) is typing.Annotated:
        from hug._describe import _read_type

        inner = typing.get_args(hint)[0]
        if any(type(mark) is not str for mark in hint.__metadata__):
            from ._formats import applies

            # Rules check the original value. Converted branches, including
            # those in nullable types, describe the representation on the wire.
            if not applies(inner, converters, semantic):
                item, _ = _read_type("result", hint)
                return entry(item)
            # Converting only None leaves the scalar's constraints intact.
            if typing.get_origin(inner) in (typing.Union, types.UnionType):
                parts = typing.get_args(inner)
                if len(parts) == 2 and type(None) in parts:
                    scalar = next(part for part in parts if part is not type(None))
                    if not applies(scalar, converters, semantic):
                        item, _ = _read_type("result", hint)
                        branch = entry({**item, "nullable": False})
                        schema = {"anyOf": [branch, child(type(None))]}
                        if "description" in branch:
                            schema["description"] = branch.pop("description")
                        return schema
        from ._prose import help_text

        schema = child(inner)
        if text := help_text(hint):
            schema["description"] = text
        return schema
    if hint is typing.Any:
        return {}
    if hint in (None, type(None)):
        return {"type": "null"}
    if isinstance(hint, type) and hint in _MOMENTS:
        schema = {"type": "string", "description": _MOMENTS[hint]}
        if moment_formats:
            schema["format"] = "time" if hint is time else "date-time"
        return schema
    if isinstance(hint, type) and hint in _RESULTS:
        return dict(_TYPES[_RESULTS[hint]])
    origin, parts = typing.get_origin(hint), typing.get_args(hint)
    if hint is Page or origin is Page:
        inside = child(parts[0]) if parts else {}
        return {
            "type": "object",
            "properties": {
                "items": {"type": "array", "items": inside},
                "next_cursor": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            },
            "required": ["items", "next_cursor"],
            "additionalProperties": False,
        }
    if origin is typing.Literal:
        kind = {str: "string", bool: "boolean"}.get(type(parts[0]), "integer")
        return {"type": kind, "enum": list(parts)}
    if origin in (typing.Union, types.UnionType):
        return {"anyOf": [child(part) for part in parts]}
    if origin is dict:
        return {
            "type": "object",
            "additionalProperties": child(parts[1]),
            "propertyNames": {"not": {"pattern": "^_"}},
        }
    if origin is tuple and parts[1:] != (...,):
        return {
            "type": "array",
            "prefixItems": [child(part) for part in parts],
            "minItems": len(parts),
            "maxItems": len(parts),
        }
    if origin is set:
        from ._formats import applies

        return {
            "type": "array",
            "items": child(parts[0]),
            # Distinct inputs may have the same public representation.
            **(
                {} if applies(parts[0], converters, semantic) else {"uniqueItems": True}
            ),
        }
    if origin in (list, tuple, Sequence) and parts:
        return {"type": "array", "items": child(parts[0])}
    if (origin or hint) in (list, tuple, set, Sequence):
        return {"type": "array", "items": {}}
    if isinstance(hint, type) and issubclass(hint, Enum):
        return {"type": "string", "enum": [member.value for member in hint]}
    if dataclasses.is_dataclass(hint) or is_dictionary(hint):
        if hint in around:
            return {"type": "object"}  # The record holds itself.
        parts, required = (
            dictionary_fields(hint) if is_dictionary(hint) else (fields(hint), None)
        )
        shapes = {name: child(part, (*around, hint)) for name, part in parts.items()}
        return {
            "type": "object",
            "properties": shapes,
            "required": [n for n in shapes if required is None or n in required],
            "additionalProperties": False,
        }
    return {"type": "object"}
