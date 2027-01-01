"""Record routes in a group, and read them back as complete operations."""

import inspect
import re
import typing
from collections.abc import Callable, Mapping, Sequence

import hug
from hug._check import _own
from hug._formats import (
    declared_text,
    dynamic_result,
    formats,
    projection,
    runtime_text,
)
from hug._group import _checks
from hug._public import planning
from hug._sensitive import _sensitive

F = typing.TypeVar("F", bound=Callable[..., typing.Any])
METHODS = ("get", "post", "put", "patch", "delete", "head", "options")
BODY = ("post", "put", "patch")
EMPTY = (204, 205, 304)
SIZE = 65536
SAFE = ("get", "head", "options")
# A caller sends "yes" in this header once a person has agreed.
AGREED = "Hug-Confirm"
UNSAFE = r"^\.{1,2}$|[/\\%\u0000-\u001f\u007f-\u009f]"


class Options(typing.TypedDict, total=False):
    """What a route takes here. hug-dev has more."""

    output: Callable
    status: int
    requires: Callable[..., bool] | Sequence[Callable[..., bool]] | None
    tags: Sequence[str]
    summary: str
    description: str
    operation_id: str
    deprecated: bool
    max_body_size: int


def settle(settings: Mapping[str, typing.Any]) -> None:
    """Check the settings of a group, or the prefix of an inclusion."""
    prefix = settings.get("prefix", "")
    if prefix:
        _segments(prefix)
        if prefix.endswith("/"):
            raise ValueError("Omit the trailing slash from a prefix.")
    if settings.get("validation_status", 400) not in (400, 422):
        raise ValueError("Use validation_status=400 or 422.")
    if type(settings.get("title", "")) is not str:
        raise TypeError("Use text for title.")
    _size(settings.get("max_body_size", SIZE))


def _size(value):
    if type(value) is not int or value < 1:
        raise ValueError("Use a positive number of bytes for max_body_size.")


def _segments(path):
    """The parts of a path. A parameter is a whole part, such as {book_id}."""
    if type(path) is not str or not path.startswith("/"):
        raise ValueError("A route path must start with '/'.")
    parts, names = path[1:].split("/"), []
    for index, part in enumerate(parts):
        if part[:1] == "{" and part[-1:] == "}" and part[1:-1].isidentifier():
            names.append(part[1:-1])
        elif not (part or index == len(parts) - 1) or not re.fullmatch(
            r"[A-Za-z0-9._~!$&'()*+,;=:@%-]*", part
        ):
            raise ValueError(
                "Use a local path such as /books/{book_id}. Each parameter needs a "
                "whole segment."
            )
    if len(set(names)) != len(names):
        raise ValueError("Use each path parameter once.")
    return parts


def _checked(options):
    for name in options:
        if name not in Options.__annotations__:
            _more(name)
    status = options.get("status", 200)
    if type(status) is not int or not 200 <= status <= 599:
        raise ValueError("Use a status from 200 to 599.")
    for name in ("summary", "description", "operation_id"):
        if type(options.get(name, "")) is not str:
            raise TypeError(f"Use text for {name}.")
    if type(options.get("deprecated", False)) is not bool:
        raise TypeError("Use deprecated=True or False.")
    _size(options.get("max_body_size", SIZE))


def _more(name):
    """Nothing is left out in silence. Most other options are those of hug-dev."""
    raise ImportError(
        f"{name}= on a route needs hug-dev. Install it with: "
        'pip install "hug[dev]", or check the spelling.',
        name="_hug_dev",
    )


def group_route(
    group: hug.Group,
    method: str,
    path: str | None = None,
    include: None = None,
    **options: typing.Unpack[Options],
) -> Callable[[F], F]:
    """Offer a function at a path. It stays an ordinary function."""
    method = method.lower()
    if method not in METHODS:
        raise ValueError("Choose GET, POST, PUT, PATCH, DELETE, HEAD or OPTIONS.")
    if include is not None:
        _more("include")
    if path is not None:
        _segments(path)
    _checked(options)
    settings = dict(options)
    requires = _checks(settings.pop("requires", None))
    tags = settings.pop("tags", ())

    def attach(function):
        where = path if path is not None else f"/{function.__name__}"
        group.add(
            "http",
            f"{method} {where}",
            function,
            settings,
            requires=requires,
            tags=tags,
        )
        return function

    return attach


def _method(method):
    def offer(
        group: hug.Group,
        path: str | None = None,
        include: None = None,
        **options: typing.Unpack[Options],
    ) -> Callable[[F], F]:
        return group_route(group, method, path, include, **options)

    offer.__name__ = offer.__qualname__ = f"group_{method}"
    offer.__doc__ = f"Offer a function for {method.upper()} requests."
    return offer


group_get = _method("get")
group_post = _method("post")
group_put = _method("put")
group_patch = _method("patch")
group_delete = _method("delete")
group_head = _method("head")
group_options = _method("options")


@planning()
def group_openapi(group: hug.Group) -> dict[str, typing.Any]:
    """The description of every route, for programs that call this API."""
    from ._openapi import document

    return document(group, operations(group))


class Operation:
    """One route with everything that the groups around it add."""

    def __init__(self, group, entry):
        if entry.record is not None:
            # hug-dev recorded more than this package knows how to keep.
            raise TypeError("Serve this group with hug.asgi or hug serve of hug-dev.")
        self.method, path = entry.name.split(" ", 1)
        around = [(group, ""), *((item.group, item.prefix) for item in entry.within)]
        self.groups = tuple(owner for owner, _ in around)
        given = {}
        prefix = ""
        for owner, extra in around:  # The nearest group decides.
            given |= owner._settings
            prefix += extra + owner._settings.get("prefix", "")
        given |= entry.settings
        self.path = prefix + path
        self.parts = _segments(self.path)
        self.entry, self.function, self.settings = entry, entry.function, given
        self.status = given.get("status", 200)
        self.invalid = given.get("validation_status", 400)
        self.limit = given.get("max_body_size", SIZE)
        try:
            self._prepare()
        except (TypeError, ValueError) as error:
            name = getattr(self.function, "__name__", "function")
            raise type(error)(
                f"{self.method.upper()} {self.path}, {name}: {error}"
            ) from None

    def _prepare(self):
        self.prepared = hug.prepare(self.function)
        unknown = [
            name
            for name, marks in self.prepared.markers.items()
            # How a command spells an input says nothing about a request.
            if any(
                type(mark).__module__.partition(".")[0] != "_hug_cli" for mark in marks
            )
        ]
        if unknown:
            raise TypeError(f"{unknown[0]}: HTTP cannot keep what this type says.")
        self.inputs = {
            item["name"]: _own(item) for item in self.prepared.description["inputs"]
        }
        self.action = self.prepared.description.get("action", {})
        self.confirm = self.action.get("confirm", "")
        if self.action.get("kind") in ("change", "delete") and self.method in SAFE:
            raise ValueError(
                f"{self.method.upper()} may be repeated or sent ahead by a browser. "
                f"Use POST, PUT, PATCH or DELETE for a function that says it "
                f"{self.action['kind']}s something."
            )
        for name in self.inputs:
            if _sensitive(name):  # A URL or a log would keep it.
                raise ValueError(f"{name}: secret values require a custom interface")
        for name in self.names:
            item = self.inputs.get(name)
            if not item or not item["required"] or item.get("many"):
                raise ValueError(
                    "Each path name needs a required public scalar parameter."
                )
        # One record alone is the body itself. Otherwise each has its name there.
        names = {name.partition(".")[0] for name in self.inputs} - set(self.names)
        alone = self.method in BODY and len(names) == 1 and not names & {*self.inputs}
        self.whole = names.pop() if alone else ""
        hints = typing.get_type_hints(self.prepared.function, include_extras=True)
        self.hint = hints.get("return", typing.Any)
        self.output = self.settings.get("output")
        if self.output is not None:
            if self.status in EMPTY:
                raise ValueError("A bodyless response cannot have a formatter.")
            inspect.signature(self.output).bind(object())
        self.converters = (
            {}
            if self.status in EMPTY
            else formats(self.function, "json", "http", self.groups)
        )
        self.publish = projection(self.hint, self.converters, semantic=False)
        human = formats(self.function, "text", "http", self.groups)
        base = formats(self.function, "structured", "http", self.groups)
        self.dynamic = dynamic_result(self.hint)
        self.runtime_text = lambda value: runtime_text(value, human, base)
        self.human = (
            projection(self.hint, human)
            if self.status not in EMPTY
            and (self.dynamic or declared_text(self.hint, human, base))
            else None
        )
        self.checks = [(check, _wanted(check)) for check in self.entry.requires]

    @property
    def names(self):
        """The inputs that stand in the path."""
        return [part[1:-1] for part in self.parts if part[:1] == "{"]

    @property
    def shape(self):
        """Two paths with one shape match the same requests."""
        return tuple("{}" if part[:1] == "{" else part for part in self.parts)


def _wanted(check):
    """What a check asks for by name. Anything else cannot be given here."""
    try:
        parameters = inspect.signature(check).parameters.values()
    except ValueError:  # A built-in may not say what it takes.
        return ()
    known = ("request", "context")
    for item in parameters:
        if item.kind in (item.VAR_KEYWORD, item.VAR_POSITIONAL):
            continue
        if item.name not in known and item.default is item.empty:
            raise TypeError(f"A check cannot ask for {item.name} here. Use request.")
    return tuple(
        item.name
        for item in parameters
        if item.name in known and item.kind is not item.POSITIONAL_ONLY
    )


def operations(group):
    """Every route, or a mistake that names it."""
    found, shapes, taken = [], {}, set()
    for entry in group.entries("http"):
        operation = Operation(group, entry)
        known = shapes.setdefault(operation.shape, operation)
        if (operation.method, operation.shape) in taken:
            raise ValueError(
                f"Duplicate {operation.method.upper()} {operation.path}. Give each "
                "route a path of its own."
            )
        if known.names != operation.names:
            raise ValueError(
                f"{known.path} and {operation.path} overlap. Use one name for the "
                "parameter."
            )
        taken.add((operation.method, operation.shape))
        found.append(operation)
    return found
