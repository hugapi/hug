"""Read a live function into plain data. Never call it.

This is the slow part, about 30 ms with its imports. A saved plan has the
result already, so only live use and the build come here.
"""

import datetime
import inspect
from collections.abc import Callable
from dataclasses import MISSING
from pathlib import Path
from types import NoneType, UnionType
from typing import (
    Annotated,
    Any,
    Literal,
    NotRequired,
    Required,
    Union,
    Unpack,
    get_args,
    get_origin,
    get_type_hints,
    is_typeddict,
)

from ._check import (
    MAX_DIGITS,
    Prepared,
    _reader,
    _required,
    _supplier,
    plain,
    requirement,
)
from ._examples import wire
from ._inputs import described, expand, record_type
from ._meaning import File, Page, ServerSentEvent, item_type
from ._prose import clean, help_text, sections
from ._rules import Dependency, Duration, Email, Length, Mark, NonEmpty, Range
from ._sensitive import _hide_default

FORMAT = 1
KINDS = {
    bool: "bool",
    int: "int",
    float: "float",
    str: "str",
    Path: "path",
    datetime.date: "date",
    datetime.time: "time",
    datetime.datetime: "datetime",
}
ACCEPTED = (
    "bool, int, float, str, Path, date, time, datetime, Literal or a list of them"
)


class _Unsupported(TypeError):
    """A type that the core does not read, unlike a rule that it cannot check."""


def _limits(name, kind, given):
    """Refuse bounds that no value can meet, as the native rule does."""
    if (
        not 1 <= len(given) <= 2
        or {"ge", "gt"} <= set(given)
        or {"le", "lt"} <= set(given)
    ):
        raise ValueError(f"{name}: use one or two bounds, one on each side.")
    if kind == "float":
        for value in given.values():
            if type(value) not in (int, float) or value - value != 0:
                raise ValueError(f"{name}: use finite bounds.")
            if type(value) is int and int(float(value)) != value:
                raise ValueError(f"{name}: a float cannot hold that bound exactly.")
        low, high = given.get("ge", given.get("gt")), given.get("le", given.get("lt"))
        empty = None not in (low, high) and (
            low > high or low == high and ("gt" in given or "lt" in given)
        )
    else:
        for value in given.values():
            if type(value) is not int or not -(2**63) <= value < 2**63:
                raise ValueError(f"{name}: use signed 64-bit integer bounds.")
            if kind == "str" and value < 0:
                raise ValueError(f"{name}: a length cannot be negative.")
        low = given.get("ge", given.get("min", given.get("gt", -(2**63) - 1)))
        high = given.get("le", given.get("max", given.get("lt", 2**63)))
        empty = low + ("gt" in given) > high - ("lt" in given)
    if empty:
        raise ValueError(f"{name}: no value satisfies these bounds.")
    return given


def _foreign(name, mark, found):
    """Translate annotated_types, which Pydantic and others share."""
    module, kind = type(mark).__module__, type(mark).__name__
    if module == "annotated_types":
        if kind in ("Ge", "Gt", "Le", "Lt"):
            key = kind.lower()
            value = getattr(mark, key)
        elif kind in ("MinLen", "MaxLen"):
            key = kind[:3].lower()
            value = getattr(mark, f"{key}_length")
        elif kind in ("Interval", "Len"):
            for part in mark:
                _foreign(name, part, found)
            return True
        elif kind == "Doc":
            return True
        else:
            raise TypeError(
                f"{name}: the core cannot check {kind} from annotated_types."
            )
        if key in found:
            raise ValueError(f"{name}: duplicate {kind} constraint.")
        found[key] = value
        return True
    if module.split(".")[0] in ("pydantic", "pydantic_core"):
        raise TypeError(f"{name}: the core cannot check Pydantic's {kind}.")
    return False


def _rule(name, item, marks):
    """Add what Hug understands to the item. Return the markers it does not."""
    limits, rest, rules = {}, [], []
    for mark in marks:
        if type(mark) is str:
            if "help" in item:
                raise TypeError(f"{name}: declare help only once.")
            item["help"] = mark
        elif isinstance(mark, (Range, Length, Duration, Email, NonEmpty)):
            rules.append(mark)
        elif getattr(type(mark), "__hug_stored__", False):
            continue
        elif not _foreign(name, mark, limits):
            rest.append(mark)
    if len(rules) + bool(limits) > 1:
        raise ValueError(f"{name}: use one rule for each input.")
    if not rules and not limits:
        return tuple(rest)
    kind = item["kind"]
    wanted = {"min": ("str",), "max": ("str",)}
    if limits:
        allowed = wanted.get(next(iter(limits)), ("int", "float"))
        if len({key in wanted for key in limits}) > 1:
            raise ValueError(f"{name}: use one kind of bound.")
    else:
        mark = rules[0]
        allowed = {Range: ("int", "float"), Duration: ("int",)}.get(
            type(mark), ("str",)
        )
        if isinstance(mark, Duration):
            item["unit"] = mark.unit
            limits = {"ge": 0}
        elif isinstance(mark, Email):
            item["format"] = "email"
        elif isinstance(mark, NonEmpty):
            item["format"] = "nonempty"
        else:
            given = (
                (key, getattr(mark, key))
                for key in ("ge", "gt", "min", "le", "lt", "max")
                if hasattr(mark, key)
            )
            limits = {key: value for key, value in given if value is not None}
            if not limits:
                raise ValueError(f"{name}: give the rule at least one bound.")
    if kind not in allowed or item.get("many") or item.get("choices"):
        raise ValueError(f"{name}: this rule needs a single {' or '.join(allowed)}.")
    if limits:
        item["limits"] = _limits(name, kind, limits)
    item["requirement"] = requirement(item)
    return tuple(rest)


def _read_type(name, hint):
    """Return what the annotation says as data, and the markers on it."""
    item, marks = {"name": name}, []
    while True:
        origin = get_origin(hint)
        if (
            origin is Annotated
            and item.get("many")
            and all(type(m) is str for m in get_args(hint)[1:])
        ):
            if text := help_text(hint, name):
                item["item_help"] = text
            hint = get_args(hint)[0]
        elif origin is Annotated and not item.get("many"):
            hint, *more = get_args(hint)
            marks = [*more, *marks]
        elif origin in (Union, UnionType) and not item.get("many"):
            kept = [part for part in get_args(hint) if part is not NoneType]
            if len(kept) != 1:
                raise _Unsupported(
                    f"{name}: a union of several types has no single reading."
                )
            hint, item["nullable"] = kept[0], True
        elif origin is list and not item.get("many"):
            (hint,), item["many"] = get_args(hint) or (None,), True
        elif type(hint).__name__ == "TypeAliasType":
            hint = hint.__value__
        else:
            break
    if origin is Literal:
        choices = get_args(hint)
        if None in choices:
            choices, item["nullable"] = [c for c in choices if c is not None], True
        kinds = {type(choice) for choice in choices}
        if len(kinds) != 1 or not kinds <= {str, int}:
            raise _Unsupported(
                f"{name}: use choices that are all text or all integers."
            )
        if kinds == {int} and any(abs(choice) >= 10**MAX_DIGITS for choice in choices):
            raise ValueError(f"{name}: use shorter integers.")
        item["choices"] = list(choices)
        (hint,) = kinds
    if hint not in KINDS:
        raise _Unsupported(f"{name}: expected {ACCEPTED}.")
    item["kind"] = KINDS[hint]
    rest = _rule(name, item, marks)
    if "help" in item and (text := clean(item.pop("help"))):
        item["help"] = text
    return item, rest


def _ruled(hint):
    """Whether a rule stands anywhere in an annotation."""
    if type(hint).__name__ == "TypeAliasType":
        return _ruled(hint.__value__)
    marks = getattr(hint, "__metadata__", ())
    return any(
        isinstance(mark, Mark)
        or type(mark).__module__.split(".")[0]
        in ("annotated_types", "pydantic", "pydantic_core")
        and type(mark).__name__ != "Doc"
        for mark in marks
    ) or any(_ruled(part) for part in get_args(hint))


def _check_result_help(hint, seen):
    """Resolve the same public result fields as live projection, including forward refs."""
    from dataclasses import is_dataclass

    from ._public import dictionary_fields, fields

    if id(hint) in seen:
        return
    seen.add(id(hint))
    origin = get_origin(hint)
    if origin is Annotated:
        help_text(hint)
        _check_result_help(get_args(hint)[0], seen)
    elif type(hint).__name__ == "TypeAliasType":
        _check_result_help(hint.__value__, seen)
    elif isinstance(hint, type) and is_dataclass(hint):
        for part in fields(hint).values():
            _check_result_help(part, seen)
    elif is_typeddict(hint):
        for part in dictionary_fields(hint)[0].values():
            _check_result_help(part, seen)
    elif origin in (
        list,
        tuple,
        set,
        dict,
        Page,
        Union,
        UnionType,
        Required,
        NotRequired,
    ):
        for part in get_args(hint):
            _check_result_help(part, seen)


def _result(hint):
    """Read the result type, or nothing for a record or a page.

    The interface decides what to do with those. A rule is never left out.
    """
    try:
        item, markers = _read_type("result", hint)
        _reader(item, "python")
    except _Unsupported:
        _check_result_help(hint, set())
        if _ruled(hint):
            raise TypeError("result: the core cannot check this rule here.") from None
        return None, ()
    return item, markers


def _hints(source):
    try:
        return get_type_hints(source, include_extras=True)
    except NameError as error:
        raise TypeError(f"Import every name used in the annotations: {error}") from None


def _parameters(function, hints):
    """Every input a caller may name, as name, hint, parameter and required."""
    parameters = inspect.signature(function).parameters
    for name, parameter in parameters.items():
        hint = hints.get(name)
        if parameter.kind is parameter.VAR_KEYWORD:
            schema = get_args(hint)[0] if get_origin(hint) is Unpack else None
            if len(parameters) != 1 or not is_typeddict(schema):
                raise TypeError("Use a sole **kwargs: Unpack[TypedDict] parameter.")
            fields = _hints(schema)
            for key, field in fields.items():
                required = key in schema.__required_keys__
                if get_origin(field) in (Required, NotRequired):
                    required = get_origin(field) is Required
                    (field,) = get_args(field)
                yield key, field, None, required
            return
        if parameter.kind not in (
            parameter.POSITIONAL_OR_KEYWORD,
            parameter.KEYWORD_ONLY,
        ):
            raise TypeError(f"{name}: use a parameter that can be given by name.")
        yield name, hint, parameter, parameter.default is parameter.empty


def _default(item, value):
    """Show a default as data. Hide a sensitive one, and say when it is neither."""
    if item.get("sensitive"):
        return
    try:
        item["default"] = wire(value)
    except ValueError:
        item["computed"] = True


def _rules(function, items, records):
    """Explain ready-made rules in full, and say which others only run."""
    scalar = {name for name, item in items.items() if not item.get("many")}
    rules = []
    declared = list(function.__dict__.get("__hug_require__", ()))
    for record in records:
        declared += described(record, items)
    for rule, given, field, message in declared:
        if not scalar.issuperset(given):
            raise ValueError(f"{field}: bind a rule to single, declared inputs.")
        found = {"inputs": list(given), "field": field, "message": message}
        if isinstance(rule, Dependency):
            _dependency(rule, items)
            found |= {"kind": rule.kind, "source": rule.source, "text": rule.text()}
            if rule.equals is not None:
                found["equals"] = rule.equals
        else:
            found |= {
                "kind": "custom",
                "text": "Checked only when the function is called.",
            }
        rules.append(found)
    guarantees = []
    for _, given in function.__dict__.get("__hug_ensure__", ()):
        if "result" in items or not scalar.issuperset(given):
            raise ValueError("Bind hug.ensure to result and single, declared inputs.")
        guarantees.append(
            {
                "inputs": list(given),
                "kind": "custom",
                "text": "The result is checked before it is shown.",
            }
        )
    used = {name for found in (*rules, *guarantees) for name in found["inputs"]}
    for name in used:
        if items[name].get("omitted"):
            raise ValueError(f"{name}: a rule needs a value even when it is left out.")
    return rules, guarantees


def _dependency(rule, items):
    """Refuse a relationship that could never hold, or never be broken."""
    source, target = items[rule.source], items[rule.target]
    problem = None
    if source.get("nullable"):
        problem = f"{rule.source} may be empty"
    elif rule.kind == "requires_positive":
        if (
            source["kind"] != "int"
            or target["kind"] != "bool"
            or target.get("nullable")
        ):
            problem = "use an integer and a switch"
    elif rule.kind == "not_before":
        if source["kind"] not in ("date", "time", "datetime") or (
            source["kind"] != target["kind"]
        ):
            problem = "use two dates, times or datetimes"
    elif rule.equals is None and source["kind"] != "bool":
        problem = f"{rule.source} must be a switch, or use equals="
    elif rule.equals is not None and rule.equals not in source.get("choices", ()):
        problem = f"equals must be a declared choice of {rule.source}"
    elif target["kind"] != "str" and not target.get("nullable"):
        problem = f"{rule.target} must be text or may be None"
    if problem:
        raise ValueError(f"{rule.target}: {problem}.")


def prepare(
    function: Callable[..., Any], *, provide: dict[str, Callable[[], Any]] | None = None
) -> Prepared:
    """Prepare a synchronous call. Private suppliers run only after admission."""
    providers = dict(provide or {})
    return Prepared(function, *_plan(plain(function), providers), provide=providers)


def _plan(function, provide, stream=False):
    providers = dict(provide or {})
    hints = _hints(function)
    items, markers, records, whole, defaults = {}, {}, [], set(), {}
    for name, hint, parameter, required in _parameters(function, hints):
        if name.startswith("_") and name in providers and parameter is not None:
            if not required:
                raise TypeError(f"{name}: a supplied parameter cannot have a default.")
            _supplier(providers.pop(name))
            whole.add(name)
            continue
        if not name.isidentifier() or name.startswith("_"):
            raise TypeError(f"{name}: use a public parameter name.")
        if hint is None:
            raise TypeError(f"{name}: add a type. Expected {ACCEPTED}.")
        if get_origin(hint) is Annotated and get_args(hint)[0] is bytes:
            marks = [m for m in get_args(hint)[1:] if type(m) is not str]
            if len(marks) != 1 or type(mark := marks[0]) is not File or not required:
                raise TypeError(f"{name}: use a required file.")
            items[name] = {
                "name": name,
                "kind": "file",
                "required": True,
                "max_bytes": mark.max_bytes,
                "accept": mark.accept,
            }
            text = help_text(hint, name)
            if text and not _hide_default(name):
                items[name]["help"] = text
            markers[name] = (mark,)
            continue
        if kind := record_type(hint, name):
            if not required:
                raise _Unsupported(f"{name}: a record input cannot have a default.")
            whole.add(name)
            for path, part, value in expand(kind, name, records):
                item, markers[path] = _read_type(path, part)
                item |= {"required": value is MISSING, "by_name": True}
                if item["kind"] == "datetime":
                    item["local"] = True  # A record has no place for an offset.
                if _hide_default(path):
                    item["sensitive"] = True
                if value is not MISSING:
                    _default(item, value)
                    defaults[path] = value
                items[path] = item
            if len(items) > 512:
                raise TypeError(f"{name}: use at most 512 inputs.")
            continue
        item, markers[name] = _read_type(name, hint)
        item["required"] = required
        if parameter is None or parameter.kind is parameter.KEYWORD_ONLY:
            item["by_name"] = True
        if _hide_default(name):
            item["sensitive"] = True
        if not required:
            if parameter is None:
                item["omitted"] = True
            else:
                _default(item, parameter.default)
        items[name] = item
    if providers:
        raise TypeError("Bind providers to private parameters.")
    if (
        set(_required(function))
        != {
            name
            for name, item in items.items()
            if item["required"] and "omitted" not in item and "." not in name
        }
        | whole
        and not function.__code__.co_flags & 0x08
    ):
        raise TypeError("Use a function whose signature was not replaced.")
    rules, guarantees = _rules(function, items, records)
    result = None
    if stream:
        from collections.abc import AsyncIterator

        from ._check import _defaults, _sound
        from ._json_schema import result as schema
        from ._public import publisher

        if guarantees:
            raise ValueError("A stream has no single result for hug.ensure.")
        for name, value in (_defaults(function) | defaults).items():
            _sound(items[name], value)

        hint = hints.get("return")
        item = item_type(hint)
        if (get_origin(hint) is AsyncIterator) != inspect.isasyncgenfunction(function):
            raise TypeError("Match the iterator to the generator.")
        event = get_origin(item) is ServerSentEvent
        if event:
            (item,) = get_args(item)
        if item is ServerSentEvent or event and item is bytes:
            raise TypeError("Declare ServerSentEvent[T] with a JSON data type.")
        if item is not bytes:
            publisher(item)
        result = {
            "kind": "stream",
            "event": event,
            "items": {"type": "string", "format": "binary"}
            if item is bytes
            else schema(item),
        }
    elif hints.get("return", NoneType) is not NoneType:
        result, found = _result(hints["return"])
        if found:
            markers["return"] = found
    examples = function.__dict__.get("__hug_examples__", ())
    for case in examples:
        if not items.keys() >= {*case.inputs, *([case.field] if case.field else ())}:
            raise ValueError("Use the function's own parameter names in hug.example.")
    doc = inspect.cleandoc((function.__doc__ or "").partition("\f")[0])
    fallback = sections(doc)
    for name, item in items.items():
        if item.get("sensitive"):
            item.pop("help", None)
            item.pop("item_help", None)
        elif name in fallback:
            item.setdefault("help", fallback[name])
    description = {
        "hug": FORMAT,
        "function": f"{function.__module__}:{function.__qualname__}",
        "text": doc,
        "inputs": list(items.values()),
        "rules": rules,
        "guarantees": guarantees,
        "examples": [case.describe() for case in examples],
        "result": result,
    }
    if text := help_text(hints.get("return")) or fallback.get("return"):
        description["return_description"] = text
        if result is not None:
            result["help"] = text
    if said := function.__dict__.get("__hug_action__"):
        # Unstated stays unstated, so a reader never takes a guess for a fact.
        description["action"] = {"kind": said[0]}
        if said[1]:
            description["action"]["confirm"] = said[1]
    return description, markers, records, defaults


def describe(
    function: Callable[..., Any], *, provide: dict[str, Callable[[], Any]] | None = None
) -> dict[str, Any]:
    """Say what a function means as plain data that JSON can hold."""
    if inspect.isgeneratorfunction(function) or inspect.isasyncgenfunction(function):
        return _plan(plain(function, stream=True), provide, True)[0]
    return prepare(function, provide=provide).description
