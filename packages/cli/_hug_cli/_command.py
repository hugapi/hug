"""Turn a described function into a command plan, and run it live."""

import sys
from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar
from typing import (
    Any,
    Literal,
    TypeVar,
    get_args,
    get_type_hints,
)

from hug import Prepared, prepare
from hug._check import fingerprint

from . import _launch
from ._options import Argument, Option

_Schema = TypeVar("_Schema")
_Handler = TypeVar("_Handler", bound=Callable[..., Any])
_Policy = Literal["status", "print", "silent"]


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
    return marker


def _builtin(name, flags, help, section):
    return {
        "name": name,
        "kind": "bool",
        "section": section,
        "flags": flags,
        "help": help,
    }


class Command:
    """Offer one function as a command.

    Command(function).main is an entry point. The function keeps its rules and
    stays directly callable. result says what to do with the return value: use
    it as the exit status, print it or ignore it.
    """

    def __init__(
        self,
        handler: Callable[..., Any],
        *,
        options: Mapping[str, Option | Argument] | None = None,
        help: Mapping[str, Mapping[str, str]] | None = None,
        section_starts: Mapping[str, str] | None = None,
        version: str | None = None,
        usage: str | Sequence[str] | None = None,
        description: str | None = None,
        group: str = "options",
        positional_group: str = "positional arguments",
        version_help: str = "Show the application version.",
        abbreviate: bool = False,
        repeat: Literal["error", "last"] = "error",
        error_format: str = "{prog}: error: {message}",
        result: _Policy = "status",
    ) -> None:
        if repeat not in ("last", "error"):
            raise ValueError("Use repeat='last' or repeat='error'.")
        if result not in ("status", "print", "silent"):
            raise ValueError("Use result='status', 'print' or 'silent'.")
        try:
            error_format.format(prog="", message="")
        except (KeyError, IndexError):
            raise ValueError("Use {prog} and {message} in error_format.") from None
        self.handler = handler
        self.prepared: Prepared = prepare(handler)
        described = self.prepared.description
        if "return" in self.prepared.markers:
            other = type(self.prepared.markers["return"][0]).__name__
            raise TypeError(f"return: a command cannot use {other}.")
        self._supplied = ContextVar(handler.__name__, default=None)
        help_text, sections = self._sections(help, section_starts)
        given = dict(options or {})
        items = [
            _builtin("help", ["-h", "--help"], "show this help message and exit", group)
        ]
        if version is not None:
            items.append(_builtin("version", ["--version"], version_help, group))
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
                name, self.prepared.markers.get(name, ()), given.pop(name, None)
            )
            title, text = help_text.pop(name, (None, None))
            own = getattr(marker, "help", "")
            if sum(map(bool, (text is not None, own, field.get("help")))) > 1:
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
                on = self.prepared.defaults.get(name) is True
                self._name(item, field, marker or Option(), taken, on)
                item["section"] = item["section"] or group
            items.append(item)
        for left, what in ((sections, "section start"), (help_text, "help parameter")):
            if left:
                raise TypeError(f"Unknown {what}: {next(iter(left))}")
        if given:
            raise TypeError(f"Unknown parameters: {', '.join(given)}")
        first = described["inputs"][0]["name"] if described["inputs"] else None
        self.plan = {
            "plan": _launch.PLAN,
            "handler": described["function"],
            "description": described["text"] if description is None else description,
            "usage": usage if usage is None or isinstance(usage, str) else list(usage),
            "version": version,
            "abbreviate": abbreviate,
            "repeat_last": repeat == "last",
            "error_format": error_format,
            "result": result,
            "leading": first,
            "items": items,
            "describes": described,
            "fingerprint": fingerprint(handler),
        }

    @staticmethod
    def _sections(help, section_starts):
        """Help grouped by section title, or titles that start at an input."""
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
        words = sys.argv[1:] if argv is None else argv
        return _launch.parse(self.plan, words, prog or _launch.program())

    def parse_as(
        self, schema: type[_Schema], argv: Sequence[str] | None = None
    ) -> _Schema:
        """Parse without calling the handler, typed as its own Unpack schema."""
        hints = get_type_hints(self.handler, include_extras=True)
        known = [get_args(hint) for name, hint in hints.items() if name != "return"]
        if (schema,) not in known or not hasattr(schema, "__required_keys__"):
            raise TypeError("Pass the TypedDict that this command unpacks.")
        return self.parse_args(argv)  # type: ignore[return-value]

    def supplied(self) -> dict[str, Any] | None:
        """Return what the command line gave, or None outside this command."""
        values = self._supplied.get()
        if values is None:
            saved, given = _launch.SAVED.get()
            values = given if saved == self.plan["handler"] else None
        return None if values is None else values.copy()

    def invoke(self, argv: Sequence[str] | None = None) -> Any:
        """Parse, check and call. Return the function's own result."""
        prog = _launch.program()
        values = self.parse_args(argv, prog=prog)
        token = self._supplied.set(values)
        try:
            return _launch.invoke(self.plan, self.prepared, values, prog)
        finally:
            self._supplied.reset(token)

    def main(
        self, argv: Sequence[str] | None = None, *, prog: str | None = None
    ) -> int:
        """Run the command and return its exit status."""
        prog = prog or _launch.program()
        values = self.parse_args(argv, prog=prog)
        token = self._supplied.set(values)
        try:
            return _launch.run(self.plan, self.prepared, values, prog)
        finally:
            self._supplied.reset(token)


class Group:
    """Several commands behind one name, such as `orders add` and `orders list`."""

    def __init__(self) -> None:
        self.commands: dict[str, Command] = {}

    @property
    def plan(self) -> dict[str, Any]:
        commands = {name: command.plan for name, command in self.commands.items()}
        return {"plan": _launch.PLAN, "commands": commands}

    def command(self, name: str, **settings: Any) -> Callable[[_Handler], _Handler]:
        """Add a function. It takes the same settings as Command."""

        def register(handler: _Handler) -> _Handler:
            if (
                not name.replace("-", "_").isidentifier()
                or name.startswith("-")
                or name in self.commands
            ):
                raise ValueError("Use a new command name, such as add or list-open.")
            self.commands[name] = Command(handler, **settings)
            return handler

        return register

    def complete(self, words: Sequence[str]) -> list[str]:
        """Complete the last word, which is empty after a space."""
        *path, prefix = words or [""]
        if not path:
            choices = list(self.commands)
        elif path[0] in self.commands and "--" not in path:
            choices = list(self.commands[path[0]].flags)
        else:
            return []
        return [choice for choice in choices if choice.startswith(prefix)]

    def main(self, argv: Sequence[str] | None = None) -> int:
        """Run one command and return its exit status."""
        words = list(sys.argv[1:] if argv is None else argv)
        name = _launch.choose(self.plan, words)
        if type(name) is int:
            return name
        prog = f"{_launch.program()} {name}"
        return self.commands[name].main(words[1:], prog=prog)
