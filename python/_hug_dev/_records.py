"""Compile dataclass inputs without constructing them or running factories."""

import inspect
from dataclasses import MISSING, fields, is_dataclass
from typing import get_args, get_origin

from hug._check import evaluate
from hug._errors import InputError
from hug._prose import help_text, is_text_list, without_help
from hug._record import _plain_fields
from hug._rules import Duration

from ._invariants import control_rules
from ._projection import _public_hints
from ._record_rules import record_requirements
from ._references import InputFields, Reference
from ._signatures import _hide_default, shape


def row_type(hint, path=None, item_descriptions=None):
    if get_origin(hint) is list and len(args := get_args(hint)) == 1:
        item = args[0] if path is None else without_help(args[0])
        if isinstance(item, type) and is_dataclass(item):
            if path is not None:
                text = help_text(args[0], path)
                if text and item_descriptions is not None and not _hide_default(path):
                    item_descriptions[path] = text
            return item
    return None


class Rows:
    """One scalar plan shared by the whole ordered list."""

    def __init__(self, cls, path, scalar_fields):
        self.path = path
        self.cls = cls
        self.converters = {}
        records = []
        fields = list(
            describe(cls, "", scalar_fields, self.converters, records, row=path)
        )
        _, _, _, self.rules, self.defaults = records[0]
        self.fields = InputFields(
            fields, {}, tuple(names for _, names, _, _ in self.rules)
        )
        self.fields.available, self.fields.requirements = control_rules(
            cls, records, fields
        )
        self.fields.durations = {}
        for name, convert in list(self.converters.items()):
            if isinstance(convert, Duration):
                self.fields.durations[name] = convert.unit
                del self.converters[name]
            elif isinstance(convert, Reference):
                raise TypeError(f"{path}[].{name}: references need a separate form")

    def validate(self, items):
        for index, row in enumerate(items):
            for name, convert in self.converters.items():
                if row.get(name) is not None:
                    try:
                        row[name] = convert(row[name])
                    except InputError as exc:
                        raise InputError(
                            f"{self.path}[{index}].{name}", exc.message
                        ) from None
            if self.rules:
                submitted = {**self.defaults, **row}
                evaluate(self.rules, submitted.__getitem__, f"{self.path}[{index}].")


def describe(
    cls,
    path,
    scalar_fields,
    converters,
    records,
    parents=(),
    *,
    row=None,
    descriptions=None,
    item_descriptions=None,
):
    location = f"{row}[]" if row else path
    if cls in parents or len(parents) >= 16:
        raise ValueError(f"{location}: recursive or excessively deep input record")
    if not cls.__dataclass_params__.init:
        raise ValueError(f"{location}: expected a dataclass with an initializer")

    if len(records) >= 512:
        raise ValueError(f"{location}: at most 512 nested records")
    members = []
    scalars = set()
    _plain_fields(cls, (f.name for f in fields(cls)))
    for field in fields(cls):
        if field.default_factory is not MISSING and not callable(field.default_factory):
            raise ValueError(f"{location}: default_factory requires a callable")
    declared = [f for f in fields(cls) if f.init]
    for field in declared:
        if (
            field.name.startswith("_")
            and field.default is MISSING
            and field.default_factory is MISSING
        ):
            raise ValueError(f"{location}: private constructor fields need defaults")
    selected = {f.name for f in declared if not f.name.startswith("_")}
    if row and len(selected) > 16:
        raise ValueError(f"{row}: use at most 16 public scalar fields per row")
    if not selected:
        raise ValueError(f"{location}: expected public constructor fields")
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
        raise ValueError(f"{location}: unsupported dataclass constructor") from None
    hints = dict(_public_hints(cls, location, selected))
    for field in declared:
        name = field.name
        if name not in selected:
            continue
        key = f"{path}.{name}" if path else name
        members.append((name, key))
        hint = hints[name]
        factory = field.default_factory
        bare = without_help(hint)
        item = row_type(bare, key, item_descriptions)
        if row and (
            _hide_default(name) or item or is_dataclass(bare) or is_text_list(bare)
        ):
            raise ValueError(f"{row}[].{name}: use a public nonsensitive scalar field")
        if item:
            text = help_text(hint, key)
            if text and descriptions is not None and not _hide_default(key):
                descriptions[key] = text
            if field.default is not MISSING or (
                factory is not MISSING and factory is not list
            ):
                raise ValueError(f"{key}: use a required list or default_factory=list")
            rows = converters[key] = Rows(item, key, scalar_fields)
            yield (
                key,
                "records",
                rows.fields,
                [] if factory is list else None,
                True,
                False,
                factory is MISSING,
            )
            continue
        if isinstance(bare, type) and is_dataclass(bare):
            help_text(hint, key)
            hint = bare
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
                hint,
                key,
                scalar_fields,
                converters,
                records,
                (*parents, cls),
                descriptions=descriptions,
                item_descriptions=item_descriptions,
            )
            continue
        empty_list = factory is list and is_text_list(bare)
        if factory is not MISSING and not empty_list:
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
                scalar_fields(
                    inspect.Signature([parameter]),
                    {},
                    leaf,
                    field_path=f"{row}.{key}" if row else key,
                )
            )
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{location}.{exc}") from None
        if row and description[0] in (
            "strings",
            "integers",
            "floats",
            "booleans",
            "file",
        ):
            raise ValueError(f"{row}[].{name}: use a public scalar field")
        if empty_list:
            # Describe omission only. Python still allocates the list per instance.
            yield (key, "strings", [], [], True, False, False)
            continue
        if name in leaf:
            converters[key] = leaf[name]
        if description[0] not in ("strings", "integers", "floats", "booleans", "file"):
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


def construct(records, values, repeated=()):
    for rows in repeated:
        if rows.path in values:
            rows.validate(values[rows.path])
    # Check every dotted input before *any* constructor or factory runs.
    for path, _, members, rules, defaults in records:
        if rules:
            submitted = defaults.copy()
            submitted.update(
                (name, values[key]) for name, key in members if key in values
            )
            evaluate(rules, submitted.__getitem__, path + ".")
    for rows in repeated:
        if rows.path in values:
            values[rows.path] = [rows.cls(**row) for row in values[rows.path]]
    for path, cls, members, _, _ in records:
        values[path] = cls(
            **{k: values.pop(key) for k, key in members if key in values}
        )
