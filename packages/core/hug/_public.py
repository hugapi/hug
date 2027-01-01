"""What others may see of a result: plain data that JSON can hold.

A record shows its public fields. A name that starts with an underscore stays
private, in a record and in a dictionary. Anything that does not fit what the
function declares is withheld, and the message says where and not what.
"""

import dataclasses
import sys
import types
import typing
from collections.abc import Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, time
from enum import Enum
from math import isfinite
from pathlib import Path

from ._check import GuaranteeError, _reader
from ._meaning import Page, _Content
from ._record import ProjectionError, _read

_DEPTH = 64
_PLAIN = {bool, int, float, str, date, time, datetime, Path}
# What needs no declared type to be understood.
_CLEAR = {bool, int, float, str}


class ConversionError(GuaranteeError):
    """A selected converter failed. Never try a broader union branch."""


def _wrong(where, problem):
    return GuaranteeError(
        f"Output guarantee failed: {where}: {problem}. Result withheld. "
        "Check for saved changes before trying again."
    )


def _scalar(value, where, wire):
    kind = type(value)
    if wire and kind is int and not -(2**63) <= value < 2**63:
        raise _wrong(where, "expected a signed 64-bit integer")
    if kind is float and not isfinite(value):
        raise _wrong(where, "expected a finite number")
    if kind is str:
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise _wrong(where, "expected valid Unicode text") from None
    if kind is time and (value.tzinfo is not None or value.fold):
        raise _wrong(where, "expected a local time without an offset")
    if kind in (date, time, datetime):
        return value.isoformat()
    return str(value) if isinstance(value, Path) else value


def _any(value, where, depth, wire, recurse=None):
    """Without a type the value itself says what is public.

    A date, a local time, a path and a set need a declared type, which tells the
    caller how to read them.
    """
    recurse = recurse or _any
    kind = type(value)
    if value is None or kind in _CLEAR:
        return _scalar(value, where, wire)
    if kind is datetime and value.utcoffset() is not None:
        return _scalar(value, where, wire)
    if depth > _DEPTH:
        raise _wrong(where, "the result is nested too deeply")
    if not wire and isinstance(value, _Content):
        return str(value)
    if kind in (list, tuple):
        return [
            recurse(v, f"{where}[{i}]", depth + 1, wire) for i, v in enumerate(value)
        ]
    if kind is dict:
        return _mapping(recurse, value, where, depth, wire)
    if isinstance(value, Enum) and isinstance(value.value, str):
        return recurse(value.value, where, depth + 1, wire)
    if kind is Page:
        return {
            "items": recurse(value.items, f"{where}.items", depth + 1, wire),
            "next_cursor": value.next_cursor,
        }
    if dataclasses.is_dataclass(kind):
        return {
            field.name: recurse(
                _read(value, field.name, where),
                f"{where}.{field.name}",
                depth + 1,
                wire,
            )
            for field in dataclasses.fields(value)
            if field.name[0] != "_"
        }
    raise _wrong(where, "convert unsupported result to plain data")


def _mapping(show, value, where, depth, wire):
    if any(type(key) is not str for key in value):
        raise _wrong(where, "expected text keys")
    return {
        key: show(item, f"{where}.value", depth + 1, wire)
        for key, item in value.items()
        if key[:1] != "_"
    }


def publisher(
    hint: "typing.Any", *, wire: bool = True
) -> "typing.Callable[[typing.Any], typing.Any]":
    """Return what turns a result of this type into its public, plain form.

    Use typing.Any for a function that declares no result type. Text commands
    can print whole numbers beyond the signed 64-bit wire limit.
    """
    show = _build(hint, {}, wire)
    return lambda value: show(value, "result", 0, wire)


def _build(hint, records, wire):
    if hint is None:
        hint = type(None)
    if hasattr(records, "select") and (selected := records.select(hint, wire)):
        return selected
    if typing.get_origin(hint) is typing.Annotated:
        return _ruled(hint, records, wire)
    if type(hint).__name__ == "TypeAliasType":
        return _build(hint.__value__, records, wire)
    if hint is typing.Any:
        return _any
    if is_dictionary(hint):
        return _dictionary(hint, records, wire)
    if not wire and isinstance(hint, type) and issubclass(hint, _Content):

        def text(value, where, depth, wire):
            if not isinstance(value, hint):
                raise _wrong(where, "expected the declared content")
            return str(value)

        return text
    if hint in (None, type(None)):
        return _exactly(type(None))
    if isinstance(hint, type) and hint in _PLAIN:
        return _exactly(hint)
    origin, parts = typing.get_origin(hint), typing.get_args(hint)
    if hint is Page or origin is Page:
        return _part(_build(parts[0] if parts else typing.Any, records, wire))
    if origin is typing.Literal:
        return _choice(parts)
    if origin in (typing.Union, types.UnionType):
        return _either(parts, [_build(part, records, wire) for part in parts])
    if hint in (list, dict, tuple, set):
        return _container(hint, _build(typing.Any, records, wire))
    if (origin or hint) is Sequence:
        if len(parts) > 1:
            raise TypeError("Use Sequence[T] with one item type.")
        return _container(
            Sequence, _build(parts[0] if parts else typing.Any, records, wire)
        )
    if origin in (list, set) or origin is tuple and parts[1:] == (...,):
        return _container(origin, _build(parts[0], records, wire))
    if origin is tuple:
        return _fixed([_build(part, records, wire) for part in parts])
    if origin is dict and parts[0] is str:
        return _container(dict, _build(parts[1], records, wire))
    if isinstance(hint, type) and issubclass(hint, Enum):
        return _member(hint)
    if isinstance(hint, type) and dataclasses.is_dataclass(hint):
        return _record(hint, records, wire)
    raise TypeError("Use a plain dataclass, list, dict or scalar as the result type.")


def _exactly(kind):
    def show(value, where, depth, wire):
        if kind is float and type(value) is int:
            try:
                value = float(value)
            except OverflowError:
                raise _wrong(where, "the number is too large for a float") from None
        if type(value) is not kind and not (kind is Path and isinstance(value, Path)):
            raise _wrong(where, f"expected {kind.__name__}")
        return _scalar(value, where, wire)

    return show


def _choice(choices):
    if {type(choice) for choice in choices} not in ({str}, {int}, {bool}):
        raise TypeError(
            "Use one kind of Literal choices: text, whole numbers or a bool."
        )
    known = [(type(choice), choice) for choice in choices]

    def show(value, where, depth, wire):
        if (type(value), value) not in known:
            raise _wrong(where, "expected a declared choice")
        return _scalar(value, where, wire)

    return show


def _member(kind):
    if not all(isinstance(member.value, str) for member in kind):
        raise TypeError("Use an Enum with text as its values.")

    def show(value, where, depth, wire):
        if type(value) is not kind:
            raise _wrong(where, f"expected {kind.__name__}")
        return _any(value.value, where, depth + 1, wire)

    return show


def _ruled(hint, records, wire):
    """A type with more to say. A rule holds here too, or the type is refused."""
    from ._describe import _read_type, _Unsupported
    from ._prose import help_text

    help_text(hint)
    inner = _build(typing.get_args(hint)[0], records, wire)
    if all(type(mark) is str for mark in hint.__metadata__):
        return inner  # Only help.
    try:
        item, unknown = _read_type("result", hint)
    except _Unsupported:
        unknown = True
    if unknown:
        raise TypeError("The result has a rule that cannot be checked here.")
    read = _reader(item, "result")

    def show(value, where, depth, wire):
        problem = read(value)[1]
        if problem:
            raise _wrong(where, "the value breaks its declared rule")
        return inner(value, where, depth, wire)

    return show


def _either(hints, shows):
    def show(value, where, depth, wire):
        # The nearest class decides. What breaks a rule there does not pass as
        # something less strict.
        for kind in type(value).__mro__:
            for hint, one in zip(hints, shows, strict=True):
                if kind is hint:
                    return one(value, where, depth, wire)
        for one in shows:
            try:
                return one(value, where, depth, wire)
            except ConversionError:
                raise
            except GuaranteeError:
                continue
        raise _wrong(where, "expected a declared type")

    return show


def _container(kind, item):
    def show(value, where, depth, wire):
        if kind is Sequence:
            if type(value) not in (list, tuple):
                raise _wrong(where, "expected a list or tuple")
        elif type(value) is not kind:
            raise _wrong(where, f"expected {kind.__name__}")
        if depth > _DEPTH:
            raise _wrong(where, "the result is nested too deeply")
        if kind is dict:
            return _mapping(item, value, where, depth, wire)
        return [item(v, f"{where}[{i}]", depth + 1, wire) for i, v in enumerate(value)]

    return show


def _part(item):
    def show(value, where, depth, wire):
        if type(value) is not Page:
            raise _wrong(where, "expected a hug.Page")
        return {
            "items": [
                item(v, f"{where}.items[{i}]", depth + 1, wire)
                for i, v in enumerate(value.items)
            ],
            "next_cursor": value.next_cursor,
        }

    return show


def _fixed(items):
    def show(value, where, depth, wire):
        if type(value) is not tuple or len(value) != len(items):
            raise _wrong(where, f"expected a tuple of {len(items)}")
        return [
            one(v, f"{where}[{i}]", depth + 1, wire)
            for i, (one, v) in enumerate(zip(items, value, strict=True))
        ]

    return show


_resolved = ContextVar("hug_record_hints", default=None)


@contextmanager
def planning():
    """Reuse selected fields only while compiling the current application's plans."""
    if _resolved.get() is not None:
        yield
        return
    cache = {}
    token = _resolved.set(cache)
    try:
        yield
    finally:
        cache.clear()
        _resolved.reset(token)


def fields(kind: type) -> "dict[str, typing.Any]":
    """The public fields of a record with their types, in order."""
    return dict(public_hints(kind, "result"))


def public_hints(cls, path, selection=None):
    cache = _resolved.get()
    # get_type_hints(cls) would also evaluate private annotations, even
    # ones that exist only for a type checker. Resolve only public fields
    # using the module of their declaring class, including inherited ones.
    owners = {
        field: base
        for base in cls.__mro__
        if dataclasses.is_dataclass(base)
        for field in dataclasses.fields(base)
    }
    for field in dataclasses.fields(cls):
        if field.name.startswith("_") or (
            selection is not None and field.name not in selection
        ):
            continue
        if cache is not None and field in cache:
            yield field.name, cache[field]
            continue
        owner = owners[field]
        hint = _resolve(owner, field.name, field.type, path)
        if cache is not None:
            cache[field] = hint
        yield field.name, hint


def _resolve(owner, name, hint, path):
    annotation = types.SimpleNamespace(__annotations__={name: hint})
    try:
        return typing.get_type_hints(
            annotation,
            vars(sys.modules[owner.__module__]),
            vars(owner),
            include_extras=True,
        )[name]
    except (NameError, TypeError, KeyError, SyntaxError):
        raise ProjectionError(f"{path}.{name}: cannot resolve annotation") from None


def _record(kind, records, wire):
    if kind in records:
        return lambda value, where, depth, wire: records[kind](
            value, where, depth, wire
        )
    records[kind] = None
    shows = {name: _build(hint, records, wire) for name, hint in fields(kind).items()}

    def show(value, where, depth, wire):
        if not isinstance(value, kind):
            raise _wrong(where, "expected the declared record")
        if depth > _DEPTH:
            raise _wrong(where, "the result is nested too deeply")
        public = {
            name: one(_read(value, name, where), f"{where}.{name}", depth + 1, wire)
            for name, one in shows.items()
        }

        return (
            types.SimpleNamespace(**public)
            if getattr(records, "source", False)
            else public
        )

    records[kind] = show
    return show


def is_dictionary(kind):
    """Recognize backported TypedDict declarations without importing a dependency."""
    if typing.is_typeddict(kind):
        return True
    extension = sys.modules.get("typing_extensions")
    return bool(
        extension
        and getattr(extension, "is_typeddict", None)
        and extension.is_typeddict(kind)
    )


def dictionary_fields(kind):
    """Resolve presence markers after evaluating postponed annotations."""
    cache = _resolved.get()
    if cache is not None and kind in cache:
        return cache[kind]
    required = set(kind.__required_keys__)
    shows = {}
    for name, hint in kind.__annotations__.items():
        if name.startswith("_"):
            continue
        hint = _resolve(kind, name, hint, "result")
        marks = []
        while (origin := typing.get_origin(hint)) in (
            typing.Required,
            typing.NotRequired,
            typing.Annotated,
            getattr(typing, "ReadOnly", False),
            getattr(sys.modules.get("typing_extensions"), "ReadOnly", False),
        ):
            if origin is typing.Required:
                required.add(name)
            elif origin is typing.NotRequired:
                required.discard(name)
            hint, *extra = typing.get_args(hint)
            marks[:0] = extra
        if marks:
            hint = typing.Annotated[hint, *marks]
        shows[name] = hint
    resolved = shows, required.intersection(shows)
    if cache is not None:
        cache[kind] = resolved
    return resolved


def _dictionary(kind, records, wire):
    if kind in records:
        return lambda value, where, depth, wire: records[kind](
            value, where, depth, wire
        )
    records[kind] = None
    hints, required = dictionary_fields(kind)
    shows = {name: _build(hint, records, wire) for name, hint in hints.items()}

    def show(value, where, depth, wire):
        if (
            type(value) is not dict
            or any(type(key) is not str for key in value)
            or not required <= value.keys()
        ):
            raise _wrong(where, "expected the declared dictionary")
        if depth > _DEPTH:
            raise _wrong(where, "the result is nested too deeply")
        return {
            name: one(value[name], f"{where}.{name}", depth + 1, wire)
            for name, one in shows.items()
            if name in value
        }

    records[kind] = show
    return show
