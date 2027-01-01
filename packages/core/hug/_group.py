"""Named functions, for any interface. A group says what belongs together.

An interface brings its own methods, such as group.cli from hug-cli. What they
record is data that only that interface reads. What decides who may call a
function is here, so that no interface can miss it.
"""

from ._check import permit
from ._rules import _DEFERRED, _FUNCTION, raw

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from typing import Any

    from _hug_cli._command import group_cli, group_complete, group_main

    _Check = Callable[[], bool]

# A method on Group, and the module that owns it.
_METHODS = {
    "cli": ("_hug_cli", "group_cli"),
    "complete": ("_hug_cli", "group_complete"),
    "main": ("_hug_cli", "group_main"),
}


def _word(name):
    if (
        type(name) is not str
        or not name.replace("-", "_").isidentifier()
        or name[0] in "-_"
    ):
        raise ValueError("Use a name such as add or list-open.")
    return name


def _called(check):
    """The function that runs, behind a partial, a method or an object."""
    while type(check).__name__ == "partial" and hasattr(check, "func"):
        check = check.func
    check = getattr(check, "__func__", check)
    return check if type(check) is _FUNCTION else type(check).__call__


def _checks(requires):
    """One check or several, none of which could pass by accident."""
    if requires is None:
        return ()
    checks = (requires,) if callable(requires) else tuple(requires)
    for check in checks:
        if not callable(check):
            raise TypeError("Use functions that return a bool in requires=.")
        code = getattr(_called(check), "__code__", None)
        if code is not None and code.co_flags & _DEFERRED:
            raise TypeError("Use synchronous functions in requires=.")
    return checks


def _tags(tags):
    if isinstance(tags, str) or not all(type(tag) is str and tag for tag in tags):
        raise TypeError("Use a sequence of text for tags.")
    return tuple(tags)


def _merged(outer, inner):
    """Outer first, and the same check only once. Equal is not the same."""
    return tuple({id(item): item for item in (*outer, *inner)}.values())


class Entry:
    """One function in a group, as one interface offers it.

    path holds the names of the groups around it, and groups those groups.
    requires and tags include what every group around it declared.
    """

    __slots__ = (
        "function",
        "groups",
        "interface",
        "name",
        "path",
        "requires",
        "settings",
        "tags",
    )

    def __init__(
        self,
        interface: str,
        name: str,
        function: "Callable[..., Any]",
        settings: "Mapping[str, Any]",
        requires: "tuple[_Check, ...]" = (),
        tags: "tuple[str, ...]" = (),
        path: "tuple[str, ...]" = (),
        groups: "tuple[Group, ...]" = (),
    ) -> None:
        self.interface, self.name, self.function = interface, name, function
        self.settings, self.requires, self.tags = settings, requires, tags
        self.path, self.groups = path, groups

    def __repr__(self) -> str:
        return f"<{self.interface} {' '.join((*self.path, self.name))}>"

    def permit(self) -> None:
        """Ask every check, outer groups first. Raise PermissionError on a refusal.

        An interface calls this before it checks inputs or calls the function.
        """
        permit(self.requires)


class Group:
    """Several functions under one name, such as `orders add` and `orders list`.

    requires guards everything in the group, on every interface: a function
    without arguments that returns True to allow a call, or a list of them. It
    guards the entry and not the function, which stays an ordinary function.
    """

    def __init__(
        self,
        name: str = "",
        *,
        description: str = "",
        version: "str | None" = None,
        tags: "Sequence[str]" = (),
        requires: "_Check | Sequence[_Check] | None" = None,
    ) -> None:
        if type(description) is not str or type(version) not in (str, type(None)):
            raise TypeError("Use text for description and version.")
        self.name = _word(name) if name != "" else ""
        self.description, self.version = description, version
        self.tags = _tags(tags)
        self._requires = _checks(requires)
        self._entries: list[Entry] = []
        self._children: list[tuple[str, Group]] = []

    @property
    def requires(self) -> "tuple[_Check, ...]":
        """The checks of this group alone."""
        return self._requires

    def add(
        self,
        interface: str,
        name: str,
        function: "Callable[..., Any]",
        settings: "Mapping[str, Any] | None" = None,
        *,
        requires: "_Check | Sequence[_Check] | None" = None,
        tags: "Sequence[str]" = (),
    ) -> None:
        """Record a function for an interface. group.cli and others use this."""
        if type(raw(function)) is not _FUNCTION:
            raise TypeError("Add an ordinary Python function.")
        if any((e.interface, e.name) == (interface, name) for e in self._entries):
            raise ValueError(f"{name}: this group has that name already.")
        self._entries.append(
            Entry(
                interface,
                name,
                function,
                dict(settings or {}),
                _checks(requires),
                _tags(tags),
            )
        )

    def include(self, group: "Group", *, name: "str | None" = None) -> None:
        """Put another group inside this one, with everything it has or gets.

        name replaces its own name. A group without a name adds its functions
        to this one. Its checks apply in both cases, after those of this group.
        """
        if not isinstance(group, Group):
            raise TypeError("Include a hug.Group.")
        if group._holds(self):
            raise ValueError("A group cannot be inside itself.")
        name = group.name if name is None else name
        if name != "":
            _word(name)
            if any(name == other for other, _ in self._children):
                raise ValueError(f"{name}: this group has that name already.")
        self._children.append((name, group))

    def _holds(self, group):
        return self is group or any(child._holds(group) for _, child in self._children)

    def entries(self, interface: "str | None" = None) -> "list[Entry]":
        """Everything in this group and the groups inside, for one interface."""
        found = [
            Entry(
                entry.interface,
                entry.name,
                entry.function,
                dict(entry.settings),
                _merged(self._requires, entry.requires),
                tuple(dict.fromkeys((*self.tags, *entry.tags))),
            )
            for entry in self._entries
            if interface in (None, entry.interface)
        ]
        for name, child in self._children:
            for entry in child.entries(interface):
                entry.requires = _merged(self._requires, entry.requires)
                entry.tags = tuple(dict.fromkeys((*self.tags, *entry.tags)))
                if name:
                    entry.path = (name, *entry.path)
                    entry.groups = (child, *entry.groups)
                found.append(entry)
        return found

    def __dir__(self) -> "list[str]":
        from importlib.util import find_spec

        owned = [name for name, (owner, _) in _METHODS.items() if find_spec(owner)]
        return sorted({*object.__dir__(self), *owned})

    # Assigned here and not inherited: a base class from a package that is not
    # installed would make a type checker accept every misspelled method.
    if TYPE_CHECKING:
        cli = group_cli
        complete = group_complete
        main = group_main
    else:

        def __getattr__(self, name):
            if name not in _METHODS:
                raise AttributeError(f"'Group' object has no attribute {name!r}")
            from . import _owned

            owner, function = _METHODS[name]
            return _owned(owner, function, f"Group.{name}").__get__(self)
