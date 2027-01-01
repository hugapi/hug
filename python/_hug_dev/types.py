"""Explicit, reusable input conversions. No implicit object serialization."""

import typing
from datetime import date, datetime, time
from decimal import Decimal
from functools import wraps
from inspect import Parameter
from pathlib import Path
from types import UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin
from uuid import UUID

from ._schema import Schema  # noqa: F401 - public hug.types.Schema


class _DeclaredMessage:
    def __init__(self, message):
        self.message = message


def _conversion_message(error):
    if type(error) is ValueError:
        marker = getattr(error, "_hug_declared_message", None)
        if type(marker) is _DeclaredMessage:
            return marker.message
    return None


def _declared_error(message):
    # Preserve the original ValueError contract for direct Python callers.
    # Only a static declaration can supply text to a wire adapter.
    error = ValueError(message)
    error._hug_declared_message = _DeclaredMessage(message)
    return error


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
        def cast(value, context=None):
            try:
                if chain and extend is not None:
                    value = convert(extend, value, context)
                return fn(value, context=context) if accept_context else fn(value)
            except Exception as exc:
                for exception, rewrite in (exception_handlers or {}).items():
                    if isinstance(exc, exception):
                        raise (
                            _declared_error(rewrite)
                            if isinstance(rewrite, str)
                            else rewrite(value)
                        ) from None
                if error_text:
                    raise _declared_error(error_text) from None
                raise

        cast.__doc__ = doc or fn.__doc__
        cast.__hug_codec__ = True
        cast.__hug_context__ = accept_context or (
            chain and extend is not None and uses_context(extend)
        )
        cast.__hug_error_text__ = error_text
        if isinstance(extend, type) and issubclass(extend, Codec):

            @wraps(fn)
            def construct(*args, **kwargs):
                return create(
                    doc,
                    error_text,
                    exception_handlers,
                    extend(*args, **kwargs),
                    chain,
                    accept_context,
                )(fn)

            construct.__hug_codec_factory__ = True
            return construct
        return cast

    return decorate


def accept(
    kind, doc=None, error_text=None, exception_handlers=None, accept_context=False
):
    return create(
        doc, error_text, exception_handlers, chain=False, accept_context=accept_context
    )(kind)


class Type:
    def __call__(self, value):
        raise NotImplementedError


class Codec(Type):
    def __class_getitem__(cls, items):
        return type(cls.__name__, (cls,), {"items": staticmethod(items)})

    items = None


def _float(value):
    """Any number that a float can hold, and infinity by name. NaN is no number."""
    try:
        result = float(value)
    except OverflowError:
        raise ValueError("Use a smaller number.") from None
    if result != result:  # noqa: PLR0124 - NaN
        raise ValueError("Use a number.")
    if result - result != 0:
        if isinstance(value, str):
            from hug._check import _number

            return _number(value.strip())
        if value != result:  # Such as Decimal("1e400").
            raise ValueError("Use a smaller number.")
    return result


number = create(error_text="Invalid whole number provided")(int)
float_number = create(error_text="Invalid float number provided")(_float)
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


def uses_context(hint):
    origin = get_origin(hint)
    if origin is Annotated:
        return uses_context(get_args(hint)[0])
    if origin in (UnionType, Union, list, tuple, set, dict):
        return any(uses_context(part) for part in get_args(hint))
    return getattr(hint, "__hug_context__", False) is True


class _ContextSignatureError(TypeError):
    """An invalid converter declaration cannot be recovered by trying another type."""


class _Composite(Codec):
    __hug_codec__ = True

    @property
    def __hug_context__(self):
        items = self.items if isinstance(self.items, tuple) else (self.items,)
        required = any(
            uses_context(item)
            for item in (
                *items,
                *getattr(self, "steps", ()),
                *getattr(self, "types", ()),
                getattr(self, "convert", None),
            )
        )
        if required:
            from inspect import signature

            try:
                signature(type(self).__call__).bind(self, object(), context=None)
            except (TypeError, ValueError):
                raise _ContextSignatureError(
                    "Accept and forward context= in a contextual converter override."
                ) from None
        return required


class DelimitedList(_Composite):
    def __init__(self, using=",", split_repeated=False):
        self.__doc__ = f"Values separated by {using}"
        self.using, self.split_repeated = using, split_repeated

    def __call__(self, value, context=None):
        if isinstance(value, str):
            value = value.split(self.using, 4096)
        elif self.split_repeated:
            parts = []
            for item in value:
                parts.extend(item.split(self.using, 4096 - len(parts)))
                if len(parts) > 4096:
                    raise ValueError("Expected at most 4096 items")
            value = parts
        if len(value) > 4096:
            raise ValueError("Expected at most 4096 items")
        return (
            [convert(self.items, item, context) for item in value]
            if self.items
            else value
        )


class InlineDictionary(_Composite):
    def __call__(self, value, context=None):
        if isinstance(self.items, tuple) and len(self.items) != 2:
            raise ValueError("InlineDictionary expects a key type and a value type.")
        key, item = (
            self.items if isinstance(self.items, tuple) else (self.items or str, str)
        )
        result = {}
        pairs = value.split("|", 4096)
        if len(pairs) > 4096:
            raise ValueError("Expected at most 4096 entries")
        for pair in pairs:
            k, v = pair.split(":", 1)
            result[convert(key, k.strip(), context)] = convert(item, v.strip(), context)
        return result


class OneOf(Codec):
    def __init__(self, values):
        self.values = tuple(values)
        self.__doc__ = "Accepts one of " + "|".join(map(str, self.values))

    def __call__(self, value):
        if value not in self.values:
            raise KeyError(
                f"Invalid value passed. The accepted values are: ({'|'.join(map(str, self.values))})"
            )
        return value


class Mapping(OneOf):
    def __init__(self, values):
        super().__init__(values)
        self.mapping = dict(values)

    def __call__(self, value):
        return self.mapping[super().__call__(value)]


class Chain(_Composite):
    def __init__(self, *steps):
        self.steps = steps

    def __call__(self, value, context=None):
        for step in self.steps:
            value = convert(step, value, context)
        return value


class Nullable(Chain):
    def __call__(self, value, context=None):
        return None if value is None else super().__call__(value, context)


class InRange(_Composite):
    def __init__(self, lower, upper, convert=number):
        self.__doc__ = f"At least {lower} and less than {upper}"
        self.lower, self.upper, self.convert = lower, upper, convert

    def __call__(self, value, context=None):
        value = convert(self.convert, value, context)
        if value < self.lower:
            raise ValueError(f"'{value}' is less than the lower limit {self.lower}")
        if value >= self.upper:
            raise ValueError(f"'{value}' reaches the limit of {self.upper}")
        return value


class Multiple(_Composite):
    def __call__(self, value, context=None):
        values = value if isinstance(value, list) else [value]
        if len(values) > 4096:
            raise ValueError("Expected at most 4096 items")
        return (
            [convert(self.items, item, context) for item in values]
            if self.items
            else values
        )


class JSON(Codec):
    def __call__(self, value):
        from .input_format import _parse_document

        try:
            if type(value) is list:
                if len(value) > 4096 or sum(map(len, value)) > 65536:
                    raise ValueError
                value = ",".join(value)
            if type(value) is str:
                value = value.encode()
            return _parse_document(value) if type(value) is bytes else value
        except (TypeError, ValueError):
            raise ValueError("Incorrectly formatted JSON provided") from None


class Multi(_Composite):
    def __init__(self, *types):
        self.types = types
        self.__doc__ = "Accepts any of the following value types:\n" + "\n".join(
            t.__doc__ or "" for t in types
        )

    def __call__(self, value, context=None):
        for cast in self.types:
            try:
                return convert(cast, value, context)
            except _ContextSignatureError:
                raise
            except (ValueError, TypeError, LookupError, ArithmeticError):
                continue
        raise ValueError(self.__doc__)


class LessThan(_Composite):
    def __init__(self, limit, convert=number):
        self.limit, self.convert = limit, convert
        self.__doc__ = f"Less than {limit}"

    def __call__(self, value, context=None):
        value = convert(self.convert, value, context)
        if not value < self.limit:
            raise ValueError(f"'{value}' must be less than {self.limit}")
        return value


class GreaterThan(_Composite):
    def __init__(self, minimum, convert=number):
        self.minimum, self.convert = minimum, convert
        self.__doc__ = f"Greater than {minimum}"

    def __call__(self, value, context=None):
        value = convert(self.convert, value, context)
        if not value > self.minimum:
            raise ValueError(f"'{value}' must be greater than {self.minimum}")
        return value


class Length(_Composite):
    def __init__(self, lower, upper, convert=text):
        self.lower, self.upper, self.convert = lower, upper, convert
        self.__doc__ = f"Length at least {lower} and less than {upper}"

    def __call__(self, value, context=None):
        value = convert(self.convert, value, context)
        if len(value) < self.lower:
            raise ValueError(
                f"'{value}' is shorter than the lower limit of {self.lower}"
            )
        if len(value) >= self.upper:
            raise ValueError(
                f"'{value}' is longer then the allowed limit of {self.upper}"
            )
        return value


class ShorterThan(Length):
    def __init__(self, limit, convert=text):
        super().__init__(0, limit, convert)


class LongerThan(_Composite):
    def __init__(self, limit, convert=text):
        self.limit, self.convert = limit, convert
        self.__doc__ = f"Longer than {limit}"

    def __call__(self, value, context=None):
        value = convert(self.convert, value, context)
        if len(value) <= self.limit:
            raise ValueError(f"'{value}' must be longer than {self.limit}")
        return value


class CutOff(_Composite):
    def __init__(self, limit, convert=text):
        self.limit, self.convert = limit, convert
        self.__doc__ = f"Keep the first {limit} characters"

    def __call__(self, value, context=None):
        return convert(self.convert, value, context)[: self.limit]


class MarshmallowInputSchema(Codec):
    __hug_codec__ = True
    __hug_context__ = True

    def __init__(self, schema):
        self.schema = schema
        self.__doc__ = schema.__doc__ or type(schema).__name__

    def __call__(self, value, context=None):
        from ._marshmallow import with_context

        return self._load(with_context(self.schema, context), value)

    @staticmethod
    def _load(schema, value):
        from marshmallow import ValidationError

        from .exceptions import InvalidTypeData
        from .input_format import _parse_document

        try:
            if isinstance(value, str):
                value = _parse_document(value.encode())
            return schema.load(value)
        except (ValidationError, ValueError) as exc:
            raise InvalidTypeData(
                f"Invalid {type(schema).__name__} passed in",
                getattr(exc, "messages", [str(exc)]),
            ) from None


class MarshmallowReturnSchema:
    def __init__(self, schema):
        from ._marshmallow import result

        self.schema = schema
        self.project = result(schema)
        self.__doc__ = schema.__doc__ or type(schema).__name__

    def __call__(self, value):
        from marshmallow import ValidationError

        from .exceptions import InvalidTypeData

        try:
            return self.project(value, "result", set())
        except (ValidationError, ValueError) as exc:
            raise InvalidTypeData(
                "Invalid schema result", getattr(exc, "messages", [str(exc)])
            ) from None


multiple = Multiple()
json = JSON()
multi = Multi
less_than = LessThan
greater_than = GreaterThan
length = Length
shorter_than = ShorterThan
longer_than = LongerThan
cut_off = CutOff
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
    return _convert(hint, value, context, {})


_alias_type = getattr(typing, "TypeAliasType", ())


def _local_hint(hint):
    """Keep forwarding annotations out of the constructor path on Python calls."""
    for _ in range(16):
        if not isinstance(hint, _alias_type):
            break
        hint = hint.__value__
    else:
        raise ValueError("Use a nonrecursive type alias with fewer than 16 layers.")

    origin = get_origin(hint)
    if origin in (Union, UnionType):
        args = get_args(hint)
        # Only Optional[T] has a single converter for every non-null value.
        if len(args) != 2 or type(None) not in args:
            return Any
    target = origin or hint
    if (
        target is type
        or target is object
        or target is typing.Unpack
        or target is typing.Self
        or target is typing.LiteralString
        or isinstance(
            hint, (typing.ParamSpecArgs, typing.ParamSpecKwargs, typing.TypeVar)
        )
        or isinstance(target, type)
        and (
            target.__module__ == "collections.abc"
            or getattr(target, "_is_protocol", False)
        )
        or origin is tuple
        and getattr(hint, "__unpacked__", False)
    ):
        return Any
    return hint


def _check_format(metadata, value):
    from hug._check import _rule, requirement
    from hug._rules import Email, NonEmpty

    for mark, name in ((Email, "email"), (NonEmpty, "nonempty")):
        item = {"format": name}
        if any(isinstance(hint, mark) for hint in metadata) and not (
            type(value) is str and _rule(item)(value)
        ):
            raise ValueError(requirement(item))


def _convert(hint, value, context, cache, *, local=False):
    from ._schema import as_input, is_schema

    if local:
        hint = _local_hint(hint)
    if is_schema(hint):
        return as_input(hint, value, context)
    if hint is Parameter.empty or hint is Any:
        return value
    origin, args = get_origin(hint), get_args(hint)
    if origin is Annotated:
        from ._record_rules import bounds

        result = _convert(args[0], value, context, cache, local=local)
        rule = bounds(args[0], args[1:], "value")
        if rule and not rule[0].accepts(result):
            raise ValueError(rule[2][1])
        _check_format(args[1:], result)
        return result
    if origin in (UnionType, Union) and len(args) == 2 and type(None) in args:
        return (
            None
            if value is None
            else _convert(
                next(t for t in args if t is not type(None)),
                value,
                context,
                cache,
                local=local,
            )
        )
    if origin is Literal:
        return OneOf(args)(value)
    if origin in (list, tuple, set):
        if not isinstance(value, (list, tuple, set)) or len(value) > 4096:
            raise ValueError("Expected at most 4096 items")
        if origin is tuple and args and args[-1] is not Ellipsis:
            return tuple(
                _convert(t, v, context, cache, local=local)
                for t, v in zip(args, value, strict=True)
            )
        return origin(
            _convert(args[0] if args else Any, v, context, cache, local=local)
            for v in value
        )
    if origin is dict:
        if not isinstance(value, dict) or len(value) > 4096:
            raise ValueError("Expected at most 4096 entries")
        k, v = args or (Any, Any)
        return {
            _convert(k, key, context, cache, local=local): _convert(
                v, item, context, cache, local=local
            )
            for key, item in value.items()
        }
    if isinstance(hint, type) and type(value) is hint:
        from dataclasses import is_dataclass

        if is_dataclass(hint):
            return value
    if hint is float:
        return _float(value)
    if hint in (date, time, datetime):
        return value if type(value) is hint else hint.fromisoformat(value)
    if hint is Decimal:
        result = Decimal(value)
        if not result.is_finite():
            raise ValueError("Expected a finite decimal")
        return result
    if hint is UUID and type(value) is UUID:
        return value
    if type(hint) is MarshmallowInputSchema:
        hint = hint.schema
    elif getattr(hint, "__hug_codec__", False):
        return hint(value, context=context) if uses_context(hint) else hint(value)

    # One schema binding or signature check per annotation within this call.
    key = id(hint)
    if key not in cache:
        cache[key] = _input_handler(hint, context)
    return cache[key](value)


def _input_handler(hint, context):
    from functools import partial

    if hasattr(hint, "from_string"):
        hint = hint.from_string
    elif hasattr(hint, "model_validate"):
        return hint.model_validate
    elif hasattr(hint, "deserialize"):
        hint = hint.deserialize
    elif hasattr(hint, "load"):
        from ._marshmallow import is_schema, with_context

        if is_schema(hint):
            return partial(MarshmallowInputSchema._load, with_context(hint, context))
        return hint.load
    if context is not None and not isinstance(hint, type):
        from inspect import signature

        try:
            parameters = signature(hint).parameters
        except (ValueError, TypeError):
            parameters = {}
        param = parameters.get("context")
        if (
            param
            and param.kind in (Parameter.KEYWORD_ONLY, Parameter.POSITIONAL_OR_KEYWORD)
            and next(iter(parameters)) != "context"
        ):
            return partial(hint, context=context)
    return hint


def result_type(hint):
    """Legacy result names declare the same public scalar as their Python type."""
    if isinstance(hint, MarshmallowReturnSchema):
        return hint.schema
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


def local_iso(value, name):
    """Encode the native calendar and local wall-clock input grammar."""
    if type(value) is date:
        return value.isoformat()
    if value.tzinfo is not None or value.microsecond % 1000 or value.fold:
        raise ValueError(
            f"{name}: use a local {type(value).__name__} with millisecond precision"
        )
    return value.isoformat(timespec="milliseconds" if value.microsecond else "seconds")


def schema_for(hint):
    if hint is UUID or hint is uuid:
        return {"format": "uuid"}
    if hint is Decimal or hint is decimal:
        return {"format": "decimal"}
    return {}
