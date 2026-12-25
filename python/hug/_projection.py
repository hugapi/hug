"""Project trusted Python results onto the public data contract (HOPE 317)."""

import inspect
import math
import sys
from dataclasses import fields, is_dataclass
from types import MemberDescriptorType, NoneType, SimpleNamespace, UnionType
from typing import Annotated, Any, Union, get_args, get_origin, get_type_hints


class ProjectionError(ValueError):
    """Safe result diagnostic containing a location but no response data."""


def _scalar(value, kind, path):
    if kind is int and not -(2**63) <= value < 2**63:
        raise ProjectionError(f"{path}: expected a signed 64-bit integer")
    if kind is float and not math.isfinite(value):
        raise ProjectionError(f"{path}: expected a finite number")
    if kind is str and not value.isascii():
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ProjectionError(f"{path}: expected valid Unicode text") from None
    return value


def _read(record, name, path):
    # Never run a getter, including one introduced by a subclass. A real
    # __slots__ field has a native member descriptor instead of a dict entry.
    try:
        raw = inspect.getattr_static(record, name)
        if type(raw) is MemberDescriptorType:
            return raw.__get__(record)
        return raw
    except AttributeError:
        raise ProjectionError(f"{path}: missing declared field") from None


def _public_hints(cls, path):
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
        if field.name.startswith("_"):
            continue
        owner = owners[field]
        annotation = SimpleNamespace(__annotations__={field.name: field.type})
        try:
            hints = get_type_hints(
                annotation, vars(sys.modules[owner.__module__]), vars(owner)
            )
        except (NameError, TypeError, KeyError, SyntaxError):
            raise ProjectionError(
                f"{path}.{field.name}: cannot resolve annotation"
            ) from None
        yield field.name, hints[field.name]


def compile_result(annotation):
    """Compile one trusted runtime annotation into a reusable result filter.

    The return value accepts one result. Each invocation owns its cycle
    detection state so sharing a child across siblings or requests is safe.
    """
    dynamic_records = {}

    def record_plan(cls, path, records):
        if cls in records:
            return records[cls]

        public = {}

        def record(value, location, active):
            if not issubclass(type(value), cls):
                raise ProjectionError(f"{location}: expected the declared record")
            result = {}
            for name, project in public.items():
                child = f"{location}.{name}"
                result[name] = project(_read(value, name, child), child, active)
            return result

        # Register before descending to support recursive record annotations.
        records[cls] = guarded(record)
        for name, hint in _public_hints(cls, path):
            public[name] = build(hint, f"{path}.{name}", records)
        return records[cls]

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

    def build(hint, path, records):
        if hint is inspect.Signature.empty or hint is Any:
            return dynamic
        if hint is None:
            hint = NoneType
        origin = get_origin(hint)
        args = get_args(hint)
        if origin is Annotated:
            return build(args[0], path, records)
        if origin in (Union, UnionType) and len(args) == 2 and NoneType in args:
            item = build(next(t for t in args if t is not NoneType), path, records)
            return lambda v, p, a: None if v is None else item(v, p, a)
        kind = origin or hint
        if kind in (NoneType, bool, int, float, str):

            def scalar(value, location, active):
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
        if kind in (list, tuple):
            if kind is list and len(args) > 1:
                raise ProjectionError(f"{path}: use list[T] with one item type")
            if kind is tuple and args and not (len(args) == 2 and args[1] is Ellipsis):
                raise ProjectionError(
                    f"{path}: use a homogeneous tuple[T, ...] or list[T]"
                )
            item = build(args[0], path + "[]", records) if args else dynamic

            @guarded
            def sequence(value, location, active):
                if type(value) is not kind:
                    raise ProjectionError(f"{location}: expected {kind.__name__}")
                return [
                    item(child, f"{location}[{i}]", active)
                    for i, child in enumerate(value)
                ]

            return sequence
        if isinstance(hint, type) and is_dataclass(hint):
            return record_plan(hint, path, records)
        raise ProjectionError(f"{path}: use a plain dataclass, list, dict or scalar")

    containers = {kind: build(kind, "result", {}) for kind in (list, tuple, dict)}
    project = build(annotation, "result", {})
    return lambda value: project(value, "result", set())
