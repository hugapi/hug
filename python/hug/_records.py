"""Compile dataclass inputs without constructing them or running factories."""

import inspect
from dataclasses import MISSING, fields, is_dataclass

from ._invariants import evaluate, record_requirements
from ._projection import _public_hints
from ._signatures import shape


def describe(cls, path, scalar_fields, converters, records, parents=()):
    if cls in parents or len(parents) >= 16:
        raise ValueError(f"{path}: recursive or excessively deep input record")
    if not cls.__dataclass_params__.init:
        raise ValueError(f"{path}: expected a dataclass with an initializer")

    if len(records) >= 512:
        raise ValueError(f"{path}: at most 512 nested records")
    members = []
    scalars = set()
    declared = [f for f in fields(cls) if f.init]
    for field in declared:
        if (
            field.name.startswith("_")
            and field.default is MISSING
            and field.default_factory is MISSING
        ):
            raise ValueError(f"{path}: private constructor fields need defaults")
    selected = {f.name for f in declared if not f.name.startswith("_")}
    if not selected:
        raise ValueError(f"{path}: expected public constructor fields")
    try:
        constructor = shape(cls)
        constructor.bind(**dict.fromkeys(selected))
        required = {
            f.name
            for f in declared
            if f.name in selected
            and f.default is MISSING
            and f.default_factory is MISSING
        }
        constructor.bind(**dict.fromkeys(required))
    except (ValueError, TypeError):
        raise ValueError(f"{path}: unsupported dataclass constructor") from None
    hints = dict(_public_hints(cls, path, selected))
    for field in declared:
        name = field.name
        if name not in selected:
            continue
        key = f"{path}.{name}"
        members.append((name, key))
        hint = hints[name]
        factory = field.default_factory
        if factory is list and hint == list[str]:
            # This empty list describes omission only. Python allocates a
            # new list per construction and never receives our plan default.
            yield (key, "strings", [], [], True, False, False)
            continue
        if isinstance(hint, type) and is_dataclass(hint):
            if field.default is not MISSING or (
                factory is not MISSING and factory is not hint
            ):
                raise ValueError(
                    f"{key}: make the nested record required or use its own class as default_factory"
                )
            if factory is hint:
                try:
                    shape(hint).bind()
                except (TypeError, ValueError):
                    raise ValueError(
                        f"{key}: give every nested input a default or omit default_factory"
                    ) from None
            yield from describe(
                hint, key, scalar_fields, converters, records, (*parents, cls)
            )
            continue
        if factory is not MISSING:
            raise ValueError(
                f"{key}: use a plain default, default_factory=list on list[str], "
                "or init=False for a generated field"
            )

        parameter = inspect.Parameter(
            name,
            inspect.Parameter.KEYWORD_ONLY,
            annotation=hint,
            default=inspect.Parameter.empty
            if field.default is MISSING
            else field.default,
        )
        leaf = {}
        try:
            _, *description = next(
                scalar_fields(inspect.Signature([parameter]), {}, leaf)
            )
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{path}.{exc}") from None
        if name in leaf:
            converters[key] = leaf[name]
        if description[0] not in ("strings", "file"):
            scalars.add(name)
        yield (key, *description)
    # Children precede parents. Each constructor consumes only its own fields.
    rules = record_requirements(cls, scalars)
    defaults = (
        {
            f.name: f.default
            for f in declared
            if f.name in scalars and f.default is not MISSING
        }
        if rules
        else None
    )
    records.append((path, cls, members, rules, defaults))


def construct(records, values):
    # Check every dotted input before *any* constructor or factory runs.
    for path, _, members, rules, defaults in records:
        if rules:
            submitted = defaults.copy()
            submitted.update(
                (name, values[key]) for name, key in members if key in values
            )
            evaluate(rules, submitted.__getitem__, path + ".")
    for path, cls, members, _, _ in records:
        values[path] = cls(
            **{k: values.pop(key) for k, key in members if key in values}
        )
