"""Named functions, for any interface. A group says what belongs together.

An interface brings its own methods, such as group.cli from hug-cli. What they
record is data that only that interface reads. What decides who may call a
function is here, so that no interface can miss it.
"""

from types import MappingProxyType

from ._check import permit
from ._rules import _DEFERRED, _FUNCTION

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from typing import Any, Literal, TypedDict, TypeVar, Unpack

    from _hug_cli._command import group_cli, group_complete, group_main
    from _hug_dev._registry import (
        group_delete,
        group_get,
        group_head,
        group_lifespan,
        group_openapi,
        group_options,
        group_patch,
        group_post,
        group_put,
        group_route,
        group_stream,
    )

    _Converter = TypeVar("_Converter", bound=Callable[..., Any])
    _Check = Callable[[], bool]

    class _More(TypedDict, total=False):
        """Settings that need hug-dev. _SETTINGS has the same names."""

        auto_head: bool
        callback: Callable[..., Any] | None
        cli_help: str
        cli_result: Literal["data", "status", "silent", "stdout"] | None
        cli_stdout: Literal["stderr", "inherit"]
        completion: bool
        docs: bool
        docs_url: str | None
        epilog: str | None
        finish: Callable[[Any], Any] | None
        markup: Literal["rich", "markdown"] | None
        max_body_size: int
        not_found: Any
        openapi_extra: Mapping[str, Any] | None
        openapi_url: str
        prefix: str
        provide: Mapping[str, Callable[..., Any]] | None
        redoc_url: str | None
        reflow: bool
        require_command: bool | Literal["stderr"]
        root: Any
        schemas: Mapping[str, Any] | None
        suggest_commands: bool
        title: str
        validation_status: Literal[400, 422]
        webhooks: Mapping[str, Any] | None


# A method on Group, and the package that owns it.
_METHODS = {
    "cli": "_hug_cli",
    "complete": "_hug_cli",
    "main": "_hug_cli",
    **dict.fromkeys(
        ["delete", "get", "head", "openapi", "options", "patch", "post", "put"]
        + ["route"],
        "_hug_http",
    ),
    **dict.fromkeys(["lifespan", "stream"], "_hug_dev"),
}

# What else Group(...) takes with hug-dev.
_SETTINGS = frozenset(
    [
        "auto_head",
        "callback",
        "cli_help",
        "cli_result",
        "cli_stdout",
        "completion",
        "docs",
        "docs_url",
        "epilog",
        "finish",
        "markup",
        "max_body_size",
        "not_found",
        "openapi_extra",
        "openapi_url",
        "prefix",
        "provide",
        "redoc_url",
        "reflow",
        "require_command",
        "root",
        "schemas",
        "suggest_commands",
        "title",
        "validation_status",
        "webhooks",
    ]
)


# The part of these that hug-http has. hug-dev has them all.
_HTTP = frozenset(["max_body_size", "prefix", "title", "validation_status"])


def _http(shown):
    """What hug-http knows of groups. With hug-dev nobody asks."""
    from . import _owned

    return _owned("_hug_http", "settle", shown)


def _dev(shown=""):
    """The part of hug-dev that knows groups, or None without hug-dev."""
    from . import _dev as installed
    from . import _missing

    if installed:
        return __import__("hug._registry", fromlist=["group_settle"])
    if shown:
        raise ImportError(_missing("_hug_dev", shown), name="_hug_dev")
    return None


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
    checks = (
        (requires,)
        if callable(requires) or not hasattr(requires, "__iter__")
        else tuple(requires)
    )
    if not all(map(callable, checks)):
        raise TypeError("Use a callable that returns a bool, or several, in requires=.")
    for check in checks:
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


class Inclusion:
    """A group inside another one, under a name or without."""

    __slots__ = ("group", "hidden", "name", "prefix")

    def __init__(
        self, group: "Group", name: str, hidden: "tuple[str, ...]", prefix: str
    ) -> None:
        self.group, self.name, self.hidden, self.prefix = group, name, hidden, prefix


class Entry:
    """One function in a group, as one interface offers it.

    path holds the names of the groups around it, and groups those groups.
    requires and tags include what every group around it declared. record is
    for the interface alone.
    """

    __slots__ = (
        "function",
        "interface",
        "name",
        "record",
        "requires",
        "settings",
        "tags",
        "within",
    )

    def __init__(
        self,
        interface: str,
        name: str,
        function: "Callable[..., Any]",
        settings: "Mapping[str, Any]",
        requires: "tuple[_Check, ...]" = (),
        tags: "tuple[str, ...]" = (),
        record: "Any" = None,
        within: "tuple[Inclusion, ...]" = (),
    ) -> None:
        self.interface, self.name, self.function = interface, name, function
        self.settings, self.requires, self.tags = settings, requires, tags
        self.record, self.within = record, within

    @property
    def path(self) -> "tuple[str, ...]":
        return tuple(around.name for around in self.within if around.name)

    @property
    def groups(self) -> "tuple[Group, ...]":
        return tuple(around.group for around in self.within if around.name)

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
    Other settings, such as prefix=, belong to hug-dev.
    """

    def __init__(
        self,
        name: str = "",
        *,
        description: str = "",
        version: "str | None" = None,
        tags: "Sequence[str]" = (),
        requires: "_Check | Sequence[_Check] | None" = None,
        **settings: "Unpack[_More]",
    ) -> None:
        for setting in settings:
            if setting not in _SETTINGS:
                raise TypeError(f"A group has no setting {setting!r}.")
        if type(description) is not str or type(version) not in (str, type(None)):
            raise TypeError("Use text for description and version.")
        self.name = _word(name) if name != "" else ""
        self.description, self.version = description, version
        self.tags = _tags(tags)
        self._requires = _checks(requires)
        self._items: list[Entry | Inclusion] = []
        self._around: list[Group] = []
        self._formats = {}
        self._closed = False
        self._settings = settings
        more = next((name for name in settings if name not in _HTTP), None)
        if dev := _dev(f"Group({more}=)" if more else ""):
            dev.group_settle(self, settings)
        elif settings:
            _http(f"Group({next(iter(settings))}=)")(settings)

    @property
    def requires(self) -> "tuple[_Check, ...]":
        """The checks of this group alone."""
        return self._requires

    def format(
        self, *kinds: type, to: str, interface: str = "", opaque: bool = False
    ) -> "Callable[[_Converter],_Converter]":
        from ._formats import declare

        return declare(self, kinds, to, interface, opaque)

    def add(
        self,
        interface: str,
        name: str,
        function: "Callable[..., Any]",
        settings: "Mapping[str, Any] | None" = None,
        *,
        requires: "_Check | Sequence[_Check] | None" = None,
        tags: "Sequence[str]" = (),
        record: "Any" = None,
    ) -> None:
        """Record a function for an interface. group.cli and others use this."""
        self._open()
        if not callable(function):
            raise TypeError("Add a Python function.")
        if any(
            (item.interface, item.name) == (interface, name)
            for item in self._items
            if isinstance(item, Entry)
        ):
            raise ValueError(f"{name}: this group has that name already.")
        given = dict(settings or {})
        checks, labels = _checks(requires), _tags(tags)
        dev = _dev() if record is None else None
        if dev and interface == "cli":
            # Both runners then read the same settings and checks.
            dev.group_command(self, name, function, given, checks, labels)
            return
        self._items.append(
            Entry(interface, name, function, given, checks, labels, record)
        )

    def include(
        self,
        group: "Group",
        *functions: "Callable[..., Any]",
        name: "str | None" = None,
        cli: bool = True,
        http: bool = True,
        prefix: str = "",
    ) -> None:
        """Put another group inside this one, with everything it has or gets.

        name replaces its own name. A group without a name adds its functions
        to this one. Its checks apply in both cases, after those of this group.
        cli=False or http=False leaves out what it has for that interface.
        hug-dev adds prefix=, and functions declared with @hug.cli in place of
        a group.
        """
        self._open()
        if type(cli) is not bool or type(http) is not bool:
            raise TypeError("Select interfaces with http=True or cli=True.")
        if functions or type(group) is _FUNCTION:
            if prefix or not cli or not http:
                raise ValueError("Use name= only when including functions.")
            dev = _dev("Group.include with functions")
            dev.group_functions(self, (group, *functions), name)
            return
        if not isinstance(group, Group):
            raise TypeError("Include a hug.Group.")
        if group._holds(self):
            raise ValueError("A group cannot be inside itself.")
        name = group.name if name is None else name
        hidden = tuple(n for n, on in (("cli", cli), ("http", http)) if not on)
        if name != "":
            _word(name)
            for item in self._items:
                # One group can appear again, such as its routes elsewhere.
                if (
                    isinstance(item, Inclusion)
                    and item.name == name
                    and (
                        item.group is not group
                        or (item.hidden, item.prefix) == (hidden, prefix)
                    )
                ):
                    raise ValueError(f"{name}: this group has that name already.")
        inclusion = Inclusion(group, name, hidden, prefix)
        if dev := _dev():
            dev.group_include(self, inclusion)
        elif prefix:
            _http("Group.include(prefix=)")({"prefix": prefix})
        self._items.append(inclusion)
        group._around.append(self)

    def _open(self):
        if self._closed:
            raise ValueError("Declare everything in a group before mounting it.")

    def _close(self):
        """Refuse additions that an application already built would miss."""
        self._closed = True
        for item in self._items:
            if isinstance(item, Inclusion):
                item.group._close()

    def _holds(self, group):
        return self is group or any(
            item.group._holds(group)
            for item in self._items
            if isinstance(item, Inclusion)
        )

    def _size(self):
        """Grows with every addition here or in a group inside."""
        return sum(
            1 + (item.group._size() if isinstance(item, Inclusion) else 0)
            for item in self._items
        )

    def entries(self, interface: "str | None" = None) -> "list[Entry]":
        """Everything in this group and the groups inside, for one interface."""
        found = []
        for item in self._items:
            if isinstance(item, Inclusion):
                found += self._included(item, interface)
            elif interface in (None, item.interface):
                found.append(self._own(item))
        return found

    def _included(self, item, interface=None):
        return [
            self._own(entry, item)
            for entry in item.group.entries(interface)
            if entry.interface not in item.hidden
        ]

    def _own(self, entry, inclusion=None):
        """A copy with what this group adds to an entry, outermost first."""
        return Entry(
            entry.interface,
            entry.name,
            entry.function,
            dict(entry.settings),
            _merged(self._requires, entry.requires),
            tuple(dict.fromkeys((*self.tags, *entry.tags))),
            entry.record,
            (inclusion, *entry.within) if inclusion else entry.within,
        )

    def __dir__(self) -> "list[str]":
        from importlib.util import find_spec

        here = {owner for owner in _METHODS.values() if find_spec(owner)}
        if "_hug_dev" in here:
            here.add("_hug_http")
        owned = [name for name, owner in _METHODS.items() if owner in here]
        return sorted({*object.__dir__(self), *owned})

    # Assigned here and not inherited: a base class from a package that is not
    # installed would make a type checker accept every misspelled method.
    if TYPE_CHECKING:
        cli = group_cli
        complete = group_complete
        main = group_main

        delete = group_delete
        get = group_get
        head = group_head
        lifespan = group_lifespan
        openapi = group_openapi
        options = group_options
        patch = group_patch
        post = group_post
        put = group_put
        route = group_route
        stream = group_stream
    else:

        def __getattr__(self, name):
            if name not in _METHODS:
                raise AttributeError(f"'Group' object has no attribute {name!r}")
            from . import _owned

            if _METHODS[name] == "_hug_dev" or _METHODS[name] == "_hug_http" and _dev():
                found = getattr(_dev(f"Group.{name}"), f"group_{name}")
            else:
                found = _owned(_METHODS[name], f"group_{name}", f"Group.{name}")
            return found.__get__(self)


def provider(*, scope="invocation", provide=None):
    """Declare private dependencies and a lifetime without wrapping a callable."""
    if scope not in ("invocation", "request", "application"):
        raise ValueError("Choose invocation, request or application provider scope.")
    dependencies = dict(provide or {})
    if any(
        not isinstance(key, str) or not key.startswith("_") or not callable(fn)
        for key, fn in dependencies.items()
    ):
        raise ValueError("Bind dependencies to private parameters such as _db.")

    def declare(function):
        if not callable(function) or hasattr(function, "__hug_provider__"):
            raise TypeError("Declare each provider once on a callable.")
        function.__hug_provider__ = (scope, MappingProxyType(dependencies))
        return function

    return declare
