"""Describe routes as OpenAPI 3.1, in the words that hug-dev uses."""

import dataclasses
import types
import typing
from datetime import date, datetime, time
from enum import Enum
from pathlib import Path

from hug._public import fields

from ._routes import BODY, EMPTY, SIZE, UNSAFE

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
_ERRORS = {
    "type": "object",
    "required": ["errors"],
    "properties": {
        "errors": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["source", "field", "code", "message"],
                "properties": {
                    name: {"type": "string"}
                    for name in ("source", "field", "code", "message")
                },
            },
        }
    },
}
_OUTCOMES = {
    "403": "Access denied",
    "413": "Request body too large",
    "415": "Expected application/json",
    "500": "Operation failed",
    "503": "Capacity exhausted or operation explicitly declined before effects",
}


def document(group, operations):
    title = group._settings.get("title") or "Hug"
    paths = {}
    for operation in operations:
        paths.setdefault(operation.path, {})[operation.method] = _operation(operation)
    return {
        "openapi": "3.1.0",
        "info": {"title": title, "version": group.version or "1.0"},
        "paths": paths,
    }


def _operation(operation):
    given, method = operation.settings, operation.method
    prose = operation.prepared.description["text"]
    found = {
        "description": given.get("description") or prose,
        "operationId": given.get("operation_id") or _identity(operation),
    }
    if given.get("summary"):
        found["summary"] = given["summary"]
    if operation.entry.tags:
        found["tags"] = list(operation.entry.tags)
    if given.get("deprecated"):
        found["deprecated"] = True
    inside = {n: i for n, i in operation.inputs.items() if n not in operation.names}
    parameters = [
        {
            "in": "path",
            "name": name,
            "required": True,
            "schema": _inside(operation.inputs[name]),
        }
        for name in operation.names
    ]
    takes_body = method in BODY
    if not takes_body:
        parameters += [_query(name, item) for name, item in inside.items()]
    if parameters or not takes_body:
        found["parameters"] = parameters
    if takes_body and inside:
        needed = [name for name, item in inside.items() if item["required"]]
        schema = {
            "type": "object",
            "properties": {name: _input(item) for name, item in inside.items()},
            "required": needed,
            "additionalProperties": False,
        }
        found["requestBody"] = {
            "required": True,
            "content": {"application/json": {"schema": schema}},
        }
        if operation.limit != SIZE:
            found["requestBody"]["x-hug-max-body-size"] = operation.limit
    found["responses"] = _responses(operation, takes_body)
    return found


def _identity(operation):
    words = [part.strip("{}") for part in operation.parts if part]
    text = "_".join([operation.method, *words])
    return "".join(c if c.isalnum() or c == "_" else "_" for c in text)


def _inside(item):
    """Text in a path. The router refuses what could change the path."""
    found = _input(item)
    if item["kind"] == "str" and not item.get("choices"):
        found["minLength"] = max(1, found.get("minLength", 1))
        found["not"] = {"pattern": UNSAFE}
    return found


def _query(name, item):
    schema = _input(item | {"nullable": False})  # A query has no word for null.
    if "default" in schema and schema["default"] is None:
        del schema["default"]
        schema["description"] = "Omit this parameter to use the default (null)."
    found = {
        "in": "query",
        "name": name,
        "required": item["required"],
        "schema": schema,
    }
    if item.get("many"):
        found |= {"explode": True, "style": "form"}
        found["schema"]["minItems"] = 1
    return found


def _responses(operation, takes_body):
    named = bool(operation.names)
    if takes_body:
        wrong = (
            "Invalid path arguments or JSON object"
            if named
            else "Invalid JSON object or arguments"
        )
    else:
        wrong = f"Invalid {'path or ' if named else ''}query arguments"
    content = {"application/json": {"schema": _ERRORS}}
    found = {"400": {"description": wrong, "content": content}}
    if operation.invalid != 400:
        text = "Validation Error"
        found[str(operation.invalid)] = {"description": text, "content": content}
    for status, text in _OUTCOMES.items():
        if status != "415" or takes_body:
            found[status] = {"description": text}
    if takes_body and operation.limit != SIZE:
        text = f"Request body exceeds {operation.limit} bytes."
        found["413"] = {"description": text}
    done = {"description": "Function result"}
    if operation.status not in EMPTY:
        schema = result(operation.hint)
        done["content"] = {"application/json": {"schema": schema}}
    found[str(operation.status)] = done
    if operation.method == "head":  # An answer to HEAD has no body.
        found = {k: {"description": v["description"]} for k, v in found.items()}
    return found


def _input(item):
    """One input. A default that JSON cannot hold is left out."""
    found = dict(_TYPES[item["kind"]])
    if item.get("choices"):
        found["enum"] = list(item["choices"])
    for name, value in (item.get("limits") or {}).items():
        found[_LIMITS[name]] = value
    if item.get("format") == "email":
        found["format"] = "email"
    if item.get("format") == "nonempty":
        found["pattern"] = r"\S"
    if item.get("many"):
        found = {"type": "array", "items": found, "maxItems": 128}
    if item.get("nullable"):
        found["type"] = [found["type"], "null"]
        if "enum" in found:
            found["enum"].append(None)
    if "default" in item:
        found["default"] = item["default"]
    return found


def result(hint, around=()):
    """The public shape of a result, which is what the caller gets to see."""
    while typing.get_origin(hint) is typing.Annotated:
        from hug._describe import _read_type

        if any(type(mark) is not str for mark in hint.__metadata__):
            item, _ = _read_type("result", hint)
            return _input(item)
        hint = typing.get_args(hint)[0]
    if hint is typing.Any:
        return {}
    if hint in (None, type(None)):
        return {"type": "null"}
    if isinstance(hint, type) and hint in _MOMENTS:
        return {"type": "string", "description": _MOMENTS[hint]}
    if isinstance(hint, type) and hint in _RESULTS:
        return dict(_TYPES[_RESULTS[hint]])
    origin, parts = typing.get_origin(hint), typing.get_args(hint)
    if origin is typing.Literal:
        kind = "string" if type(parts[0]) is str else "integer"
        return {"type": kind, "enum": list(parts)}
    if origin in (typing.Union, types.UnionType):
        return {"anyOf": [result(part, around) for part in parts]}
    if origin is dict:
        return {
            "type": "object",
            "additionalProperties": result(parts[1], around),
            "propertyNames": {"not": {"pattern": "^_"}},
        }
    if origin is tuple and parts[1:] != (...,):
        return {
            "type": "array",
            "prefixItems": [result(part, around) for part in parts],
            "minItems": len(parts),
            "maxItems": len(parts),
        }
    if origin is set:
        return {
            "type": "array",
            "items": result(parts[0], around),
            "uniqueItems": True,
        }
    if origin in (list, tuple):
        return {"type": "array", "items": result(parts[0], around)}
    if hint in (list, tuple):
        return {"type": "array", "items": {}}
    if isinstance(hint, type) and issubclass(hint, Enum):
        values = [member.value for member in hint]
        text = {"type": "string"} if all(type(v) is str for v in values) else {}
        return {"enum": values, **text}
    if dataclasses.is_dataclass(hint):
        if hint in around:
            return {"type": "object"}  # The record holds itself.
        shapes = {
            name: result(part, (*around, hint)) for name, part in fields(hint).items()
        }
        return {
            "type": "object",
            "properties": shapes,
            "required": list(shapes),
            "additionalProperties": False,
        }
    return {"type": "object"}
