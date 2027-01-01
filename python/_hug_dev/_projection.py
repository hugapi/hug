"""Project trusted Python results onto the public data contract (HOPE 317)."""

import inspect
import math
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import fields, is_dataclass
from datetime import date, datetime, time
from enum import EnumType
from types import (
    BuiltinMethodType,
    MemberDescriptorType,
    NoneType,
    SimpleNamespace,
    UnionType,
)
from typing import Annotated, Any, Literal, Union, get_args, get_origin, get_type_hints

from hug._check import GuaranteeError

from ._components import Page
from ._models import is_model, public_fields, wire_name


class ProjectionError(GuaranteeError, ValueError):
    """Safe result diagnostic containing a location but no response data."""


class _NonFinite(ProjectionError):
    """A numeric result cannot cross a JSON boundary."""


def _scalar(value, kind, path):
    if kind is int and not -(2**63) <= value < 2**63:
        raise ProjectionError(f"{path}: expected a signed 64-bit integer")
    if kind is float and not math.isfinite(value):
        raise _NonFinite(f"{path}: expected a finite number")
    if kind is str and not value.isascii():
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ProjectionError(f"{path}: expected valid Unicode text") from None
    return value


def _check_field(cls, name, value, path):
    """Reject Python accessors and slots remapped from another field."""
    if type(value) is MemberDescriptorType:
        if value.__name__ != name or not any(
            value.__objclass__ is base for base in cls.__mro__
        ):
            raise ProjectionError(f"{path}: aliased slot")
        return
    # Identity checks avoid running a custom metaclass equality operator.
    kind = type(value)
    if kind is str or kind is int or kind is bool or kind is float or value is None:
        return
    for base in kind.__mro__:
        namespace = vars(base)
        if (
            "__get__" in namespace
            or "__set__" in namespace
            or "__delete__" in namespace
        ):
            raise ProjectionError(
                f"{path}: use a plain dataclass field instead of a descriptor"
            )


def _plain_fields(cls, names):
    """Check before binding and before restoring snapshots through a class."""
    namespaces = [vars(base) for base in cls.__mro__]
    for name in names:
        for namespace in namespaces:
            if name in namespace:
                _check_field(
                    cls,
                    name,
                    namespace[name],
                    "record" if name.startswith("_") else f"record.{name}",
                )
                break


def _read(record, name, path):
    # Never run a getter, including one introduced by a subclass. A real
    # __slots__ field has a native member descriptor instead of a dict entry.
    try:
        raw = inspect.getattr_static(record, name)
        _check_field(type(record), name, raw, path)
        if type(raw) is MemberDescriptorType:
            return raw.__get__(record)
        return raw
    except AttributeError:
        raise ProjectionError(f"{path}: missing declared field") from None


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


def _public_hints(cls, path, selection):
    if is_model(cls):
        for name, hint in public_fields(cls).items():
            if selection is None or name in selection:
                yield name, hint
        return
    # get_type_hints(cls) would also evaluate private annotations, even
    # ones that exist only for a type checker. Resolve only public fields
    # using the module of their declaring class, including inherited ones.
    owners = {
        field: base
        for base in cls.__mro__
        if is_dataclass(base)
        for field in fields(base)
    }
    for field in fields(cls):
        if field.name.startswith("_") or (
            selection is not None and field.name not in selection
        ):
            continue
        cache = _resolved.get()
        if cache is not None and field in cache:
            yield field.name, cache[field]
            continue
        owner = owners[field]
        annotation = SimpleNamespace(__annotations__={field.name: field.type})
        try:
            hints = get_type_hints(
                annotation,
                vars(sys.modules[owner.__module__]),
                vars(owner),
                include_extras=True,
            )
        except (NameError, TypeError, KeyError, SyntaxError):
            raise ProjectionError(
                f"{path}.{field.name}: cannot resolve annotation"
            ) from None
        if cache is not None:
            cache[field] = hints[field.name]
        yield field.name, hints[field.name]


def _selection(annotation, include):
    if include is None:
        return None
    if type(include) not in (list, tuple) or any(
        type(name) is not str for name in include
    ):
        raise ProjectionError("result: include must be a list of public field names")
    record = annotation
    if get_origin(record) is list and len(get_args(record)) == 1:
        record = get_args(record)[0]
    if is_model(record):
        names = public_fields(record)
    elif isinstance(record, type) and is_dataclass(record):
        names = (field.name for field in fields(record))
    else:
        raise ProjectionError(
            "result: include requires a declared dataclass, model or list of records"
        )
    if any(name.startswith("_") for name in include):
        raise ProjectionError("result: include cannot select private fields")
    selected = frozenset(include)
    if len(selected) != len(include):
        raise ProjectionError("result: duplicate field in include")
    if selected.difference(names):
        raise ProjectionError("result: unknown field in include")
    return selected


def compile_result(
    annotation,
    include=None,
    *,
    local_datetime=False,
    declared_local_datetime=False,
    structural=False,
    exclude_unset=False,
):
    """Compile one trusted runtime annotation into a reusable result filter.

    The return value accepts one result. Each invocation owns its cycle
    detection state so sharing a child across siblings or requests is safe.
    """
    from .types import result_type

    annotation = result_type(annotation)
    dynamic_records = {}

    def record_plan(cls, path, records, selection=None):
        # A nested record of the same class has its own public shape.
        key = cls, selection
        if key in records:
            return records[key]

        public = {}
        defaults = {}
        omit_unset = exclude_unset
        if structural and is_model(cls) and hasattr(cls, "model_fields"):
            # Only declared defaults. Never run factories, serializers or validation hooks.
            defaults = {
                name: info
                for name, info in cls.model_fields.items()
                if not info.is_required()
            }

        def record(value, location, active):
            source = type(value)
            mapping = structural and source is dict
            allowed = None
            if structural and is_model(source):
                allowed = public_fields(source)
            elif structural and is_dataclass(source):
                allowed = {field.name for field in fields(source)}
            elif not mapping and not issubclass(source, cls):
                raise ProjectionError(f"{location}: expected the declared record")
            result = {}
            for wire, (name, project) in public.items():
                child = f"{location}.{name}"
                if name in defaults:
                    if mapping and name not in value:
                        if omit_unset:
                            continue
                        info = defaults[name]
                        if info.default_factory is None:
                            result[wire] = project(info.default, child, active)
                            continue
                    elif (
                        omit_unset
                        and isinstance(value, cls)
                        and name not in _read(value, "__pydantic_fields_set__", child)
                    ):
                        continue
                if (allowed is not None and name not in allowed) or (
                    mapping and name not in value
                ):
                    raise ProjectionError(f"{child}: missing declared field")
                item = value[name] if mapping else _read(value, name, child)
                result[wire] = project(item, child, active)
            return result

        # Register before descending to support recursive record annotations.
        records[key] = guarded(record)
        for name, hint in _public_hints(cls, path, selection):
            wire = wire_name(cls, name)
            if wire in public:
                raise ProjectionError(f"{path}.{name}: duplicate serialization alias")
            public[wire] = name, build(hint, f"{path}.{name}", records)
        return records[key]

    def guarded(project):
        def check(value, path, active):
            key = id(value)
            if key in active:
                raise ProjectionError(f"{path}: cycle in result")
            if len(active) >= 64:
                raise ProjectionError(f"{path}: result nesting exceeds 64 levels")
            active.add(key)
            try:
                return project(value, path, active)
            finally:
                active.remove(key)

        return check

    def dynamic(value, path, active):
        kind = type(value)
        if (
            kind is NoneType
            or kind is bool
            or kind is int
            or kind is float
            or kind is str
        ):
            return _scalar(value, kind, path)
        if kind is list or kind is tuple or kind is dict:
            return containers[kind](value, path, active)
        if kind is datetime:
            return timestamp(value, path, active)
        if kind is Page:
            return page(value, path, active)
        if isinstance(kind, EnumType):
            return build(kind, path, {})(value, path, active)
        if is_dataclass(kind):
            plan = dynamic_records.get(kind)
            if plan is None:
                # Only share a complete plan. A failed compilation can leave
                # unfinished recursive records in its temporary lookup.
                plan = record_plan(kind, path, {})
                if len(dynamic_records) >= 128:
                    dynamic_records.clear()
                dynamic_records[kind] = plan
            return plan(value, path, active)
        raise ProjectionError(f"{path}: convert unsupported result to plain data")

    def timestamp(value, path, active, *, declared=False):
        # Preserve local form times without inventing a timezone.
        if type(value) is not datetime or (
            not (local_datetime or (declared and declared_local_datetime))
            and value.utcoffset() is None
        ):
            raise ProjectionError(f"{path}: expected an aware datetime")
        return value.isoformat()

    @guarded
    def page(value, path, active):
        return {
            "items": dynamic(value.items, path + ".items", active),
            "next_cursor": dynamic(value.next_cursor, path + ".next_cursor", active),
        }

    def build(hint, path, records, selection=None):
        from ._invariants import normalize_optional
        from ._marshmallow import is_schema, result

        hint = normalize_optional(hint)

        if is_schema(hint):
            return result(hint)
        if hint is inspect.Signature.empty or hint is Any:
            return dynamic
        if hint is None:
            hint = NoneType
        origin = get_origin(hint)
        args = get_args(hint)
        if isinstance(hint, EnumType):
            from ._enums import Choices

            try:
                members = Choices(hint, path)
            except ValueError as exc:
                raise ProjectionError(str(exc)) from None
            for label in members.members:
                _scalar(label, str, path)

            def enum_value(value, location, active):
                try:
                    return members.encode(value)
                except ValueError:
                    raise ProjectionError(
                        f"{location}: expected a declared Enum member"
                    ) from None

            return enum_value
        from datetime import timedelta

        from ._models import array_limits, root_model

        if root_model(hint):
            child = build(public_fields(hint)["root"], path, records)

            def root(value, location, active):
                if isinstance(value, hint):
                    value = _read(value, "root", location)
                elif not structural:
                    raise ProjectionError(f"{location}: expected a root model")
                return child(value, location, active)

            return root
        if hint is timedelta:
            try:
                from pydantic import TypeAdapter
            except ImportError:
                raise ProjectionError(
                    f"{path}: install Pydantic for duration results"
                ) from None
            adapter = TypeAdapter(timedelta)

            def duration(value, location, active):
                if type(value) is not timedelta:
                    raise ProjectionError(f"{location}: expected a duration")
                return adapter.dump_python(value, mode="json")

            return duration
        if origin in (Union, UnionType) and not (len(args) == 2 and NoneType in args):
            variants = [build(a, path, records) for a in args]

            def union(value, location, active):
                # Use the nearest declared class in Python's resolution order.
                # A failed constraint on that class must not fall back to a
                # less specific projection.
                for cls in type(value).__mro__:
                    for hint, variant in zip(args, variants, strict=True):
                        if cls is hint:
                            return variant(value, location, active)
                matches = []
                for variant in variants:
                    try:
                        result = variant(value, location, active)
                    except ProjectionError:
                        continue
                    if not structural or type(value) is not dict:
                        return result
                    matches.append(result)
                if matches:
                    # A structural mapping has no runtime model type. Only
                    # select a unique most-specific projection.
                    if all(type(item) is dict for item in matches):
                        matches = [
                            item
                            for item in matches
                            if not any(item.keys() < other.keys() for other in matches)
                        ]
                    if len(matches) == 1:
                        return matches[0]
                    raise ProjectionError(f"{location}: ambiguous result variants")
                raise ProjectionError(f"{location}: no matching result variant")

            return union
        if origin is Literal and args and all(type(a) is bool for a in args):

            def boolean_choice(value, location, active):
                if type(value) is not bool or value not in args:
                    raise ProjectionError(f"{location}: expected boolean choice")
                return value

            return boolean_choice
        if origin is Literal and all(type(a) is int for a in args):

            def integer_choice(value, location, active):
                if type(value) is not int or value not in args:
                    raise ProjectionError(f"{location}: expected integer choice")
                return _scalar(value, int, location)

            return integer_choice
        if origin is Literal:
            if not args or not all(type(option) is str for option in args):
                raise ProjectionError(f"{path}: use string Literal choices")
            choices = frozenset(_scalar(option, str, path) for option in args)

            def choice(value, location, active):
                if type(value) is not str or value not in choices:
                    raise ProjectionError(
                        f"{location}: expected a declared text choice"
                    )
                return value

            return choice
        if origin is Annotated:
            from ._invariants import bounds

            item = build(args[0], path, records)
            if get_origin(args[0]) in (list, set):
                limits = array_limits(args[1:])

                def collection(value, location, active):
                    output = item(value, location, active)
                    if len(output) < limits.get("minItems", 0) or len(
                        output
                    ) > limits.get("maxItems", len(output)):
                        raise ProjectionError(f"{location}: invalid collection length")
                    return output

                return collection
            rule = bounds(args[0], args[1:], path)
            if not rule:
                return item
            compiled = rule[0]

            def guaranteed(value, location, active):
                result = item(value, location, active)
                if not compiled.accepts(result):
                    raise ProjectionError(
                        f"{location}: output guarantee failed. Check the outcome before retrying."
                    )
                return result

            return guaranteed
        if origin in (Union, UnionType) and len(args) == 2 and NoneType in args:
            item = build(next(t for t in args if t is not NoneType), path, records)
            return lambda v, p, a: None if v is None else item(v, p, a)
        kind = origin or hint
        from decimal import Decimal
        from pathlib import Path
        from uuid import UUID

        if kind in (UUID, Decimal, Path):

            def encoded(value, location, active):
                if (
                    type(value) is not (type(Path()) if kind is Path else kind)
                    or kind is Decimal
                    and not value.is_finite()
                ):
                    raise ProjectionError(f"{location}: expected {kind.__name__}")
                return str(value)

            return encoded
        if kind is datetime:
            return lambda value, path, active: timestamp(
                value, path, active, declared=True
            )
        if kind is date or kind is time:
            # An instant, a calendar day and a wall clock have distinct wire
            # formats. datetime subclasses date, so isinstance would widen it.
            def temporal(value, location, active):
                if type(value) is not kind or (
                    kind is time and (value.tzinfo is not None or value.fold)
                ):
                    raise ProjectionError(
                        f"{location}: expected a local {kind.__name__}"
                    )
                return value.isoformat()

            return temporal
        if kind is Page:
            item = build(args[0], path + ".items[]", records) if args else dynamic

            @guarded
            def typed_page(value, path, active):
                if type(value) is not Page:
                    raise ProjectionError(f"{path}: expected Page")
                return {
                    "items": [
                        item(v, f"{path}.items[{i}]", active)
                        for i, v in enumerate(value.items)
                    ],
                    "next_cursor": dynamic(
                        value.next_cursor, path + ".next_cursor", active
                    ),
                }

            return typed_page
        if kind in (NoneType, bool, int, float, str):

            def scalar(value, location, active):
                if kind is float and type(value) is int:
                    # A whole number is a float in Python's own type rules.
                    try:
                        value = float(value)
                    except OverflowError:
                        raise ProjectionError(
                            f"{location}: the number is too large for a float"
                        ) from None
                if type(value) is not kind:
                    raise ProjectionError(f"{location}: expected {kind.__name__}")
                return _scalar(value, kind, location)

            return scalar
        if kind is dict:
            if args and (len(args) != 2 or args[0] is not str):
                raise ProjectionError(f"{path}: use dict[str, T] with string keys")
            item = build(args[1], path + "[]", records) if args else dynamic

            @guarded
            def mapping(value, location, active):
                if type(value) is not dict:
                    raise ProjectionError(f"{location}: expected dict")
                result = {}
                for index, (key, child) in enumerate(value.items()):
                    # A user-provided key can itself contain sensitive text.
                    entry = f"{location}[{index}]"
                    if type(key) is not str:
                        raise ProjectionError(f"{entry}: expected a string key")
                    if not key.startswith("_"):
                        _scalar(key, str, entry)
                        result[key] = item(child, entry, active)
                return result

            return mapping
        if (
            origin is tuple
            and getattr(hint, "__args__", None) is not None
            and not (len(args) == 2 and args[1] is Ellipsis)
        ):
            positions = [
                build(child, f"{path}[{i}]", records) for i, child in enumerate(args)
            ]

            @guarded
            def fixed_tuple(value, location, active):
                if type(value) is not tuple or len(value) != len(positions):
                    raise ProjectionError(
                        f"{location}: expected tuple of length {len(positions)}"
                    )
                return [
                    project(value[i], f"{location}[{i}]", active)
                    for i, project in enumerate(positions)
                ]

            return fixed_tuple
        if kind in (list, tuple, set):
            if kind is list and len(args) > 1:
                raise ProjectionError(f"{path}: use list[T] with one item type")
            item = build(args[0], path + "[]", records, selection) if args else dynamic

            @guarded
            def sequence(value, location, active):
                if type(value) is not kind:
                    raise ProjectionError(f"{location}: expected {kind.__name__}")
                return [
                    item(child, f"{location}[{i}]", active)
                    for i, child in enumerate(value)
                ]

            return sequence
        if isinstance(hint, type) and (is_dataclass(hint) or is_model(hint)):
            return record_plan(hint, path, records, selection)
        if (
            hint is sys.modules["datetime"]
            or type(hint) is datetime
            or (type(hint) is BuiltinMethodType and hint.__self__ is datetime)
        ):
            raise ProjectionError(
                f"{path}: annotate with the datetime class and assign the timestamp separately"
            )
        raise ProjectionError(f"{path}: use a plain dataclass, list, dict or scalar")

    containers = {kind: build(kind, "result", {}) for kind in (list, tuple, dict)}
    project = build(annotation, "result", {}, _selection(annotation, include))
    return lambda value: project(value, "result", set())
