"""Explicit, reusable input conversions. No implicit object serialization."""

from datetime import date, datetime, time
from decimal import Decimal
from functools import wraps
from inspect import Parameter
from pathlib import Path
from types import UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin
from uuid import UUID


def create(
    doc=None,
    error_text=None,
    exception_handlers=None,
    extend=None,
    chain=True,
    accept_context=False,
):
    def decorate(fn):
        @wraps(fn)
        def cast(value, *, context=None):
            try:
                if chain and extend is not None:
                    value = convert(extend, value, context)
                return fn(value, context=context) if accept_context else fn(value)
            except Exception as exc:
                for exception, rewrite in (exception_handlers or {}).items():
                    if isinstance(exc, exception):
                        raise (
                            ValueError(rewrite)
                            if isinstance(rewrite, str)
                            else rewrite(value)
                        ) from None
                if error_text:
                    raise ValueError(error_text) from None
                raise

        cast.__doc__ = doc or fn.__doc__
        cast.__hug_codec__ = True
        cast.__hug_error_text__ = error_text
        return cast

    return decorate


number = create(error_text="Invalid whole number provided")(int)
float_number = create(error_text="Invalid float number provided")(float)
decimal = create(error_text="Invalid decimal number provided")(Decimal)
boolean = create()(bool)
uuid = create(error_text="Invalid UUID provided")(UUID)


@create()
def text(value):
    if value is None or isinstance(value, (list, tuple)):
        raise ValueError("Invalid text value provided")
    return str(value)


@create()
def smart_boolean(value):
    if value in (None, 1, 0):
        return bool(value)
    if isinstance(value, str):
        if value.lower() in ("true", "t", "1"):
            return True
        if value.lower() in ("false", "f", "0", ""):
            return False
    raise KeyError("Invalid value passed in for true/false field")


class Codec:
    def __class_getitem__(cls, items):
        return type(cls.__name__, (cls,), {"items": items})

    items = None


class DelimitedList(Codec):
    def __init__(self, using=",", split_repeated=False):
        self.using, self.split_repeated = using, split_repeated

    def __call__(self, value):
        if isinstance(value, str):
            value = value.split(self.using)
        elif self.split_repeated:
            value = [part for item in value for part in item.split(self.using)]
        return [self.items(item) for item in value] if self.items else value


class InlineDictionary(Codec):
    def __call__(self, value):
        key, item = (
            self.items if isinstance(self.items, tuple) else (self.items or str, str)
        )
        result = {}
        for pair in value.split("|"):
            k, v = pair.split(":", 1)
            result[key(k.strip())] = item(v.strip())
        return result


class OneOf(Codec):
    def __init__(self, values):
        self.values = tuple(values)

    def __call__(self, value):
        if value not in self.values:
            raise KeyError(
                f"Invalid value passed. The accepted values are: ({'|'.join(self.values)})"
            )
        return value


class Mapping(OneOf):
    def __init__(self, values):
        super().__init__(values)
        self.mapping = dict(values)

    def __call__(self, value):
        return self.mapping[super().__call__(value)]


class Chain(Codec):
    def __init__(self, *steps):
        self.steps = steps

    def __call__(self, value):
        for step in self.steps:
            value = step(value)
        return value


class Nullable(Chain):
    def __call__(self, value):
        return None if value is None else super().__call__(value)


class InRange(Codec):
    def __init__(self, lower, upper, convert=number):
        self.lower, self.upper, self.convert = lower, upper, convert

    def __call__(self, value):
        value = self.convert(value)
        if value < self.lower:
            raise ValueError(f"'{value}' is less than the lower limit {self.lower}")
        if value >= self.upper:
            raise ValueError(f"'{value}' reaches the limit of {self.upper}")
        return value


in_range = InRange
delimited_list = DelimitedList
comma_separated_list = DelimitedList()
inline_dictionary = InlineDictionary()
mapping = Mapping
one_of = OneOf


def wire_codec(hint):
    return (
        hint in (Decimal, UUID, Path)
        or isinstance(hint, Codec)
        or getattr(hint, "__hug_codec__", False)
        or type(hint).__module__.startswith("marshmallow.")
        and hasattr(hint, "deserialize")
    )


def convert(hint, value, context=None):
    if hint is Parameter.empty or hint is Any:
        return value
    origin, args = get_origin(hint), get_args(hint)
    if origin is Annotated:
        from ._invariants import bounds

        result = convert(args[0], value, context)
        rule = bounds(args[0], args[1:], "value")
        if rule and not rule[0].accepts(result):
            raise ValueError(rule[2][1])
        return result
    if origin in (UnionType, Union) and len(args) == 2 and type(None) in args:
        return (
            None
            if value is None
            else convert(next(t for t in args if t is not type(None)), value, context)
        )
    if origin is Literal:
        return OneOf(args)(value)
    if origin in (list, tuple, set):
        if not isinstance(value, (list, tuple, set)) or len(value) > 4096:
            raise ValueError("Expected at most 4096 items")
        if origin is tuple and args and args[-1] is not Ellipsis:
            return tuple(
                convert(t, v, context) for t, v in zip(args, value, strict=True)
            )
        return origin(convert(args[0] if args else Any, v, context) for v in value)
    if origin is dict:
        if not isinstance(value, dict) or len(value) > 4096:
            raise ValueError("Expected at most 4096 entries")
        k, v = args or (Any, Any)
        return {
            convert(k, key, context): convert(v, item, context)
            for key, item in value.items()
        }
    if hint in (date, time, datetime):
        return value if type(value) is hint else hint.fromisoformat(value)
    if hint is Decimal:
        result = Decimal(value)
        if not result.is_finite():
            raise ValueError("Expected a finite decimal")
        return result
    if hint is UUID and type(value) is UUID:
        return value
    if getattr(hint, "__hug_codec__", False):
        return hint(value, context=context)
    if hasattr(hint, "from_string"):
        return hint.from_string(value)
    if hasattr(hint, "model_validate"):
        return hint.model_validate(value)
    if hasattr(hint, "deserialize"):
        return hint.deserialize(value)
    if hasattr(hint, "load"):
        return hint.load(value)
    return hint(value)


def result_type(hint):
    """Legacy result names declare the same public scalar as their Python type."""
    for codec, kind in (
        (number, int),
        (text, str),
        (float_number, float),
        (decimal, Decimal),
        (uuid, UUID),
        (boolean, bool),
        (smart_boolean, bool),
    ):
        if hint is codec:
            return kind
    return hint


def schema_for(hint):
    if hint is UUID or hint is uuid:
        return {"format": "uuid"}
    if hint is Decimal or hint is decimal:
        return {"format": "decimal"}
    return {}
