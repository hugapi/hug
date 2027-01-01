"""Immutable page descriptions. Describing a component never executes its action."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache, partial
from types import FunctionType
from typing import Generic, TypeVar

from ._signatures import shape

T = TypeVar("T")
U = TypeVar("U")


@dataclass(frozen=True, slots=True)
class Page(Generic[T]):
    """One bounded read and an opaque continuation for the next read."""

    items: Sequence[T]
    next_cursor: str | None = None

    def map(self, project: Callable[[T], U]) -> "Page[U]":
        """Transform this page in order and keep its continuation. No further reads."""
        return Page(tuple(map(project, self.items)), self.next_cursor)

    def __post_init__(self) -> None:
        if not isinstance(self.items, Sequence) or isinstance(self.items, (str, bytes)):
            raise TypeError("Page items must be a bounded sequence")
        object.__setattr__(self, "items", tuple(self.items))
        if self.next_cursor is not None and (
            not isinstance(self.next_cursor, str) or not self.next_cursor
        ):
            raise ValueError("next_cursor must be nonempty text or None")


@dataclass(frozen=True, slots=True)
class Email:
    """Check email syntax when binding external inputs."""


@dataclass(frozen=True, slots=True)
class NonEmpty:
    """Reject blank text without trimming valid input."""


@dataclass(frozen=True, slots=True)
class TextArea:
    """Present a str parameter as a multiline field in a browser."""

    rows: int = 4

    def __post_init__(self) -> None:
        if type(self.rows) is not int or self.rows < 1:
            raise ValueError("TextArea rows must be a positive integer")


@dataclass(frozen=True, slots=True, kw_only=True)
class File:
    """Receive one file as bytes in a standalone hug ui or hug web form.

    Set max_bytes explicitly. The optional accept hint guides the browser's
    picker. Validate the contents in Python before using them.
    """

    max_bytes: int
    accept: str | None = None

    def __post_init__(self) -> None:
        if type(self.max_bytes) is not int or not 1 <= self.max_bytes <= 49_152:
            raise ValueError("Set max_bytes to an integer from 1 to 49_152.")
        if self.accept is not None:
            import re

            if (
                type(self.accept) is not str
                or len(self.accept) > 127
                or not re.fullmatch("[a-z0-9]+/[a-z0-9]+", self.accept)
            ):
                raise ValueError(
                    "Use one lowercase MIME type such as image/png for accept."
                )


class _Success:
    """Identity belongs to one form instance, even for a shared action."""

    __slots__ = ()


_Bound = tuple[tuple[str, int | str], ...]


@dataclass(frozen=True, slots=True)
class _RowEdit:
    target: _Success
    identity: str
    revision: str
    fields: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class Form:
    function: Callable[..., object]
    key: str | None
    button: str | None
    clear_on_success: tuple[str, ...]
    focus_on_success: str | None
    destructive: bool = False
    _bound: _Bound = field(default=(), repr=False)
    navigate_on_success: str | None = None
    success: _Success = field(default_factory=_Success, init=False, repr=False)

    def from_row(
        self, *, identity: str, revision: str, fields: dict[str, str]
    ) -> _RowEdit:
        """Prefill a correction from displayed columns. Map input names to columns.

        Identity and revision use the same names on the row and form. Their
        values are public input. Recheck permission and revision in the writer.
        """
        if not isinstance(fields, dict) or not fields:
            raise ValueError("Map at least one editable form input to a column.")
        inputs = _names((identity, revision, *fields), "from_row")
        _names(tuple(fields.values()), "from_row columns")
        if self.destructive or set(inputs) != set(_names_for_form(self.function)):
            raise ValueError(
                "Map each public input of a non-destructive form exactly once."
            )
        if identity in fields.values() or revision in fields.values():
            raise ValueError("Keep identity and revision out of editable fields.")
        return _RowEdit(self.success, identity, revision, tuple(fields.items()))


@dataclass(frozen=True, slots=True)
class Table:
    reader: Callable[..., object]
    key: str | None
    columns: tuple[str, ...] | None
    page_size: int
    refresh_on: _Success | tuple[_Success, ...] | None
    invalidate_on: _Success | None
    refresh_every: int | None
    filters: tuple[str, ...] = ()
    _bound: _Bound = field(default=(), repr=False)
    edit: _RowEdit | None = None
    notify_peers: str | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class _Layout:
    kind: str
    children: tuple
    key: str | None


@dataclass(frozen=True, slots=True)
class _Text:
    kind: str
    value: str
    level: int | None = None


def column(*children, key: str | None = None) -> _Layout:
    """Stack children in reading order."""
    return _Layout("column", children, key)


def row(*children, key: str | None = None) -> _Layout:
    """Place related children side by side when space permits."""
    return _Layout("row", children, key)


@dataclass(frozen=True, slots=True)
class _Image:
    path: str
    alt: str


def image(path: str, *, alt: str) -> _Image:
    """Show a mounted image. Use alt="" only for a decorative image."""
    if type(path) is not str:
        raise TypeError("Use a local URL under a hug.assets mount.")
    if type(alt) is not str or (alt and (not alt.strip() or not alt.isprintable())):
        raise ValueError('Describe the image on one line or use alt="" for decoration.')
    return _Image(path, alt)


@dataclass(frozen=True, slots=True)
class _Link:
    label: str
    path: str | Callable
    arguments: tuple[tuple[str, object], ...] = ()


def link(label: str, path: str | Callable, /, **arguments: object) -> _Link:
    """Link to a fixed path or a registered page function with named path values."""
    if type(label) is not str or not label.strip() or not label.isprintable():
        raise ValueError("Give the link a visible, single-line label.")
    if type(path) is FunctionType:
        if any(
            type(value) not in (str, int, bool, float) for value in arguments.values()
        ):
            raise TypeError("Use plain scalar path values in a page link.")
        return _Link(label, path, tuple(arguments.items()))
    if type(path) is not str or arguments:
        raise TypeError(
            "Use a fixed path or a registered page function with path values."
        )
    return _Link(label, path)


def heading(text: str, *, level: int = 1) -> _Text:
    """Name the page or a nested section using its document heading level."""
    if type(level) is not int or not 1 <= level <= 6:
        raise ValueError("Use an integer heading level from 1 to 6")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Use a nonempty heading")
    return _Text("heading", text, level)


def text(value: str) -> _Text:
    """Describe literal text to be escaped by the renderer."""
    if not isinstance(value, str):
        raise TypeError("Expected a string for text")
    return _Text("text", value)


def _names(values: list[str] | tuple[str, ...], option: str) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple)):
        raise TypeError(f"Use a list or tuple of public field names for {option}")
    if any(type(v) is not str or not v.strip() or v.startswith("_") for v in values):
        raise ValueError(f"Only public field names are allowed in {option}")
    if len(set(values)) != len(values):
        raise ValueError(f"Remove duplicate fields from {option}")
    return tuple(values)


def stable_function(function):
    return (
        type(function) is FunctionType
        and function.__globals__.get(function.__name__) is function
        and "<locals>" not in function.__qualname__
    )


def _resource(function):
    """Copy server-supplied identifiers before inspecting the original callable."""
    if not isinstance(function, partial):
        return function, ()
    if (
        type(function) is not partial
        or function.args
        or not stable_function(function.func)
    ):
        raise ValueError(
            "Use a module-level function and private keywords in partial()."
        )
    supplied = tuple(function.keywords.items())
    if not supplied or len(supplied) > 16:
        raise ValueError("Bind one to sixteen private identifiers in partial().")
    for name, value in supplied:
        if (
            type(name) is not str
            or not name.isidentifier()
            or not name.startswith("_")
            or name.startswith(("__", "_hug"))
            or name == "_actor"
        ):
            raise ValueError("Bind only private identifiers. The page supplies _actor.")
        if not (
            (type(value) is int and -(2**63) <= value < 2**63)
            or (
                type(value) is str
                and value
                and len(value.encode()) <= 1024
                and value.isprintable()
            )
        ):
            raise ValueError(
                "Use a signed 64-bit integer or a short printable string as an identifier."
            )
    return function.func, tuple(sorted(supplied))


def _names_for_form(function):
    return tuple(
        name for name in shape(function).parameters if not name.startswith("_")
    )


_cached_names = lru_cache(maxsize=256)(_names_for_form)


def form(
    function: Callable[..., object],
    *,
    key: str | None = None,
    button: str | None = None,
    destructive: bool = False,
    clear_on_success: list[str] | tuple[str, ...] = (),
    focus_on_success: str | None = None,
    navigate_on_success: str | None = None,
) -> Form:
    """Build a form from a function's parameters and display its result.

        hug.form(calculate_shipping, button="Get quote")

    Pass the function itself. Hug calls it on submission. For a form on
    its own, run hug ui calculate_shipping without writing a page.

    In a hug.page, give repeated forms distinct keys. After success,
    clear_on_success=["text"] resets just that input and
    focus_on_success="text" returns focus to it. Use the parameter names.
    For a public Flutter page, navigate_on_success="/history" opens that
    fixed page only after a successful submission. A failed visit never
    repeats the write. Semantic websites keep the result on the same page.
    Clearing a numeric input restores its numeric default when declared.
    For a destructive action, supply a clear button label. Flutter and HTML
    show a warning. Flutter asks for confirmation before submission.

    For a server-selected record use a module-level function with a
    required private keyword-only parameter, for example
    hug.form(partial(rename, _book_id=book_id)). Authorize in the writer.

    """
    function, bound = _resource(function)
    if not callable(function):
        raise TypeError("Pass a callable to form")
    if button is not None and (not isinstance(button, str) or not button.strip()):
        raise ValueError("Use a nonempty button label")
    if type(destructive) is not bool:
        raise TypeError("Use True or False for destructive")
    if destructive and button is None:
        raise ValueError(
            "Name the destructive action explicitly, for example button='Remove draft'"
        )
    if navigate_on_success is not None:
        from . import _native

        if type(navigate_on_success) is not str or "{" in navigate_on_success:
            raise ValueError("Choose a fixed page path for navigate_on_success.")
        _native.check_route(navigate_on_success, "page", None)
        if focus_on_success is not None or destructive:
            raise ValueError(
                "Choose navigation on a non-destructive form without focus_on_success."
            )
    clear = _names(clear_on_success, "clear_on_success")
    focus = (
        ()
        if focus_on_success is None
        else _names((focus_on_success,), "focus_on_success")
    )
    if clear or focus:
        names = _cached_names if stable_function(function) else _names_for_form
        parameters = names(function)
        for option, fields in (
            ("clear_on_success", clear),
            ("focus_on_success", focus),
        ):
            for name in fields:
                # Page planning resolves annotation types and checks the exact
                # leaf. Do not evaluate annotations again to construct a form.
                root, *members = name.split(".")
                if root not in parameters or any(
                    not part.isidentifier() or part.startswith("_") for part in members
                ):
                    public = ", ".join(parameters)
                    raise ValueError(
                        f"Unknown {option} field {name!r}. Public parameters: {public or 'none'}"
                    )
    return Form(
        function,
        key,
        button,
        clear,
        focus_on_success,
        destructive,
        bound,
        navigate_on_success,
    )


def table(
    reader: Callable[..., object],
    *,
    key: str | None = None,
    columns: list[str] | tuple[str, ...] | None = None,
    filters: list[str] | tuple[str, ...] = (),
    page_size: int = 20,
    refresh_on: _Success | tuple[_Success, ...] | None = None,
    invalidate_on: _Success | None = None,
    refresh_every: int | None = None,
    edit: _RowEdit | None = None,
    notify_peers: str | None = None,
) -> Table:
    """Describe a public projection and optional read-only updates.

    Connect a saved form to a reader without calling either function.

        composer = hug.form(create_post)
        messages = hug.table(recent_posts, columns=["text", "created"],
                             refresh_on=composer.success)
        return hug.column(composer, messages)

    For paged data, accept cursor and limit as keyword arguments and
    return a hug.Page. The first read starts at cursor=None. The table
    supplies page_size as limit, independently of the reader's default.

        def recent_posts(cursor: str | None = None, limit: int = 20):
            return posts.recent(cursor=cursor, limit=limit)

    To refresh after either of two actions, set
    refresh_on=(composer.success, editor.success).

    Choose 1 to 100 rows per page. For periodic reads, set refresh_every
    to an integer from 1 to 4_294_967_295 seconds. None disables polling.

    For signed-in Flutter tabs on one local server, notify_peers="team"
    shares the fact of a linked save with that named audience. Each tab
    checks on return or by request. Only Refresh reads the latest rows.
    Choose an audience allowed to know about every linked save, even if
    individual tabs use different filters.

    Use filters=["category"] to offer a public reader argument such as
    def books(*, category: Literal["all", "fiction"] = "all"). Filter
    choices and defaults are visible. Keep permissions in the reader.
    Bind a record with partial(history, _book_id=book_id) as for a form.

    To populate an existing form from a selected Flutter row, add
    edit=editor.from_row(identity="entry", revision="revision",
                         fields={"new_quantity": "quantity"}).
    Only displayed columns can supply values. Selection never submits.
    """
    reader, bound = _resource(reader)
    _check_reader(reader)
    if not callable(reader):
        raise TypeError("Pass a callable to table")
    selected = None if columns is None else _names(columns, "columns")
    if edit is not None:
        if not isinstance(edit, _RowEdit):
            raise TypeError("Use a form's .from_row(...) for edit.")
        required = {edit.identity, edit.revision, *dict(edit.fields).values()}
        if not selected or not required.issubset(selected):
            raise ValueError("Include all correction columns in the displayed columns.")
    names = _names(filters, "filters")
    if any(not name.isidentifier() or name in ("cursor", "limit") for name in names):
        raise ValueError("Use simple filter names other than cursor and limit")
    if type(page_size) is not int or not 1 <= page_size <= 100:
        raise ValueError("page_size must be an integer from 1 to 100")
    if refresh_every is not None and (
        type(refresh_every) is not int or not 1 <= refresh_every <= 4_294_967_295
    ):
        raise ValueError(
            "Set refresh_every to an integer from 1 to 4_294_967_295 seconds or None."
        )
    if refresh_on is not None and invalidate_on is not None:
        raise ValueError("Choose either refresh_on or invalidate_on")
    if notify_peers is not None:
        if (
            type(notify_peers) is not str
            or not 1 <= len(notify_peers) <= 64
            or not notify_peers.isascii()
            or not all(c.isalnum() or c in "_-" for c in notify_peers)
        ):
            raise ValueError("Use a short audience name with letters, digits, _ or -.")
        if refresh_on is None and invalidate_on is None:
            raise ValueError("Link a form success event before using notify_peers.")
        if refresh_every is not None:
            raise ValueError("Choose either notify_peers or refresh_every.")
    triggers = refresh_on if isinstance(refresh_on, tuple) else (refresh_on,)
    if isinstance(refresh_on, tuple) and (not triggers or None in triggers):
        raise ValueError("Supply one or more form success events")
    for event in (*triggers, invalidate_on):
        if event is not None and not isinstance(event, _Success):
            raise TypeError("Use a form's .success to connect a table to a submission")
    if len(set(triggers)) != len(triggers):
        raise ValueError("List each form success event once")
    return Table(
        reader,
        key,
        selected,
        page_size,
        refresh_on,
        invalidate_on,
        refresh_every,
        names,
        bound,
        edit,
        notify_peers,
    )


def flatten(tree) -> tuple:
    """Validate one page, returning nested tuples for the native renderer.

    Explicit layout keys create namespaces. Unkeyed layouts are transparent,
    so moving a heading or wrapping a form does not change the target path.
    """
    return flatten_with_events(tree)[0]


def flatten_with_events(tree) -> tuple:
    """Resolve success events to placement keys while validating the page."""
    from .extensions import Widget

    paths = set()
    handlers = {}
    events = {}
    links = []

    def claim(parent, key):
        if (
            type(key) is not str
            or not key
            or any(not c.isalnum() and c not in "_-" for c in key)
        ):
            raise ValueError(
                "Supply key= using letters, numbers, underscores or hyphens"
            )
        path = f"{parent}.{key}" if parent else key
        if path in paths:
            raise ValueError(
                f"Duplicate component key {path!r}. Give repeated components distinct key= values."
            )
        paths.add(path)
        return path

    def visit(node, parent):
        if type(node) is Widget:
            return ("widget", node)
        if isinstance(node, str):
            return ("text", node)
        if isinstance(node, _Image):
            return ("image", node.path, node.alt)
        if isinstance(node, _Link):
            if type(node.path) is FunctionType:
                return ("page_link", node.label, node.path, node.arguments)
            return ("link", node.label, node.path)
        if isinstance(node, _Text):
            if node.level is not None:
                return (node.kind, node.value, node.level)
            return (node.kind, node.value)
        if isinstance(node, _Layout):
            path = parent if node.key is None else claim(parent, node.key)
            return (node.kind, [visit(child, path) for child in node.children])
        if not isinstance(node, (Form, Table)):
            raise TypeError("Expected a component or plain text on this page")
        function = node.function if isinstance(node, Form) else node.reader
        identity = (parent, id(function))
        explicit = node.key is not None
        if identity in handlers and not (handlers[identity] and explicit):
            raise ValueError("Give every repeated component a distinct explicit key=")
        handlers[identity] = explicit
        path = claim(
            parent, node.key if explicit else getattr(function, "__name__", None)
        )
        if isinstance(node, Form):
            if node.success in events:
                raise ValueError("Create a separate form instance for each placement")
            events[node.success] = path
            return ("form", path, node)
        event = node.refresh_on or node.invalidate_on
        if event is not None:
            links.append((path, event))
        if node.edit:
            links.append((path, node.edit.target))
        return ("table", path, node)

    result = visit(tree, "")
    for path, event in links:
        sources = event if isinstance(event, tuple) else (event,)
        if any(source not in events for source in sources):
            raise ValueError(f"Table {path!r} refers to a form outside this page")
        # Placement keys cannot contain spaces. Keep the single-key wire shape
        # and resolve the same ordered group for guarded page comparisons.
        if isinstance(event, tuple):
            events[event] = " ".join(events[source] for source in sources)
    return result, events


def refresh(reader: Callable, *, after: Callable | tuple[Callable, ...]) -> None:
    """Opt a local record reader into automatic reads alongside selected writers.

    Call hug.refresh(recent, after=(create, correct)) once at module level.
    Choose list[Record] or a hug.Page[Record] reader taking cursor=None
    and limit=20 for older entries. Optional keyword-only
    string Literal parameters become filters. Defaults apply on the first read.
    Its result should be bounded, for example the latest 20 records. Flutter
    can call it on opening, after success and on explicit refresh. Nothing
    is called by this declaration. Direct calls to the writers are unchanged.
    """
    _check_reader(reader)
    writers = after if isinstance(after, tuple) else (after,)
    if not writers or any(
        not stable_function(fn)
        or fn.__name__.startswith("_")
        or fn.__globals__ is not reader.__globals__
        for fn in (reader, *writers)
    ):
        raise ValueError("Choose public functions defined together in this module.")
    if len({reader, *writers}) != len(writers) + 1:
        raise ValueError("Choose a reader and distinct writers.")
    params = shape(reader).parameters
    paging = {"cursor", "limit"} & params.keys()
    if paging and (
        len(paging) != 2
        or params["cursor"].default is not None
        or type(params["limit"].default) is not int
        or not 1 <= params["limit"].default <= 100
        or any(
            params[n].kind == params[n].POSITIONAL_ONLY
            or params[n].annotation is not params[n].empty
            for n in paging
        )
    ):
        raise ValueError("For paging use cursor=None and limit=20 (1 to 100).")
    if any(
        p.kind != p.KEYWORD_ONLY or p.default is p.empty or p.name.startswith("_")
        for p in params.values()
        if p.name not in paging
    ):
        raise ValueError(
            "Choose a reader with only optional public keyword-only Literal filters."
        )
    if hasattr(reader, "__hug_refresh__") or any(
        hasattr(fn, "__hug_refresh__") for fn in writers
    ):
        raise ValueError(
            "Declare each reader once and keep readers separate from writers."
        )
    reader.__hug_refresh__ = writers


def _check_reader(reader):
    if any(op.kind != "read" for op in getattr(reader, "__hug_effects__", ())):
        raise ValueError("A managed writer cannot be an automatic reader.")
