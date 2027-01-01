"""How an input is spelled on a command line. Inert until a Command reads it.

Applications import these when they start, so they use no dataclasses or re.
"""

_LETTERS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
_TAIL = _LETTERS | frozenset("0123456789-")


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


class _Marker:
    __slots__ = ()

    def __repr__(self):
        given = ((name, getattr(self, name)) for name in self.__slots__)
        # A saved command compares this, so leave out only what was not given.
        text = ", ".join(
            f"{name}={value!r}"
            for name, value in given
            if value is not None and (name == "implicit" or value not in ("", ()))
        )
        return f"hug.{type(self).__name__}({text})"


class Option(_Marker):
    """Make an input a named option. Set names to replace the generated spelling.

    implicit is the value when the name stands alone. Options that share an
    exclusive label cannot be used together. negative renames the --no- form of
    a switch, or removes it with False.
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
        "short",
    )

    def __init__(
        self,
        short: "str | None" = None,
        help: str = "",
        *,
        names: "tuple[str, ...] | list[str]" = (),
        aliases: "tuple[str, ...] | list[str]" = (),
        negative: "str | tuple[str, ...] | list[str] | bool | None" = None,
        implicit: "str | int | None" = None,
        choices: "tuple[str | int, ...] | list[str | int]" = (),
        exclusive: str = "",
        group: str = "",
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
            raise TypeError("Use a name for negative, or False to remove it.")
        if isinstance(negative, list):
            negative = tuple(negative)
        off = negative if isinstance(negative, tuple) else (negative or ())
        off = (off,) if isinstance(off, str) else off
        if not all(_flag(name) and name != "-h" for name in (*aliases, *off)):
            raise ValueError("Use option names such as --output-dir or -o.")
        if len(set(names)) != len(names):
            raise ValueError("Use each option name once.")
        self.short, self.help, self.names = short, help, names
        self.aliases, self.negative, self.implicit = aliases, negative, implicit
        self.choices = _sequence(choices, "choices")
        self.exclusive, self.group = exclusive, group

    def spell(self, name, *, switch, on):
        """Return the accepted names, and which of them turn a switch off."""
        flag = "--" + name.replace("_", "-")
        names = self.names or (*filter(None, (self.short, flag)), *self.aliases)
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

    __slots__ = ("help",)

    def __init__(self, help: str = "") -> None:
        self.help = help
