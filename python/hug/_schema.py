"""Legacy mutable Python records, using Hug's converters and model boundary."""

import json
from decimal import Decimal
from types import MappingProxyType

from ._errors import InputError
from ._signatures import _sensitive


class _SchemaMeta(type):
    def __new__(meta, name, bases, namespace):
        if not bases:
            return super().__new__(meta, name, bases, namespace)
        from .types import Codec, uses_context

        if len(bases) != 1 or type(bases[0]) is not meta:
            raise TypeError("Inherit one Schema class.")
        fields = dict(bases[0]._schema_fields)
        slots = []
        for key, hint in tuple(namespace.items()):
            if (
                key in fields
                or key.removeprefix("_") in fields
                or key
                in (
                    "__slots__",
                    "_schema_fields",
                    "__new__",
                    "__init__",
                    "__getattr__",
                    "__setattr__",
                    "__delattr__",
                    "__getattribute__",
                )
            ):
                raise TypeError("Do not override Schema fields or storage methods.")
            if isinstance(hint, type) and issubclass(hint, Codec):
                raise TypeError(f"{key}: instantiate the converter.")
            if not (
                isinstance(hint, Codec)
                or type(hint) is meta
                or getattr(hint, "__hug_codec__", False) is True
            ):
                continue
            if (
                key.startswith("_")
                or "_" + key in namespace
                or key in ("force", "directive", "context")
            ):
                raise TypeError(
                    f"{key}: choose a public, unreserved Schema field name."
                )
            fields[key] = namespace.pop(key)
            # Public slots hold validated values. Explicit force=True stores
            # unvalidated data only in private slots, outside result projection.
            slots.extend((key, "_" + key))
        if len(fields) > 512:
            raise ValueError("Use up to 512 Schema fields.")
        namespace["__slots__"] = tuple(slots)
        namespace["_schema_fields"] = MappingProxyType(fields)
        namespace["__hug_context__"] = any(
            uses_context(hint) for hint in fields.values()
        )
        return super().__new__(meta, name, bases, namespace)


class Schema(metaclass=_SchemaMeta):
    """Declare converter fields on a slotted record. Force is for trusted Python only."""

    __slots__ = ()
    _schema_fields = MappingProxyType({})

    def __new__(cls, json, *, force=False, context=None):
        if type(force) is not bool:
            raise TypeError("force must be a boolean.")
        if context is not None and (type(json) is cls or force):
            raise ValueError("Pass a dictionary for validation with context.")
        if type(json) is cls:
            if force:
                raise ValueError(
                    "Use force=True only when constructing from a dictionary."
                )
            return json
        if (
            type(json) is not dict
            or len(json) > len(cls._schema_fields)
            or any(
                type(key) is not str or key not in cls._schema_fields for key in json
            )
        ):
            raise ValueError("Supply a dictionary of declared Schema fields.")
        instance = super().__new__(cls)
        for key, value in json.items():
            if force:
                object.__setattr__(instance, "_" + key, value)
            else:
                object.__setattr__(
                    instance, key, _validated(cls._schema_fields[key], value, context)
                )
        return instance

    def __getattr__(self, key):
        field = key.removeprefix("_")
        if field not in type(self)._schema_fields:
            raise AttributeError(key)
        # Hug 2 exposed the stored value under both spellings. Omitted
        # fields read as None in Python but have no public result slot.
        try:
            return object.__getattribute__(
                self, field if key.startswith("_") else "_" + field
            )
        except AttributeError:
            return None

    def __setattr__(self, key, value):
        from .types import uses_context

        fields = type(self)._schema_fields
        if key not in fields:
            raise AttributeError(key)
        if uses_context(fields[key]):
            raise ValueError("Construct a new Schema with context for this field.")
        validated = _validated(fields[key], value)
        object.__setattr__(self, key, validated)
        try:
            object.__delattr__(self, "_" + key)
        except AttributeError:
            pass

    def __delattr__(self, key):
        raise AttributeError("Schema fields cannot be deleted.")


def _validated(hint, value, context=None):
    from .types import convert

    converted = convert(hint, value, context)
    if type(converted) is Decimal and not converted.is_finite():
        raise ValueError("Expected a finite decimal")
    return converted


def is_schema(hint):
    return type(hint) is _SchemaMeta


def as_input(cls, value, context):
    if type(value) is cls:
        if cls.__hug_context__:
            raise ValueError("Pass a dictionary for validation in the current context.")
        for key in cls._schema_fields:
            try:
                object.__getattribute__(value, "_" + key)
            except AttributeError:
                continue
            raise ValueError(
                "Validate forced fields before passing a Schema to a managed call."
            )
        return value
    return cls(value, context=context)


def field_type(hint):
    from .types import InRange, result_type

    if type(hint) is InRange:
        return result_type(hint.convert)
    return result_type(hint)


def request(cls, name, many, codec_context):
    """Compile a closed JSON object without running any converters during planning."""
    from ._projection import _scalar
    from ._snapshot import _SCALARS
    from .types import InRange

    remaining = 512

    def plan(record, depth):
        nonlocal remaining
        if depth > 16 or not record._schema_fields:
            raise ValueError(f"{name}: use a nonempty Schema up to 16 levels deep.")
        properties = {}
        checks = {}
        for key, hint in record._schema_fields.items():
            remaining -= 1
            if remaining < 0 or _sensitive(key):
                raise ValueError(
                    f"{name}: use up to 512 public nonsensitive Schema fields."
                )
            kind = field_type(hint)
            if is_schema(kind):
                properties[key], checks[key] = plan(kind, depth + 1)
                continue
            if not isinstance(kind, type) or kind not in _SCALARS:
                # Custom converters take text on the wire, just as scalar parameters do.
                kind = str
            spec = dict(_SCALARS[kind])
            if type(hint) is InRange and kind in (int, float):
                spec.update(minimum=hint.lower, exclusiveMaximum=hint.upper)
            properties[key] = spec
            checks[key] = {
                "string": str,
                "integer": int,
                "boolean": bool,
                "number": float,
            }[spec["type"]]

        def check(value):
            if type(value) is not dict or value.keys() != properties.keys():
                raise ValueError
            for key, expected in checks.items():
                if isinstance(expected, type):
                    actual = type(value[key])
                    if actual is not expected and not (
                        expected is float and actual is int
                    ):
                        raise ValueError
                    _scalar(value[key], actual, key)
                else:
                    expected(value[key])

        return {
            "type": "object",
            "properties": properties,
            "additionalProperties": False,
            "required": list(properties),
        }, check

    spec, check = plan(cls, 1)
    if many:
        spec = {"type": "array", "items": spec, "maxItems": 128}
    variable = codec_context(name) if codec_context and cls.__hug_context__ else None

    def load(encoded):
        try:
            value = json.loads(encoded)
            rows = value if many else [value]
            if type(rows) is not list or len(rows) > 128:
                raise ValueError
            for row in rows:
                check(row)
            context = variable.get() if variable is not None else None
            result = [as_input(cls, row, context) for row in rows]
            return result if many else result[0]
        except Exception:  # noqa: BLE001 - never expose inputs or converter exceptions
            raise InputError(name, f"Check the value at {name}.") from None

    return json.dumps(spec, allow_nan=False), load
