"""Optional Marshmallow adapters for live, explicitly declared wire schemas."""

import inspect
import json
import math
import sys
from collections import OrderedDict
from types import GetSetDescriptorType

from hug._errors import InputError

from ._signatures import _sensitive


class UnsupportedSchema(ValueError):
    """A planning error with a developer-facing migration instruction."""


def is_schema(hint):
    module = sys.modules.get("marshmallow.schema")
    base = vars(module).get("Schema") if module else None
    return base is not None and any(t is base for t in type(hint).__mro__)


def with_context(schema, context, *, output=False):
    """Bind a private schema to this invocation, including cached nested fields."""
    from copy import copy

    from marshmallow import fields

    if context is None:
        context = dict(getattr(schema, "context", None) or {})
    remaining = 512

    def private(obj):
        other = copy(obj)
        if other is obj:
            raise UnsupportedSchema(
                "Use copyable Marshmallow schemas and fields for context."
            )
        return other

    def bind(field, parent, root, depth, owners, active):
        nonlocal remaining
        if active:
            remaining -= 1
        if remaining < 0 or depth > 16:
            raise UnsupportedSchema(
                "Use up to 512 fields and 16 nested levels for context."
            )
        # Keep user validators, defaults and resources by identity. Only
        # schema ownership and bound field methods belong to the invocation.
        bound = private(field)
        bound.parent = parent
        bound.root = root
        if isinstance(field, getattr(fields, "Inferred", ())):
            # Cached fields retain their original parent and its context.
            bound._field_cache = {}
        if isinstance(field, fields.Nested):
            # Resolve with an empty parent context. Marshmallow otherwise
            # updates a shared instance returned by a factory in place.
            if active:
                bound._schema = clone(bound.schema, depth + 1, owners)
            else:

                def resolve():
                    from collections.abc import MutableMapping

                    if not isinstance(context, MutableMapping):
                        raise UnsupportedSchema(
                            "Use a dictionary context for hooks inspecting inactive nested schemas."
                        )
                    owner = private(root)
                    owner.context = {}
                    detached = private(field)
                    detached.parent = detached.root = owner
                    return clone(detached.schema, depth + 1, owners)

                bound._schema = None
                bound.nested = resolve
                # The detached field already applied its selection.
                bound.only = None
                bound.exclude = ()
            return bound
        if isinstance(field, fields.Method):
            bound._bind_to_schema(field.name, parent)
        # Marshmallow rebinds containers when an inactive parent resolves.
        # The detached nested field already owns the selection in that case.
        if not active and (
            isinstance(field, fields.List)
            and isinstance(field.inner, fields.Nested)
            or isinstance(field, fields.Mapping)
            and isinstance(field.value_field, fields.Nested)
        ):
            bound.only = None
            bound.exclude = ()
        chain = {**owners, id(field): (field, bound)}

        def child_field(item):
            return bind(item, bound, root, depth + 1, chain, active)

        if isinstance(field, fields.Tuple):
            bound.tuple_fields = [child_field(item) for item in field.tuple_fields]
        # Includes List.inner, Mapping key/value fields, Enum.field
        # and direct fields on user-defined wrappers.
        for name, child in vars(field).items():
            if name in ("parent", "root", "load_default", "dump_default"):
                continue
            if id(child) in chain:
                setattr(bound, name, chain[id(child)][1])
            elif child is field.parent and child is not None:
                setattr(bound, name, parent)
            elif child is field.root and child is not None:
                setattr(bound, name, root)
            elif isinstance(child, fields.Field):
                setattr(bound, name, child_field(child))
            elif active and is_schema(child):
                setattr(bound, name, clone(child, depth + 1, chain))
        return bound

    def clone(model, depth, owners):
        result = private(model)
        result.context = {}
        # Lazy descendants can outlive an intermediate source schema.
        # Hold it alongside its binding so Python cannot reuse its id.
        owners = {**owners, id(model): (model, result)}
        # Keep each Marshmallow map intact, even when application code
        # edits fields independently of load_fields and dump_fields.
        active = model.dump_fields if output else model.load_fields
        used = {id(f) for f in active.values()}
        copies = {}

        def bound_fields(source):
            mapping = {}
            for name, field in source.items():
                key = id(field)
                if key not in copies:
                    copies[key] = bind(
                        field, result, result, depth, owners, key in used
                    )
                mapping[name] = copies[key]
            return mapping

        result.fields = bound_fields(model.fields)
        result.load_fields = bound_fields(model.load_fields)
        result.dump_fields = bound_fields(model.dump_fields)
        # Excluded fields remain declared so Marshmallow skips their validators.
        result.declared_fields = {
            k: copies.get(id(f), f) for k, f in model.declared_fields.items()
        }
        result.context = context
        return result

    return clone(schema, 0, {})


def local_dump(schema, context):
    """Local Python can use schema hooks directly, outside public projection."""
    from marshmallow import ValidationError

    from .exceptions import InvalidTypeData

    bound = with_context(schema, context, output=True)

    def dump(value):
        try:
            return bound.dump(value)
        except (ValidationError, ValueError) as exc:
            raise InvalidTypeData(
                f"Invalid {type(schema).__name__} passed in",
                getattr(exc, "messages", [str(exc)]),
            ) from None

    return dump


def _read_field(value, key, path):
    """Only read stored values. Never cause a lazy ORM load or call a getter."""
    from hug._record import _read

    from ._projection import ProjectionError

    if type(value) in (dict, OrderedDict):
        if key in value:
            return value[key]
        raise ProjectionError(f"{path}: missing field")
    orm = sys.modules.get("sqlalchemy.orm.attributes")
    attribute = vars(orm).get("InstrumentedAttribute") if orm else None
    if attribute and type(inspect.getattr_static(value, key, None)) is attribute:
        storage = inspect.getattr_static(value, "__dict__", None)
        if type(storage) is GetSetDescriptorType and storage.__name__ == "__dict__":
            values = storage.__get__(value)
            if type(values) is dict and key in values:
                return values[key]
        raise ProjectionError(f"{path}: load the ORM field before returning it")
    return _read(value, key, path)


def plan(schema, *, output):
    from marshmallow import fields, missing, validate

    from hug._record import _scalar

    from ._projection import ProjectionError

    kinds = {
        fields.String: (str, "string"),
        fields.Integer: (int, "integer"),
        fields.Boolean: (bool, "boolean"),
        fields.Float: (float, "number"),
    }
    remaining = 512

    def visit(model, many, depth):
        nonlocal remaining
        if depth > 16:
            raise UnsupportedSchema(
                "Use a nonrecursive Marshmallow schema up to 16 levels."
            )
        if not output and model.partial:
            raise UnsupportedSchema(
                "Declare optional fields explicitly instead of partial=True."
            )
        properties = {}
        required = []
        members = {}
        for key, field in (model.dump_fields if output else model.load_fields).items():
            remaining -= 1
            if remaining < 0:
                raise UnsupportedSchema("Use at most 512 expanded Marshmallow fields.")
            if not key.isidentifier() or key.startswith("_") or _sensitive(key):
                raise UnsupportedSchema("Use public nonsensitive Marshmallow fields.")
            if field.attribute is not None or field.data_key is not None:
                raise UnsupportedSchema(
                    "Use direct Marshmallow field names without aliases."
                )
            if type(field) is fields.Nested:
                spec, read = visit(
                    field.schema, field.many or field.schema.many, depth + 1
                )
            elif type(field) in kinds:
                if type(field) in (fields.Integer, fields.Float) and field.as_string:
                    raise UnsupportedSchema(
                        f"{key}: use numeric fields without as_string."
                    )
                kind, label = kinds[type(field)]
                spec = {"type": label}
                if not output:
                    for validator in field.validators:
                        if type(validator) is validate.Range and kind in (int, float):
                            if any(
                                type(n) is float and not math.isfinite(n)
                                for n in (validator.min, validator.max)
                            ):
                                raise UnsupportedSchema(
                                    f"{key}: use finite range limits."
                                )
                            if type(validator.min) in (int, float):
                                spec[
                                    "minimum"
                                    if validator.min_inclusive
                                    else "exclusiveMinimum"
                                ] = validator.min
                            if type(validator.max) in (int, float):
                                spec[
                                    "maximum"
                                    if validator.max_inclusive
                                    else "exclusiveMaximum"
                                ] = validator.max
                        if type(validator) is validate.Length and kind is str:
                            if validator.min is not None:
                                spec["minLength"] = validator.min
                            if validator.max is not None:
                                spec["maxLength"] = validator.max
                            if validator.equal is not None:
                                spec["minLength"] = spec["maxLength"] = validator.equal

                def read(value, path, kind=kind):
                    if kind is float and type(value) is int and abs(value) <= 2**53:
                        value = float(value)
                    if type(value) is not kind:
                        raise ProjectionError(f"{path}: expected {kind.__name__}")
                    return _scalar(value, kind, path)
            else:
                raise UnsupportedSchema(
                    f"{key}: use a scalar or nested Marshmallow field."
                )
            if field.allow_none:
                spec = {"anyOf": [spec, {"type": "null"}]}
            if output and field.dump_default is not missing:
                raise UnsupportedSchema(
                    f"{key}: return an explicit value instead of a dump default."
                )
            properties[key] = spec
            if output or field.required:
                required.append(key)
            members[key] = read, field.allow_none
        if not properties:
            raise UnsupportedSchema("Use a Marshmallow schema with public fields.")
        shape = {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }

        def record(value, path):
            if not output and (
                type(value) is not dict or value.keys() - members.keys()
            ):
                raise ProjectionError(f"{path}: expected a closed JSON object")
            result = {}
            for key, (read, nullable) in members.items():
                if not output and key not in value and key not in required:
                    continue
                location = path + "." + key
                item = _read_field(value, key, location)
                result[key] = (
                    None if item is None and nullable else read(item, location)
                )
            return result

        if not many:
            return shape, record

        def rows(value, path):
            orm = sys.modules.get("sqlalchemy.orm.collections")
            if output and orm and type(value) is vars(orm).get("InstrumentedList"):
                value = list.__getitem__(value, slice(129))
            if type(value) not in (list, tuple) or len(value) > 128:
                raise ProjectionError(f"{path}: expected up to 128 records")
            return [record(item, f"{path}[{i}]") for i, item in enumerate(value)]

        return {"type": "array", "items": shape, "maxItems": 128}, rows

    return visit(schema, schema.many, 0)


def request(schema, name, *, codec_context=None):
    from marshmallow import RAISE, ValidationError

    from ._projection import ProjectionError

    shape, check = plan(schema, output=False)

    def validate(encoded):
        value = json.loads(encoded)
        try:
            loader = schema
            if codec_context is not None:
                loader = with_context(schema, codec_context.get())
            return loader.load(check(value, name), unknown=RAISE)
        except (ValidationError, ProjectionError):
            raise InputError(name, f"Check the value at {name}.") from None

    return json.dumps(shape, allow_nan=False), validate


def result(schema):
    _, read = plan(schema, output=True)

    def project(value, path, active):
        # Serialization runs on a detached public copy, never on a live ORM
        # entity. Recheck the result before allowing it onto any transport.
        return read(schema.dump(read(value, path)), path)

    return project
