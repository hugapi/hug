"""Trusted console entry points and their in-process test runner."""

import inspect
import io
import json
import math
import os
import re
import sys
from collections.abc import Mapping, Sequence
from contextlib import (
    chdir,
    contextmanager,
    nullcontext,
    redirect_stderr,
    redirect_stdout,
)
from dataclasses import dataclass, field, replace
from dataclasses import fields as dataclass_fields
from enum import EnumType
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from types import UnionType
from typing import Annotated, Any, Literal, Never, Union, get_args, get_origin

from hug._check import _integer as parse_integer
from hug._rules import Range

from . import _help_layout, _native, console
from ._argument import (
    _PYDANTIC_DATETIME,
    Argument,
    ArgumentPlan,
    Option,
    OptionPlan,
    _Count,
    _env_names,
    _Parser,
    _suggestion_inputs,
    settled,
)
from ._async import AsyncBridge
from ._command_files import _Files, _Mode
from ._lifespan import registered, resources
from ._local_calls import asking, stated
from ._registry import UNSET, _check_status
from ._signatures import _hide_default, shape, signature

_INF = float("inf")


def _clamp(value, limits):
    if isinstance(value, list):
        return [_clamp(item, limits) for item in value]
    low, high = limits
    if low is not None and value < low:
        return type(value)(low)
    if high is not None and value > high:
        return type(value)(high)
    return value


@dataclass(frozen=True, slots=True)
class _Positional(OptionPlan):
    suggest_files: bool = False
    sources: tuple[str, ...] = ()
    passthrough: bool = False


class UsageError(ValueError):
    """A public command usage diagnostic captured without a traceback."""


class UnknownOption(UsageError):
    """A rejected switch, without an attached argument."""

    def __init__(self, option_name: str, message: str):
        super().__init__(message)
        self.option_name = option_name


class ParameterConflict(UsageError):
    """Incompatible CLI declarations. Only store names and public marker types."""

    def __init__(
        self, parameter: str, code: str, markers: tuple[type, ...], message: str
    ):
        super().__init__(message)
        self.parameter = parameter
        self.code = code
        self.markers = markers


class _Usage(ValueError):
    detail: console.MissingParameter | UsageError | None = None


def _unknown(option, message):
    error = _Usage(message)
    error.detail = UnknownOption(
        console._diagnostic(option), console._diagnostic(message)
    )
    return error


class _Rejected(_Usage):
    """A check explicitly rejected the value, so a prompt can ask again."""


def _conflict(parameter, code, message, *markers):
    # The public error is never raised. Keep the plan and private defaults
    # out of the traceback returned to the caller.
    kinds = tuple(
        Argument if isinstance(marker, (Argument, ArgumentPlan)) else Option
        for marker in markers
        if isinstance(marker, (Argument, Option, ArgumentPlan, OptionPlan))
    )
    failure = _Usage(f"{parameter}: {message}")
    failure.detail = ParameterConflict(parameter, code, kinds, str(failure))
    return failure


def _named(kind, keyword, nullable, required, option):
    return not isinstance(option, _Positional) and (
        keyword
        or not required
        or nullable
        or kind in ("strings", "integers", "floats", "booleans", "records")
    )


def _flag(key, option):
    if option and not option.positive:
        return option.negative_names[0]
    if option and option.names:
        return next(
            (word for word in option.names if word.startswith("--")), option.names[0]
        )
    return "--" + key.replace("_", "-")


def _exact_flags(options):
    return {
        key: _flag(key, option)
        for key, option in options.items()
        if option.names or not option.positive
    }


def _literal_parameter(param):
    annotation = param.annotation
    if get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    return get_origin(annotation) is Literal


def _private_input(key, option):
    if _hide_default(key):
        return True
    if option is None:
        return False
    return any(
        _hide_default(name.removeprefix("/").replace("-", "_"))
        for name in (*option.names, *option.aliases, *option.negative_names)
    )


def _public_hint(key, option):
    return not (
        option.hidden
        or option.hide_input
        or option.confirmation
        or not option.show_choices
        or _private_input(key, option)
        or any(
            _hide_default(name.replace("-", "_"))
            for name in (*_env_names(option.env), *getattr(option, "sources", ()))
        )
    )


def _binding_hints(fields, options, entry, conversions):
    """Only public declarations, never a selected source or supplied value."""
    if entry.command_hidden or any(
        section.hidden for section in entry.command_sections
    ):
        return {}
    env_hints = {}
    choice_hints = {}
    for key, kind, choices, _, _, _, required in fields:
        option = options.get(key)
        if option and option.env and option.show_env and _public_hint(key, option):
            env_hints[key] = _env_names(option.env)
        if not required or kind not in ("str", "strings"):
            continue
        conversion = conversions.get(key)
        if isinstance(conversion, _Scalar):
            choices = conversion.choices
        elif isinstance(conversion, _Collection) and conversion.members:
            choices = conversion.members.words
        if choices and _public_hint(key, option or OptionPlan()):
            choice_hints[key] = tuple(choices)
    return {"env_hints": env_hints or None, "choice_hints": choice_hints or None}


def validate_metadata(sig):
    """Parameter options must describe the whole value, including omission."""

    def nested(hint):
        parts = get_args(hint)
        if get_origin(hint) is Annotated:
            return any(
                isinstance(item, (Option, Argument, _Mode)) for item in parts[1:]
            ) or nested(parts[0])
        return any(nested(part) for part in parts)

    for name, param in sig.parameters.items():
        hint = param.annotation
        if get_origin(hint) is Annotated:
            hint = get_args(hint)[0]
        if nested(hint):
            raise _Usage(
                f"{name}: put Option or Argument on the outermost Annotated, "
                "for example Annotated[int | None, hug.Option()]."
            )


def _input_markers(function):
    # functools.wraps may copy all metadata, or just preserve __wrapped__.
    # Honor both forms without applying a copied declaration twice.
    seen = set()
    while function is not None:
        if id(function) in seen:
            raise _Usage("Cyclic command wrapper.")
        seen.add(id(function))
        for declaration in getattr(function, "__hug_cli_inputs__", ()):
            if id(declaration) not in seen:
                seen.add(id(declaration))
                yield declaration
        function = getattr(function, "__wrapped__", None)


def _prints_only(sig, entry):
    """An explicit -> None on a module command leaves stdout to the function."""
    return (
        sig is not None
        and not entry.grouped
        and entry.command_result is None
        and entry.output is None
        and (sig.return_annotation is None or sig.return_annotation is type(None))
    )


def has_command_metadata(sig, function):
    """Explicit CLI parameters opt a module command into named dispatch."""
    validate_metadata(sig)
    return any(_input_markers(function)) or any(
        isinstance(item, (Option, Argument, _Mode))
        for param in sig.parameters.values()
        if get_origin(param.annotation) is Annotated
        for item in get_args(param.annotation)[1:]
    )


@dataclass(frozen=True, slots=True)
class _Scalar:
    """A command-line word with explicit Python validation before setup."""

    annotation: object
    default: object
    label: str
    convert: object = None
    flag: str = ""
    choices: tuple[str, ...] = ()
    choice_default: str | None = None
    parse_default: bool = False
    limit: "_Bounded | None" = None
    path: bool = False
    show_in_errors: bool = False
    default_only: bool = False

    def restore(self, values, key):
        supplied = key in values
        if supplied and self.default_only:
            raise _Usage(
                f"Invalid value for '{self.flag or key}': input is not a valid {self.label}. "
                "Omit this input or declare a parser."
            )
        if not supplied:
            if self.default is inspect.Parameter.empty:
                return
            values[key] = self.default
            if not self.parse_default:
                return
        try:
            if self.convert is not None:
                values[key] = self.convert(values[key])
            else:
                try:
                    from pydantic import TypeAdapter
                except ImportError:
                    raise _Usage(
                        f"{self.flag or key}: install Pydantic 2 for this input."
                    ) from None

                values[key] = TypeAdapter(self.annotation).validate_python(values[key])
        except _Usage:
            raise
        except Exception as error:  # noqa: BLE001 - converter errors can reveal private values
            from datetime import datetime

            label = self.flag or key
            if self.annotation is datetime and self.convert is None:
                raise _Usage(
                    f"Invalid value for '{label}': input should be a valid datetime or date."
                ) from None
            detail = ""
            if supplied and self.show_in_errors:
                if self.choices:
                    raise _invalid_choice(label, values[key], self.choices) from None
                if isinstance(error, console.CommandError):
                    raise _Usage(f"Invalid value for '{label}': {error}") from None
                detail = f" Got {values[key]!r}."
            raise _Usage(
                f"Invalid value for '{label}': expected {self.label}.{detail}"
            ) from None


def _duration(text):
    from datetime import timedelta

    match = re.fullmatch(
        r"([+-]?)([0-9]+):([0-5][0-9]):([0-5][0-9])(?:\.([0-9]{1,6}))?", text
    )
    if not match:
        raise ValueError
    sign, hours, minutes, seconds, fraction = match.groups()
    delta = timedelta(
        hours=int(hours),
        minutes=int(minutes),
        seconds=int(seconds),
        microseconds=int((fraction or "").ljust(6, "0")),
    )
    return -delta if sign == "-" else delta


@dataclass(frozen=True, slots=True)
class _Words:
    """Bind CLI spellings without collapsing equal Python values like 1 and True."""

    words: tuple[str, ...]
    lookup: dict
    folded: bool

    def parse(self, word):
        return self.lookup[word.casefold() if self.folded else word]

    def accepts(self, value):
        return any(
            value is member
            or type(value) is type(member)
            and type(value) in (str, int, bool)
            and value == member
            for member in self.lookup.values()
        )


def _words(annotation, key, folded):
    if isinstance(annotation, EnumType):
        from ._enums import Choices

        members = Choices(annotation, key).members
    elif get_origin(annotation) is Literal:
        values = get_args(annotation)
        if not values or any(type(v) not in (str, int, bool) for v in values):
            raise _Usage(f"{key}: use string, integer or boolean literals.")
        members = {str(v): v for v in values}
        if len(members) != len(values):
            raise _Usage(f"{key}: ambiguous literal spellings.")
    else:
        return None
    if any(not word.isprintable() for word in members):
        raise _Usage(f"{key}: use printable choices.")
    lookup = (
        {word.casefold(): value for word, value in members.items()}
        if folded
        else members
    )
    if len(lookup) != len(members):
        raise _Usage(f"{key}: ambiguous case-insensitive choices.")
    return _Words(tuple(members), lookup, folded)


def _invalid_choice(label, word, choices):
    """Only called for a declared public choice supplied on the command line."""
    return _Usage(
        f"Invalid value for '{label}': {word!r} is not one of {', '.join(map(repr, choices))}."
    )


def _choice_label(words):
    return "|".join(
        word if word and word.isprintable() and "|" not in word else repr(word)
        for word in words
    )


@dataclass(frozen=True, slots=True)
class _Bounded:
    """Reuse the scalar contract when a CLI parser or collection owns the wire type."""

    base: type
    rule: object
    label: str

    def validate(self, value, name):
        try:
            valid = self.rule.accepts(value)
        except OverflowError:
            raise _Usage(
                f"Invalid value for '{name}': expected a signed 64-bit integer."
            ) from None
        if not valid:
            raise _Usage(
                f"Invalid value for '{name}': must be {self.rule.requirement()}."
            )
        return value


def _bounded(annotation, key):
    if get_origin(annotation) is not Annotated:
        return None
    from ._record_rules import bounds

    base, *metadata = get_args(annotation)
    if not isinstance(base, type) or base is bool or not issubclass(base, (int, float)):
        return None
    from hug._prose import help_text

    try:
        help_text(annotation, key)
    except TypeError as exc:
        raise _Usage(str(exc)) from None
    number = int if issubclass(base, int) else float
    result = bounds(number, metadata, key)
    if not result:
        return None
    rule, _, description = result
    return _Bounded(base, rule, _range_help(base.__name__, description))


def _empty_false(word):
    return False if word == "" else _native.command_boolean(word)


def _scalar(param, hint, *, public=False):
    if isinstance(hint, ArgumentPlan) and hint.empty_is_false:
        if (
            param.annotation is not bool
            or hint.formats
            or not hint.case_sensitive
            or (param.default is not param.empty and type(param.default) is not bool)
        ):
            raise _Usage(
                f"{param.name}: use empty_is_false on a plain boolean argument."
            )
        return _Scalar(
            bool,
            param.default,
            "boolean (empty means false)",
            _empty_false,
        )
    if hint and hint.parser is not None:
        target = param.annotation
        metadata = ()
        if get_origin(target) is Annotated:
            target, *metadata = get_args(target)
        optional = (
            get_origin(target) in (Union, UnionType)
            and type(None) in get_args(target)
            and len(get_args(target)) == 2
        )
        if optional:
            target = next(t for t in get_args(target) if t is not type(None))
        limit = None
        if metadata:
            limit = _bounded(Annotated[target, *metadata], param.name)
            if limit is None:
                raise _Usage(f"{param.name}: use a numeric range with a custom parser.")
        if not isinstance(target, type) or target is Any or target is param.empty:
            raise _Usage(f"{param.name}: annotate the parser's result type.")
        if (
            param.default is not param.empty
            and param.default is not None
            and type(param.default) is not str
            and not isinstance(param.default, target)
        ):
            raise _Usage(f"{param.name}: use a text or typed parser default.")

        def parse_word(value):
            result = hint.parser(value)
            if optional and result is None:
                return None
            if not isinstance(result, target) or (
                target is int and type(result) is bool
            ):
                raise TypeError
            if isinstance(result, float) and math.isnan(result):
                raise ValueError
            return result

        return _Scalar(
            target,
            param.default,
            limit.label if limit else target.__name__,
            parse_word,
            limit=limit,
            parse_default=type(param.default) is str,
        )

    annotation = param.annotation
    folded = bool(hint and not hint.case_sensitive)
    if folded and get_origin(annotation) in (list, tuple, set, frozenset):
        if hint.formats:
            raise _Usage(f"{param.name}: formats requires datetime.")
        return None
    public_choice = (public or (hint and hint.show_in_errors)) and (
        isinstance(annotation, EnumType) or get_origin(annotation) is Literal
    )
    if (
        folded
        or public_choice
        or (
            get_origin(annotation) is Literal
            and any(type(v) is not str for v in get_args(annotation))
        )
    ):
        if hint and hint.formats:
            raise _Usage(f"{param.name}: formats requires datetime.")
        choices = _words(annotation, param.name, folded)
        if choices is None:
            raise _Usage(
                f"{param.name}: case_sensitive=False needs an Enum or Literal."
            )
        if param.default is not param.empty and not choices.accepts(param.default):
            raise _Usage(f"{param.name}: use a declared choice as the default.")
        label = "<" + _choice_label(choices.words) + ">"
        if folded:
            label += " (case insensitive)"
        # Native string choices display their declared spelling, never a
        # user-defined repr. Keep that help when the CLI parses a public word.
        choice_default = None
        if public_choice and not folded and param.default is not param.empty:
            if isinstance(annotation, EnumType):
                choice_default = next(
                    w for w in choices.words if choices.parse(w) is param.default
                )
            elif type(param.default) is str:
                choice_default = param.default
        return _Scalar(
            annotation,
            param.default,
            label,
            choices.parse,
            choices=choices.words,
            choice_default=choice_default,
        )

    if hint and hint.formats:
        from datetime import datetime

        if param.annotation is not datetime:
            raise _Usage(f"{param.name}: formats requires datetime.")

        def parse(value):
            for fmt in hint.formats:
                try:
                    return datetime.strptime(value, fmt)
                except ValueError:
                    continue
            raise _Usage(f"Invalid value for '{param.name}': does not match {formats}.")

        formats = ", ".join(map(repr, hint.formats))
        return _Scalar(
            datetime,
            param.default,
            "<" + console._diagnostic("|".join(hint.formats)) + ">",
            parse,
        )

    annotation = param.annotation
    base = annotation
    metadata = ()
    if get_origin(annotation) is Annotated:
        base, *metadata = get_args(annotation)
    if not isinstance(base, type):
        return None
    if len(metadata) == 1 and metadata[0] is _PYDANTIC_DATETIME:
        from datetime import datetime

        if base is not datetime:
            raise _Usage(f"{param.name}: use PydanticDatetime for datetime inputs.")
        return _Scalar(
            datetime,
            param.default,
            "<datetime>",
            parse_default=param.default is not None,
        )
    if not metadata:
        if base.__module__ == "datetime":
            from datetime import timedelta

            if base is timedelta:
                if (
                    param.default is not param.empty
                    and type(param.default) is not timedelta
                ):
                    raise _Usage(f"{param.name}: expected a timedelta default.")
                return _Scalar(annotation, param.default, "HH:MM:SS", _duration)
        if base is bytes:
            return _Scalar(
                annotation, param.default, "<bytes> (UTF-8 text)", str.encode
            )
        if base.__module__ == "ipaddress":
            from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network

            if base in (IPv4Address, IPv4Network, IPv6Address, IPv6Network):
                return _Scalar(annotation, param.default, base.__name__, base)
    # Pydantic defines these aliases as Annotated standard-library types.
    # Preserve the complete annotation for validation, including the UUID version.
    if len(metadata) == 1 and type(metadata[0]).__module__ == "pydantic.types":
        marker = metadata[0]
        label = None
        if base is Path and type(marker).__name__ == "PathType":
            label = {"file": "FilePath", "dir": "DirectoryPath", "new": "NewPath"}.get(
                marker.path_type
            )
        elif type(marker).__name__ == "UuidVersion":
            from uuid import UUID

            if base is UUID:
                label = f"UUID{marker.uuid_version}"
        if label:
            return _Scalar(
                annotation,
                param.default,
                label,
                parse_default=param.default is not None,
                path=base is Path,
            )
    # Opt in only for explicit scalar types. Leave portable numeric bounds
    # and mixed Hug metadata on the existing native validation path.
    if base.__module__ in ("pydantic.networks", "pydantic.types"):
        if base.__name__ not in {
            "ByteSize",
            "EmailStr",
            "SecretStr",
            "SecretBytes",
            "HttpUrl",
            "AnyHttpUrl",
            "AnyUrl",
            "PostgresDsn",
            "IPvAnyAddress",
            "IPvAnyNetwork",
            "PastDate",
            "FutureDate",
            "AwareDatetime",
            "NaiveDatetime",
        }:
            return None
    elif not (
        base in (str, int, float, bytes)
        and any(
            type(item).__module__
            in ("pydantic.functional_validators", "pydantic.types")
            and type(item).__name__ in ("AfterValidator", "EncodedBytes")
            for item in metadata
        )
    ):
        return None
    if not all(
        type(item).__module__
        in ("pydantic.functional_validators", "pydantic.types", "annotated_types")
        for item in metadata
    ):
        raise _Usage(f"{param.name}: do not mix scalar validators with other metadata.")
    return _Scalar(annotation, param.default, base.__name__)


def _tuple_item(annotation, value, name):
    """Restore a mixed tuple after the native parser has bound its words."""
    if isinstance(annotation, _Bounded):
        return annotation.validate(_tuple_item(annotation.base, value, name), name)
    if annotation is str:
        return value
    if annotation is Path:
        return Path(value)
    if annotation is bool:
        return _native.command_boolean(value)
    if annotation is int:
        return parse_integer(value)
    if annotation is float:
        from hug._check import _number

        return _number(value)
    if isinstance(annotation, _Words):
        return annotation.parse(value)
    raise ValueError


@dataclass(frozen=True, slots=True)
class _Collection:
    """Restore typed CLI collections before setup or command effects."""

    item: type
    container: type
    default: object
    count: int | None
    members: _Words | None
    columns: tuple = ()
    rows: bool = False
    flag: str = ""
    limit: _Bounded | None = None
    show_in_errors: bool = False

    @property
    def has_choices(self):
        return self.members is not None or any(
            isinstance(c, _Words) for c in self.columns
        )

    def restore(self, values, key):
        if key not in values:
            if self.default is not inspect.Parameter.empty and self.default is not None:
                if self.count:
                    for index, value in enumerate(self.default):
                        if value is None:
                            column = self.columns[index] if self.columns else self.item
                            kind = "string" if column is str else "tuple item"
                            raise _Usage(
                                f"Invalid value for '{self.flag or key}': "
                                f"None is not a valid {kind} at position {index + 1}."
                            )
                values[key] = self.container(self.default)
            return
        items = values[key]
        if self.count and len(items) != self.count:
            raise _Usage(f"Argument '{key}' takes {self.count} values.")
        if self.columns:
            width = len(self.columns)
            if len(items) % width:
                raise _Usage(
                    f"{key}: {width} values are required, but {len(items) % width} given."
                )
            rows = []
            for start in range(0, len(items), width):
                row = []
                for index, annotation in enumerate(self.columns):
                    try:
                        row.append(
                            _tuple_item(
                                annotation, items[start + index], self.flag or key
                            )
                        )
                    except _Usage:
                        raise
                    except (ValueError, KeyError, OverflowError):
                        if self.show_in_errors and isinstance(annotation, _Words):
                            raise _invalid_choice(
                                self.flag or key, items[start + index], annotation.words
                            ) from None
                        raise _Usage(
                            f"Invalid value for '{self.flag or key}': expected {_column_label(annotation)} at position {index + 1}."
                        ) from None
                rows.append(tuple(row))
            values[key] = self.container(rows) if self.rows else rows[0]
            return
        if self.members:
            parsed = []
            for item in items:
                try:
                    parsed.append(self.members.parse(item))
                except KeyError:
                    if self.show_in_errors:
                        raise _invalid_choice(
                            self.flag or key, item, self.members.words
                        ) from None
                    raise _Usage(
                        f"Invalid value for '{self.flag or key}': choose from {', '.join(self.members.words)}."
                    ) from None
            items = parsed
        elif self.item is Path:
            items = [Path(item) for item in items]
        if self.limit:
            for item in items:
                self.limit.validate(item, self.flag or key)
        values[key] = self.container(items)


def _column_label(column):
    if isinstance(column, _Bounded):
        return column.base.__name__
    return (
        _choice_label(column.words) if isinstance(column, _Words) else column.__name__
    )


def _matches(column, value, *, fixed):
    # A fixed tuple may contain a missing Python default. Reject it only
    # when selected, so help and a complete replacement remain available.
    if fixed and value is None:
        return True
    if isinstance(column, _Bounded):
        try:
            return type(value) is column.base and column.rule.accepts(value)
        except OverflowError:
            return False
    if isinstance(column, _Words):
        return column.accepts(value)
    return isinstance(value, Path) if column is Path else type(value) is column


def _collection(param, hint):
    folded = bool(hint and not hint.case_sensitive)
    base = param.annotation
    if (
        get_origin(base) in (Union, UnionType)
        and len(get_args(base)) == 2
        and type(None) in get_args(base)
        and param.default is None
    ):
        base = next(arg for arg in get_args(base) if arg is not type(None))
    container, items = get_origin(base), get_args(base)
    if container is list and len(items) > 1:
        raise _Usage(f"{param.name}: expected one list item type.")
    if container not in (list, tuple, set, frozenset) or not items:
        return None
    item = items[0]
    count = None
    columns = ()
    rows = False
    if container is tuple and items != (item, Ellipsis):
        count = len(items)
        if not all(t is item for t in items):
            columns = items
    elif len(items) != (2 if container is tuple else 1):
        return None
    elif get_origin(item) is tuple and container in (list, tuple):
        columns = get_args(item)
        if not columns or Ellipsis in columns:
            raise _Usage(f"{param.name}: repeated tuples need a fixed width.")
        rows = True
    default = param.default
    if columns:
        columns = tuple(
            _words(t, param.name, folded) or _bounded(t, param.name) or t
            for t in columns
        )
        if folded and not any(isinstance(t, _Words) for t in columns):
            raise _Usage(
                f"{param.name}: case_sensitive=False needs an Enum or Literal."
            )
        if any(
            t not in (str, int, float, bool, Path)
            and not isinstance(t, (_Words, _Bounded))
            for t in columns
        ):
            raise _Usage(f"{param.name}: expected scalar tuple elements.")
        if (
            default is not param.empty
            and default is not None
            and (
                type(default) is not container
                or any(
                    not isinstance(row, tuple)
                    or len(row) != len(columns)
                    or any(
                        not _matches(t, v, fixed=not rows)
                        for v, t in zip(row, columns, strict=True)
                    )
                    for row in (default if rows else [default])
                )
            )
        ):
            raise _Usage(f"{param.name}: expected a matching tuple default.")
        return _Collection(str, container, default, count, None, columns, rows)
    limit = _bounded(item, param.name)
    if limit:
        item = limit.base
    members = _words(item, param.name, folded)
    if folded and not members:
        raise _Usage(f"{param.name}: case_sensitive=False needs an Enum or Literal.")
    if (
        not members
        and not limit
        and item is not Path
        and not (container is not list and item in (int, float, str, bool))
    ):
        return None
    if (
        default is not param.empty
        and default is not None
        and (
            type(default) is not container
            or (count and len(default) != count)
            or any(
                not _matches(limit or members or item, value, fixed=count is not None)
                for value in default
            )
        )
    ):
        raise _Usage(f"{param.name}: expected a matching collection default.")
    return _Collection(item, container, default, count, members, limit=limit)


def _path_option(key, option, conversions, files):
    conversion = conversions.get(key)
    return (
        option.path
        or key in files
        or (isinstance(conversion, _Scalar) and conversion.path)
    )


def _check_stem_source(key, source, fields, options, conversions, files):
    marker = options.get(source)
    if (
        marker is None
        or isinstance(marker, _Positional)
        or not _public_hint(source, marker)
        or not _path_option(source, marker, conversions, files)
        or marker.path == "directory"
        or marker.parser is not None
        or not any(name == source and kind == "str" for name, kind, *_ in fields)
    ):
        raise _Usage(f"{key}: suggest_stem needs a public named file or path option.")


def _with_bounds(param, rule):
    """Attach a CLI-only range without changing direct calls or other interfaces."""
    if param.annotation is not int and param.annotation is not float:
        raise _Usage(
            f"{param.name}: use bounds on a plain int or float without another range."
        )
    if type(param.default) is int and not -(2**63) <= param.default < 2**63:
        raise _Usage(f"{param.name}: choose a signed 64-bit default.")
    return param.replace(annotation=Annotated[param.annotation, rule])


def _check_extra_option(entry, fields, options, conversions, files):
    """Only a literal, public text option can authorize a misplaced pair."""
    if entry.command_hidden or any(
        section.hidden for section in entry.command_sections
    ):
        raise _Usage("show_extra needs a public command.")
    flag = entry.command_show_extra
    found = False
    for key, kind, choices, _, keyword, nullable, required in fields:
        option = options.get(key)
        if not _named(kind, keyword, nullable, required, option):
            raise _Usage(
                "Use a named show_extra flag only on commands without positional inputs."
            )
        if flag != "--" + key.replace("_", "-"):
            continue
        if (
            kind != "str"
            or choices
            or nullable
            or key in conversions
            or key in files
            or (
                option
                and (
                    option.names
                    or option.env
                    or option.prompt
                    or option.path
                    or option.parser is not None
                    or option.default_factory is not None
                    or option.format
                )
            )
        ):
            raise _Usage(
                "show_extra needs a public text option without custom names, conversions or fallbacks."
            )
        found = True
    if not found:
        raise _Usage("Name an existing public long option for show_extra.")


def _plan(function, bridge, entry=None, sig=None, *, env_prefix=None):
    from ._worker import _handler

    if sig is None:
        sig = signature(function, entry)
    validate_metadata(sig)
    if entry:
        _check_status(entry, sig.return_annotation, entry.result_origin)
    if entry:
        env_prefix = entry.command_env_prefix
    hints = dict(entry.command_options) if entry else {}
    public_choices = set()
    if entry and entry.command_public_choices is not None:
        for key in entry.command_public_choices:
            if key not in sig.parameters:
                raise _Usage(f"Unknown public choice parameter {key}.")
            if key.startswith("_") or key in public_choices:
                raise _Usage("Name each public choice parameter once.")
            public_choices.add(key)
    for key, marker in _input_markers(function):
        if key is None:
            if len(sig.parameters) != 1:
                raise _Usage("Name the parameter unless the command has exactly one.")
            key = next(iter(sig.parameters))
        if key.startswith("_") or key not in sig.parameters:
            raise _Usage(f"{key}: use a public command parameter.")
        if key in hints:
            raise _conflict(
                key,
                "duplicate_marker",
                "declare only one CLI input marker.",
                hints[key],
                marker,
            )
        if isinstance(marker, _Parser):
            param = sig.parameters[key]
            if get_origin(param.annotation) is Annotated:
                raise _Usage(f"{key}: use parse on a plain parameter.")
            positional = param.kind == param.POSITIONAL_ONLY or (
                param.kind == param.POSITIONAL_OR_KEYWORD
                and param.default is param.empty
            )
            marker = (ArgumentPlan if positional else OptionPlan)(parser=marker.parser)
        hints[key] = marker
    paths = set()
    conversions = {}
    files = _Files()
    params = []
    for param in sig.parameters.values():
        # Root callbacks previously ran without arguments. Keep unannotated
        # closure defaults out of help and out of the user's control.
        if entry is None and param.annotation is param.empty:
            if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
                continue
            if param.name.startswith("_"):
                params.append(param)
            elif param.kind == param.POSITIONAL_ONLY or param.default is param.empty:
                raise _Usage(
                    f"{param.name}: annotate root options or mark private defaults with _."
                )
            continue
        rule = hints.get(param.name)
        if isinstance(rule, _Count):
            if param.annotation is not int:
                raise _Usage(f"{param.name}: use count on a plain int.")
            hints[param.name] = rule.option
            rule = Range(ge=rule.minimum, le=rule.maximum)
        elif isinstance(rule, Range):
            del hints[param.name]
        if isinstance(rule, Range):
            param = _with_bounds(param, rule)
        if entry and param.annotation is list and param.default is None:
            param = param.replace(annotation=list[str] | None)
        if (
            entry
            and param.annotation is param.empty
            and not param.name.startswith("_")
            and type(param.default) is tuple
            and param.default
            and all(type(item) in (int, float, bool, str) for item in param.default)
        ):
            param = param.replace(annotation=tuple[*map(type, param.default)])
        base = param.annotation
        others = []
        if get_origin(base) is Annotated:
            base, *metadata = get_args(base)
            for item in map(settled, metadata):
                if isinstance(item, _Mode):
                    if not entry or param.name in files or param.name.startswith("_"):
                        raise _Usage(
                            f"{param.name}: use one file mode on a public command input."
                        )
                    files[param.name] = item.mode
                elif isinstance(item, (OptionPlan, ArgumentPlan)):
                    if param.name in hints:
                        raise _conflict(
                            param.name,
                            "duplicate_marker",
                            "declare only one Argument or Option.",
                            hints[param.name],
                            item,
                        )
                    hints[param.name] = item
                else:
                    others.append(item)
            param = param.replace(
                annotation=Annotated[base, *others] if others else base
            )
        hint = hints.get(param.name)
        if isinstance(hint, ArgumentPlan) and hint._has_default:
            raise _conflict(
                param.name,
                "argument_default",
                "put the positional default in the Python signature.",
                hint,
            )
        # A word before the command must not need conversion or a
        # callback to determine the boundary during discovery.
        if (
            entry is None
            and isinstance(hint, ArgumentPlan)
            and (
                param.annotation != (str | None)
                or param.default is not None
                or any(
                    getattr(hint, field.name) is not field.default
                    for field in dataclass_fields(ArgumentPlan)
                )
            )
        ):
            raise _Usage(
                "Use a plain Argument() on an optional str | None = None root parameter."
            )
        if hint and hint.bounds is not None:
            low, high = hint.bounds
            param = _with_bounds(param, Range(ge=low, le=high))
        elif hint and hint._has_endpoints:
            param = _with_bounds(
                param, Range(ge=hint.ge, gt=hint.gt, le=hint.le, lt=hint.lt)
            )
        if hint and isinstance(param.default, (Argument, Option)):
            raise _conflict(
                param.name,
                "marker_default",
                "put the CLI marker in one place and use a Python value as the default.",
                hint,
                param.default,
            )
        if (
            isinstance(hint, ArgumentPlan)
            and hint.passthrough
            and (
                entry is None
                or param.annotation != list[str]
                or param.default is not param.empty
                or param.name in entry.defaults
                or hint.default_factory is not None
                or hint.parser is not None
                or hint.path
                or hint.exists
                or hint.formats
            )
        ):
            raise _Usage(
                f"{param.name}: passthrough needs a plain list[str] without defaults."
            )
        if isinstance(hint, OptionPlan):
            hint.check_group(param.name)
        if hint and (hint.default_factory is not None or hint.parser is not None):
            if not entry or param.name in files or getattr(hint, "format", None):
                raise _Usage(
                    f"{param.name}: use input hooks on ordinary command values."
                )
            if hint.default_factory is not None and (
                param.default is not param.empty
                or param.name in entry.defaults
                or getattr(hint, "default", UNSET) is not UNSET
            ):
                raise _conflict(
                    param.name,
                    "factory_default",
                    "choose a factory or a default.",
                    hint,
                )
        if (
            hint
            and not hint.case_sensitive
            and (not entry or hint.formats or param.name in files)
        ):
            raise _Usage(
                f"{param.name}: use case_sensitive=False only on command choices."
            )
        if hint and hint.lazy is not None:
            if files.get(param.name) != "a":
                raise _Usage(f"{param.name}: use lazy only on TextAppend.")
            if not hint.lazy:
                files.eager.add(param.name)
        if hint and hint.atomic:
            mode = files.get(param.name)
            if mode == "a":
                raise _Usage(
                    f"{param.name}: Appending to an existing file is not supported with atomic replacement."
                )
            if mode == "x":
                raise _Usage(
                    f"{param.name}: exclusive creation cannot replace an existing file. Use TextOutput for atomic replacement."
                )
            if mode not in ("w", "wb"):
                raise _Usage(
                    f"{param.name}: Atomic writes only make sense with `w`-mode. Use TextOutput or BinaryOutput."
                )
            files.atomic.add(param.name)
        if param.name in files:
            if (
                others
                or param.default is not param.empty
                or param.name in entry.defaults
                or (
                    hint
                    and (
                        hint.path
                        or hint.exists
                        or hint.formats
                        or getattr(hint, "default", UNSET) is not UNSET
                    )
                )
            ):
                raise _Usage(
                    f"{param.name}: use a required file stream without extra conversions."
                )
            paths.add(param.name)
            param = param.replace(annotation=str)
        if hint and hint.formats and (entry is None or getattr(hint, "format", None)):
            raise _Usage(f"{param.name}: formats requires a datetime command input.")
        if isinstance(hint, OptionPlan) and hint.format == "json":
            if param.annotation != base:
                raise _Usage(
                    f"{param.name}: do not combine JSON with other converters."
                )
            obj = base
            nullable = (
                get_origin(base) in (Union, UnionType)
                and type(None) in get_args(base)
                and len(get_args(base)) == 2
            )
            if nullable:
                obj = next(arg for arg in get_args(base) if arg is not type(None))
            if obj is not dict and not (
                get_origin(obj) is dict and get_args(obj) == (str, Any)
            ):
                raise _Usage(
                    f"{param.name}: use format='json' with dict or dict[str, Any]."
                )
            param = param.replace(annotation=str | None if nullable else str)
        if entry and (
            scalar := _scalar(param, hint, public=param.name in public_choices)
        ):
            if (
                param.name in entry.defaults
                or getattr(hint, "default", UNSET) is not UNSET
            ):
                raise _Usage(f"{param.name}: declare the typed default in Python.")
            if isinstance(hint, OptionPlan) and (
                hint.path or hint.exists or hint.format
            ):
                raise _Usage(
                    f"{param.name}: do not mix path or JSON conversion with scalar validators."
                )
            if scalar.path and hint and hint.suggest:
                raise _Usage(f"{param.name}: paths already supply suggestions.")
            conversions[param.name] = scalar
            if param.default is param.empty:
                param = param.replace(annotation=str)
            else:
                param = param.replace(annotation=str | None, default=None)
        elif entry and (collection := _collection(param, hint)):
            if isinstance(hint, OptionPlan) and (
                hint.path or hint.exists or hint.prompt
            ):
                raise _Usage(
                    f"{param.name}: use a scalar for path checks or prompt input."
                )
            if (
                param.name in entry.defaults
                or getattr(hint, "default", UNSET) is not UNSET
            ):
                raise _Usage(f"{param.name}: declare the collection default in Python.")
            if collection.rows and not (
                isinstance(hint, OptionPlan) or param.kind == param.KEYWORD_ONLY
            ):
                raise _Usage(f"{param.name}: declare repeated tuples as an option.")
            conversions[param.name] = collection
            wire = list[
                str
                if collection.members or collection.item is Path
                else collection.item
            ]
            if param.default is param.empty:
                param = param.replace(annotation=wire)
            else:
                param = param.replace(annotation=wire | None, default=None)
        if base is Path or base == (Path | None):
            # A constrained path already has a converter and must not also
            # acquire the plain path validator.
            conversion = conversions.get(param.name)
            if not isinstance(conversion, _Scalar) or not conversion.path:
                paths.add(param.name)
        params.append(param)
    option_defaults = {
        key: hint.default
        for key, hint in hints.items()
        if isinstance(hint, OptionPlan) and hint.default is not UNSET
    }
    if option_defaults:
        if entry is None:
            raise _Usage("Use Option(default=...) on a command parameter.")
        entry = replace(entry, defaults={**option_defaults, **entry.defaults})
    object_defaults = {} if entry else None
    handler, name, doc, fields = _handler(
        function,
        sig.replace(parameters=params),
        "command",
        entry,
        bridge,
        command_files=files,
        object_defaults=object_defaults,
    )
    if object_defaults:
        for key, value in object_defaults.items():
            marker = hints.get(key)
            if marker and (getattr(marker, "prompt", None) or marker.suggest):
                raise _Usage(
                    f"{key}: declare a parser before prompting or suggesting values."
                )
            label = console._diagnostic(type(value).__name__)
            conversions[key] = _Scalar(type(value), value, label, default_only=True)
    if unknown := hints.keys() - {f[0] for f in fields}:
        raise _Usage(
            f"{min(unknown)}: use Argument or Option on a public command field."
        )
    # Only change the wire description. Preserve positional-only calls.
    options = {}
    aliases = {}
    reserved = {
        "--help",
        "--version",
        "--completion",
        "--install-completion",
        "--traceback",
    }
    for key, kind, _, _, _, nullable, required in fields:
        flag = "--" + key.replace("_", "-")
        reserved.add(flag)
        if nullable:
            reserved.add("--null-" + flag[2:])
        if _switch(kind, required, hints.get(key)):
            inverse = "--no-" + flag[2:]
            if (required or kind == "booleans") and any(
                f[0] == "no_" + key for f in fields
            ):
                raise _Usage(f"Conflicting option {inverse}.")
            reserved.add(inverse)
    variadic = False
    for index, description in enumerate(fields):
        key, kind, choices, default, keyword, nullable, required = description
        if key in conversions:
            nullable = False
            conversion = conversions[key]
            if isinstance(conversion, _Collection):
                choices = list(conversion.members.words) if conversion.members else []
        hint = hints.get(key)
        keyword = (
            keyword
            or isinstance(hint, OptionPlan)
            or (entry is None and not isinstance(hint, ArgumentPlan))
        )
        positional = sig.parameters.get(key)
        before_slash = (
            positional is not None and positional.kind == positional.POSITIONAL_ONLY
        )
        # Fixed tuples use positional words by default. Only positional_collections
        # extends that to variable-length collections.
        fixed = isinstance(conversions.get(key), _Collection) and conversions[key].count
        repeated = kind in ("strings", "integers", "floats", "booleans")
        positional_collection = fixed or (
            repeated and entry and entry.command_positional_collections
        )
        if isinstance(hint, ArgumentPlan) or (
            (before_slash or (required and positional_collection))
            and not keyword
            and hint is None
        ):
            if keyword or kind == "records":
                raise _Usage(f"{key}: use Argument on a positional parameter.")
            marker = hint or ArgumentPlan()
            sources = _env_names(marker.env)
            if marker.passthrough:
                required = False
                default = []
            hint = _Positional(
                passthrough=marker.passthrough,
                help=marker.help,
                atomic=marker.atomic,
                lazy=marker.lazy,
                show_in_errors=marker.show_in_errors,
                metavar=marker.metavar,
                panel=marker.panel,
                default_label=marker.default_label,
                hidden=marker.hidden,
                show_env=marker.show_env,
                show_choices=marker.show_choices,
                case_sensitive=marker.case_sensitive,
                clamp=marker.clamp,
                default_factory=marker.default_factory,
                parser=marker.parser,
                sources=sources,
                check=marker.check,
                suggest=marker.suggest,
                on_suggest=marker.on_suggest,
                suggest_files=marker.suggest_files,
                path=marker.path,
                exists=marker.exists,
                readable=marker.readable,
                writable=marker.writable,
                resolve=marker.resolve,
            )
        named = _named(kind, keyword, nullable, required, hint)
        if (
            env_prefix
            and named
            and key not in files
            and (hint is None or (hint.env is None and not hint.prompt))
        ):
            hint = replace(hint or OptionPlan(), env=f"{env_prefix}_{key.upper()}")
        show_extra = entry and entry.command_show_extra
        if key in public_choices and hint and hint.show_in_errors:
            raise _Usage(f"{key}: declare show_in_errors only once.")
        show_value = key in public_choices or (hint and hint.show_in_errors)
        before_version = hint and hint.check_before_version
        if (
            hint
            and hint.on_suggest is not None
            and (
                not entry
                or not _public_hint(key, hint)
                or hint.env
                or getattr(hint, "sources", ())
                or hint.prompt
                or hint.parser
                or hint.on_suggest is function
            )
        ):
            raise _Usage(
                f"{key}: on_suggest needs a separate diagnostic function and a public input without prompts or environment sources."
            )
        trace = hint and hint.trace_suggestions
        if (show_extra or show_value or before_version or trace) and (
            _private_input(key, hint)
            or (hint and (hint.hidden or hint.hide_input or not hint.show_choices))
        ):
            setting = "show_extra" if show_extra else "show_in_errors"
            if before_version:
                setting = "check_before_version"
            if trace:
                setting = "trace_suggestions"
            raise _Usage(f"{key}: {setting} needs a public command-line input.")
        if trace and (hint.env or hint.prompt):
            raise _Usage(
                f"{key}: trace_suggestions needs a public option without prompts or environment input."
            )
        if before_version and (
            not entry
            or entry.grouped
            or entry.command_version is None
            or not named
            or kind != "str"
            or choices
            or nullable
            or hint.prompt
            or hint.env
            or hint.default_factory is not None
        ):
            raise _Usage(
                f"{key}: check_before_version needs a plain text option on a standalone command with version=."
            )
        if show_value:
            conversion = conversions.get(key)
            if (
                entry
                and (
                    entry.command_hidden
                    or any(section.hidden for section in entry.command_sections)
                )
            ) or (
                hint
                and (
                    hint.atomic
                    or hint.prompt
                    or hint.env
                    or getattr(hint, "sources", ())
                    or hint.default_factory is not None
                )
            ):
                raise _Usage(
                    f"{key}: show_in_errors needs a public command-line input without fallbacks."
                )
            choice = (
                isinstance(conversion, _Scalar)
                and conversion.choices
                or isinstance(conversion, _Collection)
                and conversion.has_choices
            )
            if key in public_choices and not choice:
                raise _Usage(f"{key}: public_choices needs an Enum or Literal choice.")
            if key in files or (
                hint
                and (
                    hint.exists
                    or hint.path in ("file", "directory")
                    or hint.readable
                    or hint.writable
                )
            ):
                if not entry or not required or nullable:
                    raise _Usage(
                        f"{key}: show_in_errors needs a required command-line path."
                    )
                files.public_paths.add(key)
            elif choice or (hint and hint.parser is not None):
                conversions[key] = replace(conversion, show_in_errors=True)
            else:
                raise _Usage(
                    f"{key}: use show_in_errors on a choice, parser, checked path or non-atomic file stream."
                )
        if named and key in conversions:
            conversions[key] = replace(conversions[key], flag=_flag(key, hint))
        if not named:
            if variadic and (not required or (repeated and not fixed)):
                raise _Usage(
                    f"{key}: only required scalars or fixed tuples may follow a variadic argument."
                )
            variadic |= repeated
        if key in paths and not (hint and hint.path):
            hint = replace(hint or OptionPlan(), path=True)
        if key in files:
            direction = "stdin" if files[key].startswith("r") else "stdout"
            guidance = (
                "Replace a file atomically."
                if key in files.atomic
                else f"Use - for {direction}."
            )
            if key in files.eager:
                guidance = f"Open for append before the command runs. {guidance}"
            hint = replace(hint, help=f"{hint.help} {guidance}".strip())
        if hint:
            if hint.clamp is not None:
                conversion = conversions.get(key)
                numeric = (
                    conversion.annotation.__name__
                    if isinstance(conversion, _Scalar)
                    and conversion.annotation in (int, float)
                    else kind
                )
                if conversion is None and kind in ("integers", "floats"):
                    numeric = "int" if kind == "integers" else "float"
                if numeric not in ("int", "float") or hint.count:
                    raise _Usage(f"{key}: use clamp on a number or list of numbers.")
                if numeric == "int" and any(
                    type(bound) is float for bound in hint.clamp
                ):
                    raise _Usage(f"{key}: use integer clamp limits for an integer.")
                shown = default
                if default is None and sig.parameters[key].default in (_INF, -_INF):
                    shown = sig.parameters[key].default  # The plan cannot hold it.
                if (
                    shown is not None
                    and not required
                    and _clamp(shown, hint.clamp) != shown
                ):
                    raise _Usage(f"{key}: the default must be inside the clamp limits.")
            if (
                hint.default_label is not None
                and required
                and hint.default_factory is None
            ):
                raise _Usage(f"{key}: only optional parameters have a default label.")
            if not hint.case_sensitive and hint.suggest:
                raise _Usage(f"{key}: choices already supply suggestions.")
            if (hint.exists or hint.path) and (
                kind != "str" or hint.format or key in conversions
            ):
                raise _Usage(f"{key}: path checks need Path or str.")
            if hint.check is not None and key in files.atomic:
                if hint.readable or hint.writable or hint.resolve:
                    raise _Usage(
                        f"{key}: check the staged stream without path modifiers."
                    )
                # A file check receives the actual stream inside the authorization
                # boundary, never the untrusted path during scalar validation.
                files.checks[key] = (hint, key if not named else _flag(key, hint))
                hint = replace(hint, check=None)
            if hint.check is not None and (
                key in conversions
                or hint.path
                or hint.format
                or (choices and not _literal_parameter(positional))
                or (
                    kind not in ("str", "int", "float", "bool")
                    and kind not in ("strings", "integers", "floats", "booleans")
                )
            ):
                raise _Usage(f"{key}: use a check on a plain scalar or list option.")
            if (
                isinstance(hint, _Positional)
                and hint.suggest_files
                and (
                    kind != "str"
                    or choices
                    or key in conversions
                    or key in files
                    or hint.path
                    or not _public_hint(key, hint)
                )
            ):
                raise _Usage(f"{key}: suggest_files needs a public free-text argument.")
            if hint.suggest_stem and (
                entry is None
                or not named
                or kind != "str"
                or choices
                or hint.format
                or key in conversions
                or hint.path
                or not _public_hint(key, hint)
            ):
                raise _Usage(f"{key}: suggest_stem needs a public free-text option.")
            if hint.suggest_once and kind != "strings":
                raise _Usage(f"{key}: suggest_once requires a repeated text option.")
            if hint.suggest and (
                kind not in ("str", "strings")
                or hint.path
                or hint.format
                or choices
                or hint.hide_input
                or _private_input(key, hint)
            ):
                raise _Usage(
                    f"{key}: only public free-text options accept suggestions."
                )
            if hint.count and (kind not in ("int", "range_int") or nullable):
                raise _Usage(f"{key}: count needs a non-nullable integer.")
            if hint.negative is not None and not (
                (kind == "bool" and not required)
                or (kind == "booleans" and hint.negative_names)
            ):
                raise _Usage(
                    f"{key}: negative requires an optional boolean flag or paired boolean collection."
                )
            if isinstance(hint, OptionPlan) and hint.prompt:
                _check_prompt(hint, positional, kind, choices, entry, conversions)
            options[key] = hint
            flag = "--" + key.replace("_", "-")
            names = list(hint.names or hint.aliases)
            if not hint.positive:
                if nullable:
                    raise _Usage(f"{key}: positive=False needs a non-nullable boolean.")
                aliases[flag] = None
            if hint.names:
                if nullable and kind == "bool":
                    # Omission can still yield None. Exact switches do not
                    # expose the binder's synthetic third spelling.
                    aliases["--null-" + flag[2:]] = None
                if flag in hint.names:
                    names.remove(flag)
                else:
                    aliases[flag] = None
            if hint.short:
                names.append(hint.short)
            names.extend(hint.negative_names)
            # The binder uses --no-NAME internally. A replacement spelling
            # must not leave that internal flag accessible through argv.
            inverse = "--no-" + flag[2:]
            if _switch(kind, required, hint) and inverse not in _negative_flags(
                hint, flag[2:]
            ):
                aliases[inverse] = None
            elif inverse in hint.negative_names and inverse != "--no-input":
                # The binder already recognizes its own inverse. Avoid making
                # a self-alias, but still reject a second field claiming it.
                if any(field[0] == "no_" + key for field in fields):
                    raise _Usage(f"Conflicting option {inverse}.")
                names.remove(inverse)
            for alias in names:
                if alias in reserved or alias in aliases or alias == "--no-input":
                    label = "short option" if len(alias) == 2 else "option"
                    raise _Usage(f"Conflicting {label} {alias}.")
                aliases[alias] = inverse if alias in hint.negative_names else flag
        fields[index] = key, kind, choices, default, keyword, nullable, required
    passthrough = [
        key
        for key, option in options.items()
        if isinstance(option, _Positional) and option.passthrough
    ]
    if len(passthrough) > 1:
        raise _Usage("Use only one passthrough argument.")
    if passthrough:
        for key, kind, _, default, _, nullable, required in fields:
            option = options.get(key)
            if isinstance(option, _Positional) and option.passthrough:
                continue
            if not (
                isinstance(hints.get(key), OptionPlan)
                and kind == "bool"
                and isinstance(default, bool)
                and not nullable
                and not required
                and option.prompt is None
                and not option.count
                and option.parser is None
                and option.default_factory is None
            ):
                raise _Usage(
                    f"{key}: use passthrough alone or with explicit defaulted boolean switches."
                )
    for key, option in options.items():
        if option.suggest_stem:
            _check_stem_source(
                key, option.suggest_stem, fields, options, conversions, files
            )
    if entry and type(entry.command_show_extra) is str:
        _check_extra_option(entry, fields, options, conversions, files)
    plan = (handler, name, doc, fields)
    if error := _native.check_plan(plan, True):
        raise _Usage(error)
    return plan, options, aliases, conversions, files


def _command_plan(entry, bridge, sig=None):
    try:
        return _plan(entry.function, bridge, entry, sig)
    except (TypeError, ValueError, _native.PlanError) as error:
        failure = _Usage(f"{entry.name}: {error}")
        if isinstance(error, _Usage):
            failure.detail = error.detail
        raise failure from None


def _command_help(entry, bridge, sig, prog, standalone):
    """Keep display plans separate from every path that can run a command."""
    if sig is None:
        try:
            sig = signature(entry.function, entry)
        except (TypeError, ValueError, _native.PlanError) as error:
            raise _Usage(f"{entry.name}: {error}") from None
    try:
        plan, options, _, conversions, _ = _command_plan(entry, bridge, sig)
    except _Usage as error:
        if error.detail is not None:
            raise
        # Some commands supply a string placeholder for a non-text input.
        # Only explicitly declared CLI inputs can be described without it.
        params = []
        removed = False
        for param in sig.parameters.values():
            if (
                type(param.default) is str
                and not param.name.startswith("_")
                and param.name not in entry.defaults
                and get_origin(param.annotation) is Annotated
                and get_args(param.annotation)[0] is not str
                and any(
                    (
                        (isinstance(marker, OptionPlan) and marker.default is UNSET)
                        or (
                            isinstance(marker, ArgumentPlan)
                            and param.kind
                            in (param.POSITIONAL_ONLY, param.POSITIONAL_OR_KEYWORD)
                        )
                    )
                    and marker.default_factory is None
                    for marker in map(settled, get_args(param.annotation)[1:])
                )
            ):
                param = param.replace(default=param.empty)
                removed = True
            params.append(param)
        if not removed:
            raise
        try:
            sig = sig.replace(parameters=params)
            plan, options, _, conversions, _ = _command_plan(entry, bridge, sig)
        except ValueError:
            raise error from None
        print(
            "Invalid command declaration. Showing help without text defaults. Fix the defaults before running.",
            file=sys.stderr,
        )
    _help(
        plan,
        options,
        prog,
        conversions,
        entry,
        standalone=standalone,
        parameters=sig.parameters,
    )
    return 0


def _argument_help(doc, fields):
    """Move a simple final Args section onto the matching help lines."""
    lines = doc.splitlines()
    if lines.count("Args:") != 1:
        return doc, {}
    start = lines.index("Args:")
    names = {field[0] for field in fields}
    descriptions = {}
    for line in lines[start + 1 :]:
        key, _, text = line.strip().partition(": ")
        if key not in names or key in descriptions or not text.strip():
            # Leave complex sections intact, including continuation lines.
            return doc, {}
        descriptions[key] = text.strip()
    if not descriptions:
        return doc, {}
    return "\n".join(lines[:start]).rstrip(), descriptions


def _render_help(text, markup, *, completion=False):
    """Render authored prose only. Argument values and labels stay literal."""
    if not markup:
        return text
    try:
        from rich.console import Console
        from rich.errors import MarkupError
    except ImportError:
        if completion:
            # Descriptions are optional. Never put raw markup into a shell script.
            return ""
        raise _Usage("Install rich to render formatted help.") from None

    # Check the dependency before any part of formatted help is emitted,
    # even for a command with no description.
    if not text:
        return text
    output = Console(
        file=sys.stdout,
        force_terminal=not completion and sys.stdout.isatty(),
        highlight=False,
    )
    try:
        with output.capture() as capture:
            if markup == "markdown":
                from rich.emoji import Emoji
                from rich.markdown import Markdown

                output.print(Markdown(Emoji.replace(text)))
            else:
                output.print(text, markup=True)
        return "\n".join(line.rstrip() for line in capture.get().splitlines()).strip()
    except MarkupError:
        raise _Usage("Check the markup in the command help text.") from None


def _help_prose(description, epilog, markup, width, reflow):
    if reflow and markup != "markdown":
        description = _help_layout.reflow(description, first_only=markup == "rich")
        if not markup:
            epilog = _help_layout.reflow(epilog)
    if markup:
        return _render_help(description, markup), _render_help(epilog, markup)
    return _help_layout.prose(width, description), _help_layout.prose(width, epilog)


def _range_help(kind, choices):
    encoded, guidance = choices
    limits = json.loads(encoded)
    interval = "x"
    if "ge" in limits:
        interval = f"{limits['ge']}<=x"
    elif "gt" in limits:
        interval = f"{limits['gt']}<x"
    if "le" in limits:
        interval += f"<={limits['le']}"
    elif "lt" in limits:
        interval += f"<{limits['lt']}"
    return f"<{kind.removeprefix('range_')} range> {interval}. {guidance}"


def _choice_type(annotation):
    """Describe the declared type without listing its accepted values."""
    if get_origin(annotation) in (Union, UnionType):
        members = [t for t in get_args(annotation) if t is not type(None)]
        return _choice_type(members[0]) if len(members) == 1 else "choice"
    if get_origin(annotation) is Literal:
        types = {type(value) for value in get_args(annotation)}
        return types.pop().__name__ if len(types) == 1 else "choice"
    if isinstance(annotation, EnumType):
        return annotation.__name__
    if get_origin(annotation) in (list, set, frozenset, tuple):
        container = get_origin(annotation).__name__
        elements = get_args(annotation)
        if container == "tuple" and Ellipsis not in elements:
            return ",".join(_choice_type(t) for t in elements)
        return f"{container}[{_choice_type(elements[0])}]"
    return getattr(annotation, "__name__", "value")


def _scalar_label(value):
    if type(value) is str and (not value or not value.isprintable()):
        return repr(value)
    return str(value)


def _public_default(param, option, conversion):
    """Only show declared, literal data. Never stringify application objects."""
    if (
        param is None
        or _private_input(param.name, option)
        or option.hide_input
        or not option.show_choices
        or option.default_factory is not None
    ):
        return None
    default = param.default
    values = default if type(default) in (tuple, list) else (default,)
    words = []
    for value in values:
        if type(value) in (str, int, float, bool) or value is None:
            word = _scalar_label(value)
        elif isinstance(conversion, _Collection) and conversion.members:
            choices = conversion.members
            word = next(
                (
                    w
                    for w, member in zip(
                        choices.words, choices.lookup.values(), strict=True
                    )
                    if member is value
                ),
                None,
            )
            if word is None:
                return None
        else:
            return None
        words.append(word)
    return ", ".join(words) if words else ("[]" if type(default) is list else "()")


def _labels(
    fields,
    options,
    conversions=None,
    *,
    descriptions=None,
    panels,
    markup=None,
    parameters=None,
):
    width = _help_layout.columns(markup)
    positionals = []
    flags = []
    for key, kind, choices, default, keyword, nullable, required in fields:
        option = options.get(key, OptionPlan())
        flag = key.replace("_", "-")
        named = _named(kind, keyword, nullable, required, option)
        if option.hidden:
            continue
        label = (
            (", ".join(option.names) or f"--{flag}") if named else option.metavar or key
        )
        if option.short:
            label = f"{option.short}, {label}"
        if option.aliases:
            label += ", " + ", ".join(option.aliases)
        conversion = conversions.get(key) if conversions else None
        param = parameters.get(key) if parameters else None
        annotation = param.annotation if param else None
        metadata = ()
        if get_origin(annotation) is Annotated:
            annotation, *metadata = get_args(annotation)
        if named and option.metavar:
            label += " " + option.metavar
        elif not option.show_choices and (
            (kind in ("str", "strings") and choices)
            or getattr(conversion, "choices", ())
            or (
                isinstance(conversion, _Collection)
                and (
                    conversion.members
                    or any(isinstance(c, _Words) for c in conversion.columns)
                )
            )
        ):
            label += " <" + console._diagnostic(_choice_type(annotation)) + ">"
            if isinstance(conversion, _Collection) and (
                conversion.count or conversion.rows
            ):
                label += "..."
        elif isinstance(conversion, _Scalar):
            label += " " + conversion.label
        elif isinstance(conversion, _Collection) and conversion.limit:
            label += " " + conversion.limit.label + " (repeatable)"
        elif isinstance(conversion, _Collection) and (
            conversion.columns or conversion.count
        ):
            columns = (
                conversion.columns
                or (conversion.members or conversion.item,) * conversion.count
            )
            parts = ",".join(
                _choice_label(tuple(w.casefold() for w in column.words))
                if isinstance(column, _Words) and column.folded
                else _column_label(column)
                for column in columns
            )
            if conversion.rows:
                parts = f"{conversion.container.__name__}[tuple[{parts}]]"
            label += f" <{parts}>..."
            for index, column in enumerate(columns, 1):
                if isinstance(column, _Bounded):
                    label += f" (value {index}: {column.rule.requirement()})"
            if conversion.rows:
                label += " (repeatable)"
        elif named and _switch(kind, required, option):
            if negatives := _negative_flags(option, flag):
                label = (label + " / " if option.positive else "") + ", ".join(
                    negatives
                )
            if kind == "booleans":
                label += " (repeatable)"
        elif option.count:
            label += " (repeat to increase)"
            if kind == "range_int":
                label += " " + _range_help(kind, choices)
        elif option.format:
            label += " JSON OBJECT"
        elif option.path and kind == "str" and not choices:
            if option.path == "directory":
                label += " <dir>"
            elif option.path == "file":
                label += " <file>"
            elif any(isinstance(m, _Mode) for m in metadata):
                mode = next(m.mode for m in metadata if isinstance(m, _Mode))
                label += (
                    " <"
                    + {
                        "r": "TextInput",
                        "rb": "BinaryInput",
                        "w": "TextOutput",
                        "wb": "BinaryOutput",
                        "a": "TextAppend",
                        "x": "TextExclusive",
                    }[mode]
                    + ">"
                )
            elif annotation is str and option.resolve:
                label += " <str> (resolved path)"
            elif annotation is Path and named:
                label += " <path>"
            else:
                label += " PATH"
        elif kind in ("strings", "integers", "floats", "booleans"):
            container = (
                conversion.container.__name__
                if isinstance(conversion, _Collection)
                else "list"
            )
            elements = (
                _choice_label(choices)
                if choices
                else (
                    "Path"
                    if isinstance(conversion, _Collection) and conversion.item is Path
                    else {
                        "strings": "str",
                        "integers": "int",
                        "floats": "float",
                        "booleans": "bool",
                    }[kind]
                )
            )
            if container == "tuple":
                elements += ", ..."
            label += f" <{container}[{elements}]> (repeatable)"
        elif kind == "str" and choices:
            label += " <" + _choice_label(choices) + ">"
        elif kind == "length_str":
            label += " " + choices[1]
        elif kind in ("range_int", "range_float"):
            label += " " + _range_help(kind, choices)
        else:
            label += " " + {
                "str": "<str>",
                "int": "<int>",
                "float": "<float>",
                "datetime": "<datetime>",
                "records": "JSON ARRAY",
            }.get(kind, kind.upper())
        if isinstance(conversion, _Collection) and not option.case_sensitive:
            label += " (case insensitive)"
        if option.clamp is not None:
            low, high = option.clamp
            limits = [f"min {low}"] if low is not None else []
            if high is not None:
                limits.append(f"max {high}")
            label += f" (clamp to {', '.join(limits)})"
        if nullable and not (kind == "bool" and option.names):
            label += f" / --null-{flag}"
        if isinstance(conversion, _Collection) and conversion.count:
            label += f" (exactly {conversion.count} values)"
        shared = getattr(fields, "descriptions", {}).get(key, "")
        help_text = option.help or shared or (descriptions or {}).get(key, "")
        # A final, standalone token opts in. No Python formatting or markup
        # interpretation of the value, even for Rich command descriptions.
        show_default = (option.help or not shared) and (
            help_text == "{default}" or help_text.endswith(" {default}")
        )
        if show_default:
            help_text = help_text.removesuffix("{default}").rstrip()
        if isinstance(option, _Positional) and option.passthrough:
            label += " [accepts flags, use -- for literal help flags]"
        elif option.default_factory is not None:
            label += f" [default: ({option.default_label or 'dynamic'})]"
        elif required:
            label += " [required]"
        elif option.default_label is not None:
            label += f" [default: ({option.default_label})]"
        elif (
            show_default
            and (public := _public_default(param, option, conversion)) is not None
        ):
            label += f" [default: {public}]"
        elif (
            isinstance(conversion, _Scalar)
            and conversion.choice_default is not None
            and _public_hint(key, option)
        ):
            label += " [default: " + _choice_label([conversion.choice_default]) + "]"
        elif isinstance(conversion, _Scalar) and conversion.default_only:
            label += " (Python default only)"
        elif conversion:
            label += " (default hidden)"
        elif (
            kind == "str"
            and choices
            and option.show_choices
            and type(default) is str
            and not _private_input(key, option)
            and not option.hide_input
        ):
            label += " [default: " + _choice_label([default]) + "]"
        elif (
            not _private_input(key, option)
            and not option.hide_input
            and (default is None or type(default) in (int, float, bool))
        ):
            label += f" (default {default!r})"
        else:
            label += " (default hidden)"
        if option.show_env and isinstance(option, _Positional) and option.sources:
            label += " [env var: " + ", ".join(option.sources) + "]"
        if option.show_env and option.env:
            label += " [env var: " + ", ".join(_env_names(option.env)) + "]"
            if option.ignore_empty_env:
                label += " [ignore empty values]"
        help_text = _render_help(help_text, markup)
        rows = flags if named else positionals
        if option.panel:
            rows = panels.setdefault(option.panel, [])
        rows.append(_help_layout.option(width, label, help_text))
    return positionals, flags


def _output(*parts, sep=" "):
    from ._worker import _print_command

    return _print_command(None, 0, sep.join(map(str, parts)))


def _print_panels(panels, markup, *, write=_output):
    for title, rows in panels.items():
        if rows:
            write(_help_layout.section(title, rows, markup))


def _print_options(
    width, flags, markup, *, completion=False, root=False, write=_output
):
    if completion:
        flags.append(
            _help_layout.option(
                width,
                "--completion [SHELL [--stdin]]",
                "Print a script (defaults to $SHELL) or query suggestions.",
            )
        )
        if os.name == "posix":
            flags.append(
                _help_layout.option(
                    width,
                    "--install-completion [SHELL]",
                    "Save completion for Bash, Fish, Zsh or PowerShell.",
                )
            )
    if root:
        flags.append(_help_layout.option(width, "--no-input", "Disable prompts."))
        flags.append(
            _help_layout.option(
                width,
                "--traceback",
                "Show application errors (may reveal private data).",
            )
        )
    flags.append(_help_layout.option(width, "-h, --help", "Show this help."))
    write(_help_layout.section("Options", flags, markup))


def _command_usage(width, program, entry, fields, options):
    usage = []
    for key, kind, _, _, keyword, nullable, required in fields:
        option = options.get(key)
        if _named(kind, keyword, nullable, required, option):
            continue
        word = option.metavar if option and option.metavar else key
        if not required or option and option.default_factory is not None:
            if not (word.startswith("[") and word.endswith("]")):
                word = f"[{word}]"
        elif not (option and option.metavar):
            word = "{" + word + "}"
        if kind in ("strings", "integers", "floats", "booleans"):
            word += "..."
        usage.append(word)
    return _help_layout.usage(
        width, program, entry.command_options_metavar or "[OPTIONS]", *usage
    )


def _help(
    plan,
    options,
    prog,
    conversions,
    entry,
    *,
    standalone=False,
    parameters=None,
):
    _, name, doc, fields = plan
    markup = entry.command_markup
    width = _help_layout.columns(markup)
    version = entry.command_version
    if entry.command_help is not None:
        doc = entry.command_help
    else:
        from hug._prose import cli_summary

        doc = cli_summary(doc)
    doc, descriptions = _argument_help(doc.partition("\f")[0].rstrip(), fields)
    doc, epilog = _help_prose(
        doc, entry.command_epilog, markup, width, entry.command_reflow
    )
    panels = {}
    positionals, flags = _labels(
        fields,
        options,
        conversions,
        descriptions=descriptions,
        parameters=parameters,
        panels=panels,
        markup=markup,
    )
    if version is not None:
        flags.append(
            _help_layout.option(width, "--version", "Show the application version.")
        )
    program = prog if standalone else f"{prog} {name}"
    _output(_command_usage(width, program, entry, fields, options))
    if entry.deprecated:
        _output("\n(deprecated)")
    if doc:
        _output("\n" + doc)
    if positionals:
        _output(_help_layout.section("Arguments", positionals, markup))
    _print_options(width, flags, markup, completion=standalone)
    _print_panels(panels, markup)
    if text := getattr(fields, "result_help", None):
        _output(f"\nReturns: {text}")
    if epilog:
        _output("\n" + epilog)
    if entry is not None and (agree := stated(entry.function)[1]):
        _output(f"\nAdd --yes to confirm without being asked: {agree}")


def _check_prompt(option, param, kind, choices, entry, conversions):
    if not option.prompt.endswith((" {default}", " {choices}")):
        return
    key = param.name
    if not _public_hint(key, option):
        raise _Usage(f"{key}: only show prompt hints for public inputs.")
    if option.prompt.endswith(" {choices}"):
        if (
            kind != "str"
            or not choices
            or not all(type(word) is str and word.isprintable() for word in choices)
        ):
            raise _Usage(f"{key}: show choices for a text option with visible choices.")
    elif (
        option.default_label is not None
        or option.default_factory is not None
        or (entry and key in entry.defaults)
        or key in conversions
        or type(param.default)
        is not {"str": str, "int": int, "bool": bool, "float": float}.get(kind)
    ):
        raise _Usage(f"{key}: show a static Python scalar default in a prompt.")


def _prompt(option, simulated, kind, choices, default):
    boolean = kind == "bool"
    label = option.prompt
    use_default = label.endswith(" {default}")
    if use_default:
        label = label.removesuffix(" {default}")
        if boolean:
            label += " [Y/n]" if default else " [y/N]"
        else:
            label += f" [{_scalar_label(default)}]"
    elif label.endswith(" {choices}"):
        label = label.removesuffix(" {choices}") + " (" + ", ".join(choices) + ")"
    elif boolean:
        label += " [y/n]"

    def read(label):
        if option.hide_input and not simulated:
            import getpass
            import warnings

            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                return getpass.getpass(label + ": ", stream=sys.stderr)
        print(label + ": ", file=sys.stderr, end="", flush=True)
        return console._answer(hidden=option.hide_input)

    try:
        while True:
            value = read(label)
            if use_default and value == "":
                return None
            if not option.confirmation:
                break
            if not value:
                print("Enter a value.", file=sys.stderr)
                continue
            repeated = read("Repeat for confirmation")
            while not repeated:
                repeated = read("Repeat for confirmation")
            if repeated == value:
                break
            print("Error: The two entered values do not match.", file=sys.stderr)
        if boolean:
            answer = value.strip().lower()
            if answer in ("y", "yes", "true"):
                return "true"
            if answer in ("n", "no", "false"):
                return "false"
            raise _Usage("Answer yes or no.")
        return value
    except EOFError:
        raise _Usage("Input ended before the prompt was answered.") from None


def _negative_flags(option, name):
    flags = option.negative_names
    if (
        not option.positive
        or option.negative is False
        or option.names
        or any(flag.startswith("--") for flag in flags)
    ):
        return flags
    return (*flags, "--no-" + name)


def _counters(options):
    return {"--" + key.replace("_", "-") for key, opt in options.items() if opt.count}


def _switch(kind, required, option):
    if kind == "booleans":
        return isinstance(option, OptionPlan) and bool(option.negative_names)
    return kind == "bool" and (
        not required or (isinstance(option, OptionPlan) and bool(option.prompt))
    )


def _switches(fields, options):
    return {
        prefix + key.replace("_", "-")
        for key, kind, *_, required in fields
        if _switch(kind, required, options.get(key))
        for prefix in ("--", "--no-")
    }


def _passthrough_args(args, fields, options, aliases, asks=False):
    """Keep recognized switches in the normal binder and quote the remaining words.

    After the first of those words, --yes speaks to the other program.
    """
    stop = args.index("--") if "--" in args else len(args)
    switches = _switches(fields, options)
    flags = []
    words = []
    for arg in args[:stop]:
        if asks and arg == "--yes" and not words:
            flags.append(arg)
            continue
        name, equals, value = arg.partition("=")
        if name.startswith(("--", "/")):
            if aliases.get(name, name) in switches:
                flags.append(arg)
                continue
        elif switches and name.startswith("-") and len(name) > 1:
            rest = []
            for char in name[1:]:
                if aliases.get("-" + char) in switches:
                    flags.append("-" + char)
                else:
                    rest.append(char)
            if not rest:
                flags[-1] += equals + value
                continue
            arg = "-" + "".join(rest) + equals + value
        words.append(arg)
    return [*flags, "--", *words, *args[stop + 1 :]]


def _expand(arg, aliases, switches):
    # Resolve only explicitly declared slash spellings. A path cannot be
    # a cluster or a value attached to a shorter slash option.
    if arg.startswith(("--", "/")):
        name, equals, value = arg.partition("=")
        canonical = aliases.get(name, name)
        if canonical is None:
            raise _unknown(name, f"No such option: {name}.")
        return [canonical + equals + value]
    tokens = []
    while arg[:2] in aliases:
        flag, suffix = aliases[arg[:2]], arg[2:]
        if not suffix or suffix.startswith("="):
            return [*tokens, flag + suffix]
        if flag not in switches:
            return [*tokens, flag + "=" + suffix]
        tokens.append(flag)
        arg = "-" + suffix
    if not tokens and arg.lower() in ("-inf", "-infinity"):
        return [arg]  # A number, as -1 is, unless -i is an option.
    if tokens or (re.match(r"^-[a-zA-Z]", arg) and arg != "-h"):
        raise _unknown(
            arg[:2], f"Unknown short option {arg[:2]}. Use -- before positional text."
        )
    return [arg]


def _public_flag(flag, options):
    key = flag[2:].replace("-", "_")
    return _flag(key, options.get(key))


def _tuple_options(tokens, conversions, options, fields, switches):
    """Group complete flag occurrences before lowering to repeated native words."""
    groups = {
        "--" + key.replace("_", "-"): value
        for key, value in conversions.items()
        if isinstance(value, _Collection) and (value.count or value.rows)
    }
    if not groups:
        return tokens
    reserved = {
        "--help",
        "--version",
        "--completion",
        "--install-completion",
        "--traceback",
        "--no-input",
    }
    reserved.update(switches)
    reserved.update("--" + key.replace("_", "-") for key, *_ in fields)
    seen = set()
    repeated = set()
    for token in tokens:
        flag = token.partition("=")[0]
        if flag in groups:
            if flag in seen:
                repeated.add(flag)
            seen.add(flag)
    complete = set()
    result = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        i += 1
        flag, attached, first = token.partition("=")
        group = groups.get(flag)
        if group is None:
            result.append(token)
            continue
        width = group.count or len(group.columns)
        # Preserve the previous repeated spelling for homogeneous tuples.
        if not group.columns and (attached or flag in repeated):
            result.append(token)
            continue
        words = [first] if attached else []
        while len(words) < width:
            # A repeated row may itself describe flags, e.g. --item --width 2.
            # Never consume a known option or a control flag as a row label.
            if (
                i == len(tokens)
                or tokens[i] == "-h"
                or (
                    tokens[i].startswith("--")
                    and not (
                        group.rows
                        and not words
                        and group.columns[0] is str
                        and width > 1
                        and tokens[i].partition("=")[0] not in reserved
                    )
                )
            ):
                raise _Usage(
                    f"Option '{_public_flag(flag, options)}' requires {width} arguments."
                )
            words.append(tokens[i])
            i += 1
        if group.count and flag in repeated:
            if flag in complete:
                raise _Usage(
                    f"Option '{_public_flag(flag, options)}' was supplied twice."
                )
            complete.add(flag)
        result.extend(f"{flag}={word}" for word in words)
    return result


def _environment_words(value, conversion):
    paths = isinstance(conversion, _Collection) and conversion.item is Path
    return value.split(os.pathsep) if paths and value else value.split()


def _arguments(
    args,
    fields,
    options,
    aliases,
    simulated,
    *,
    syntax_only=False,
    root_flags=(),
    prompted=None,
    defaults=(),
    conversions=None,
    agreed=None,
):
    """Lower the words for the native binder.

    With a list as agreed, --yes is a switch of its own. It is added there and
    never reaches the binder.
    """
    # Apply fallbacks as attached values so environment or prompt text can
    # never become a second option. The native binder validates every value.
    stop = args.index("--") if "--" in args else len(args)
    tokens = []
    supplied = set()
    counters = _counters(options)
    switches = _switches(fields, options) | counters
    if agreed is not None:
        switches = switches | {"--yes"}
    # Required prompts and ordered boolean collections take values in the
    # native plan. Preserve every switch and distinguish omission from no.
    answers = {}
    for key, kind, *_, required in fields:
        if (required or kind == "booleans") and _switch(
            kind, required, options.get(key)
        ):
            name = key.replace("_", "-")
            option = options[key]
            answers["--" + name] = ("--" + name, "true", _flag(key, option))
            negatives = _negative_flags(option, name)
            if negatives:
                answers["--no-" + name] = ("--" + name, "false", negatives[0])
    no_value = switches | {
        "--null-" + key.replace("_", "-") for key, *_, nullable, _ in fields if nullable
    }
    counts = {}
    for arg in args[:stop]:
        for token in _expand(arg, aliases, switches):
            flag, equals, _ = token.partition("=")
            if flag in answers:
                flag, answer, spelling = answers[flag]
                if equals:
                    raise _Usage(f"{spelling} takes no value.")
                token = f"{flag}={answer}"
            supplied.add(flag)
            if flag in counters:
                if equals:
                    raise _Usage(
                        f"{_public_flag(flag, options)} takes no value. Repeat it to increase the count."
                    )
                # Keep the first occurrence in place so a preceding option
                # cannot consume a later word as its missing value.
                if flag in counts:
                    if (
                        tokens
                        and tokens[-1].startswith("--")
                        and "=" not in tokens[-1]
                        and tokens[-1] not in no_value
                    ):
                        raise _Usage(
                            f"Missing value for {_public_flag(tokens[-1], options)}."
                        )
                    index, total = counts[flag]
                    counts[flag] = index, total + 1
                    continue
                counts[flag] = len(tokens), 1
            tokens.append(token)
    for flag, (index, total) in counts.items():
        tokens[index] = f"{flag}={total}"
    if conversions:
        tokens = _tuple_options(tokens, conversions, options, fields, no_value)
    # Only inspect option names after tuple rows have consumed their data.
    # A child can deliberately declare the same spelling as the root.
    if root_flags:
        local = no_value | {
            "--" + key.replace("_", "-")
            for key, kind, _, _, keyword, nullable, required in fields
            if _named(kind, keyword, nullable, required, options.get(key))
        }
        for token in tokens:
            flag = token.partition("=")[0]
            if flag in root_flags and flag not in local:
                raise _Usage(
                    f"No such option: {flag}. Put {flag} before the command name."
                )
    # Diagnose missing values before prompting, using only public spellings.
    for index, token in enumerate(tokens):
        if token in no_value or not token.startswith("--") or "=" in token:
            continue
        following = tokens[index + 1] if index + 1 < len(tokens) else None
        if (
            following is not None
            and following != "-h"
            and not following.startswith("--")
        ):
            continue
        for key, kind, _, _, keyword, nullable, required in fields:
            option = options.get(key)
            if token == "--" + key.replace("_", "-") and _named(
                kind, keyword, nullable, required, option
            ):
                label = _flag(key, option)
                message = f"Option '{label}' requires an argument."
                if following:
                    message += f" Use {label}=VALUE for text that looks like an option."
                raise _Usage(message)
    if agreed is not None and "--yes" in tokens:
        agreed.append("--yes")
        tokens = [token for token in tokens if token != "--yes"]
    if syntax_only:
        return tokens + args[stop:]
    for key, kind, choices, default, _, nullable, required in fields:
        if key not in options:
            continue
        option = options[key]
        name = key.replace("_", "-")
        flag = "--" + name
        if (
            flag in supplied
            or (nullable and "--null-" + name in supplied)
            or (kind == "bool" and not required and "--no-" + name in supplied)
        ):
            continue
        value = next(
            (
                value
                for name in _env_names(option.env)
                if (value := os.environ.get(name)) is not None
                and (value != "" or not option.ignore_empty_env)
            ),
            None,
        )
        if (
            value is None
            and key not in defaults
            and option.prompt
            and simulated is not None
            and "CI" not in os.environ
            and (simulated or sys.stdin.isatty() and sys.stderr.isatty())
        ):
            value = _prompt(option, simulated, kind, choices, default)
            if prompted is not None:
                prompted[key] = simulated
        if value is None:
            continue
        if kind in ("strings", "integers", "floats", "booleans"):
            conversion = conversions.get(key) if conversions else None
            words = _environment_words(value, conversion)
            if not words and required:
                raise _Usage(f"Missing option '{_flag(key, option)}'.")
            tokens.extend(f"{flag}={word}" for word in words)
            continue
        if kind == "bool" and not required:
            try:
                enabled = _native.command_boolean(value)
            except ValueError as error:
                raise _Usage(
                    f"Invalid value for '{_flag(key, option)}': {error}"
                ) from None
            tokens.append(flag if enabled else "--no-" + name)
        else:
            tokens.append(f"{flag}={value}")
    return tokens + args[stop:]


@dataclass(frozen=True, slots=True)
class _SuggestionContext:
    info_name: str
    command: tuple[str, ...]
    shell: str


@dataclass(frozen=True, slots=True)
class _SuggestionParameter:
    name: str


def _report_suggestion(diagnostics, event):
    # Decode only indexes into our own public snapshot. Do not send the hook
    # any input from stdin, even if the native executable is out of date.
    try:
        index, word, length = (event[key] for key in ("diagnostic", "word", "length"))
        if any(type(value) is not int or value < 0 for value in (index, word, length)):
            raise ValueError
        callback, ctx, param, words = diagnostics[index]
        suggestion = words[word]
        if length > len(suggestion) or len(suggestion) > 128:
            raise ValueError
    except (IndexError, KeyError, ValueError, TypeError):
        raise console.CommandError("Invalid completion diagnostic.") from None
    # The native parser emits an event only after consuming all prior words.
    values = {"ctx": ctx, "param": param, "args": [], "incomplete": suggestion[:length]}
    try:
        with redirect_stdout(sys.stderr):
            callback(**{key: values[key] for key in _suggestion_inputs(callback)})
    except (Exception, SystemExit):  # noqa: BLE001 - keep diagnostic failures private
        raise console.CommandError("Completion diagnostic failed.") from None


def _query_completion(manifest, shell, *, trace, diagnostics):
    """Send the same bounded public snapshot and words as the shell adapters."""
    import subprocess

    from .docs import _executable

    if not console._input_enabled.get() or sys.stdin is None or sys.stdin.isatty():
        raise _Usage("Pipe one completion word per line to --stdin.")
    limit = 1_048_576  # hug completion --stdin caps the complete frame at 1 MiB.
    words = sys.stdin.read(limit + 1)
    if not words or "\x00" in words or "\r" in words:
        raise _Usage("Supply one word per line. Use a blank line for an empty prefix.")
    request = (manifest + "\n" + words).encode("utf-8")
    if len(request) > limit:
        raise _Usage("Completion request exceeds 1 MiB.")
    try:
        args = [_executable(), "completion", "--stdin"]
        if shell != "bash":
            args.append("--descriptions")
        result = subprocess.run(
            args, input=request, capture_output=True, timeout=10, check=True
        )
    except (OSError, subprocess.SubprocessError):
        raise console.CommandError(
            "Cannot query the installed Hug executable."
        ) from None
    if result.stderr and (trace or diagnostics):
        # Only the active slot can emit a diagnostic.
        try:
            event = json.loads(result.stderr)
        except (ValueError, UnicodeError):
            raise console.CommandError("Invalid completion diagnostic.") from None
        if isinstance(event, dict) and "diagnostic" in event:
            _report_suggestion(diagnostics, event)
        elif trace:
            print(result.stderr.decode("utf-8").rstrip("\n"), file=sys.stderr)
    if not result.stdout:
        return 0
    return _output(result.stdout.decode("utf-8").removesuffix("\n"))


def _completion(paths, prog, shell, *, query=False, installing=False, default=None):
    """Export public choices once. No app discovery or execution on Tab."""

    def inert(word):
        return bool(re.fullmatch(r"[A-Za-z0-9_.-]+", word))

    commands = {}
    trace = False
    diagnostics = []
    if query:
        # Reject reusing an application operation as the diagnostic hook.
        operations = {id(default)}
        for entry in paths.values():
            operations.add(id(entry.function))
            operations.update(map(id, entry.callbacks))
            operations.update(id(finish) for _, finish in entry.finishers)
    with AsyncBridge() as bridge:
        for path, entry in paths.items():
            if entry.command_hidden or any(
                section.hidden for section in entry.command_sections
            ):
                continue
            if not all(map(inert, path)):
                continue
            plan, options, _, conversions, files = _command_plan(entry, bridge)
            flags = {"--version": None} if entry.command_version is not None else {}
            positional = []
            for key, kind, values, _, keyword, nullable, required in plan[3]:
                option = options.get(key, OptionPlan())
                choices = []
                if option.hidden:
                    if not _named(kind, keyword, nullable, required, option):
                        positional.append([])
                    continue
                conversion = conversions.get(key)
                if isinstance(conversion, _Scalar) and conversion.choices:
                    values = conversion.choices
                if not option.hide_input and not _private_input(key, option):
                    if kind in ("str", "strings") and values and option.show_choices:
                        choices = [v for v in values if inert(v)]
                        if choices and not option.case_sensitive:
                            choices = {"words": choices, "ignore_case": True}
                    elif option.suggest_stem:
                        source = option.suggest_stem
                        marker = options[source]
                        spellings = list(
                            marker.names or ("--" + source.replace("_", "-"),)
                        )
                        spellings.extend(marker.aliases)
                        if marker.short:
                            spellings.append(marker.short)
                        choices = {"words": [], "stem_from": spellings}
                    elif option.suggest:
                        labels = {}
                        for item in option.suggest:
                            if isinstance(item, tuple):
                                word, label = item
                                labels[word] = label
                            else:
                                word = item
                            choices.append(word)
                        observe = query and option.on_suggest is not None
                        if (
                            labels
                            or option.suggest_once
                            or option.trace_suggestions
                            or observe
                        ):
                            choices = {"words": choices, "descriptions": labels}
                            # Aliases share a public spelling, never a private Python name.
                            public = (option.names or ("--" + key.replace("_", "-"),))[
                                0
                            ]
                            if observe:
                                if id(option.on_suggest) in operations:
                                    raise _Usage(
                                        "Use a separate diagnostic function for on_suggest."
                                    )
                                choices["diagnostic"] = len(diagnostics)
                                label = (
                                    key
                                    if isinstance(option, _Positional)
                                    else public.lstrip("-/").replace("-", "_")
                                )
                                diagnostics.append(
                                    (
                                        option.on_suggest,
                                        _SuggestionContext(prog, path, shell),
                                        _SuggestionParameter(label),
                                        choices["words"],
                                    )
                                )
                            if option.suggest_once:
                                choices["once"] = public
                            if option.trace_suggestions:
                                choices["trace"] = public
                                trace = True
                    elif (
                        isinstance(option, _Positional) and option.suggest_files
                    ) or _path_option(key, option, conversions, files):
                        choices = ["/"]
                if not _named(kind, keyword, nullable, required, option):
                    positional.append(choices)
                    continue
                name = key.replace("_", "-")
                if not inert(name):
                    continue
                if _switch(kind, required, option):
                    choices = None
                    for negative in _negative_flags(option, name):
                        flags[negative] = None
                    if not option.positive:
                        continue
                if option.count:
                    choices = None
                if nullable and not (kind == "bool" and option.names):
                    flags["--null-" + name] = None
                for spelling in option.names or ("--" + name,):
                    flags[spelling] = choices
                for alias in option.aliases:
                    flags[alias] = choices
                if option.short:
                    flags[option.short] = choices
            command = {"flags": flags, "positional": positional}
            if not entry.command_help_option:
                command["help_option"] = False
            if path:
                doc = entry.command_short_help
                if doc is None:
                    doc = plan[2] if entry.command_help is None else entry.command_help
                summary = (doc or "").partition("\f")[0].partition("\n")[0]
                summary = _render_help(summary, entry.command_markup, completion=True)
                if re.fullmatch(r"[A-Za-z0-9 .,!?_:/-]{1,240}", summary):
                    command["description"] = summary
            commands[" ".join(path)] = command
    manifest = json.dumps(commands, sort_keys=True)
    script = _native.completion_script(
        shell, prog.removesuffix(".exe"), manifest, trace=trace
    )
    if not script:
        raise _Usage(
            "Use --completion bash, zsh, fish or powershell on a named console script."
        )
    if installing:
        from ._completion_install import activation, install

        try:
            path = install(shell, prog.removesuffix(".exe"), script + "\n")
        except ValueError as error:
            raise _Usage(str(error)) from None
        return _output(
            f"{shell} completion installed in {path}. {activation(shell, path)}"
        )
    return (
        _query_completion(manifest, shell, trace=trace, diagnostics=diagnostics)
        if query
        else _output(script)
    )


def _root_options(callback):
    if inspect.isfunction(callback) or inspect.ismethod(callback):
        for param in shape(callback).parameters.values():
            if not param.name.startswith("_") and param.annotation is not param.empty:
                yield param


def _split_root(args, plan, aliases, options, paths, folded):
    # Find the command boundary only. Leave all parsing and validation to Rust.
    flags = {}
    public = set()
    argument = None
    for key, kind, _, _, _, nullable, required in plan[3]:
        name = key.replace("_", "-")
        marker = options.get(key, OptionPlan())
        if isinstance(marker, _Positional):
            if argument is not None:
                raise _Usage(
                    "Use at most one optional root argument before the command."
                )
            argument = key
            continue
        switch = _switch(kind, required, options.get(key))
        if _public_hint(key, marker):
            if marker.positive:
                public.update(marker.names or ("--" + name,))
                public.update(marker.aliases)
            if switch:
                public.update(_negative_flags(marker, name))
        flags["--" + name] = switch
        if switch:
            flags["--no-" + name] = True
        if nullable:
            flags["--null-" + name] = True
    if reserved := flags.keys() & {
        "--version",
        "--no-input",
        "--completion",
        "--install-completion",
        "--traceback",
    }:
        raise _Usage(f"Reserved root option {min(reserved)}.")
    switches = _switches(plan[3], options) | _counters(options)
    for counter in _counters(options):
        flags[counter] = True
    index = 0
    while index < len(args) and (
        args[index].startswith("-") or args[index].partition("=")[0] in aliases
    ):
        if args[index] in ("--help", "-h") or (argument and args[index] == "--"):
            break
        flag, equals, _ = _expand(args[index], aliases, switches)[-1].partition("=")
        if flag not in flags:
            raise _unknown(flag, f"Unknown root option {flag}.")
        index += 1
        if not flags[flag] and not equals:
            if (
                index == len(args)
                or args[index].startswith("--")
                or re.match(r"^-[a-zA-Z]", args[index])
            ):
                raise _Usage(f"Missing value for {_public_flag(flag, options)}.")
            index += 1
    if argument and index < len(args):
        word = args[index]
        # Known commands (including aliases) win over the optional value.
        # An explicit separator quotes one word, even a command name.
        if word == "--":
            if index + 2 >= len(args):
                raise _Usage("Supply a root argument and command after --.")
            index += 2
        elif word not in ("--help", "-h") and index + 1 < len(args):
            first = folded.get(((), word.casefold()), word)
            if not any(path[0] == first for path in paths):
                index += 1
    return args[:index], args[index:], public, argument


def _command_summary(entry):
    doc = entry.command_short_help
    if doc is None:
        doc = entry.command_help
    if doc is None:
        from ._worker import _command_doc

        doc = _command_doc(entry.function)
    return (doc or "").partition("\f")[0].partition("\n")[0]


def _select(paths, args, prog, flags, group, root_panels, root_argument):
    from ._registry import _CommandSection, _section

    markup = None
    empty = _CommandSection()
    sections = {(): _section(group) if group else empty}
    for parts, entry in paths.items():
        for depth, section in enumerate(entry.command_sections, 1):
            key = parts[:depth]
            previous = sections.setdefault(key, section)
            if (
                previous.hidden != section.hidden
                or previous.deprecated != section.deprecated
                or previous.panel != section.panel
                or (previous != empty and section != empty and previous != section)
            ):
                raise _Usage(f"Conflicting command help for {' '.join(key)}.")
            if previous == empty:
                sections[key] = section
    prefix = ()
    while prefix not in paths:
        section = sections.get(prefix, empty)
        markup = section.markup or markup
        depth = len(prefix)
        children = set()
        visible = {}
        for parts, entry in paths.items():
            if parts[:depth] == prefix:
                key = parts[depth]
                children.add(key)
                # Explicit navigation can enter a hidden group. Once inside,
                # only its own hidden children should remain unlisted.
                if not entry.command_hidden and not any(
                    part.hidden for part in entry.command_sections[depth:]
                ):
                    visible[key] = entry
        if len(args) == depth or args[depth] in ("--help", "-h"):
            width = _help_layout.columns(markup)
            description, epilog = _help_prose(
                section.help,
                section.epilog,
                markup,
                width,
                section.reflow or (group and group.reflow),
            )
            longest = max(map(len, visible), default=0)
            panels = {"Commands": []}
            for key, entry in visible.items():
                path = (*prefix, key)
                leaf = path in paths
                if leaf:
                    panel, deprecated = entry.command_panel, entry.deprecated
                    summary = _command_summary(entry)
                else:
                    child = sections.get(path, empty)
                    panel, deprecated = child.panel, child.deprecated
                    doc = child.help if child.summary is None else child.summary
                    summary = (doc or "").partition("\f")[0].partition("\n")[0]
                style = entry.command_markup if leaf else markup
                summary = _render_help(summary, style)
                warning = "(deprecated) " if deprecated else ""
                if not style:
                    summary = _help_layout.summary(
                        width, longest + len(warning), summary
                    )
                summary = warning + summary
                panels.setdefault(panel or "Commands", []).append(
                    f"  {key}  {summary}".rstrip()
                )
            missing = len(args) == depth and group is not None and group.require_command
            write = partial(print, file=sys.stderr) if missing == "stderr" else _output
            usage = [section.options_metavar]
            if root_argument:
                if depth:
                    prog = f"{prog} {root_argument}"
                else:
                    usage.append(root_argument)
            write(
                _help_layout.usage(
                    width,
                    " ".join((prog, *prefix)),
                    *usage,
                    "[COMMAND [ARGS]...]"
                    if not depth and getattr(group, "default", None) is not None
                    else "COMMAND [ARGS]...",
                )
            )
            if description:
                write("\n" + description)
            _print_panels(panels, markup, write=write)
            if depth:
                _print_options(width, [], markup, write=write)
            else:
                if group:
                    flags.insert(
                        0,
                        _help_layout.option(
                            width, "--version", "Show the application version."
                        ),
                    )
                _print_options(
                    width,
                    flags,
                    markup,
                    completion=not group or group.completion,
                    root=True,
                    write=write,
                )
                _print_panels(root_panels, markup, write=write)
            if epilog:
                write("\n" + epilog)
            return 2 if missing else 0
        if args[depth] not in children:
            word = args[depth]
            if word.startswith("--") and word != "--":
                raise _unknown(word.partition("=")[0], "No such option.")
            if re.match(r"^-[a-zA-Z]", word):
                raise _unknown(word[:2], "No such option.")
            message = "No such command."
            if (not group or group.suggest_commands) and 2 <= len(args[depth]) <= 64:
                from difflib import get_close_matches

                suggestions = get_close_matches(
                    args[depth],
                    [key for key in visible if len(key) <= 64],
                    n=3,
                    cutoff=0.7,
                )
                if suggestions:
                    message += (
                        " Did you mean " + " or ".join(map(repr, suggestions)) + "?"
                    )
            if visible and (not group or group.suggest_commands):
                message += f" Choose from {', '.join(visible)}."
            raise _Usage(message)
        # A valid child selects this group. Its own help and unknown
        # children do not enter it, even when the group is deprecated.
        if prefix and sections.get(prefix, empty).deprecated:
            name = " ".join(prefix)
            print(f"Warning: command group {name!r} is deprecated.", file=sys.stderr)
        prefix += (args[depth],)
    return paths[prefix], args[len(prefix) :]


def _finite_number(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("Expected a finite number.")
    return value


def _check_option(option, key, value, label, choices=()):
    """A check can reject input. It cannot rewrite a validated value."""
    check = option.check
    rejected = _Rejected if option.atomic else _Usage
    try:
        signature = inspect.signature(check)
    except Exception:  # noqa: BLE001 - a custom signature can expose private data
        raise _Usage(f"{label}: cannot inspect check parameters.") from None
    parameter = signature.parameters.get("name")
    kwargs = (
        {"name": key} if parameter and parameter.kind == parameter.KEYWORD_ONLY else {}
    )
    try:
        signature.bind(value, **kwargs)
    except TypeError:
        raise _Usage(
            f"{label}: check must accept one value and may take keyword-only name."
        ) from None
    try:
        result = check(value, **kwargs)
    except console.CommandError as error:
        public = _public_hint(key, option)
        flags = [label]
        if public:
            flags.extend(
                name
                for name in (*option.names, *option.aliases, option.short)
                if name and name != label
            )
        hint = error.hint or " / ".join(f"'{name}'" for name in flags)
        if isinstance(error, console.MissingParameter):
            message = f"Missing parameter {hint}."
            reason = str(error)
            if reason:
                message += " " + reason
                if not reason.endswith((".", "!", "?")):
                    message += "."
            if choices and public:
                message += " Choose from: " + ", ".join(choices) + "."
            failure = _Usage(message)
            failure.detail = console.MissingParameter(
                reason or f"Missing parameter: {key}"
            )
            raise failure from None
        if option.atomic and isinstance(error, console.Abort):
            raise
        raise rejected(f"Invalid value for {hint}: {error}") from None
    except Exception:  # noqa: BLE001 - a validator may include private input in an exception
        raise _Usage(f"Invalid value for '{label}'.") from None
    if result is False:
        raise rejected(f"Invalid value for '{label}'.")
    if result is not None and result is not True:
        if inspect.iscoroutine(result):
            result.close()
        raise _Usage(f"{label}: a check must return a boolean or None.")


def _check_before_version(tokens, options):
    """Visit explicit text options in argv order after native syntax validation."""
    for index, token in enumerate(tokens):
        if token in ("--version", "--"):
            break
        if not token.startswith("--"):
            continue
        # Aliases and clusters are already canonical. A separate option value
        # cannot start with --. Only the first = separates a literal value.
        flag, attached, value = token.partition("=")
        key = flag[2:].replace("-", "_")
        option = options.get(key)
        if option and option.check_before_version:
            if not attached:
                value = tokens[index + 1]
            _check_option(option, key, value, _flag(key, option))


def _validate(values, options, fields, conversions=None, *, public_paths=()):
    """Validate bound inputs before resources, callbacks or handlers run."""
    for key, _, choices, default, *_ in fields:
        option = options.get(key)
        if option is None:
            continue
        # Rust omits absent inputs so that Python defaults stay intact.
        value = values.get(key, default)
        flag = key if isinstance(option, _Positional) else _flag(key, option)
        if option.clamp is not None and value is not None and key in values:
            value = values[key] = _clamp(value, option.clamp)
        conversion = conversions.get(key) if conversions else None
        if isinstance(conversion, _Scalar) and conversion.limit and value is not None:
            conversion.limit.validate(value, flag)
        if option.atomic and (value == "-" or isinstance(value, io.IOBase)):
            raise _Usage(f"{flag}: atomic replacement requires a file path.")
        if option.check is not None:
            _check_option(
                option,
                key,
                value.copy() if isinstance(value, list) else value,
                flag,
                choices,
            )
        if value is None:
            continue
        if option.format == "json":
            try:
                obj = json.loads(
                    value, parse_constant=_finite_number, parse_float=_finite_number
                )
            except (ValueError, RecursionError):
                raise _Usage(f"{flag}: expected a JSON object.") from None
            if not isinstance(obj, dict):
                raise _Usage(f"{flag}: expected a JSON object.")
            values[key] = obj
        if (
            option.exists
            or option.path in ("file", "directory")
            or option.readable
            or option.writable
            or option.resolve
        ):
            # Capture only the caller's word. Resolving a relative path or a
            # symlink must never put local directory names in diagnostics.
            supplied = f" {value!r}" if key in public_paths and key in values else ""
            path = Path(value)
            try:
                if option.resolve:
                    path = path.resolve()
                    values[key] = str(path)
                exists = path.exists()
                if option.exists and not exists:
                    kind = option.path if isinstance(option.path, str) else "path"
                    raise _Usage(
                        f"Invalid value for '{flag}': {kind}{supplied} does not exist."
                    )
                if exists and option.path == "file" and not path.is_file():
                    subject = f"file{supplied}" if supplied else "path"
                    reason = (
                        f"{subject} is a directory"
                        if path.is_dir()
                        else "expected a file"
                    )
                    raise _Usage(f"Invalid value for '{flag}': {reason}.")
                if exists and option.path == "directory" and not path.is_dir():
                    subject = f"directory{supplied}" if supplied else "path"
                    reason = (
                        f"{subject} is a file"
                        if path.is_file()
                        else "expected a directory"
                    )
                    raise _Usage(f"Invalid value for '{flag}': {reason}.")
                if exists and option.readable and not os.access(path, os.R_OK):
                    raise _Usage(
                        f"Invalid value for '{flag}': path{supplied} is not readable."
                    )
                if exists and option.writable and not os.access(path, os.W_OK):
                    raise _Usage(
                        f"Invalid value for '{flag}': path{supplied} is not writable."
                    )
            except (OSError, RuntimeError):
                raise _Usage(f"{flag}: cannot inspect path.") from None


def _standalone(function, *, offered=False):
    """Resolve one command without publishing a registration on import or invocation."""
    from ._registry import (
        Registration,
        _declared_command,
        protected,
        runs_alone,
    )

    module = inspect.getmodule(function) or function
    if protected(function) or not (offered or runs_alone(module, function)):
        raise _Usage("Pass the declaring Group to preserve its command policy.")
    entry = Registration(
        "cli",
        function.__name__,
        function,
        None,
        {},
        None,
        function.__code__.co_firstlineno,
    )
    try:
        return module, _declared_command(function, entry, standalone=True)
    except (TypeError, ValueError) as error:
        raise _Usage(str(error)) from None


def _default_command(group):
    """Bind the root action with the same checks as a named command."""
    from ._argument import _declared_cli

    fn = group.default
    if (
        not inspect.isfunction(fn)
        or inspect.signature(fn).parameters
        or inspect.isgeneratorfunction(fn)
        or inspect.isasyncgenfunction(fn)
        or hasattr(fn, "__wrapped__")
        or _declared_cli.get(id(fn)) is fn
    ):
        raise _Usage("Use a plain function without parameters for default=.")
    _, entry = _standalone(fn, offered=True)
    return replace(
        entry,
        grouped=True,
        command_env_prefix=group.env_prefix,
        group_checks=group.requires,
        callbacks=tuple(f for f in group.callbacks if f is not fn),
        command_result=group.cli_result,
        finishers=((-1, group.finish),) if group.finish is not None else (),
    )


def _decode_default(value, caller_stdin):
    """Read text defaults in the caller's input encoding, then the filesystem's."""
    filesystem = sys.getfilesystemencoding()
    if sys.platform == "win32":
        import locale

        encoding = locale.getpreferredencoding()
    else:
        encoding = getattr(caller_stdin, "encoding", None) or filesystem
    for codec in dict.fromkeys((encoding, filesystem)):
        try:
            return value.decode(codec)
        except UnicodeError:
            continue
        except LookupError:
            raise ValueError from None
    return value.decode("utf-8", "replace")


def _runner_value(value, caller_stdin=UNSET):
    """Encode a test input as data for the command binder, never as argv."""
    from datetime import date, time
    from enum import Enum
    from uuid import UUID

    if isinstance(value, Enum):
        value = value.value
    if isinstance(value, os.PathLike):
        return os.fsdecode(value)
    if isinstance(value, bytes):
        if caller_stdin is not UNSET:
            return _decode_default(value, caller_stdin)
        return value.decode("utf-8", "replace")
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if value is None or type(value) in (int, str, float, bool):
        return value
    raise TypeError


def _runner_defaults(
    defaults, fields, options, conversions, files, typed, caller_stdin
):
    """Select only absent public inputs. Retain borrowed streams in Python."""
    factories = {
        key: opt.default_factory
        for key, opt in options.items()
        if opt.default_factory is not None
    }
    sources = {
        key: opt.sources
        for key, opt in options.items()
        if isinstance(opt, _Positional) and opt.sources
    }
    if not defaults and not factories and not sources:
        return None

    def resolve(missing):
        from datetime import datetime, timedelta

        values = {}
        for key, kind, _, _, keyword, nullable, required in fields:
            if key not in missing:
                continue
            if key in sources:
                value = next(
                    (os.environ[name] for name in sources[key] if name in os.environ),
                    None,
                )
                if value is not None:
                    if kind in ("strings", "integers", "floats", "booleans"):
                        value = _environment_words(value, conversions.get(key))
                        if required and not value:
                            raise _Usage(f"Missing argument '{key}'.")
                    values[key] = value
                    continue
            if key not in defaults and key not in factories:
                continue
            named = _named(kind, keyword, nullable, required, options.get(key))
            label = _flag(key, options.get(key)) if named else key
            value = defaults[key] if key in defaults else factories[key]()
            if isinstance(files, _Files):
                # Only an explicit command-line path can be included in an error.
                files.public_paths.discard(key)
            conversion = conversions.get(key)
            if (
                isinstance(conversion, (_Scalar, _Collection))
                and conversion.show_in_errors
            ):
                conversions[key] = replace(conversion, show_in_errors=False)
            text_input = UNSET
            if (
                key in defaults
                and kind in ("str", "strings")
                and conversion is None
                and key not in files
                and not (key in options and (options[key].path or options[key].exists))
            ):
                text_input = caller_stdin
            try:
                if key in files and isinstance(value, io.IOBase):
                    mode = files[key]
                    if ("b" in mode) == isinstance(
                        value, io.TextIOBase
                    ) or value.closed:
                        raise TypeError
                    # Only a selected default installs a borrowed stream.
                    # An explicit dash always retains its standard meaning.
                    typed[key] = value
                    values[key] = "-"
                elif (
                    isinstance(conversion, _Scalar)
                    and conversion.convert is _empty_false
                    and type(value) is bool
                ):
                    values[key] = str(value)
                elif (
                    isinstance(conversion, _Scalar)
                    and conversion.annotation in (datetime, timedelta)
                    and type(value) is conversion.annotation
                ):
                    # A datetime already has a time, even when the accepted
                    # textual formats would discard the hour and minute.
                    typed[key] = value
                    values[key] = str(value)
                elif kind in ("strings", "integers", "floats", "booleans"):
                    if not isinstance(value, (tuple, list)):
                        if isinstance(conversion, _Collection) and conversion.count:
                            raise _Usage(
                                f"Invalid value for '{label}': value is not a valid tuple."
                            )
                        # A numeric scalar is one item. Text is ambiguous
                        # (one word or many), so still require a sequence.
                        plain_list = conversion is None or (
                            isinstance(conversion, _Collection)
                            and conversion.container is list
                            and not conversion.rows
                        )
                        if (
                            key not in defaults
                            or not plain_list
                            or type(value) not in (int, float, bool)
                        ):
                            raise TypeError
                        value = [value]
                    # A factory may supply zero items. Keep the required-input
                    # check for runner overrides and enforce fixed arity below.
                    if required and not value and key in defaults:
                        raise _Usage(
                            f"Missing {'option' if named else 'argument'} '{label}'."
                        )
                    if (
                        isinstance(conversion, _Collection)
                        and conversion.count
                        and len(value) != conversion.count
                    ):
                        raise _Usage(
                            f"Invalid value for '{label}': {conversion.count} values are required, but {len(value)} given."
                        )
                    if isinstance(conversion, _Collection) and conversion.columns:
                        rows = value if conversion.rows else [value]
                        if any(
                            not isinstance(row, (tuple, list))
                            or len(row) != len(conversion.columns)
                            or any(item is None for item in row)
                            for row in rows
                        ):
                            raise TypeError
                        values[key] = [
                            str(_runner_value(item)) for row in rows for item in row
                        ]
                    else:
                        values[key] = [
                            _runner_value(item, text_input) for item in value
                        ]
                else:
                    values[key] = _runner_value(value, text_input)
            except _Usage:
                raise
            except (ValueError, TypeError, OSError):
                raise _Usage(f"Invalid value for '{label}'.") from None
        return values

    return resolve


def _command_defaults(default_map, entry, standalone):
    if not default_map or standalone:
        return default_map
    # A group accepts the canonical command path, including mounted groups.
    current = default_map
    for name in entry.name.split():
        if not isinstance(current.get(name), Mapping):
            break
        current = current[name]
    return current


def _program_name():
    """Preserve python -m in help without mistaking a runner for a module."""
    executable = sys.argv[0]
    spec = getattr(sys.modules.get("__main__"), "__spec__", None)
    if spec is not None and spec.origin == executable:
        module = spec.name.removesuffix(".__main__")
        if all(part.isidentifier() for part in module.split(".")):
            return f"python -m {module}"
    return Path(executable).name


def _check_debug_fields(names, fields, options):
    public = {field[0] for field in fields}
    for name in names:
        marker = options.get(name)
        if name not in public or _private_input(name, marker):
            raise _Usage("Only public command inputs may be shown in a traceback.")
        if marker is None:
            continue
        if (
            marker.hidden
            or marker.hide_input
            or not marker.show_choices
            or marker.env
            or getattr(marker, "sources", ())
        ):
            raise _Usage("Only public command inputs may be shown in a traceback.")


def _finishers(entry):
    """Prepare public result projections before the handler can have effects."""
    if not entry.finishers or entry.command_result in ("status", "silent", "stdout"):
        return ()
    from ._projection import compile_result

    return tuple(
        (scope, finish, compile_result(signature(finish).return_annotation))
        for scope, finish in entry.finishers
    )


def _command_paths(entries, *, case_sensitive):
    paths = {}
    for entry in entries:
        if entry.kind == "cli":
            for path in (entry.name, *entry.aliases):
                parts = tuple(path.split())
                if parts in paths:
                    raise _Usage(f"Conflicting command {path}.")
                paths[parts] = entry
    for path in paths:
        if any(path[:index] in paths for index in range(1, len(path))):
            raise _Usage(f"Command hides a nested command: {' '.join(path)}.")
    folded = {}
    if not case_sensitive:
        for path in paths:
            for depth, word in enumerate(path):
                key = (path[:depth], word.casefold())
                if folded.setdefault(key, word) != word:
                    raise _Usage(
                        "Conflicting case-insensitive command names or aliases."
                    )
    return paths, folded


def _command_words(args, folded):
    """Normalize only known path segments, stopping before option or payload words."""
    if not folded:
        return args
    words = list(args)
    for index, word in enumerate(words):
        match = folded.get((tuple(words[:index]), word.casefold()))
        if match is None:
            break
        words[index] = match
    return words


@dataclass(slots=True)
class _UsageReport:
    as_exception: bool
    help_available: bool = True


def _agree(text, name):
    """Ask the person at the terminal, in the words of hug-cli."""
    from _hug_cli import _launch

    answer = _launch.agreed(text, name)
    if answer is not True:
        said = (
            f"{text} Add --yes to confirm."
            if answer is None
            else "stopped. Nothing was done."
        )
        _launch.say(console._diagnostic(f"{name}: {said}"))
        raise console.Exit(2 if answer is None else 1)
    return True


def _dispatch(
    group,
    args,
    overrides,
    simulated,
    sig,
    inferred,
    default_map,
    caller_stdin,
    positional_collections,
    public_choices,
    markup,
    debug_show,
    capture,
    usage,
):
    from ._registry import CLI, Group, bindings
    from ._worker import _print_command

    standalone = inspect.isfunction(group)
    if standalone:
        group, inferred = _standalone(group)
        if markup is not None:
            if (
                inferred.command_markup is not None
                and inferred.command_markup != markup
            ):
                declared = (
                    "Markdown" if inferred.command_markup == "markdown" else "Rich"
                )
                raise _Usage(
                    f"Use a matching markup setting or omit markup= for a command declaring {declared} help."
                )
            inferred = replace(inferred, command_markup=markup)
        if positional_collections or public_choices is not None:
            inferred = replace(
                inferred,
                command_positional_collections=positional_collections,
                command_public_choices=public_choices,
            )
    paths, folded = _command_paths(
        (inferred,) if inferred else bindings(group),
        case_sensitive=not isinstance(group, CLI) or group.case_sensitive,
    )
    prog = _program_name()
    if not standalone and inspect.ismodule(group) and getattr(group, "__file__", None):
        prog = f"hug run {Path(group.__file__).name}"
    root = isinstance(group, Group)
    if args and args[0] in ("--completion", "--install-completion"):
        installing = args[0] == "--install-completion"
        if root and not group.completion:
            raise _Usage("Completion is disabled for this application.")
        if installing and len(args) > 2:
            raise _Usage("Use --install-completion [bash|fish|zsh|powershell].")
        query = args[2:] == ["--stdin"]
        if len(args) > 2 and not query:
            raise _Usage(
                "Choose bash, zsh, fish or powershell, optionally followed by --stdin."
            )
        # SHELL is only a name hint. Never run it or inspect the path.
        shell = (
            args[1] if len(args) > 1 else os.path.basename(os.environ.get("SHELL", ""))
        )
        if shell in ("pwsh", "pwsh.exe", "powershell.exe"):
            shell = "powershell"
        if installing:
            if shell not in ("bash", "fish", "zsh", "powershell"):
                label = (
                    f"Shell {shell}"
                    if len(args) == 2 and re.fullmatch(r"[a-zA-Z0-9.-]{1,32}", shell)
                    else "Shell"
                )
                raise _Usage(
                    f"{label} is not supported or SHELL is unset. Use --install-completion bash, fish, zsh or powershell."
                )
            # An existing application option must never turn into a file write.
            target = (
                inferred.function
                if standalone
                else (group.callbacks[0] if root and group.callbacks else None)
            )
            if (
                target is not None
                and "install_completion" in inspect.signature(target).parameters
            ):
                raise _Usage("Reserved option --install-completion.")
        if len(args) == 1 and shell not in ("bash", "zsh", "fish", "powershell"):
            raise _Usage(
                "Unsupported or missing SHELL. Use --completion bash, zsh, fish or powershell."
            )
        return _completion(
            {(): inferred} if standalone else paths,
            prog,
            shell,
            query=query,
            installing=installing,
            default=group.default if isinstance(group, CLI) else None,
        )
    if root and args == ["--version"]:
        return _output(prog, group.version or "1.0")
    with AsyncBridge() as bridge:
        bridge.provider_overrides = overrides
        flags = []
        callback = group.callbacks[0] if root and group.callbacks else None
        root_plan = None
        root_flags = ()
        root_argument = None
        root_panels = {}
        try:
            if any(_root_options(callback)) or (
                (inspect.isfunction(callback) or inspect.ismethod(callback))
                and any(
                    isinstance(marker, ArgumentPlan)
                    for _, marker in _input_markers(callback)
                )
            ):
                root_plan, settings, aliases, _, _ = _plan(
                    callback, bridge, env_prefix=getattr(group, "env_prefix", None)
                )
                root_args, args, root_flags, root_argument = _split_root(
                    args, root_plan, aliases, settings, paths, folded
                )
                if root_argument and (
                    not paths or getattr(group, "default", None) is not None
                ):
                    raise _Usage(
                        "Use a root argument with named commands and no default action."
                    )
                if not args or args[0] in ("--help", "-h"):
                    flags.extend(
                        _labels(
                            root_plan[3],
                            settings,
                            panels=root_panels,
                            markup=group.markup,
                        )[1]
                    )
            default_action = (
                isinstance(group, CLI) and group.default is not None and not args
            )
            if standalone:
                selected = inferred, args
            elif default_action:
                selected = _default_command(group), args
            else:
                selected = _select(
                    paths,
                    _command_words(args, folded),
                    prog,
                    flags,
                    group if root else None,
                    root_panels,
                    f"[{root_argument}]" if root_argument else None,
                )
            if isinstance(selected, int):
                return selected
            entry, args = selected
            if entry.command_elsewhere:
                shown = ", ".join(f"{name}=" for name in entry.command_elsewhere)
                raise _Usage(f"Start this application with main() to use {shown}.")
            usage.help_available = entry.command_help_option
            if root_plan and (
                not entry.callbacks or entry.callbacks[0] is not callback
            ):
                raise _Usage("Set the root callback before registering commands.")
            from ._surfaces import check_policy

            check_policy(group, entry.function, entry)
        except _Usage:
            raise
        except (TypeError, ValueError) as error:
            raise _Usage(str(error)) from None
        if root_argument:
            prog = f"{prog} [{root_argument}]"
        if not entry.command_help_option:
            for word in args:
                if word == "--":
                    break
                flag = word.partition("=")[0]
                if flag in ("--help", "-h"):
                    raise _unknown(flag, f"Unknown option {flag}")
        elif args in (["--help"], ["-h"]):
            usage.help_available = False
            return _command_help(entry, bridge, sig, prog, standalone)
        plan, options, command_aliases, conversions, files = _command_plan(
            entry, bridge, sig
        )
        if debug_show:
            _check_debug_fields(debug_show, plan[3], options)
        positionals = [
            (key, None)
            for key, option in options.items()
            if isinstance(option, _Positional)
        ]
        passthrough = next(
            (
                key
                for key, option in options.items()
                if isinstance(option, _Positional) and option.passthrough
            ),
            None,
        )
        before_separator = args[: args.index("--") if "--" in args else None]
        agree = stated(entry.function)[1]
        agreed = [] if agree else None
        if agree and any(field[0] == "yes" for field in plan[3]):
            raise _Usage("yes: --yes is taken to confirm. Use another name.")
        show_help = entry.command_help_option and any(
            word in ("--help", "-h") for word in before_separator
        )
        show_version = (
            entry.command_version is not None and "--version" in before_separator
        )
        if (show_help and not passthrough) or (standalone and show_version):
            tokens = _arguments(
                args,
                plan[3],
                options,
                command_aliases,
                simulated,
                syntax_only=True,
                conversions=conversions,
                agreed=agreed,
            )
            if error := _native.check_display_args(
                plan, tokens, positionals, show_help
            ):
                raise _Usage(error)
            if show_version:
                _check_before_version(tokens, options)
                return _output(entry.command_version)
        if show_version and args == ["--version"]:
            return _output(entry.name, entry.command_version)
        if show_help:
            usage.help_available = False
            _help(
                plan,
                options,
                prog,
                conversions,
                entry,
                standalone=standalone,
            )
            return 0
        if passthrough:
            args = _passthrough_args(
                args, plan[3], options, command_aliases, bool(agree)
            )
        if entry.deprecated:
            print(f"Warning: command {entry.name!r} is deprecated.", file=sys.stderr)
        if root_plan:
            # Bind root options with the native parser, but defer the callback
            # until command validation succeeds. No application code on help.
            bound = {}

            def collect(_authorization, /, **values):
                bound.update(values)

            root_tokens = _arguments(
                root_args,
                root_plan[3],
                settings,
                aliases,
                simulated,
                defaults=default_map,
            )
            code, text = _native.run_command(
                (collect, prog, "", root_plan[3]),
                root_tokens,
                False,
                [(root_argument, None)] if root_argument else [],
                return_unknown=usage.as_exception,
                spellings=_exact_flags(settings),
                **_binding_hints(root_plan[3], settings, entry, {}),
                defaults=_runner_defaults(
                    default_map, root_plan[3], settings, {}, {}, {}, caller_stdin
                ),
            )
            if code:
                raise _Usage(text)
            _validate(bound, settings, root_plan[3])
        elif not root and entry.callbacks:
            # A mount retains callbacks but has no single root option namespace.
            for param in _root_options(entry.callbacks[0]):
                if param.default is param.empty and param.kind not in (
                    param.VAR_POSITIONAL,
                    param.VAR_KEYWORD,
                ):
                    option = "--" + param.name.replace("_", "-")
                    raise _Usage(
                        f"{entry.name} requires root option {option}. "
                        f"Use the installed command with {option} before {entry.name} "
                        "or give the root callback a default."
                    )
        defaults = _command_defaults(default_map, entry, standalone)
        if passthrough and passthrough in defaults:
            raise _Usage("Passthrough arguments come only from the command line.")
        typed = {}
        resolve = _runner_defaults(
            defaults, plan[3], options, conversions, files, typed, caller_stdin
        )
        tokens = _arguments(
            args,
            plan[3],
            options,
            command_aliases,
            simulated,
            defaults=defaults,
            prompted=files.prompted,
            root_flags=root_flags,
            conversions=conversions,
            agreed=agreed,
        )
        finishers = _finishers(entry)
        silent = False
        failed = False
        returned = None

        prints_only = _prints_only(sig, entry)

        def call(authorization, /, **kwargs):
            nonlocal silent, failed, returned
            for key, conversion in conversions.items():
                if key not in typed:
                    conversion.restore(kwargs, key)
            kwargs.update(typed)
            if passthrough:
                kwargs.setdefault(passthrough, [])
            _validate(
                kwargs, options, plan[3], conversions, public_paths=files.public_paths
            )
            console._env_prefix.set(entry.command_env_prefix)
            if not standalone and not default_action:
                console._command_name.set(entry.name)
            contexts = console._contexts(console.command_name())
            console._context.set(contexts[0])
            with resources(registered(group, http=False), bridge):
                for index, prepare in enumerate(entry.callbacks):
                    scopes = entry.callback_scopes
                    console._context.set(
                        contexts[scopes[index] if index < len(scopes) else -1]
                    )
                    if root_plan and index == 0:
                        root_plan[0](**bound)
                    else:
                        bridge(prepare())
                console._context.set(contexts[-1])
                ask = agree and (lambda text: bool(agreed) or _agree(text, entry.name))
                with asking(ask or None):
                    value = plan[0](authorization, **kwargs)
                if entry.command_result == "status":
                    if type(value) is not bool:
                        raise TypeError("Use result='status' with a boolean result.")
                    failed = not value
                if entry.command_result in ("status", "silent", "stdout"):
                    silent = True
                    return None
                if getattr(bridge, "command_status", 200) < 400:
                    # Only the projected public value reaches a group. A failed
                    # transformation can follow effects and must never retry them.
                    for scope, finish, project in finishers:
                        console._context.set(contexts[scope])
                        try:
                            value = project(bridge(finish(value)))
                        except KeyboardInterrupt:
                            raise
                        except BaseException:  # noqa: BLE001 - even Exit(0) cannot commit an incomplete result
                            raise console.CommandError(
                                "Command result processing failed. Check the outcome before trying again."
                            ) from None
                    returned = value
                # Native text rendering cannot distinguish None from the string "null".
                silent = (
                    value is None
                    and (standalone or entry.grouped or prints_only)
                    and entry.output is None
                )
                return value

        inherit = (
            entry.command_result == "stdout"
            or (
                entry.command_inherit_stdout
                and not root
                and entry.output is None
                and entry.command_result is None
            )
            or prints_only
            or (standalone and entry.output is None)
            or (
                root
                and group.cli_stdout == "inherit"
                and (not isinstance(group, CLI) or entry.output is None)
            )
        )
        with (
            files.dispatch(),
            nullcontext() if inherit else redirect_stdout(sys.stderr),
        ):
            code, text = _native.run_command(
                (call, *plan[1:]),
                tokens,
                entry.output == "json",
                positionals,
                resolve,
                return_unknown=usage.as_exception,
                spellings=_exact_flags(options),
                widths={
                    key: conversion.count
                    for key, conversion in conversions.items()
                    if isinstance(conversion, _Collection)
                    and conversion.count
                    and isinstance(options.get(key), _Positional)
                },
                **_binding_hints(plan[3], options, entry, conversions),
                show_extra=entry.command_show_extra is True,
                show_extra_option=entry.command_show_extra
                if type(entry.command_show_extra) is str
                else None,
            )
            if not code and not failed:
                files.publish()
    if failed and not code:
        return 1
    if code == 2 and usage.as_exception:
        raise _Usage(text)
    if (
        code == 2
        # Only infer a missing positional from a plain sequence of words.
        # An unknown switch already carries its own diagnostic.
        and (
            (root_argument and not args)
            or (standalone and all(not word.startswith("-") for word in tokens))
        )
        and len(tokens)
        < sum(
            1
            for key, kind, _, _, keyword, nullable, required in plan[3]
            if required
            and not _named(kind, keyword, nullable, required, options.get(key))
        )
    ):
        program = console._diagnostic(prog if standalone else f"{prog} {entry.name}")
        print(_command_usage(None, program, entry, plan[3], options), file=sys.stderr)
        if entry.command_help_option:
            print(f"Try '{program} --help' for help.", file=sys.stderr)
    status = _print_command(bridge, code, text, silent)
    if not status and capture is not None:
        capture.append(returned)
    return status


def _run(
    group,
    args,
    overrides,
    simulated,
    sig=None,
    *,
    inferred=None,
    default_map=None,
    caller_stdin=None,
    echo_prompts=False,
    color=False,
    positional_collections=False,
    public_choices=None,
    markup=None,
    debug_show=None,
    capture=None,
    usage_errors="print",
    exit_stream=None,
):
    args = list(args)
    usage = _UsageReport(usage_errors == "exception")
    diagnostic = False
    while args and args[0] in ("--traceback", "--no-input"):
        if args.pop(0) == "--traceback":
            diagnostic = True
        else:
            simulated = None
    prefix_token = console._env_prefix.set(None)
    context_token = console._context.set(None)
    name_token = console._command_name.set(None)
    token = console._input_enabled.set(simulated is not None)
    echo_token = console._echo_prompts.set(echo_prompts)
    colors = console._color_streams.set((sys.stdout, sys.stderr) if color else ())
    try:
        return _dispatch(
            group,
            args,
            overrides,
            simulated,
            sig,
            inferred,
            default_map or {},
            caller_stdin,
            positional_collections,
            public_choices,
            markup,
            debug_show,
            capture,
            usage,
        ), None
    except console.CommandError as exc:
        print(f"Error: {console._diagnostic(exc)}", file=sys.stderr)
        return 1, exc
    except console.Exit as exc:
        return exc.code, None
    except _native._UnknownOption as exc:
        return 1, UnknownOption(*exc.args)
    except (_Usage, _native.PlanError) as exc:
        detail = exc.detail if isinstance(exc, _Usage) else None
        if usage.as_exception:
            return 1, detail or UsageError(console._diagnostic(exc))
        hint = " Try --help." if usage.help_available else ""
        print(f"{console._diagnostic(exc)}{hint}", file=sys.stderr)
        return 2, detail or exc
    except PermissionError as exc:
        print("Permission denied.", file=sys.stderr)
        return 1, exc
    except KeyboardInterrupt as exc:
        print("Interrupted.", file=sys.stderr)
        return 130, exc
    except SystemExit as exc:
        if type(exc) is SystemExit and type(exc.code) is str:
            if exit_stream is not None:
                print(console._diagnostic(exc.code), file=exit_stream)
                # The runner opted into this text, never a cause or traceback.
                return 1, SystemExit(exc.code)
            # A handler can remove stderr. print(file=None) would write to stdout.
            if sys.stderr is not None:
                print("Command failed. Exit message withheld.", file=sys.stderr)
        code = 0 if exc.code is None else exc.code if type(exc.code) is int else 1
        return code, exc if code else None
    except Exception as exc:
        if debug_show is not None and not diagnostic:
            raise
        if diagnostic:
            import traceback

            traceback.print_exc()
        print("Command failed. Check the outcome before trying again.", file=sys.stderr)
        return 1, exc
    finally:
        console._color_streams.reset(colors)
        console._echo_prompts.reset(echo_token)
        console._input_enabled.reset(token)
        console._command_name.reset(name_token)
        console._context.reset(context_token)
        console._env_prefix.reset(prefix_token)


def _normalize_argv(argv):
    if argv is None:
        return None
    if isinstance(argv, (str, bytes)) or not isinstance(argv, Sequence):
        raise TypeError(
            "Pass argv as a sequence of strings, or omit it to use sys.argv."
        )
    items = list(argv)
    if not all(type(item) is str for item in items):
        raise TypeError(
            "Pass argv as a sequence of strings, or omit it to use sys.argv."
        )
    return items


def _public_choice_names(fields):
    if type(fields) is str:
        names = tuple(fields.split())
        if not names:
            raise TypeError(
                "Supply explicit public choice parameter names as a string or sequence of strings."
            )
    elif isinstance(fields, (tuple, list)):
        if not fields or any(type(name) is not str for name in fields):
            raise TypeError(
                "Supply explicit public choice parameter names as a string or sequence of strings."
            )
        names = tuple(fields)
    else:
        raise TypeError(
            "Supply explicit public choice parameter names as a string or sequence of strings."
        )
    if any(not name.isidentifier() or name.startswith("_") for name in names):
        raise ValueError("Use public Python parameter names for public_choices.")
    if len(set(names)) != len(names):
        raise ValueError("Name each public choice parameter once.")
    return names


def _launcher_settings(
    target,
    *,
    positional_collections: bool = False,
    public_choices: str | Sequence[str] | None = None,
    markup: Literal["rich", "markdown"] | None = None,
):
    if type(positional_collections) is not bool:
        raise TypeError("Use a boolean positional_collections setting.")
    if markup is not None and (
        type(markup) is not str or markup not in ("rich", "markdown")
    ):
        raise ValueError("Choose markup='rich', 'markdown' or None.")
    choices = None if public_choices is None else _public_choice_names(public_choices)
    if not inspect.isfunction(target):
        if positional_collections:
            raise TypeError(
                "positional_collections=True applies only to a standalone function. "
                "Use @hug.argument in a Group."
            )
        if choices is not None:
            raise TypeError(
                "public_choices applies only to a standalone function. "
                "Use show_in_errors=True on Option or Argument in a Group."
            )
        if markup is not None:
            raise TypeError(
                "markup= applies only to a standalone function. "
                "Set markup= on hug.CLI() or hug.Group()."
            )
    return positional_collections, choices, markup


def run(
    command,
    /,
    *,
    argv: Sequence[str] | None = None,
    positional_collections: bool = False,
    public_choices: str | Sequence[str] | None = None,
    markup: Literal["rich", "markdown"] | None = None,
) -> Never:
    """Run a single function or an explicit Group as a script and exit with its status.

    Pass explicit keyword-only settings to compose invocation options:
    - argv: sequence of CLI words instead of sys.argv[1:].
    - positional_collections: treat one required list or variable tuple as positional.
    - public_choices: explicit public Enum/Literal parameter names to quote on error.
    - markup: 'rich' or 'markdown' for authored help on this standalone function.
    """
    from ._registry import Group

    if not inspect.isfunction(command) and not isinstance(command, Group):
        raise TypeError("Pass a Python function or a Group to hug.run.")
    args = _normalize_argv(argv)
    positional_collections, choices, markup = _launcher_settings(
        command,
        positional_collections=positional_collections,
        public_choices=public_choices,
        markup=markup,
    )
    raise SystemExit(
        main(
            command,
            args,
            positional_collections=positional_collections,
            public_choices=choices,
            markup=markup,
        )
    )


def debug(
    command,
    /,
    *,
    argv: Sequence[str] | None = None,
    show: tuple[str, ...] = (),
    full: bool = False,
    rich: bool = True,
    context: int = 0,
) -> Never:
    """Run a trusted local script with diagnostic tracebacks on unexpected errors.

    Source lines and exception messages can contain private data. Use run()
    instead in production. Only name public handler inputs in show.
    Use context=1 to include one preceding handler source line.
    """
    if not inspect.isfunction(command):
        raise TypeError("Pass a Python function to hug.debug.")
    if type(full) is not bool or type(rich) is not bool:
        raise TypeError("Use boolean full and rich settings.")
    if type(show) is not tuple or not all(
        type(key) is str and key.isidentifier() and not key.startswith("_")
        for key in show
    ):
        raise TypeError("Use a tuple of public parameter names for show.")
    if type(context) is not int or context < 0:
        raise ValueError("Use a nonnegative number of source lines for context.")
    if not rich and (show or full or context):
        raise ValueError("Use show, full and context only with formatted tracebacks.")
    args = _normalize_argv(argv)
    if sys.stderr is None:
        run(command, argv=args)
    try:
        status, _ = _run(
            command,
            sys.argv[1:] if args is None else args,
            {},
            False,
            debug_show=show,
        )
    except Exception as exc:
        if not rich or os.environ.get("HUG_STANDARD_TRACEBACK", "").lower() in (
            "1",
            "true",
        ):
            raise
        from ._debug import render

        render(command, exc, show=show, full=full, context=context)
        status = 1
    raise SystemExit(status)


def main(
    group,
    argv=None,
    *,
    positional_collections=False,
    public_choices=None,
    markup=None,
) -> int:
    """Return a console entry point's exit status."""
    args = sys.argv[1:] if argv is None else argv
    positional_collections, choices, markup = _launcher_settings(
        group,
        positional_collections=positional_collections,
        public_choices=public_choices,
        markup=markup,
    )
    settings = {
        "positional_collections": positional_collections,
        "public_choices": choices,
        "markup": markup,
    }
    if sys.stderr is None:
        # print(file=None) would mix diagnostics into a data pipeline.
        with open(os.devnull, "w", encoding="utf-8") as sink, redirect_stderr(sink):
            return _run(group, args, {}, False, **settings)[0]
    return _run(group, args, {}, False, **settings)[0]


@dataclass(frozen=True, slots=True)
class CliResult:
    exit_code: int
    stdout: str
    stderr: str
    exception: BaseException | None
    stdout_bytes: bytes = b""
    stderr_bytes: bytes = b""
    return_value: object = field(default=None, hash=False)

    def __repr__(self):
        error = type(self.exception).__name__ if self.exception is not None else None
        return (
            f"CliResult(exit_code={self.exit_code}, stdout={self.stdout!r}, "
            f"stderr={self.stderr!r}, exception={error})"
        )

    @property
    def output(self):
        return self.stdout


@contextmanager
def _capture(fd, capture_fds):
    """Include inherited child writes in the same stream as Python writes."""
    if not capture_fds:
        with io.TextIOWrapper(
            io.BytesIO(), encoding="utf-8", errors="replace", write_through=True
        ) as output:
            yield output
        return
    stream = sys.stdout if fd == 1 else sys.stderr
    if stream is not None:
        stream.flush()
    inheritable = os.get_inheritable(fd)
    saved = os.dup(fd)
    try:
        with TemporaryFile(
            mode="w+", encoding="utf-8", errors="replace", buffering=1
        ) as output:
            os.dup2(output.fileno(), fd)
            try:
                yield output
            finally:
                os.dup2(saved, fd, inheritable=inheritable)
    finally:
        os.close(saved)


class CliRunner:
    """Run trusted commands serially. Streams, environment and cwd are process-wide."""

    def __init__(
        self,
        group,
        *,
        prog_name=None,
        overrides=None,
        capture_fds=False,
        positional_collections=False,
        markup: Literal["rich", "markdown"] | None = None,
        public_choices: str | Sequence[str] | None = None,
    ):
        (
            self.positional_collections,
            self.public_choices,
            self.markup,
        ) = _launcher_settings(
            group,
            positional_collections=positional_collections,
            public_choices=public_choices,
            markup=markup,
        )
        self.prog_name = prog_name
        self.capture_fds = capture_fds
        self.group = group
        self.overrides = dict(overrides or {})

    @contextmanager
    def isolated_filesystem(self):
        with TemporaryDirectory() as directory, chdir(directory):
            yield Path(directory)

    def invoke(
        self,
        args,
        *,
        input=None,
        env=None,
        cwd=None,
        prog_name=None,
        default_map=None,
        echo_prompts=False,
        color=False,
        exit_message: Literal["stdout", "stderr"] | None = None,
        usage_errors: Literal["print", "exception"] = "print",
    ):
        """Select a test stream for public SystemExit strings. Omit for silence."""
        from unittest.mock import patch

        if type(usage_errors) is not str or usage_errors not in ("print", "exception"):
            raise ValueError("Use 'print' or 'exception' for usage_errors.")
        if exit_message is not None and (
            type(exit_message) is not str or exit_message not in ("stdout", "stderr")
        ):
            raise ValueError("Use 'stdout', 'stderr' or None for exit_message.")
        if type(color) is not bool:
            raise TypeError("Use a boolean color setting.")
        if type(echo_prompts) is not bool:
            raise TypeError("Use a boolean echo_prompts setting.")
        if default_map is not None and not isinstance(default_map, Mapping):
            raise TypeError("Supply a mapping of command defaults.")
        # Keep the caller's stream for selected byte defaults only.
        caller_stdin = sys.stdin
        if isinstance(args, str):
            import shlex

            args = shlex.split(args)
        else:
            args = list(args)
        if prog_name is None:
            prog_name = self.prog_name
        if prog_name is None and inspect.isfunction(self.group):
            prog_name = self.group.__name__
        with (
            _capture(1, self.capture_fds) as stdout,
            _capture(2, self.capture_fds) as stderr,
            patch.dict(os.environ),
            chdir(cwd or Path.cwd()),
            io.TextIOWrapper(
                io.BytesIO(
                    input if isinstance(input, bytes) else (input or "").encode()
                ),
                encoding="utf-8",
            ) as stdin,
            patch.object(sys, "stdin", stdin),
            patch.object(sys, "argv", [prog_name or sys.argv[0], *args]),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            for key, value in (env or {}).items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            captured = []
            code, error = _run(
                self.group,
                args,
                self.overrides,
                input is not None,
                default_map=default_map,
                caller_stdin=caller_stdin,
                echo_prompts=echo_prompts,
                color=color,
                positional_collections=self.positional_collections,
                markup=self.markup,
                public_choices=self.public_choices,
                capture=captured,
                usage_errors=usage_errors,
                exit_stream={"stdout": stdout, "stderr": stderr}.get(exit_message),
            )
            stdout.seek(0)
            stderr.seek(0)
            out, err = stdout.buffer.read(), stderr.buffer.read()
            return CliResult(
                code,
                out.decode("utf-8", "replace"),
                err.decode("utf-8", "replace"),
                error,
                out,
                err,
                captured[0] if not code and error is None and captured else None,
            )
