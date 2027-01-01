"""Turn a described function into a command plan, and run it live.

A saved command imports this too, to compare itself with the live one. Only
building a plan may import typing or read the annotations.
"""

from __future__ import annotations

import sys
from contextvars import ContextVar

from hug._check import MAX_DIGITS, fingerprint
from hug._group import _checks, _dev, _word
from hug._rules import raw

from . import _launch
from ._options import CLAIMED, Argument, Option

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from typing import Any, Literal, TypedDict, TypeVar, Unpack, overload

    from hug import Group, Prepared
    from hug._group import Entry

    _Schema = TypeVar("_Schema")
    _Handler = TypeVar("_Handler", bound=Callable[..., Any])
    _Policy = Literal["status", "print", "silent"]

    class _Settings(TypedDict, total=False):
        options: Mapping[str, Option | Argument] | None
        help: Mapping[str, Mapping[str, str]] | str | None
        section_starts: Mapping[str, str] | None
        version: str | None
        usage: str | Sequence[str] | None
        description: str | None
        group: str
        positional_group: str
        version_help: str
        abbreviate: bool
        repeat: Literal["error", "last"]
        error_format: str
        result: _Policy
        output: Literal["json"]

    class _GroupSettings(TypedDict, total=False):
        """What group.cli takes: the settings above, and the rest with hug-dev."""

        options: Mapping[str, Option | Argument] | None
        help: Mapping[str, Mapping[str, str]] | str | None
        section_starts: Mapping[str, str] | None
        version: str | None
        usage: str | Sequence[str] | None
        description: str | None
        group: str
        positional_group: str
        version_help: str
        abbreviate: bool
        repeat: Literal["error", "last"]
        error_format: str
        result: Literal["status", "print", "silent", "data", "stdout"]

        aliases: Sequence[str]
        callback: Callable[..., Any] | None
        defaults: Mapping[str, Any] | None
        deprecated: bool
        env_prefix: str | None
        epilog: str | None
        help_option: bool
        hidden: bool
        markup: Literal["rich", "markdown"] | None
        options_metavar: str | None
        output: Any
        panel: str | None
        provide: Mapping[str, Callable[..., Any]] | None
        short_help: str | None
        show_extra: bool | str


_DEFAULTS = {
    "options": None,
    "help": None,
    "section_starts": None,
    "version": None,
    "usage": None,
    "description": None,
    "group": "options",
    "positional_group": "positional arguments",
    "version_help": "Show the application version.",
    "abbreviate": False,
    "repeat": "error",
    "error_format": "{prog}: error: {message}",
    "result": "status",
}


def _marker(name, found, given):
    """One Option or Argument, declared beside the type or in options=."""
    markers = [mark for mark in found if isinstance(mark, (Option, Argument))]
    if len(markers) != len(found):
        other = next(mark for mark in found if mark not in markers)
        raise TypeError(f"{name}: a command cannot use {type(other).__name__}.")
    if given is not None:
        markers.append(given)
    if len(markers) > 1:
        raise TypeError(f"{name}: declare an option only once.")
    marker = markers[0] if markers else None
    if marker is not None and not isinstance(marker, (Option, Argument)):
        raise TypeError(f"{name}: expected Option or Argument.")
    if marker is not None:
        marker.unsupported(name)
    return marker


def _builtin(name, flags, help, section):
    return {
        "name": name,
        "kind": "bool",
        "section": section,
        "flags": flags,
        "help": help,
    }


def _unclaimed(handler):
    """A command of its own would leave out what hug-dev was told about it."""
    function = raw(handler)
    if any(claimed.get(id(function)) is function for claimed in CLAIMED):
        raise TypeError("Command cannot preserve a declared CLI policy. Use Group.")
    if "__hug_cli_inputs__" in getattr(function, "__dict__", ()):
        raise TypeError(
            "Command does not read @hug.option/@hug.argument decorators. "
            "Use hug.run or hug.CLI, or pass options= to hug.Command."
        )


class Command:
    """Offer one function as a command.

    Command(function).main is an entry point. The function keeps its rules and
    stays directly callable. result says what to do with the return value: use
    it as the exit status, print it or ignore it.
    """

    def __init__(
        self,
        handler: Callable[..., Any],
        **settings: Unpack[_Settings],
    ) -> None:
        if "output" in settings:
            if settings.pop("output") != "json" or "result" in settings:
                raise ValueError("Choose output='json' or a result policy.")
            settings["result"] = "json"
        elif settings.get("result") == "json":
            raise ValueError("Use output='json' for JSON.")
        _known(settings)
        self.handler = handler
        self._settings = settings
        self._supplied: ContextVar[dict[str, Any] | None] = ContextVar(
            "supplied", default=None
        )
        self._built: tuple[Prepared, dict[str, Any]] | None = None
        if not _launch.starting.get():  # A mistake shows where it was made.
            self._build(**{**_DEFAULTS, **settings})  # type: ignore[arg-type]

    @property
    def prepared(self) -> Prepared:
        """The function with its checks."""
        return self._ready()[0]

    @property
    def plan(self) -> dict[str, Any]:
        """Everything a saved command needs, as plain data."""
        return self._ready()[1]

    def _ready(self):
        if self._built is None:
            self._build(**{**_DEFAULTS, **self._settings})
        return self._built

    def stamp(self) -> list[Any]:
        """Everything that parsing, checks and results depend on, read cheaply."""
        from zlib import crc32

        given = {
            key: self._settings[key]  # type: ignore[literal-required]
            for key in _DEFAULTS
            if key in self._settings
        }
        function = raw(self.handler)
        return [
            f"{function.__module__}:{function.__qualname__}",
            crc32(repr(_exact(given)).encode("utf-8", "backslashreplace")),
            fingerprint(self.handler),
        ]

    def _build(
        self,
        *,
        options,
        help,
        section_starts,
        version,
        usage,
        description,
        group,
        positional_group,
        version_help,
        abbreviate,
        repeat,
        error_format,
        result,
    ):
        from hug import prepare

        handler = self.handler
        _unclaimed(handler)
        if repeat not in ("last", "error"):
            raise ValueError("Use repeat='last' or repeat='error'.")
        if result not in ("status", "print", "json", "silent"):
            raise ValueError("Use result='status', 'print', 'json' or 'silent'.")
        if not isinstance(error_format, str):
            raise TypeError("Use text for error_format.")
        try:
            error_format.format(prog="", message="")
        except (KeyError, IndexError):
            raise ValueError("Use {prog} and {message} in error_format.") from None
        if isinstance(help, str):
            if description is not None:
                raise TypeError("Use help or description for the text, not both.")
            help, description = None, help
        prepared = prepare(handler)
        described = prepared.description
        if "return" in prepared.markers:
            other = type(prepared.markers["return"][0]).__name__
            raise TypeError(f"return: a command cannot use {other}.")
        help_text, sections = self._sections(help, section_starts)
        given = dict(options or {})
        items = [
            _builtin("help", ["-h", "--help"], "show this help message and exit", group)
        ]
        if version is not None:
            items.append(_builtin("version", ["--version"], version_help, group))
        if prepared.confirm:
            # No input can have this name, so the two never mix.
            agree = f"confirm without being asked: {prepared.confirm}"
            items.append(_builtin(_launch.AGREED, ["--yes"], agree, group))
        taken = {flag: item for item in items for flag in item["flags"]}
        section = None
        rules = {}
        for rule in described["rules"]:
            # A ready-made rule explains itself. Of any other, only its message is known.
            said = rule["message"] if rule["kind"] == "custom" else rule["text"]
            rules.setdefault(rule["field"], []).append(said)
        for field in described["inputs"]:
            name = field["name"]
            section = sections.pop(name, section)
            marker = _marker(
                name, prepared.markers.get(name, ()), given.pop(name, None)
            )
            title, text = help_text.pop(name, (None, None))
            own = getattr(marker, "help", "")
            if text is not None and own:
                raise TypeError(f"{name}: declare help only once.")
            if title and getattr(marker, "group", ""):
                raise TypeError(f"{name}: declare its section only once.")
            # Say each rule before a caller breaks it.
            said = [text or own or field.get("help", ""), field.get("requirement", "")]
            item = {
                "name": name,
                "kind": field["kind"],
                "section": title or getattr(marker, "group", "") or section,
                "help": " ".join(filter(None, (*said, *rules.get(name, ())))),
            }
            item |= {
                key: True for key in ("many", "required", "sensitive") if field.get(key)
            }
            if field.get("choices"):
                item["choices"] = field["choices"]
            if isinstance(marker, Argument):
                self._place(item, field, items)
                item["section"] = item["section"] or positional_group
            else:
                # A hidden default still decides how a switch is turned off.
                on = prepared.defaults.get(name) is True
                self._name(item, field, marker or Option(), taken, on)
                item["section"] = item["section"] or group
            items.append(item)
        for left, what in ((sections, "section start"), (help_text, "help parameter")):
            if left:
                raise TypeError(f"Unknown {what}: {next(iter(left))}")
        if given:
            raise TypeError(f"Unknown parameters: {', '.join(given)}")
        first = described["inputs"][0]["name"] if described["inputs"] else None
        from hug._prose import cli_summary

        plan = {
            "plan": _launch.PLAN,
            "description": cli_summary(
                described["text"], (field["name"] for field in described["inputs"])
            )
            if description is None
            else description,
            "usage": usage if usage is None or isinstance(usage, str) else list(usage),
            "version": version,
            "abbreviate": abbreviate,
            "repeat_last": repeat == "last",
            "error_format": error_format,
            "result": result,
            "leading": first,
            "items": items,
            "describes": described,
            "stamp": self.stamp(),
        }
        if getattr(
            handler, "__hug_formats__", None
        ) or prepared.function.__globals__.get("__hug_formats__"):
            _offer_json(plan)
        _launch.check_defaults(plan, prepared.defaults)
        self._built = prepared, plan

    @staticmethod
    def _sections(help, section_starts):
        """Help grouped by section title, or titles that start at an input."""
        from collections.abc import Mapping

        texts = {}
        for title, fields in (help or {}).items():
            if (
                not isinstance(title, str)
                or not title
                or not isinstance(fields, Mapping)
            ):
                raise TypeError(
                    "Map each help section title to parameter descriptions."
                )
            for name, text in fields.items():
                if name in texts or not isinstance(text, str):
                    raise TypeError(f"{name}: provide a single help string.")
                texts[name] = (title, text)
        starts = dict(section_starts or {})
        if starts and texts:
            raise TypeError("Use section_starts with inline help only.")
        if any(not isinstance(title, str) or not title for title in starts.values()):
            raise TypeError("Use a title for each section start.")
        return texts, starts

    @staticmethod
    def _place(item, field, items):
        """An Argument has no name on the command line."""
        last = next((i for i in reversed(items) if "flags" not in i), {})
        if (
            field["kind"] == "bool"
            or not (field["required"] or field.get("many"))
            or last.get("many")
        ):
            raise TypeError(
                f"{field['name']}: use required single arguments, then one list."
            )

    @staticmethod
    def _name(item, field, marker, taken, on):
        """A named option. A plain required input can be given by position too."""
        name, kind = field["name"], field["kind"]
        types = {"str": str, "int": int}.get(kind)
        if marker.choices:
            if field.get("choices"):
                raise TypeError(f"{name}: use Literal or choices, not both.")
            if any(type(choice) is not types for choice in marker.choices):
                raise TypeError(f"{name}: choices must match the type.")
            item["choices"] = list(marker.choices)
        for value in (*marker.choices, marker.implicit):
            if type(value) is int and abs(value) >= 10**MAX_DIGITS:
                raise ValueError(f"{name}: use shorter integers.")
        if marker.implicit is not None:
            if field.get("sensitive"):
                # It would stand in the source, in a saved command and in errors.
                raise ValueError(f"{name}: a sensitive option has no implicit value.")
            if field.get("many") or type(marker.implicit) is not types:
                raise TypeError(f"{name}: implicit must match the type.")
            if item.get("choices") and marker.implicit not in item["choices"]:
                raise ValueError(f"{name}: implicit must be one of the choices.")
            item["implicit"] = marker.implicit
        switch = kind == "bool" and not field["required"] and not field.get("many")
        flags, off = marker.spell(name, switch=switch, on=on)
        item["flags"] = list(flags)
        if off:
            item["negatives"] = list(off)
        if kind == "bool" and not switch:
            item["takes_value"] = True
        if marker.exclusive:
            item["exclusive"] = marker.exclusive
        if field["required"] and not field.get("by_name") and not field.get("many"):
            item["placed"] = True
        for flag in flags:
            if flag in taken:
                raise ValueError(f"Duplicate flag {flag}.")
            taken[flag] = item

    @property
    def flags(self) -> dict[str, str]:
        """Every accepted spelling and the input it sets."""
        return {
            flag: item["name"]
            for item in self.plan["items"]
            for flag in item.get("flags", ())
        }

    def format_help(self, prog: str | None = None) -> str:
        """Return the help page without calling application code."""
        return _launch.format_help(
            self.plan, prog or _launch.program(), _launch._columns()
        )

    def parse_args(
        self, argv: Sequence[str] | None = None, *, prog: str | None = None
    ) -> dict[str, Any]:
        """Read the words once. An input left out keeps its Python default."""
        values = self._parse(argv, prog or _launch.program())
        values.pop(_launch.AGREED, None)
        values.pop("--json", None)
        return values

    def _parse(self, argv, prog):
        words = sys.argv[1:] if argv is None else argv
        return _launch.parse(self.plan, words, prog)

    def parse_as(
        self, schema: type[_Schema], argv: Sequence[str] | None = None
    ) -> _Schema:
        """Parse without calling the handler, typed as its own Unpack schema."""
        from typing import get_args, get_type_hints

        hints = get_type_hints(self.handler, include_extras=True)
        known = [get_args(hint) for name, hint in hints.items() if name != "return"]
        if (schema,) not in known or not hasattr(schema, "__required_keys__"):
            raise TypeError("Pass the TypedDict that this command unpacks.")
        return self.parse_args(argv)  # type: ignore[return-value]

    def supplied(self) -> dict[str, Any] | None:
        """Return what the command line gave, or None outside this command."""
        values = self._supplied.get()
        return None if values is None else values.copy()

    def invoke(self, argv: Sequence[str] | None = None) -> Any:
        """Parse, check and call. Return the function's own result."""
        prog = _launch.program()
        _unclaimed(self.handler)
        values = self._parse(argv, prog)
        token = self._supplied.set(_launch.inputs(values))
        try:
            return _launch.invoke(self.plan, self.prepared, values, prog)
        finally:
            self._supplied.reset(token)

    def main(
        self, argv: Sequence[str] | None = None, *, prog: str | None = None
    ) -> int:
        """Run the command and return its exit status."""
        prog = prog or _launch.program()
        values = self._parse(argv, prog)
        return self._run(self.plan, self.prepared, values, prog)

    def _run(self, plan, prepared, values, prog, permit=None, groups=()):
        """The one way to run, for a live or saved plan."""
        _unclaimed(self.handler)
        if permit is not None and not _launch.permitted(permit, prog):
            return 1
        token = self._supplied.set(_launch.inputs(values))
        try:
            return _launch.run(plan, prepared, values, prog, groups=groups)
        finally:
            self._supplied.reset(token)


def _known(settings, more=()):
    for name in settings:
        if name not in _DEFAULTS and name not in more:
            raise TypeError(f"A command has no setting {name!r}.")
    help = settings.get("help")
    if not (help is None or isinstance(help, str) or hasattr(help, "items")):
        raise TypeError("Use text, or sections of parameter descriptions, for help.")


def _exact(value):
    """A setting as plain values. Never trust a repr that an application wrote."""
    if value is None or isinstance(value, (bool, int, Option, Argument)):
        return value
    if isinstance(value, str):
        return str.__str__(value)
    if hasattr(value, "items"):
        return [[_exact(key), _exact(part)] for key, part in value.items()]
    return [_exact(part) for part in value]


def _settings(entry):
    """In a group a command prints its result. hug.Command replaces a main()."""
    return (
        dict(entry.settings)
        if "output" in entry.settings
        else {"result": "print", **entry.settings}
    )


# What the runner of hug-dev hands to a check that names it.
_GIVEN = {"context", "module", "request", "response"}


def _without_arguments(checks):
    """Refuse a check that another runner would call differently."""
    for check in checks:
        if type(check) is type(_exact) and not check.__dict__:
            code = check.__code__
            named = code.co_argcount or code.co_kwonlyargcount
            if not named and not code.co_flags & 12:  # No *args or **settings.
                continue
        from inspect import signature

        try:
            shape = signature(check)
        except ValueError:  # A built-in may not say.
            continue
        shown = getattr(check, "__qualname__", type(check).__qualname__)
        try:
            shape.bind()
        except TypeError as error:
            raise TypeError(
                f"A command calls the check {shown} without arguments: {error}."
            ) from None
        for name, item in shape.parameters.items():
            if name in _GIVEN or item.kind is item.VAR_KEYWORD:
                raise TypeError(
                    f"The check {shown} takes {name}, which only hug-dev can give. "
                    "Use a check without arguments."
                )


def _offer_json(plan):
    items = plan["items"]
    if plan["result"] == "print" and not any(
        "--json" in item.get("flags", ()) for item in items
    ):
        items.append(
            _builtin(
                "--json",
                ["--json"],
                "print the public result as JSON",
                items[0]["section"],
            )
        )


def _command(entry):
    """One function of a group as a command."""
    _without_arguments(entry.requires)
    return Command(entry.function, **_settings(entry))


def _node(group):
    return {
        "plan": _launch.PLAN,
        "description": group.description,
        "version": group.version,
        "commands": {},
    }


def _tree(group):
    """The plan of every command in a group, and each command by its path."""
    root, known, commands = _node(group), {}, {}
    for entry in group.entries("cli"):
        node, path = root, ()
        for name, child in zip(entry.path, entry.groups, strict=True):
            path = (*path, name)
            if known.setdefault(path, child) is not child:
                raise ValueError(f"{' '.join(path)}: two of these have the same name.")
            node = node["commands"].setdefault(name, _node(child))
        path = (*path, entry.name)
        if path in known:
            raise ValueError(f"{' '.join(path)}: two of these have the same name.")
        try:
            command = known[path] = _command(entry)
        except (TypeError, ValueError) as error:
            kind = TypeError if isinstance(error, TypeError) else ValueError
            raise kind(f"{' '.join(path)}: {error}") from error
        if group._formats or any(i.group._formats for i in entry.within):
            _offer_json(command.plan)
        node["commands"][entry.name] = command.plan
        commands[path] = entry, command
    return root, commands


def find(source: Any, path: tuple[str, ...]) -> tuple[Entry | None, Command] | None:
    """The live command behind a saved one, without building a plan."""
    if isinstance(source, Command):
        return None if path else (None, source)
    if (dev := _dev()) and dev.group_rich(source):
        return None  # It has gained something that only hug-dev can run.
    entries = source.entries("cli")
    found = [e for e in entries if (*e.path, e.name) == path]
    if len(found) != 1:
        return None
    groups = found[0].groups
    for entry in entries:
        # Something else that took one of these names since is a mistake.
        whole = (*entry.path, entry.name)
        if whole != path and whole == path[: len(whole)]:
            return None
        for at, group in enumerate(entry.groups, 1):
            if entry.path[:at] == path[:at] and (
                at > len(groups) or group is not groups[at - 1]
            ):
                return None
    try:
        _without_arguments(found[0].requires)
    except TypeError:
        return None  # The live command says what is wrong, or hug-dev runs it.
    return found[0], Command(found[0].function, **_settings(found[0]))


def plan(source: Command | Group) -> dict[str, Any]:
    """The plan of a command or of everything in a group."""
    if isinstance(source, Command):
        return source.plan
    if (dev := _dev()) and dev.group_rich(source):
        raise TypeError("This group needs hug-dev to run, so it cannot be saved.")
    return _tree(source)[0]


if TYPE_CHECKING:

    @overload
    def group_cli(group: Group, name: _Handler, /) -> _Handler: ...
    @overload
    def group_cli(
        group: Group,
        name: Callable[..., Any],
        second: Callable[..., Any],
        /,
        *functions: Callable[..., Any],
    ) -> None: ...
    @overload
    def group_cli(
        group: Group,
        name: str | None = None,
        /,
        *,
        requires: Callable[[], bool] | Sequence[Callable[[], bool]] | None = None,
        **settings: Unpack[_GroupSettings],
    ) -> Callable[[_Handler], _Handler]: ...


def group_cli(group, name=None, /, *functions, requires=None, **settings):  # type: ignore[no-untyped-def]
    """Offer a function of this group as a command.

    Use it as @group.cli, @group.cli() or @group.cli("name"), or give it several
    functions. It takes the settings of hug.Command, and requires= for a check of
    its own. It prints what the function returns, unless result= says otherwise.
    A mistake in the function shows when the group starts, is saved or completes
    a word.
    """
    dev = _dev()
    _known(settings, dev._COMMAND if dev else ("output",))
    if name is not None and not callable(name):
        _word(name)
    if not all(map(callable, functions)):
        raise TypeError("Use group.cli(first, second) with functions.")
    if dev:
        return dev.group_cli(
            group, name, functions, requires=requires, settings=settings
        )
    if callable(name):
        if requires is not None or settings:
            raise TypeError("Use group.cli(...)(function) to give a command settings.")
        for function in (name, *functions):
            group_cli(group)(function)
        return None if functions else name

    requires = _checks(requires)

    def register(function):
        given = name or _word(function.__name__)
        group.add("cli", given, function, settings, requires=requires)
        return function

    return register


def group_complete(group: Group, words: Sequence[str]) -> list[str]:
    """Complete the last word, which is empty after a space."""
    *path, prefix = words or [""]
    node, _ = _tree(group)
    for at, word in enumerate(path):
        node = node["commands"].get(word, {})
        if "items" in node:
            if "--" in path[at:]:
                return []
            flags = (flag for i in node["items"] for flag in i.get("flags", ()))
            return [flag for flag in flags if flag.startswith(prefix)]
        if not node:
            return []
    return [name for name in node["commands"] if name.startswith(prefix)]


def group_main(group: Group, argv: Sequence[str] | None = None) -> int:
    """Run one command of this group and return its exit status."""
    words = list(sys.argv[1:] if argv is None else argv)
    if dev := _dev():
        # The same application starts the same way with or without hug-dev. What
        # only hug-dev can do goes to its own runner.
        rich = dev.group_rich(group)
        rich = rich or words[:1] in (["--completion"], ["--install-completion"])
        try:
            tree, commands = (None, None) if rich else _tree(group)
        except (ImportError, TypeError, ValueError):
            tree = None
        if tree is None:
            from hug._commands import main

            return main(group, argv)
    else:
        tree, commands = _tree(group)
    found = _launch.choose(tree, words)
    if type(found) is int:
        return found
    chosen, path, words = found
    entry, command = commands[path]
    prog = " ".join((_launch.program(), *path))
    values = _launch.parse(chosen, words, prog)
    return command._run(
        chosen,
        command.prepared,
        values,
        prog,
        entry.permit,
        (group, *(i.group for i in entry.within)),
    )
