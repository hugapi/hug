"""Public model fields and trusted JSON input plans."""

import json
import math
import sys
from typing import get_args, get_origin

from hug._errors import _ModelCorrections, _safe_message

from . import _schema
from ._signatures import _hide_default, _sensitive


def is_model(cls):
    if _schema.is_schema(cls):
        return True
    # A real subclass already loaded its base. Don't import Pydantic to
    # discover whether a scalar, dataclass or arbitrary Python class is one.
    module = sys.modules.get("pydantic.main")
    base = vars(module).get("BaseModel") if module else None
    return (
        isinstance(cls, type)
        and base is not None
        and hasattr(base, "model_validate_json")
        and any(parent is base for parent in cls.__mro__)
    )


def public_fields(cls):
    if _schema.is_schema(cls):
        return {
            name: _schema.field_type(hint)
            for name, hint in cls._schema_fields.items()
            if not _sensitive(name)
        }
    # Conditional exclusions cannot be evaluated during planning. Omit
    # such fields unconditionally, without calling user serializers.
    return {
        name: _field_hint(cls, field)
        for name, field in cls.model_fields.items()
        if not name.startswith("_")
        and not field.exclude
        and getattr(field, "exclude_if", None) is None
    }


def _field_hint(cls, field):
    hint = field.rebuild_annotation()
    limits = (
        cls.model_config.get("str_min_length"),
        cls.model_config.get("str_max_length"),
    )
    if limits == (None, None):
        return hint
    from types import UnionType
    from typing import Annotated, Union

    from annotated_types import MaxLen, MinLen

    def configured(value):
        base, *metadata = (
            get_args(value) if get_origin(value) is Annotated else (value,)
        )
        origin = get_origin(base)
        args = get_args(base)
        if base is str:
            for limit, rule in zip(limits, (MinLen, MaxLen), strict=True):
                if limit is not None and not any(isinstance(m, rule) for m in metadata):
                    metadata.append(rule(limit))
        elif origin in (Union, UnionType):
            from functools import reduce
            from operator import or_

            base = reduce(or_, map(configured, args))
        elif origin in (list, set, tuple, dict) and args:
            base = origin[tuple(configured(item) for item in args)]
        return Annotated[base, *metadata] if metadata else base

    return configured(hint)


def flat_form(schema):
    """Only scalar fields and repeated scalars have a form encoding."""

    def scalar(node):
        return node.get("type") in (
            "string",
            "integer",
            "number",
            "boolean",
            "null",
        ) or (bool(node.get("anyOf")) and all(scalar(case) for case in node["anyOf"]))

    fields = json.loads(schema).get("properties", {})
    return bool(fields) and all(
        all(
            scalar(case)
            or (case.get("type") == "array" and scalar(case.get("items", {})))
            for case in node.get("anyOf", [node])
        )
        for node in fields.values()
    )


def array_limits(metadata):
    from hug._rules import Length

    from ._record_rules import _external_bounds

    result = {}
    for rule in _external_bounds(metadata, "collection"):
        if isinstance(rule, Length):
            if rule.min is not None:
                result["minItems"] = rule.min
            if rule.max is not None:
                result["maxItems"] = rule.max
    return result


def root_model(cls):
    return (
        isinstance(cls, type)
        and is_model(cls)
        and getattr(cls, "__pydantic_root_model__", False)
    )


def wire_name(cls, name):
    """Project stored attributes by their declared external names only."""
    if is_model(cls) and not _schema.is_schema(cls):
        alias = cls.model_fields[name].serialization_alias
        if alias is not None:
            if (
                not alias
                or not alias.isprintable()
                or alias.startswith("_")
                or _sensitive(alias)
                or "." in alias
            ):
                raise ValueError(f"{name}: choose a public model serialization alias")
            return alias
    return name


def model_kind(annotation):
    from ._marshmallow import is_schema

    if is_schema(annotation):
        return "models" if annotation.many else "model"
    if is_model(annotation):
        return "model"
    if (
        get_origin(annotation) is list
        and len(args := get_args(annotation)) == 1
        and is_model(args[0])
    ):
        return "models"
    return None


def _request_schema(raw, name):
    """Inline local definitions within a bounded, public validation schema."""
    definitions = raw.get("$defs", {})
    remaining = 4096
    active = set()
    recursive = {}

    def visit(node, depth=0):
        nonlocal remaining
        remaining -= 1
        if depth > 32 or remaining < 0:
            raise ValueError(f"{name}: use a smaller model")
        if "$ref" in node:
            ref = node["$ref"]
            key = ref.removeprefix("#/$defs/")
            if key == ref or key not in definitions:
                raise ValueError(f"{name}: expected a local model definition")
            if key in active:
                recursive[key] = None
                return {"$ref": f"#/components/schemas/{key}Input"}
            active.add(key)
            value = visit(definitions[key], depth + 1)
            active.remove(key)
            if key in recursive:
                recursive[key] = value
            return value
        # Never copy defaults, examples, arbitrary extensions or docstrings
        # from the model into a public document.
        schema = {
            key: value
            for key, value in node.items()
            if key
            in {
                "type",
                "format",
                "minimum",
                "maximum",
                "exclusiveMinimum",
                "exclusiveMaximum",
                "multipleOf",
                "minLength",
                "maxLength",
                "pattern",
                "minItems",
                "maxItems",
                "uniqueItems",
                "enum",
                "const",
            }
        }
        # Pydantic emits one entry per name, including aliases of the
        # same member. JSON Schema enumerates unique wire values.
        values = schema.get("enum")
        if type(values) is list and all(type(v) in (str, int) for v in values):
            schema["enum"] = list(dict.fromkeys(values))
        if "properties" in node:
            fields = node["properties"]
            if any(k.startswith("_") or _sensitive(k) or "." in k for k in fields):
                raise ValueError(f"{name}: use public nonsensitive model input names")
            schema["properties"] = {k: visit(v, depth + 1) for k, v in fields.items()}
            schema["required"] = list(node.get("required", ()))
            schema["additionalProperties"] = False
        for key in ("items", "additionalProperties"):
            if isinstance(node.get(key), dict):
                schema[key] = visit(node[key], depth + 1)
        for key in ("anyOf", "oneOf", "allOf", "prefixItems"):
            if key in node:
                schema[key] = [visit(item, depth + 1) for item in node[key]]
        return schema

    result = visit(raw)
    if recursive:
        result = {
            **result,
            "x-hug-definitions": {key + "Input": v for key, v in recursive.items()},
        }
    return result


def _public_path(name, schema, loc, query=None):
    # Unknown properties and union labels can be arbitrary caller input.
    # Stop at the last unambiguous public node, including nullable children.
    root = name if query is None else next(iter(query.values()))
    path = name
    for part in loc:
        if query is not None and type(part) is str:
            # A model may set loc_by_alias=False.
            part = query.get(part, part)
        if "anyOf" in schema:
            options = [item for item in schema["anyOf"] if item.get("type") != "null"]
            if len(options) != 1:
                break
            schema = options[0]
        if type(part) is int and 0 <= part < 2**31 and "items" in schema:
            path += f"[{part}]"
            schema = schema["items"]
        elif type(part) is str and part in schema.get("properties", {}):
            if query is not None:
                root = path = part
                query = None
            else:
                path += f".{part}"
            schema = schema["properties"][part]
        else:
            break
    return root, path if path.isprintable() and len(path) <= 450 else root


def _correction(name, schema, error, query=None):
    issues = []
    for issue in error.errors(
        include_input=False, include_context=False, include_url=False
    )[:64]:
        root, path = _public_path(name, schema, issue["loc"], query)
        kind = issue["type"]
        if kind == "missing":
            code, problem = "model_missing", "Supply the required field"
        elif kind == "extra_forbidden":
            code, problem = "model_extra", "Remove unexpected fields"
        elif kind.endswith(("_type", "_parsing")):
            code, problem = "model_type", "Check the type"
        elif kind in {
            "greater_than",
            "greater_than_equal",
            "less_than",
            "less_than_equal",
            "string_too_short",
            "string_too_long",
            "too_short",
            "too_long",
            "multiple_of",
            "string_pattern_mismatch",
            "literal_error",
            "enum",
        }:
            code, problem = "model_constraint", "Check the value"
        else:
            code, problem = "model_invalid", "Check the value"
        issues.append((root, path, code, f"{problem} at {path}."))
    if not issues:
        root, path = _public_path(name, schema, (), query)
        issues.append((root, path, "model_invalid", f"Check the value at {path}."))
    return _ModelCorrections(issues)


def request_model(annotation, name, kind, *, codec_context=None):
    cls = (
        get_args(annotation)[0]
        if kind == "models" and get_origin(annotation) is list
        else annotation
    )
    if _schema.is_schema(cls):
        return _schema.request(cls, name, kind == "models", codec_context)
    from ._marshmallow import is_schema, request

    if is_schema(annotation):
        return request(
            annotation,
            name,
            codec_context=codec_context(name, schema=True) if codec_context else None,
        )
    try:
        from pydantic import VERSION, TypeAdapter, ValidationError
    except ImportError:
        raise ValueError(
            f"{name}: install pydantic>=2.12,<3 for structured JSON inputs"
        ) from None

    if not VERSION.startswith("2.") or int(VERSION.split(".")[1]) < 12:
        raise ValueError(f"{name}: install pydantic>=2.12,<3 for model inputs")
    adapter = TypeAdapter(annotation)
    schema = _request_schema(adapter.json_schema(mode="validation"), name)
    if kind == "json_value" and schema.get("type") == "array":
        schema["maxItems"] = min(128, schema.get("maxItems", 128))
        if schema.get("minItems", 0) > schema["maxItems"]:
            raise ValueError(f"{name}: incompatible list limits")
    item = schema if kind == "model" else schema.get("items", {})
    if kind != "json_value" and (
        item.get("type") != "object" or "properties" not in item
    ):
        raise ValueError(f"{name}: use a model with named fields")

    def validate(encoded, *, query=None):
        try:
            value = adapter.validate_json(encoded, extra="forbid")
            if (
                kind == "json_value"
                and schema.get("type") == "array"
                and len(json.loads(encoded)) > schema["maxItems"]
            ):
                from hug._errors import InputError

                raise InputError(name, "Too many items.")
            return value
        except ValidationError as error:
            raise _correction(name, schema, error, query) from None

    # A second model may run application code. Preserve short-circuiting
    # if validation, defaults or construction can invoke a Python callback.
    def independent(node):
        if isinstance(node, list):
            return all(independent(item) for item in node)
        if not isinstance(node, dict):
            return True
        if (
            node.get("custom_init")
            or node.get("post_init")
            or "default_factory" in node
            or "function" in node
        ):
            return False
        return all(
            independent(child)
            for key, child in node.items()
            if key not in ("metadata", "serialization", "default")
        )

    if independent(adapter.core_schema):
        validate.__hug_model__ = True
    return json.dumps(schema, allow_nan=False), validate


def _query_metadata(node, field, wire, info):
    """Expose only public query hints. Model factories stay request-local."""
    if (
        _hide_default(field)
        or _hide_default(wire.replace("-", "_"))
        or info.exclude
        or getattr(info, "exclude_if", None) is not None
    ):
        return
    if _safe_message(info.description):
        node["description"] = info.description
    if info.default_factory is not None or info.is_required():
        return
    value = info.default
    # Free-form text and object defaults can carry private data. Only expose
    # text choices that are already present in the public validation schema.
    if (
        type(value) is bool
        and node["type"] == "boolean"
        or type(value) is int
        and node["type"] in ("integer", "number")
        and -(2**63) <= value < 2**63
        or type(value) is float
        and node["type"] == "number"
        and math.isfinite(value)
        or type(value) is str
        and (value in node.get("enum", ()) or value == node.get("const"))
    ):
        node["default"] = value


def query_model(
    cls, name, schema, validate, locations, formats, reserved, source="query"
):
    """Use the native text parser, then run one model validation per request."""
    if not is_model(cls) or _schema.is_schema(cls) or not cls.model_fields:
        raise ValueError(f"{name}: use a flat Pydantic filter or a JSON body")
    properties = json.loads(schema)["properties"]
    fields, mapping = [], {}
    kinds = {"integer": "int", "number": "float", "boolean": "bool", "string": "str"}
    repeated = {
        "int": "integers",
        "float": "floats",
        "bool": "booleans",
        "str": "strings",
    }
    for field, info in cls.model_fields.items():
        wire = info.validation_alias if info.validation_alias is not None else field
        if (
            type(wire) is not str
            or not wire
            or wire not in properties
            or wire in locations
            or (wire != name and wire in reserved)
            or wire in mapping
            or _sensitive(wire.replace("-", "_"))
            or not wire.isprintable()
            or any(c.isspace() for c in wire)
            or (field != name and field in reserved)
            or field in locations
            or field.startswith("_")
            or _sensitive(field)
        ):
            raise ValueError(f"{name}.{field}: choose a distinct public query field")
        node = properties[wire]
        if "anyOf" in node:
            options = [v for v in node["anyOf"] if v.get("type") != "null"]
            node = options[0] if len(options) == 1 else {}
        kind = kinds.get(node.get("type"))
        if node.get("type") == "array":
            kind = repeated.get(kinds.get(node["items"].get("type")))
        if not kind:
            raise ValueError(
                f"{name}.{field}: use a scalar, a scalar list or a JSON body"
            )
        # Native parsing and duplicate checks run before model construction.
        # Use the public name throughout so their diagnostics use it too.
        mapping[field] = wire
        if kind in repeated.values():
            node["maxItems"] = min(128, node.get("maxItems", 128))
            node["minItems"] = max(1, node.get("minItems", 1))
            if node["minItems"] > node["maxItems"]:
                raise ValueError(f"{name}.{field}: incompatible HTTP list limits")
        locations[wire] = (
            source,
            wire.replace("_", "-") if source == "header" else wire,
        )
        _query_metadata(node, field, wire, info)
        formats[wire] = node
        fields.append((wire, kind, [], None, True, False, info.is_required()))

    def construct(kwargs):
        data = {wire: kwargs.pop(wire) for wire in mapping.values() if wire in kwargs}
        kwargs[name] = validate(json.dumps(data, allow_nan=False), query=mapping)

    return fields, construct


def text_pattern(name, pattern):
    """Compile the same linear-time pattern engine as a Pydantic model field."""
    from pydantic_core import SchemaValidator, ValidationError, core_schema

    from hug._errors import InputError

    validator = SchemaValidator(core_schema.str_schema(pattern=pattern, strict=True))

    def parse(text):
        try:
            return validator.validate_python(text)
        except ValidationError:
            raise InputError(
                name, "Text does not match the required pattern."
            ) from None

    parse.__hug_schema__ = {"pattern": pattern}
    return parse


def parse_datetime(name):
    import re
    from datetime import datetime

    from hug._errors import InputError

    pattern = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T([01][0-9]|2[0-3]):[0-9]{2}(:[0-9]{2}([.][0-9]{1,6})?)?(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])?$"

    def parse(text):
        if re.fullmatch(pattern, text):
            try:
                return datetime.fromisoformat(text)
            except ValueError:
                pass
        raise InputError(
            name, "Expected an ISO date and time with optional UTC offset."
        )

    parse.__hug_schema__ = {"type": "string", "pattern": pattern}
    return parse
