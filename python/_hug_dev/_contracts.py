"""Conservative, import-free client contracts for public scalar, list and record operations."""

import ast
import inspect
import math
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, time
from decimal import Decimal
from enum import EnumType
from functools import lru_cache
from pathlib import Path
from types import NoneType, UnionType
from typing import (
    Literal,
    NotRequired,
    Optional,
    Required,
    TypedDict,
    Union,
    get_args,
    get_origin,
    is_typeddict,
)
from uuid import UUID

from ._enums import Choices
from ._models import is_model, public_fields
from ._registry import _HTTP, UNSET, bindings
from ._signatures import _hide_default
from .types import local_iso

_TYPES = {"int": int, "bool": bool, "str": str, "float": float}
_JSON = {
    int: "integer",
    bool: "boolean",
    str: "string",
    float: "number",
    Path: "string",
    UUID: "string",
    Decimal: "string",
    date: "string",
    time: "string",
    datetime: "string",
}
_LISTS = {list[t]: t for t in _TYPES.values()}
_ARRAYS = _LISTS | {tuple[t, ...]: t for t in _TYPES.values()}
_FORMATS = {UUID: "uuid", Decimal: "decimal"}
P = inspect.Parameter


_CALENDAR = (date, time, datetime)


@lru_cache(maxsize=3)
def _calendar_input(kind):
    """Use the native field schema so accepted precision matches the host."""
    import json

    from . import _native

    field = ("value", kind.__name__, [], None, False, False, True)
    plan = (None, "calendar", "", [field])
    operation = json.loads(_native.openapi_operation(plan, "post", "/", "{}", None))
    return operation["requestBody"]["content"]["application/json"]["schema"][
        "properties"
    ]["value"]


@lru_cache(maxsize=1)
def _datetime_input():
    from ._models import parse_datetime

    return parse_datetime("value").__hug_schema__


def _nullable(kind):
    """Return the sole non-null member, preserving the distinction from omission."""
    if get_origin(kind) in (UnionType, Union):
        args = get_args(kind)
        if len(args) == 2 and NoneType in args:
            return next(t for t in args if t is not NoneType)
    return None


def _model(kind):
    return is_model(kind) and hasattr(kind, "model_fields")


def _model_contract(kind):
    """Use declared public inputs only. Never dump a model or run a factory."""
    fields = public_fields(kind)
    if not 1 <= len(fields) <= 512 or fields.keys() != kind.model_fields.keys():
        raise TypeError("Use a closed public model without excluded fields.")
    for name, hint in fields.items():
        field = kind.model_fields[name]
        if (
            not _public(name)
            or field.validation_alias is not None
            or field.serialization_alias is not None
        ):
            raise TypeError("Use public model inputs without aliases.")
        if hint not in _TYPES.values() and not _choice(hint):
            raise TypeError(f"{name}: use scalar or string choice model inputs.")
        if isinstance(hint, EnumType) and kind.model_config.get("use_enum_values"):
            # Validated instances hold strings under this model setting.
            hint = Literal[tuple(Choices(hint, name).members)]
        fields[name] = hint if field.is_required() else NotRequired[hint]
    return TypedDict("Input", fields)


def _choice(kind):
    return get_origin(kind) is Literal or isinstance(kind, EnumType)


def _options(values):
    if (
        not 1 <= len(values) <= 128
        or any(type(value) is not str for value in values)
        or len(set(values)) != len(values)
    ):
        raise TypeError("Use 1 to 128 distinct string choices.")
    return frozenset(values)


def _rows(kind):
    return (
        get_origin(kind) is list
        and len(args := get_args(kind)) == 1
        and is_typeddict(args[0])
    )


def _record(kind):
    return is_typeddict(kind) or _rows(kind)


def _public(key):
    return (
        isinstance(key, str)
        and key.isidentifier()
        and not key.startswith("_")
        and not _hide_default(key)
    )


def _field_type(kind):
    return get_args(kind)[0] if get_origin(kind) in (Required, NotRequired) else kind


def _shape(kind, depth=0, budget=None):
    """Compare independently declared records by public structure, never class identity."""
    if budget is None:
        budget = [512]
    budget[0] -= 1
    if depth > 16 or budget[0] < 0:
        raise TypeError("Client record contract is too large.")
    if (inner := _nullable(kind)) is not None:
        return ("nullable", _shape(inner, depth + 1, budget))
    if _rows(kind):
        return ("rows", _shape(get_args(kind)[0], depth + 1, budget))
    if is_typeddict(kind):
        fields = kind.__annotations__
        if (
            not fields
            or kind.__required_keys__ | kind.__optional_keys__ != fields.keys()
            or kind.__required_keys__ & kind.__optional_keys__
            or not all(map(_public, fields))
        ):
            raise TypeError("Use public TypedDict fields.")
        return (
            kind.__required_keys__,
            {k: _shape(_field_type(v), depth + 1, budget) for k, v in fields.items()},
        )
    if _choice(kind):
        values = (
            Choices(kind, "contract").members
            if isinstance(kind, EnumType)
            else get_args(kind)
        )
        return ("choices", _options(values))
    if kind in _ARRAYS:
        return list[_ARRAYS[kind]]
    if kind in _JSON:
        # A Path has no distinct wire format. Only explicit clients restore it.
        return str if kind is Path else kind
    raise TypeError("Unsupported client record field.")


def _input_default(kind, value, name):
    """Validate the wire representation of an omitted field, never run a factory."""
    if (inner := _nullable(kind)) is not None:
        if value is None:
            return
        kind = inner
    if _rows(kind) or kind in _ARRAYS:
        if type(value) is not list or value:
            raise ValueError(f"{name}: expected an empty list default")
        return
    if is_typeddict(kind):
        raise ValueError(f"{name}: nested records require an explicit object")
    if kind is float and type(value) is int:
        _check(int, value, name)
        if float(value) != value:
            raise ValueError(f"{name}: expected an exactly representable default")
        return
    if kind in _CALENDAR or kind in _FORMATS:
        from .types import convert

        if type(value) is not str:
            raise ValueError(f"{name}: expected a textual default")
        try:
            converted = convert(kind, value)
        except (ValueError, ArithmeticError):
            raise ValueError(f"{name}: invalid default") from None
        if kind in _CALENDAR and local_iso(converted, name) != value:
            raise ValueError(f"{name}: expected a local ISO default")
        return
    _check(kind, value, name)


def described_type(spec, *, result=False, model_input=False):
    """Read closed Hug records without evaluating annotations or resolving references."""
    from ._snapshot import _SCALARS

    remaining = 512

    def read(node, depth):
        nonlocal remaining
        remaining -= 1
        if depth > 16 or remaining < 0 or type(node) is not dict:
            raise ValueError("Invalid or oversized record schema.")
        clean = {
            k: v
            for k, v in node.items()
            if k not in ("title", "examples", "description")
        }
        variants = clean.get("anyOf")
        tags = clean.get("type")
        if (
            result
            and set(clean) == {"anyOf"}
            and type(variants) is list
            and len(variants) == 2
            and variants[1] == {"type": "null"}
        ):
            member = read(variants[0], depth + 1)
            if _nullable(member) is not None:
                raise ValueError("Unexpected nested nullable result.")
            return member | None
        if not result and type(tags) is list:
            if len(tags) != 2 or tags[1] != "null" or type(tags[0]) is not str:
                raise ValueError("Expected a nullable input with one concrete type.")
            concrete = node | {"type": tags[0]}
            if "enum" in concrete:
                values = concrete["enum"]
                if type(values) is not list or values.count(None) != 1:
                    raise ValueError("Expected a nullable choice.")
                concrete["enum"] = [v for v in values if v is not None]
            return read(concrete, depth + 1) | None
        if (
            model_input
            and set(clean) == {"type", "const"}
            and tags == "string"
            and type(clean["const"]) is str
        ):
            return Literal[clean["const"]]
        if (
            set(clean) == {"type", "enum"}
            and tags == "string"
            and type(clean["enum"]) is list
        ):
            _options(clean["enum"])
            return Literal[tuple(clean["enum"])]
        # The published local-time schema distinguishes a wall clock
        # from plain text with a description rather than a format.
        if result and clean == {"type": "string"}:
            for temporal in (time, datetime):
                if node.get("description") == _SCALARS[temporal]["description"]:
                    return temporal
        if not result and clean == _datetime_input():
            return datetime
        if clean.get("type") == "object":
            props = clean.get("properties")
            required = clean.get("required")
            if (
                set(clean) == {"type", "properties", "additionalProperties", "required"}
                and clean["additionalProperties"] is False
                and type(props) is dict
                and props
                and type(required) is list
                and len(required) <= len(props) <= remaining
                and all(map(_public, props))
                and all(map(_public, required))
                and len(set(required)) == len(required)
                and set(required) <= props.keys()
            ):
                keys = set(required)
                fields = {}
                for name, child in props.items():
                    if name in keys:
                        fields[name] = read(child, depth + 1)
                        continue
                    # The server owns defaults. Validate advertised literals
                    # without inserting them into the submitted dictionary.
                    if not result and type(child) is dict and "default" in child:
                        child = child.copy()
                        default = child.pop("default")
                        field = read(child, depth + 1)
                        _input_default(field, default, name)
                    else:
                        field = read(child, depth + 1)
                    fields[name] = NotRequired[field]
                return TypedDict("Record", fields)
        elif clean.get("type") == "array":
            for kind in _LISTS:
                if _matches(kind, node, result=result):
                    return kind
            if not result and clean.pop("maxItems", None) not in (32, 128):
                raise ValueError("Expected bounded input rows.")
            if set(clean) == {"type", "items"}:
                item = read(clean["items"], depth + 1)
                if is_typeddict(item):
                    return list[item]
        else:
            if model_input and clean in ({"type": "integer"}, {"type": "number"}):
                # Pydantic omits int64 and double. Values still go through _check.
                return int if tags == "integer" else float
            for kind in _JSON:
                expected = (
                    _calendar_input(kind)
                    if kind in _CALENDAR and not result
                    else _SCALARS[kind]
                )
                if clean == {k: v for k, v in expected.items() if k != "description"}:
                    return kind
        raise ValueError(
            "Expected a supported scalar, bounded list or closed public record with an explicit required list."
        )

    return read(spec, 0)


def described_input(spec, *, model_input=False):
    if type(spec) is not dict:
        raise ValueError("Expected an input schema.")
    if "default" not in spec:
        return described_type(spec, model_input=model_input)
    node = spec.copy()
    default = node.pop("default")
    kind = described_type(node, model_input=model_input)
    _input_default(kind, default, "input")
    return kind


def _value(kind, value, name, *, result=False, budget=None):
    if budget is None:
        budget = [65536]
    budget[0] -= len(value) + 1 if type(value) is list else 1
    if budget[0] < 0:
        raise TypeError("Record value is too large.")
    if (inner := _nullable(kind)) is not None:
        if value is None:
            return None
        kind = inner
    if _rows(kind):
        limit = 128 if result else 32
        if type(value) is not list or len(value) > limit:
            raise TypeError(f"{name}: expected up to {limit} rows")
        return [
            _value(get_args(kind)[0], v, f"{name}[{i}]", result=result, budget=budget)
            for i, v in enumerate(value)
        ]
    if is_typeddict(kind):
        fields = kind.__annotations__
        if (
            type(value) is not dict
            or not kind.__required_keys__ <= value.keys() <= fields.keys()
        ):
            raise TypeError(f"{name}: expected the declared public fields")
        return {
            k: _value(
                _field_type(t), value[k], f"{name}.{k}", result=result, budget=budget
            )
            for k, t in fields.items()
            if k in value
        }
    if not result:
        return _wire(kind, value, name)
    if isinstance(kind, EnumType):
        return Choices(kind, name).decode(value)
    if kind is Path:
        if type(value) is not str:
            raise TypeError("Expected a textual path.")
        path = Path(value)
        if str(path) != value:
            raise TypeError("Expected a canonical path spelling.")
        value = path
    if kind in _FORMATS or kind in _CALENDAR:
        from .types import convert

        if type(value) is not str:
            raise TypeError("Expected a textual result.")
        value = convert(kind, value)
        if (
            type(value) is datetime
            and value.utcoffset() is None
            or type(value) is time
            and value.tzinfo is not None
        ):
            raise TypeError("Expected an aware timestamp or a local time.")
    if kind in _ARRAYS and get_origin(kind) is tuple:
        _check(list[_ARRAYS[kind]], value, name)
        return tuple(value)
    _check(kind, value, name)
    return value


def _wire(kind, value, name, *, query=False):
    if query and (inner := _nullable(kind)) is not None:
        return None if value is None else _wire(inner, value, name, query=True)
    if _model(kind):
        if type(value) is not kind or value.__pydantic_extra__:
            raise TypeError(f"{name}: expected the declared model without extras")
        record = _model_contract(kind)
        supplied = value.__pydantic_fields_set__
        if (
            not supplied <= record.__annotations__.keys()
            or not supplied <= vars(value).keys()
        ):
            raise TypeError(f"{name}: unexpected or missing model fields")
        fields = {k: vars(value)[k] for k in supplied}
        if kind.model_config.get("use_enum_values"):
            # Assignment may retain a member even when construction stored
            # a string. Only encode members of the field's own enum.
            for key, item in fields.items():
                hint = kind.model_fields[key].annotation
                if isinstance(hint, EnumType) and type(item) is hint:
                    fields[key] = Choices(hint, key).encode(item)
        return _value(record, fields, name)
    if _record(kind) or _nullable(kind) is not None:
        return _value(kind, value, name)
    if isinstance(kind, EnumType):
        return Choices(kind, name).encode(value)
    if kind in _ARRAYS and type(value) is get_origin(kind):
        if len(value) > 128:
            raise TypeError(f"{name}: expected up to 128 items")
        if query and not value:
            raise ValueError(f"{name}: a repeated query requires at least one value")
        value = list(value)
        kind = list[_ARRAYS[kind]]
    _check(kind, value, name)
    if kind in _CALENDAR:
        return local_iso(value, name)
    return str(value) if kind in _FORMATS or kind is Path else value


def _matches(kind, spec, *, result=False, query=False):
    if _model(kind):
        return (
            not query
            and not result
            and _shape(_model_contract(kind))
            == _shape(described_type(spec, model_input=True))
        )
    if kind is Path:
        return (
            described_type(spec, result=True) if result else described_input(spec)
        ) is str
    if _choice(kind) or _record(kind) or _nullable(kind) is not None:
        return (not query or _choice(kind)) and _shape(kind) == _shape(
            described_type(spec, result=True) if result else described_input(spec)
        )
    if kind in _ARRAYS:
        from ._snapshot import _SCALARS

        expected = {"type": "array", "items": _SCALARS[_ARRAYS[kind]]}
        if not result:
            expected["maxItems"] = 128
            if query:
                expected["minItems"] = 1
        return {
            k: v
            for k, v in spec.items()
            if k not in ("title", "description", "examples")
        } == expected
    if kind in _CALENDAR:
        from ._snapshot import _SCALARS

        if (
            kind is datetime
            and not result
            and {
                k: v
                for k, v in spec.items()
                if k not in ("description", "title", "examples", "default")
            }
            == _datetime_input()
        ):
            return True
        expected = _SCALARS[kind] if result else _calendar_input(kind)
        return all(spec.get(k) == v for k, v in expected.items()) and not set(
            spec
        ) - expected.keys() - {"title", "description", "examples", "default"}
    if spec.get("type") != _JSON[kind]:
        return False
    if kind in _FORMATS or kind is str:
        return spec.get("format") == _FORMATS.get(kind)
    return True


@dataclass(frozen=True)
class Operation:
    name: str
    sig: inspect.Signature
    doc: str
    method: str
    path: str
    version: int | None = None
    status: int = 200
    query_fields: tuple[str, ...] = ()
    http: bool = True

    def is_query(self, key):
        if not self.http:
            return False
        return key in self.query_fields or (
            self.method in ("get", "delete") and "{" + key + "}" not in self.path
        )

    def bind(self, args, kwargs):
        bound = self.sig.bind(*args, **kwargs)
        bound.apply_defaults()
        return {
            key: _wire(
                self.sig.parameters[key].annotation,
                value,
                key,
                query=self.is_query(key),
            )
            for key, value in bound.arguments.items()
            if not (
                self.is_query(key)
                and value is None
                and self.sig.parameters[key].default is None
            )
            and not (
                self.method == "patch"
                and value is UNSET
                and self.sig.parameters[key].default is UNSET
            )
        }

    def verify(self, schema, result):
        properties = schema.get("properties", {})
        if properties.keys() != self.sig.parameters.keys() or (
            self.status not in (204, 205)
            and not _matches(self.sig.return_annotation, result, result=True)
        ):
            raise ValueError(f"{self.name}: destination contract changed")
        required = set(schema.get("required", ()))
        for key, p in self.sig.parameters.items():
            spec = properties[key]
            # An omitted PATCH key is never a wire value, even for a
            # nullable field. A change to a JSON default is contract drift.
            unset = self.method == "patch" and p.default is UNSET
            query = self.is_query(key)
            optional_query = (
                query and p.default is None and _nullable(p.annotation) is not None
            )
            default = (
                P.empty
                if p.default is P.empty or unset or optional_query
                else _wire(p.annotation, p.default, key)
            )
            kind = _nullable(p.annotation) if optional_query else p.annotation
            try:
                matches = _matches(kind, spec, query=query)
            except (TypeError, ValueError, AttributeError, KeyError):
                raise ValueError(f"{self.name}: incompatible field {key}") from None
            if (
                not matches
                or (key in required) != (p.default is P.empty)
                or (unset or optional_query)
                and "default" in spec
                or default is not P.empty
                and (
                    "default" not in spec
                    or type(spec["default"]) is not type(default)
                    or spec["default"] != default
                )
                or kind not in _CALENDAR
                and kind not in _ARRAYS
                and not _model(kind)
                and not _choice(kind)
                and not _record(kind)
                and _nullable(kind) is None
                and set(spec)
                - {"type", "format", "default", "description", "title", "examples"}
            ):
                raise ValueError(f"{self.name}: incompatible field {key}")

    def verify_http(self, description):
        try:
            op = description["paths"][self.path][self.method]
            if self.version is not None:
                check_version(self.path, op, self.version)
            response = op["responses"][str(self.status)]
            if self.status in (204, 205):
                if "content" in response:
                    raise ValueError(f"{self.name}: expected a bodyless response")
                result = None
            else:
                result = response["content"]["application/json"]["schema"]
            schema = http_fields(self.method, self.path, op)
            # Hug adds its own path grammar to string captures. The native
            # router enforces it. Keep rejecting unrelated schema restrictions.
            for param in op.get("parameters", ()):
                if param["in"] == "path":
                    spec = param["schema"]
                    if (
                        spec.get("type") == "string"
                        and spec.get("minLength") == 1
                        and spec.get("not")
                        == {"pattern": r"^\.{1,2}$|[/\\%\u0000-\u001f\u007f-\u009f]"}
                    ):
                        schema["properties"][param["name"]] = {
                            k: v
                            for k, v in spec.items()
                            if k not in ("minLength", "not")
                        }
            if self.method in ("post", "put", "patch") and set(self.query_fields) != {
                p["name"] for p in op.get("parameters", ()) if p["in"] == "query"
            }:
                raise ValueError(
                    f"{self.name}: destination parameter locations changed"
                )
            self.verify(schema, result)
            return op.get("requestBody", {}).get("x-hug-parameter")
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError(
                f"{self.name}: expected a described {self.method.upper()} {self.path} with a JSON result"
            ) from exc


def check_version(path, op, version):
    # Older descriptions only expose the leading /vN/ convention.
    if "x-hug-version" in op:
        declared = op["x-hug-version"]
        if type(declared) is int and declared == version and f"/v{version}/" in path:
            return
    elif "x-hug-unversioned-only" not in op and path.startswith(f"/v{version}/"):
        return
    raise ValueError("Description does not match the selected version.")


def http_fields(method, path, op):
    params = op.get("parameters", [])
    if method not in ("get", "post", "put", "patch", "delete") or any(
        p["in"] not in ("query", "path") for p in params
    ):
        raise ValueError("Unsupported HTTP parameters.")
    for param in params:
        if type(param["schema"].get("type")) is list:
            raise ValueError("Use nullable fields only in a JSON body.")
        if param["schema"].get("type") == "array" and (
            param["in"] != "query"
            or param.get("explode") is not True
            or param.get("style") != "form"
        ):
            raise ValueError("Expected repeated query parameters.")
    locations = {p["name"] for p in params if p["in"] == "path"}
    if (
        len({p["name"] for p in params}) != len(params)
        or locations != set(re.findall(r"\{([^{}]+)\}", path))
        or any(p["name"] in locations and not p.get("required") for p in params)
    ):
        raise ValueError("Ambiguous or changed HTTP parameter locations.")
    if method in ("post", "put", "patch"):
        body = op.get("requestBody", {})
        schema = body["content"]["application/json"]["schema"] if body else {}
        if "x-hug-parameter" in body:
            key = body["x-hug-parameter"]
            if (
                not isinstance(key, str)
                or not key.isidentifier()
                or key.startswith("_")
            ):
                raise ValueError("Invalid whole-body parameter.")
            schema = {
                "properties": {key: schema},
                "required": [key] if body.get("required") else [],
            }
        properties = schema.get("properties", {})
        if any(p["name"] in properties for p in params) or (
            body and "properties" not in schema
        ):
            raise ValueError("Use distinct path parameters and a JSON object body.")
        return {
            "properties": {p["name"]: p["schema"] for p in params} | properties,
            "required": [
                *(p["name"] for p in params if p.get("required")),
                *schema.get("required", ()),
            ],
        }
    if "requestBody" in op:
        raise ValueError("Use a separate client for this request body.")
    return {
        "properties": {p["name"]: p["schema"] for p in params},
        "required": [p["name"] for p in params if p.get("required")],
    }


def _check(kind, value, name):
    if get_origin(kind) is Literal:
        if type(value) is not str or value not in get_args(kind):
            raise TypeError(f"{name}: expected a declared string choice")
        return
    if kind in _ARRAYS:
        if type(value) is not get_origin(kind) or len(value) > 128:
            raise TypeError(
                f"{name}: expected a {get_origin(kind).__name__} of up to 128 items"
            )
        for item in value:
            _check(_ARRAYS[kind], item, name)
        return
    if kind is Path:
        if type(value) is not type(Path()) or "\x00" in str(value):
            raise TypeError(f"{name}: expected a native Path without NUL characters")
        return
    if (
        type(value) is not kind
        or kind is Decimal
        and not value.is_finite()
        or kind is float
        and not math.isfinite(value)
        or kind is int
        and not -(2**63) <= value < 2**63
    ):
        raise TypeError(
            f"{name}: expected a finite {kind.__name__} in the supported wire range"
        )


def _annotation(node, types):
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        for null, member in ((node.right, node.left), (node.left, node.right)):
            if isinstance(null, ast.Constant) and null.value is None:
                return _plain_annotation(member, types) | None
    if (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and types.get(node.value.id) is Optional
    ):
        return _plain_annotation(node.slice, types) | None
    return _plain_annotation(node, types)


def _plain_annotation(node, types):
    if (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and types.get(node.value.id) is Literal
    ):
        nodes = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        if not all(isinstance(item, ast.Constant) for item in nodes):
            raise TypeError("Use literal strings for client choices.")
        values = tuple(item.value for item in nodes)
        _options(values)
        return Literal[values]
    if (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and node.value.id == "tuple"
        and isinstance(node.slice, ast.Tuple)
        and len(node.slice.elts) == 2
        and isinstance(item := node.slice.elts[0], ast.Name)
        and item.id in _TYPES
        and isinstance(end := node.slice.elts[1], ast.Constant)
        and end.value is Ellipsis
    ):
        return tuple[_TYPES[item.id], ...]
    if (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and node.value.id == "list"
        and isinstance(node.slice, ast.Name)
        and (node.slice.id in _TYPES or is_typeddict(types.get(node.slice.id)))
    ):
        return list[types[node.slice.id]]
    if (
        isinstance(node, ast.Name)
        and node.id in types
        and types[node.id] not in (TypedDict, Required, NotRequired, Optional, Literal)
    ):
        return types[node.id]
    raise TypeError("Use supported scalar annotations in the client stub.")


def _stub(path):
    if path.suffix != ".pyi" or path.stat().st_size > 65536:
        raise ValueError("Select a .pyi file up to 64 KiB.")
    types = _TYPES.copy()
    for node in ast.parse(path.read_bytes()).body:
        if isinstance(node, ast.ImportFrom) and not node.level:
            permitted = {
                ("typing", "Literal"): Literal,
                ("typing", "TypedDict"): TypedDict,
                ("typing", "Required"): Required,
                ("typing", "Optional"): Optional,
                ("typing", "NotRequired"): NotRequired,
                ("pathlib", "Path"): Path,
                ("uuid", "UUID"): UUID,
                ("decimal", "Decimal"): Decimal,
                **{("datetime", t.__name__): t for t in _CALENDAR},
            }
            for imported in node.names:
                kind = permitted.get((node.module, imported.name))
                if kind is None or imported.asname is not None:
                    raise ValueError(
                        "Use unaliased Literal, TypedDict, Required, NotRequired, Optional, Path, UUID, Decimal, date, time or datetime imports in client stubs."
                    )
                types[imported.name] = kind
            continue
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            continue
        if isinstance(node, ast.ClassDef):
            if (
                node.name in types
                or node.name in ("list", "tuple")
                or node.decorator_list
                or len(node.keywords) > 1
                or any(
                    kw.arg != "total"
                    or not isinstance(kw.value, ast.Constant)
                    or type(kw.value.value) is not bool
                    for kw in node.keywords
                )
                or getattr(node, "type_params", ())
                or len(node.bases) != 1
                or not isinstance(node.bases[0], ast.Name)
                or types.get(node.bases[0].id) is not TypedDict
            ):
                raise ValueError("Use plain TypedDict declarations in client stubs.")
            fields = {}
            for field in node.body[int(ast.get_docstring(node) is not None) :]:
                if (
                    not isinstance(field, ast.AnnAssign)
                    or not field.simple
                    or field.value is not None
                    or field.target.id in fields
                ):
                    raise ValueError(
                        "Use unique annotated TypedDict fields without defaults."
                    )
                hint = field.annotation
                if (
                    isinstance(hint, ast.Subscript)
                    and isinstance(hint.value, ast.Name)
                    and types.get(hint.value.id) in (Required, NotRequired)
                ):
                    fields[field.target.id] = types[hint.value.id][
                        _annotation(hint.slice, types)
                    ]
                else:
                    fields[field.target.id] = _annotation(hint, types)
            total = node.keywords[0].value.value if node.keywords else True
            record = TypedDict(node.name, fields, total=total)
            _shape(record)
            types[node.name] = record
            continue
        if (
            not isinstance(node, ast.FunctionDef)
            or node.decorator_list
            or node.args.vararg
            or node.args.kwarg
            or getattr(node, "type_params", ())
        ):
            raise ValueError("Use plain function declarations in a client stub.")
        doc = ast.get_docstring(node)
        body = node.body[int(doc is not None) :]
        if body and (
            len(body) != 1
            or not isinstance(body[0], ast.Expr)
            or not isinstance(body[0].value, ast.Constant)
            or body[0].value.value is not Ellipsis
        ):
            raise ValueError("Use an ellipsis for each stub body.")
        a = node.args
        pos = a.posonlyargs + a.args
        defaults = [None] * (len(pos) - len(a.defaults)) + a.defaults + a.kw_defaults
        params = []
        for i, (arg, default) in enumerate(
            zip(pos + a.kwonlyargs, defaults, strict=True)
        ):
            kind = (
                P.POSITIONAL_ONLY
                if i < len(a.posonlyargs)
                else P.POSITIONAL_OR_KEYWORD
                if i < len(pos)
                else P.KEYWORD_ONLY
            )
            params.append(
                P(
                    arg.arg,
                    kind,
                    annotation=_annotation(arg.annotation, types),
                    default=P.empty if default is None else ast.literal_eval(default),
                )
            )
        yield Operation(
            node.name,
            inspect.Signature(
                params, return_annotation=_annotation(node.returns, types)
            ),
            doc or "",
            "post",
            "/" + node.name,
        )


def _module(module, version, requested=None):
    from ._signatures import signature

    entries = bindings(module)
    if not entries and version is None:
        for name in vars(module).get("__all__", ()):
            fn = vars(module).get(name)
            if (
                not inspect.isfunction(fn)
                or fn.__module__ != module.__name__
                or fn.__name__ != name
            ):
                raise ValueError("Use explicit public functions in a module contract.")
            yield Operation(
                name, signature(fn), inspect.getdoc(fn) or "", "post", "/" + name
            )
        return
    for entry in entries:
        if entry.kind not in _HTTP or entry.version != version:
            continue
        fn = entry.function
        if requested is not None and fn.__name__ != requested:
            continue
        if (
            any(
                source not in ("query", "body", "embedded") or alias and alias != name
                for name, (source, alias) in entry.inputs.items()
            )
            or entry.defaults
            or entry.output
            or entry.kind not in ("get", "post", "patch", "put", "delete")
            or not 200 <= entry.status < 300
        ):
            raise ValueError("Use a separate contract for custom HTTP bindings.")
        sig = signature(fn, entry)
        params = [
            p
            for p in sig.parameters.values()
            if p.name not in entry.provide
            and not getattr(p.annotation, "directive", False)
        ]
        yield Operation(
            fn.__name__,
            sig.replace(parameters=params),
            inspect.getdoc(fn) or "",
            entry.kind,
            entry.name,
            entry.version,
            entry.status,
            tuple(
                name for name, (source, _) in entry.inputs.items() if source == "query"
            ),
        )


def from_execution(client, contract):
    from ._execution import digest, encode

    params = []
    for key, kind, choices, default, keyword, nullable, required in contract["fields"]:
        if kind not in _TYPES or choices or nullable:
            raise ValueError(f"Unsupported execution field {key}")
        params.append(
            P(
                key,
                P.KEYWORD_ONLY if keyword else P.POSITIONAL_OR_KEYWORD,
                annotation=_TYPES[kind],
                default=P.empty if required else default,
            )
        )
    results = [
        kind
        for name, kind in _TYPES.items()
        if digest(encode(name)) == contract["result"]
    ]
    if not results:
        raise ValueError("Use a scalar execution return type.")
    op = Operation(
        contract["name"],
        inspect.Signature(params, return_annotation=results[0]),
        contract["doc"],
        "post",
        "/" + contract["name"],
    )
    return _method(client, op)


def install(client, interface, version=None, *, http=False, requested=None):
    if interface is None:
        return
    operations = (
        _stub(Path(interface))
        if isinstance(interface, (str, Path))
        else _module(interface, version, requested)
    )
    selected = {}
    for op in operations:
        if not http and (op.status != 200 or op.query_fields):
            raise ValueError(
                "HTTP status and location declarations require a Local or HTTP destination."
            )
        if op.method in ("patch", "put", "delete") and not http:
            raise ValueError(
                f"{op.method.upper()} contracts require a Local or HTTP destination."
            )
        # Named transports use JSON arguments even for a shared GET handler.
        if not http:
            op = replace(op, http=False)
        if (
            not op.name.isidentifier()
            or op.name.startswith("_")
            or op.name in selected
            or inspect.getattr_static(client, op.name, None) is not None
        ):
            raise ValueError(f"Ambiguous or reserved client operation {op.name!r}.")
        for hint in (
            op.sig.return_annotation,
            *(p.annotation for p in op.sig.parameters.values()),
        ):
            if _choice(hint) or _record(hint) or _nullable(hint) is not None:
                _shape(hint)
        result = _nullable(op.sig.return_annotation) or op.sig.return_annotation
        if op.status in (204, 205):
            if result not in (None, NoneType):
                raise TypeError(
                    f"{op.name}: declare a None result for a bodyless response"
                )
        elif (
            not _choice(result)
            and not _record(result)
            and result not in _JSON
            and result not in _ARRAYS
        ):
            raise TypeError(f"{op.name}: unsupported return contract")
        for k, p in op.sig.parameters.items():
            inner = _nullable(p.annotation)
            kind = inner or p.annotation
            if _model(kind):
                _shape(_model_contract(kind))
            if (
                k.startswith("_")
                or _hide_default(k)
                or k in ("url", "method", "headers", "url_params", "self")
                or (
                    inner is not None
                    and (
                        "{" + k + "}" in op.path
                        or (op.is_query(k) and p.default is not None)
                        or op.method not in ("get", "delete", "post", "put", "patch")
                    )
                )
                or (
                    kind not in _JSON
                    and not _choice(kind)
                    and kind not in _ARRAYS
                    and not (
                        op.method in ("post", "put", "patch")
                        and not op.is_query(k)
                        and (_record(kind) or _model(kind))
                    )
                )
                or p.kind in (P.VAR_POSITIONAL, P.VAR_KEYWORD)
            ):
                raise TypeError(f"{op.name}: unsupported parameter {k}")
            if op.method == "patch" and p.default is UNSET:
                if "{" + k + "}" in op.path:
                    raise TypeError(f"{op.name}: a path input cannot use hug.UNSET")
                continue
            if p.default is not P.empty and not (
                inner is not None and p.default is None
            ):
                if kind not in _JSON and not _choice(kind):
                    raise TypeError(f"{op.name}: unsupported default for {k}")
                _wire(kind, p.default, k)
        if version is not None and op.version != version:
            raise ValueError("Choose an explicitly versioned module contract.")
        selected[op.name] = op
    if not selected:
        raise ValueError("No matching public operations in the selected contract.")
    for name, op in selected.items():
        setattr(client, name, _method(client, op))


def _method(client, op):
    def invoke(*args, **kwargs):
        values = op.bind(args, kwargs)
        response = client._invoke(op, values)
        if response.status_code != op.status:
            from .use import ServiceError

            raise ServiceError(response)
        if op.status in (204, 205):
            if response.data not in (None, b"", ""):
                raise TypeError(
                    "Unexpected response body. Check effects before trying again."
                )
            return None
        try:
            result = _value(
                op.sig.return_annotation, response.data, "result", result=True
            )
        except (TypeError, ValueError, ArithmeticError) as exc:
            raise TypeError(
                "Unexpected result. Check effects before trying again."
            ) from exc
        return result

    invoke.__name__ = op.name
    invoke.__doc__ = op.doc
    invoke.__signature__ = op.sig
    invoke.__annotations__ = {k: p.annotation for k, p in op.sig.parameters.items()} | {
        "return": op.sig.return_annotation
    }
    return invoke
