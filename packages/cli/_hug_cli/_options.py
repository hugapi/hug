"""How an input is spelled on a command line. Inert until a Command reads it.

Applications import these when they start, so they use no dataclasses or re.
"""

_LETTERS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
_TAIL = _LETTERS | frozenset("0123456789-")

# What only the commands of hug-dev act on: hug.run, hug.CLI and its groups.
_SHARED = """
atomic bounds case_sensitive check clamp default default_factory default_label env
exists formats ge gt hidden lazy le lt maximum metavar minimum on_suggest parser path
readable resolve show_choices show_env show_in_errors suggest writable
"""
_MORE = {
    "Option": _SHARED
    + """
check_before_version confirmation count format hide_input ignore_empty_env
prompt suggest_once suggest_stem trace_suggestions
""",
    "Argument": _SHARED + "empty_is_false passthrough suggest_files",
}
# hug-dev adds each function here that it offers with a policy of its own.
CLAIMED: "list[Any]" = []

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from typing import Any, Literal, TypedDict, Unpack

    _Limits = tuple[int | float | None, int | float | None]

    class _Shared(TypedDict, total=False):
        atomic: bool
        bounds: _Limits | None
        case_sensitive: bool
        check: Callable[..., bool | None] | None
        clamp: _Limits | bool | None
        default_factory: Callable[[], object] | None
        default_label: str | None
        env: str | tuple[str, ...] | None
        exists: bool
        formats: tuple[str, ...]
        ge: int | float | None
        gt: int | float | None
        hidden: bool
        lazy: bool | None
        le: int | float | None
        lt: int | float | None
        maximum: int | float | None
        metavar: str | None
        minimum: int | float | None
        on_suggest: Callable[..., None] | None
        parser: Callable[[str], object] | None
        path: bool | Literal["file", "directory", "readable_file"]
        readable: bool
        resolve: bool
        show_choices: bool
        show_env: bool
        show_in_errors: bool
        suggest: Sequence[str | tuple[str, str]]
        writable: bool

    class _MoreOption(_Shared, total=False):
        check_before_version: bool
        confirmation: bool
        count: bool
        default: str | int | float | bool | None
        format: Literal["json"] | None
        hide_input: bool
        ignore_empty_env: bool
        prompt: str | None
        suggest_once: bool
        suggest_stem: str | None
        trace_suggestions: bool

    class _MoreArgument(_Shared, total=False):
        empty_is_false: bool
        passthrough: bool
        suggest_files: bool


def _flag(name, *, slash=False):
    """Accept -n and --number, and /number where the application asked for it."""
    if type(name) is not str:
        return False
    if name.startswith("--"):
        return name[2:3] in _LETTERS and name[2:3] != "" and _TAIL.issuperset(name[2:])
    if name.startswith("/") and slash:
        return name[1:2] in _LETTERS and name[1:2] != "" and _TAIL.issuperset(name[1:])
    return len(name) == 2 and name[0] == "-" and name[1] in _LETTERS


def _sequence(values, what):
    if isinstance(values, (str, set, frozenset)):  # A set has no order to show.
        raise TypeError(f"Use a sequence of {what}.")
    return tuple(values)


def _title(group, panel):
    """A section title. panel is the name that Typer uses for it."""
    if group and panel:
        raise TypeError("Declare group or panel, which mean the same.")
    title = group or panel or ""
    if type(title) is not str or title and not (title.strip() and title.isprintable()):
        raise ValueError("Use printable, single-line labels for help.")
    return title


class _Marker:
    __slots__ = ("more",)
    # The names of any settings for hug-dev, and everything as it reads them.
    more: "tuple[tuple[str, ...], Any] | None"

    def _extend(self, more):
        kind = type(self).__name__
        for name in more:
            if name not in _MORE[kind].split():
                raise TypeError(f"hug.{kind} has no setting {name!r}.")
        if not more:
            return None
        try:
            from hug import _argument
        except ImportError as error:
            if error.name not in ("hug", "hug._argument", None):
                raise
            raise ImportError(
                f"hug.{kind}({next(iter(more))}=) needs hug-dev. "
                'Install it with: pip install "hug[dev]"',
                name="_hug_dev",
            ) from None
        return tuple(more), _argument.plan(self, more)

    def unsupported(self, name):
        """Refuse what hug.Command would otherwise leave out."""
        if self.more is not None:
            if type(self) is Argument and "default" in self.more[0]:
                raise TypeError(f"{name}: Argument cannot declare a default.")
            given = ", ".join(self.more[0])
            raise TypeError(
                f"{name}: {given} requires hug.run or hug.CLI/hug.Group "
                "(not supported by standalone hug.Command)."
            )

    def __repr__(self):
        given = ((name, getattr(self, name)) for name in self.__slots__)
        # A saved command compares this, so leave out only what was not given.
        text = ", ".join(
            f"{name}={value!r}"
            for name, value in given
            if value is not None
            and (name == "implicit" or value not in ("", ()))
            and (name != "positive" or not value)
        )
        if self.more is not None:
            text = ", ".join(filter(None, (text, *self.more[0])))
        return f"hug.{type(self).__name__}({text})"


class Option(_Marker):
    """Make an input a named option. Set names to replace the generated spelling.

    implicit is the value when the name stands alone. Options that share an
    exclusive label cannot be used together. negative renames the --no- form of
    a switch, or removes it with False. positive=False leaves only that form.
    """

    __slots__ = (
        "aliases",
        "choices",
        "exclusive",
        "group",
        "help",
        "implicit",
        "names",
        "negative",
        "positive",
        "short",
    )

    def __init__(
        self,
        short: "str | None" = None,
        help: str = "",
        *,
        names: "tuple[str, ...] | list[str]" = (),
        aliases: "tuple[str, ...] | list[str]" = (),
        negative: "str | tuple[str, str] | list[str] | bool | None" = None,
        positive: bool = True,
        implicit: "str | int | None" = None,
        choices: "tuple[str | int, ...] | list[str | int]" = (),
        exclusive: str = "",
        group: str = "",
        panel: "str | None" = None,
        **more: "Unpack[_MoreOption]",
    ) -> None:
        names = _sequence(names, "names")
        aliases = _sequence(aliases, "aliases")
        if names and (short or aliases):
            raise ValueError("Use exact names, or short and aliases.")
        if not all(_flag(name, slash=True) for name in names):
            raise ValueError("Use flags such as -n, --number or /number.")
        if short is not None and (not _flag(short) or short.startswith("--")):
            raise ValueError("Use a short option such as -s.")
        if short == "-h" or "-h" in aliases:
            raise ValueError("Help reserves -h.")
        if negative is True:
            raise ValueError("Use a name for negative, or False to remove it.")
        if isinstance(negative, (list, tuple)):
            negative = negative[0] if len(negative) == 1 else tuple(negative)
        off = negative if isinstance(negative, tuple) else (negative or ())
        off = (off,) if isinstance(off, str) else off
        if not all(_flag(name) and name != "-h" for name in (*aliases, *off)):
            raise ValueError("Use option names such as --output-dir or -o.")
        if isinstance(negative, tuple) and sorted(n[:2] == "--" for n in off) != [0, 1]:
            raise ValueError("Use one long and one short negative name.")
        if type(positive) is not bool:
            raise TypeError("Use True or False for positive.")
        if not positive and (not off or names or aliases or short):
            raise ValueError("Use positive=False with negative names only.")
        if len(set(names)) != len(names):
            raise ValueError("Use each option name once.")
        self.short, self.help, self.names = short, help, names
        self.aliases, self.negative, self.implicit = aliases, negative, implicit
        self.positive = positive
        self.choices = _sequence(choices, "choices")
        self.exclusive, self.group = exclusive, _title(group, panel)
        self.more = self._extend(more)

    def spell(self, name, *, switch, on):
        """Return the accepted names, and which of them turn a switch off."""
        flag = "--" + name.replace("_", "-")
        names = self.names or (*filter(None, (self.short, flag)), *self.aliases)
        names = names if self.positive else ()
        if not switch:
            if self.negative is not None:
                raise ValueError(f"{name}: negative needs an optional switch.")
            return names, ()
        if self.choices or self.implicit is not None:
            raise ValueError(f"{name}: a switch takes no values.")
        negative = self.negative
        # Exact names on a switch that starts off are its whole spelling.
        if negative is None and (on or not self.names):
            negative = "--no-" + flag[2:]
        off = (
            negative if isinstance(negative, tuple) else (negative,) if negative else ()
        )
        return (*names, *off), off


class Argument(_Marker):
    """Take an input by position instead of by name."""

    __slots__ = ("group", "help")

    def __init__(
        self,
        help: str = "",
        *,
        group: str = "",
        panel: "str | None" = None,
        **more: "Unpack[_MoreArgument]",
    ) -> None:
        self.help, self.group = help, _title(group, panel)
        self.more = self._extend(more)
