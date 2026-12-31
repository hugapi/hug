"""Single-command console scripts for trusted, ordinary Python functions."""

import inspect
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, replace
from dataclasses import fields as dataclass_fields
from pathlib import Path
from types import UnionType
from typing import (
    Annotated,
    Any,
    Literal,
    NotRequired,
    Required,
    TypeVar,
    Union,
    Unpack,
    cast,
    get_args,
    get_origin,
    get_type_hints,
    is_typeddict,
)

from ._argument import Argument, Option, _declared_cli, _grouped_cli

_Schema = TypeVar("_Schema")


def Flag(*names, **settings):
    """Compatibility spelling for the original standalone experiment."""
    return Option(names=names, **settings)


@dataclass(frozen=True, slots=True)
class _Field:
    name: str
    kind: type
    flag: Option
    required: bool = False
    many: bool = False
    help_text: str = ""

    @property
    def label(self):
        if not self.flag.names:
            return self.name
        if self.kind is bool:
            return ", ".join(self.flag.names)
        value = self.name.upper()
        if self.flag.choices:
            value = "{" + ",".join(map(str, self.flag.choices)) + "}"
        if self.flag.implicit is not None:
            value = f"[{value}]"
        return ", ".join(f"{name} {value}" for name in self.flag.names)


def _local_marker(marker):
    """Revalidate declarations from a coinstalled sibling without importing it."""
    if marker is None or isinstance(marker, (Option, Argument)):
        return marker
    sibling = "hug_cli" if __package__ == "hug" else "hug"
    module = sys.modules.get(f"{sibling}._argument")
    if module is None or type(marker) not in (module.Option, module.Argument):
        return marker
    local = Option if type(marker) is module.Option else Argument
    fields = dataclass_fields(marker)
    if [f.name for f in fields] != [f.name for f in dataclass_fields(local)]:
        raise TypeError("Install matching Hug and hug-cli declarations.")
    return local(
        **{
            f.name: getattr(marker, f.name)
            for f in fields
            if getattr(marker, f.name) is not module.UNSET
        }
    )


def _plain(handler):
    declarations = sys.modules.get("hug._argument")
    indexes = [_declared_cli, _grouped_cli]
    if declarations is not None and __package__ != "hug":
        indexes.extend((declarations._declared_cli, declarations._grouped_cli))
    if any(index.get(id(handler)) is handler for index in indexes):
        raise TypeError("Command cannot preserve a declared CLI policy. Use Group.")
    if (
        not inspect.isfunction(handler)
        or inspect.iscoroutinefunction(handler)
        or inspect.isgeneratorfunction(handler)
        or inspect.isasyncgenfunction(handler)
        or hasattr(handler, "__wrapped__")
        or any(k.startswith("__hug_") for k in vars(handler))
    ):
        raise TypeError(
            "Command needs an ordinary, synchronous function without Hug policies."
        )


def _parameters(handler, hints):
    """Expose only named parameters or an explicit PEP 692 keyword schema."""
    params = inspect.signature(handler).parameters
    for name, param in params.items():
        annotation = hints.get(name)
        if param.kind is param.VAR_KEYWORD:
            if len(params) != 1 or get_origin(annotation) is not Unpack:
                raise TypeError("Use a sole **kwargs: Unpack[TypedDict] parameter.")
            (schema,) = get_args(annotation)
            if not is_typeddict(schema):
                raise TypeError("Unpack requires a TypedDict.")
            for key, hint in get_type_hints(schema, include_extras=True).items():
                required = key in schema.__required_keys__
                if get_origin(hint) in (Required, NotRequired):
                    required = get_origin(hint) is Required
                    (hint,) = get_args(hint)
                yield key, hint, required, False
        else:
            if param.kind not in (param.POSITIONAL_OR_KEYWORD, param.KEYWORD_ONLY):
                raise TypeError(f"{name}: use a public keyword-bindable parameter.")
            yield name, annotation, param.default is param.empty, param.default is True


class Command:
    """Bind a flat console script. parse_args returns supplied values without invoking it."""

    def __init__(
        self,
        handler: Callable[..., Any],
        *,
        options: Mapping[str, Option | Argument] | None = None,
        help: Mapping[str, Mapping[str, str]] | None = None,
        section_starts: Mapping[str, str] | None = None,
        flags: Mapping[str, Option | Argument] | None = None,
        version: str | None = None,
        usage: str | Sequence[str] | None = None,
        description: str | None = None,
        group: str = "options",
        positional_group: str = "positional arguments",
        version_help: str = "Show the application version.",
        abbreviate: bool = False,
        repeat: Literal["error", "last"] = "error",
        error_format: str = "{prog}: error: {message}",
    ) -> None:
        _plain(handler)
        if repeat not in ("last", "error"):
            raise ValueError("Use repeat='last' or repeat='error'.")
        self.handler = handler
        self.usage = usage
        self.description = (
            inspect.getdoc(handler) if description is None else description
        )
        self.version = version
        self.abbreviate = abbreviate
        self.repeat = repeat
        self.error_format = error_format
        self.groups = {}
        self.flags = {}
        self.positionals = []
        self._supplied = ContextVar(handler.__name__, default=None)
        self.required = []
        self._add(
            _Field(
                "help",
                bool,
                Option(names=("-h", "--help"), help="show this help message and exit"),
            ),
            group,
        )
        if version is not None:
            self._add(
                _Field(
                    "version", bool, Option(names=("--version",), help=version_help)
                ),
                group,
            )
        if options is not None and flags is not None:
            raise TypeError("Supply options only once.")
        declarations = dict(options if options is not None else flags or {})
        descriptions = {}
        for title, fields in (help or {}).items():
            if (
                not isinstance(title, str)
                or not title
                or not isinstance(fields, Mapping)
            ):
                raise TypeError(
                    "Map each help section title to parameter descriptions."
                )
            for key, help_text in fields.items():
                if key in descriptions or not isinstance(help_text, str):
                    raise TypeError(f"{key}: provide a single help string.")
                descriptions[key] = (title, help_text)
        starts = dict(section_starts or {})
        if starts and descriptions:
            raise TypeError("Use section_starts with inline help only.")
        section = None
        hints = get_type_hints(handler, include_extras=True)
        parameters = list(_parameters(handler, hints))
        self._schema = next(
            (
                get_args(hint)[0]
                for key, hint in hints.items()
                if key != "return" and get_origin(hint) is Unpack
            ),
            None,
        )
        self._order = tuple(p[0] for p in parameters)
        self._first = next(iter(self._order), None)
        for name, annotation, required, default_true in parameters:
            if not name.isidentifier() or name.startswith("_"):
                raise TypeError(f"{name}: use a public keyword-bindable parameter.")
            if name in starts:
                section = starts.pop(name)
                if not isinstance(section, str) or not section:
                    raise TypeError(f"{name}: expected a nonempty section title.")
            marker = _local_marker(declarations.pop(name, None))
            title, help_text = descriptions.pop(name, (None, None))
            if get_origin(annotation) is Annotated:
                if marker is not None:
                    raise TypeError(f"{name}: declare an option only once.")
                annotation, *markers = get_args(annotation)
                if isinstance(markers[-1], str):
                    if title is not None:
                        raise TypeError(f"{name}: declare help only once.")
                    help_text = markers.pop()
                if markers:
                    markers[0] = _local_marker(markers[0])
                    if len(markers) != 1 or not isinstance(
                        markers[0], (Option, Argument)
                    ):
                        raise TypeError(
                            f"{name}: use one Option or Argument and optional help."
                        )
                    marker = markers[0]
                    if help_text is not None and marker.help:
                        raise TypeError(f"{name}: declare help only once.")
            if title is not None and (
                getattr(marker, "help", "") or getattr(marker, "group", "")
            ):
                raise TypeError(f"{name}: declare help and group only once.")
            if (
                get_origin(annotation) in (Union, UnionType)
                and type(None) in get_args(annotation)
                and len(get_args(annotation)) == 2
            ):
                annotation = next(
                    t for t in get_args(annotation) if t is not type(None)
                )
            choices = ()
            if get_origin(annotation) is Literal:
                choices = get_args(annotation)
                annotation = type(choices[0])
                if annotation not in (str, int) or any(
                    type(v) is not annotation for v in choices
                ):
                    raise TypeError(
                        f"{name}: use homogeneous string or integer literals."
                    )
            many = annotation in (list[str], list[Path])
            kind = get_args(annotation)[0] if many else annotation
            if kind not in (bool, int, str, Path):
                raise TypeError(
                    f"{name}: expected bool, int, str, Path, Literal, list[str] or list[Path]."
                )
            if isinstance(marker, (Option, Argument)):
                supported = {"help", "panel"}
                if isinstance(marker, Option):
                    supported.update(
                        (
                            "names",
                            "short",
                            "aliases",
                            "negative",
                            "positive",
                            "group",
                            "exclusive",
                            "choices",
                            "implicit",
                        )
                    )
                for setting in dataclass_fields(type(marker)):
                    if (
                        setting.name not in supported
                        and getattr(marker, setting.name) != setting.default
                    ):
                        raise TypeError(
                            f"{name}: {setting.name} requires Group or hug.run."
                        )
                if marker.panel:
                    if title or getattr(marker, "group", ""):
                        raise TypeError(f"{name}: declare a help panel only once.")
                    title = marker.panel
            if isinstance(marker, Argument):
                if (
                    kind is bool
                    or (not required and not many)
                    or (self.positionals and self.positionals[-1].many)
                ):
                    raise TypeError(
                        f"{name}: use required scalar arguments then one optional variadic list."
                    )
                field = _Field(
                    name,
                    kind,
                    Option(help=help_text or marker.help, choices=choices),
                    required,
                    many,
                )
                self.positionals.append(field)
                self.groups.setdefault(title or section or positional_group, []).append(
                    field
                )
                continue
            if marker is None:
                marker = Option()
            if not isinstance(marker, Option):
                raise TypeError(f"{name}: expected Option or Argument.")
            names = marker.names or tuple(
                filter(
                    None, (marker.short, "--" + name.replace("_", "-"), *marker.aliases)
                )
            )
            if choices and marker.choices:
                raise TypeError(f"{name}: use Literal or choices, not both.")
            if choices:
                marker = replace(marker, choices=choices)
            if any(type(choice) is not kind for choice in marker.choices):
                raise TypeError(f"{name}: choices must match the parameter type.")
            if kind is bool and (marker.choices or marker.implicit is not None):
                raise ValueError(f"{name}: boolean switches take no values.")
            if marker.negative is not None and (kind is not bool or required):
                raise ValueError(f"{name}: negative requires an optional boolean.")
            if kind is bool and default_true and marker.negative is None:
                marker = replace(marker, negative="--no-" + name.replace("_", "-"))
            names = (
                (*names, *marker.negative_names)
                if marker.positive
                else marker.negative_names
            )
            if marker.implicit is not None and (
                many or type(marker.implicit) is not kind
            ):
                raise TypeError(
                    f"{name}: implicit value must match the parameter type."
                )
            if not marker.names or marker.negative_names:
                marker = replace(
                    marker,
                    names=names,
                    positive=True,  # names now contains every accepted spelling
                    short=None,
                    aliases=(),
                )
            field = _Field(name, kind, marker, required, many, help_text or "")
            self._add(field, title or marker.group or section or group)
            if required:
                self.required.append(field)

        if starts:
            raise TypeError(f"Unknown section start: {next(iter(starts))}")
        if descriptions:
            raise TypeError(f"Unknown help parameter: {next(iter(descriptions))}")
        if declarations:
            raise TypeError(f"Unknown parameters: {', '.join(declarations)}")

    def _add(self, field, group):
        for name in field.flag.names:
            if name in self.flags:
                raise ValueError(f"Duplicate flag {name}.")
            self.flags[name] = field
        self.groups.setdefault(group, []).append(field)

    def _usage(self, prog, width):
        if isinstance(self.usage, str):
            return "usage: " + self.usage.rstrip()
        if self.usage:
            prefix = f"usage: {prog} "
            line = prefix.rstrip()
            for part in self.usage:
                if len(line.rsplit("\n", 1)[-1]) + len(part) + 1 > width:
                    line += "\n" + " " * len(prefix) + part
                else:
                    line += " " + part
            return line
        parts = ["[options]"]
        for positional in self.positionals:
            name = positional.name
            if positional.many:
                name = (
                    f"{name} [{name} ...]" if positional.required else f"[{name} ...]"
                )
            parts.append(name)
        return "usage: " + " ".join([prog, *parts])

    def format_help(self, prog=None):
        """Render grouped help without calling application code."""
        import shutil
        import textwrap

        width = max(32, shutil.get_terminal_size().columns - 2)
        blocks = [self._usage(prog or Path(sys.argv[0]).name, width)]
        if self.description:
            blocks.append(textwrap.fill(self.description, width))
        groups = dict(self.groups)
        if self.positionals and self._first == self.positionals[0].name:
            for title, fields in self.groups.items():
                if self.positionals[0] in fields:
                    groups = {title: fields, **groups}
                    break
        column = min(
            max(len(f.label) for fields in groups.values() for f in fields) + 4,
            24,
            width - 20,
        )
        for title, fields in groups.items():
            lines = [title + ":"]
            for field in fields:
                label = "  " + field.label
                details = textwrap.wrap(
                    " ".join((field.help_text or field.flag.help).split()),
                    width - column,
                )
                if details and len(label) <= column - 2:
                    label = label.ljust(column) + details.pop(0)
                lines.append(label)
                lines.extend(" " * column + line for line in details)
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)

    def _error(self, message):
        import shutil

        from .console import _diagnostic

        prog = _diagnostic(Path(sys.argv[0]).name)
        message = _diagnostic(message)
        print(
            self._usage(prog, max(32, shutil.get_terminal_size().columns - 2)),
            file=sys.stderr,
        )
        print(self.error_format.format(prog=prog, message=message), file=sys.stderr)
        raise SystemExit(2)

    def _switch(self, word):
        if (
            not word.startswith("-")
            or word == "-"
            or re.fullmatch(r"-(?:\d+|\d*\.\d+)", word)
        ):
            return False
        return (
            " " not in word
            or word[:2] in self.flags
            or word.partition("=")[0] in self.flags
        )

    def _resolve(self, word, words):
        flag, equals, suffix = word.partition("=")
        if (
            (flag.startswith("--") or flag == "-")
            and flag not in self.flags
            and self.abbreviate
        ):
            matches = [key for key in self.flags if key.startswith(flag)]
            if len(matches) > 1:
                self._error(
                    f"ambiguous option: {word} could match {', '.join(matches)}"
                )
            if matches:
                flag = matches[0]
        elif flag not in self.flags and flag[:2] in self.flags:
            flag, equals, suffix = word[:2], "=", word[2:]
            if self.flags[flag].kind is bool:
                words.append("-" + suffix)
                equals = ""
        return self.flags.get(flag), suffix if equals else None, flag

    def _value(self, field, label, suffix, words, spelling):
        if field.kind is bool:
            if suffix is not None:
                self._error(f"argument {label}: ignored explicit argument {suffix!r}")
            return spelling not in field.flag.negative_names
        if suffix is not None:
            value = suffix
        elif words and not self._switch(words[-1]):
            value = words.pop()
        elif field.flag.implicit is not None:
            value = field.flag.implicit
        else:
            self._error(f"argument {label}: expected one argument")
        return self._convert(field, label, value)

    def _convert(self, field, label, value):
        if field.kind is Path:
            value = Path(value)
        if field.kind is int:
            try:
                value = int(value)
            except ValueError:
                self._error(f"argument {label}: invalid int value: {value!r}")
        if field.flag.choices and value not in field.flag.choices:
            choices = ", ".join(map(str, field.flag.choices))
            self._error(
                f"argument {label}: invalid choice: {value!r} (choose from {choices})"
            )
        return value

    def parse_args(self, argv: Sequence[str] | None = None) -> dict[str, Any]:
        """Parse argv once. Omitted parameters retain their Python defaults."""
        result = {}
        exclusive = {}
        extras = []
        pending = iter(self.positionals)
        positional = next(pending, None)
        words = list(reversed(sys.argv[1:] if argv is None else argv))
        while words:
            word = words.pop()
            if not self._switch(word) or word == "--":
                paths = []
                accepted = positional is not None
                while True:
                    if word == "--":
                        if not accepted:
                            paths.append("--")
                        paths.extend(reversed(words))
                        words.clear()
                        break
                    paths.append(word)
                    if not words or (self._switch(words[-1]) and words[-1] != "--"):
                        break
                    word = words.pop()
                for path in paths:
                    if positional is None:
                        extras.append(path)
                        continue
                    key = positional.name
                    value = self._convert(positional, key, path)
                    if positional.many:
                        result.setdefault(key, []).append(value)
                    else:
                        result[key] = value
                        positional = next(pending, None)
                if positional and positional.name in result:
                    positional = None
                continue
            field, suffix, spelling = self._resolve(word, words)
            if field is None:
                extras.append(word)
                continue
            label = "/".join(field.flag.names)
            value = self._value(field, label, suffix, words, spelling)
            if field is self.flags["--help"] or (
                self.version is not None and field is self.flags["--version"]
            ):
                print(
                    self.format_help()
                    if field is self.flags["--help"]
                    else self.version
                )
                raise SystemExit(0)
            if field.flag.exclusive:
                other = exclusive.setdefault(field.flag.exclusive, label)
                if other != label:
                    self._error(f"argument {label}: not allowed with argument {other}")
            if field.many:
                result.setdefault(field.name, []).append(value)
            elif self.repeat == "error" and field.name in result:
                self._error(f"argument {label}: specified more than once")
            else:
                result[field.name] = value
        missing = [
            "/".join(f.flag.names) for f in self.required if f.name not in result
        ]
        missing.extend(
            f.name for f in self.positionals if f.required and f.name not in result
        )
        if missing:
            self._error("the following arguments are required: " + ", ".join(missing))
        if extras:
            self._error("unrecognized arguments: " + " ".join(extras))
        return {key: result[key] for key in self._order if key in result}

    def parse_as(
        self, schema: type[_Schema], argv: Sequence[str] | None = None
    ) -> _Schema:
        """Parse without invoking the handler, retaining its exact Unpack schema."""
        if schema is not self._schema or not is_typeddict(schema):
            raise TypeError(
                "Pass the TypedDict used by this command's Unpack annotation."
            )
        return cast(_Schema, self.parse_args(argv))

    def supplied(self) -> dict[str, Any] | None:
        """Return the explicit CLI overrides, or None outside this command."""
        values = self._supplied.get()
        return None if values is None else values.copy()

    def invoke(self, argv: Sequence[str] | None = None) -> Any:
        """Run the same parser and return the application result to its caller."""
        _plain(self.handler)
        values = self.parse_args(argv)
        _plain(self.handler)
        token = self._supplied.set(values)
        try:
            return self.handler(**values)
        finally:
            self._supplied.reset(token)

    def main(self, argv: Sequence[str] | None = None) -> int:
        """Run the command, preserving application streams and SystemExit."""
        status = self.invoke(argv)
        if status is None:
            return 0
        if type(status) is not int or not 0 <= status <= 255:
            raise TypeError(
                "Console handlers must return None or an exit status (0..255)."
            )
        return status
