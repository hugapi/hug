"""A dataclass as input: its public fields are inputs such as order.count.

Each field is checked like any other input. Only when all of them and all rules
hold, the record is built, from the inside out. Nothing here builds one early.
"""

import dataclasses
import sys
from inspect import signature
from types import SimpleNamespace
from typing import Annotated, get_args, get_origin, get_type_hints

from ._prose import without_help
from ._record import _plain_fields
from ._rules import Dependency

_DEPTH, _MOST = 16, 512


class Record:
    """How to build one record, and the rules that stand on its class."""

    __slots__ = ("defaults", "kind", "members", "name", "rules")

    def __init__(self, name, kind, members, defaults):
        self.name, self.kind = name, kind
        self.members, self.defaults = members, defaults
        self.rules = rules(kind)

    def changed(self):
        return rules(self.kind) != self.rules


def rules(kind):
    """Every hug.require on a record class, with those of its parents."""
    return tuple(
        rule
        for owner in reversed(kind.__mro__)
        for rule in vars(owner).get("__hug_require__", ())
    )


def record_type(hint):
    """The record class that an input declares, or nothing."""
    while get_origin(hint) is Annotated and all(
        isinstance(mark, str) for mark in get_args(hint)[1:]
    ):
        hint = get_args(hint)[0]
    if isinstance(hint, type) and dataclasses.is_dataclass(hint):
        return hint
    return None


def _hints(kind, names, where):
    """Resolve only public fields, each where its own class was declared."""
    owners = {
        field: base
        for base in kind.__mro__
        if dataclasses.is_dataclass(base)
        for field in dataclasses.fields(base)
    }
    found = {}
    for field in dataclasses.fields(kind):
        if field.name in names:
            owner = owners[field]
            try:
                found |= get_type_hints(
                    SimpleNamespace(__annotations__={field.name: field.type}),
                    vars(sys.modules[owner.__module__]),
                    dict(vars(owner)),
                    include_extras=True,
                )
            except (NameError, TypeError, KeyError, SyntaxError):
                raise TypeError(
                    f"{where}.{field.name}: import every name used in the annotation."
                ) from None
    return found


def _declared(kind, where):
    """The public constructor fields, or why this record cannot be an input."""
    if not kind.__dataclass_params__.init:
        raise TypeError(f"{where}: use a dataclass with an initializer.")
    fields = [f for f in dataclasses.fields(kind) if f.init]
    _plain_fields(kind, (f.name for f in dataclasses.fields(kind)))
    needed = {f.name for f in fields if _needed(f)}
    public = [f for f in fields if f.name[0] != "_"]
    if any(name[0] == "_" for name in needed):
        raise TypeError(f"{where}: give private fields a default.")
    if not public:
        raise TypeError(f"{where}: a record needs a public field.")
    try:
        settings = {"annotation_format": 4} if sys.version_info >= (3, 14) else {}
        call = signature(kind, **settings)
        call.bind(**dict.fromkeys(f.name for f in public))
        call.bind(**dict.fromkeys(needed))
    except (TypeError, ValueError):
        raise TypeError(
            f"{where}: this constructor does not take its fields."
        ) from None
    return public


def _needed(field):
    missing = dataclasses.MISSING
    return field.default is missing and field.default_factory is missing


def expand(kind, where, records, around=()):
    """Yield each field as name, hint and default. Add the records, inside first."""
    if kind in around or len(around) >= _DEPTH or len(records) >= _MOST:
        raise TypeError(f"{where}: this record holds itself or nests too deeply.")
    public, members, defaults = _declared(kind, where), [], {}
    hints = _hints(kind, {f.name for f in public}, where)
    for field in public:
        name, hint, factory = f"{where}.{field.name}", hints[field.name], None
        members.append((field.name, name))
        if field.default_factory is not dataclasses.MISSING:
            factory = field.default_factory
        if inner := record_type(hint):
            if field.default is not dataclasses.MISSING or factory not in (None, inner):
                raise TypeError(
                    f"{name}: make it required, or use its own class as default_factory."
                )
            fields = list(expand(inner, name, records, (*around, kind)))
            if factory and any(value is dataclasses.MISSING for *_, value in fields):
                raise TypeError(f"{name}: give each of its fields a default.")
            yield from fields
        elif factory is None:
            if field.default is not dataclasses.MISSING:
                defaults[field.name] = field.default
            yield name, hint, field.default
        elif factory is list and without_help(hint) == list[str]:
            yield name, hint, []
        else:
            raise TypeError(f"{name}: use a plain default, or init=False.")
    records.append(Record(where, kind, members, defaults))


def described(record, items):
    """The rules on a record in terms of the whole inputs."""
    where = record.name + "."
    for rule, given, field, message in record.rules:
        names = tuple(where + name for name in given)
        if not all(name in items and not items[name].get("many") for name in names):
            raise ValueError(f"{where}{field}: bind a rule to single, public fields.")
        if isinstance(rule, Dependency):
            rule = Dependency(
                rule.kind, where + rule.source, where + rule.target, rule.equals
            )
        yield rule, names, where + field, message
