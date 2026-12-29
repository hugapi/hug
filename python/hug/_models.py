"""Public model fields and trusted JSON input plans."""

import json
import sys
from typing import get_args, get_origin

from . import _schema
from ._errors import InputError
from ._signatures import _sensitive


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
        name: field.rebuild_annotation()
        for name, field in cls.model_fields.items()
        if not name.startswith("_")
        and not field.exclude
        and getattr(field, "exclude_if", None) is None
    }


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

    def visit(node, depth=0):
        nonlocal remaining
        remaining -= 1
        if depth > 32 or remaining < 0:
            raise ValueError(f"{name}: use a smaller, nonrecursive model")
        if "$ref" in node:
            ref = node["$ref"]
            key = ref.removeprefix("#/$defs/")
            if key == ref or key not in definitions:
                raise ValueError(f"{name}: expected a local model definition")
            return visit(definitions[key], depth + 1)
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

    return visit(raw)


def _correction(name, schema, error):
    # ValidationError can contain raw inputs, arbitrary keys, exception
    # text and private validator context. Only repeat known schema paths.
    issues = error.errors(include_input=False, include_context=False, include_url=False)
    if not issues:
        return InputError(name, f"Check the value at {name}.")
    first = issues[0]
    path = name
    for part in first["loc"]:
        if type(part) is int and "items" in schema:
            path += f"[{part}]"
            schema = schema["items"]
        elif part in schema.get("properties", {}):
            path += f".{part}"
            schema = schema["properties"][part]
        else:
            break
    problem = {
        "missing": "Supply the required field",
        "extra_forbidden": "Remove unexpected fields",
    }.get(first["type"], "Check the value")
    if not path.isprintable() or len(path) > 450:
        path = name
    return InputError(name, f"{problem} at {path}.")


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
    from pydantic import VERSION, TypeAdapter, ValidationError

    if not VERSION.startswith("2.") or int(VERSION.split(".")[1]) < 12:
        raise ValueError(f"{name}: install pydantic>=2.12,<3 for model inputs")
    adapter = TypeAdapter(annotation)
    schema = _request_schema(adapter.json_schema(mode="validation"), name)
    item = schema if kind == "model" else schema.get("items", {})
    if item.get("type") != "object" or "properties" not in item:
        raise ValueError(f"{name}: use a model with named fields")

    def validate(encoded):
        try:
            return adapter.validate_json(encoded, extra="forbid")
        except ValidationError as error:
            raise _correction(name, schema, error) from None

    return json.dumps(schema, allow_nan=False), validate
