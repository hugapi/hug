"""Trusted page sessions shared by the Flutter and transitional native hosts."""

from contextlib import contextmanager
from inspect import isawaitable
from threading import Lock

from ._components import flatten_with_events
from ._providers import identify


def _bindings(node, events):
    """Ignore changing display text. Keep callable identity and placement policy."""
    kind = node[0]
    if kind in ("column", "row"):
        return kind, tuple(_bindings(child, events) for child in node[1])
    if kind == "form":
        _, key, form = node
        return (
            kind,
            key,
            id(form.function),
            form.button,
            form.destructive,
            form.clear_on_success,
            form.focus_on_success,
            form._bound,
        )
    if kind == "table":
        _, key, table = node
        return (
            kind,
            key,
            id(table.reader),
            events.get(table.refresh_on),
            events.get(table.invalidate_on),
            table.notify_peers,
            table.columns,
            table.filters,
            table.page_size,
            table.refresh_every,
            table._bound,
            (
                events[table.edit.target],
                table.edit.identity,
                table.edit.revision,
                table.edit.fields,
            )
            if table.edit
            else None,
        )
    if kind == "page_link":
        # Python treats 1, 1.0 and True as equal. A path must retain its type.
        return (*node[:3], tuple((k, type(v), v) for k, v in node[3]))
    if kind in ("link", "image"):
        return node
    if kind == "heading":
        return kind, node[2]
    return kind


class PageAccount:
    """A single explicit credential, checked again at every operation."""

    @property
    def session_type(self):
        return PageSession

    def __init__(self, provider, value, await_result):
        self._lock = Lock()
        self._value = value
        self._provider = provider
        self.await_result = await_result
        self.actor = None

    def accepts(self, item):
        return (
            set(item.provide) == {"_actor"} and item.provide["_actor"] is self._provider
        )

    @contextmanager
    def authorized(self):
        with self._lock:
            if self._value is None:
                raise PermissionError
            try:
                current = identify(self._provider, self._value)
                if self.actor is None:
                    self.actor = current
                elif self.actor != current:
                    raise PermissionError
                yield
            except Exception:  # noqa: BLE001 - hide provider errors and revoke every page
                self._value = None
                self.revoked()
                raise PermissionError from None

    def revoked(self):
        """Notify a host that the protected view must be retired."""

    def open(self, factory, arguments):
        with self.authorized():
            return self.session_type(self, factory, arguments)

    @property
    def expired_or_closed(self):
        return self._value is None

    def close(self):
        with self._lock:
            self._value = None


class PageSession:
    """A page's exact arguments and the bindings the user reviewed."""

    def __init__(self, account, factory, arguments):
        self.account = account
        self.actor = account.actor
        self._factory = factory
        self._arguments = dict(arguments)
        self.layout = self._render()
        self._original = _bindings(*self.layout)

    def peer_channels(self):
        """Private match keys for this page's explicitly shared success edges."""
        root, events = self.layout
        forms, tables = {}, {}

        def collect(node):
            if node[0] in ("row", "column"):
                for child in node[1]:
                    collect(child)
            elif node[0] == "form":
                _, key, form = node
                forms[key] = (id(form.function), form._bound)
            elif node[0] == "table" and node[2].notify_peers is not None:
                tables[node[1]] = node[2]

        collect(root)
        channels = {}
        for key, table in tables.items():
            links = events[table.refresh_on or table.invalidate_on]
            scope = (table.notify_peers, id(table.reader), table._bound)
            channels[key] = {writer: (scope, forms[writer]) for writer in links.split()}
        return channels

    def _render(self):
        page = self._factory(_actor=self.actor, **self._arguments)
        if isawaitable(page):
            page = self.account.await_result(page)
        return flatten_with_events(page)

    def _checked_layout(self):
        current = self._render()
        if _bindings(*current) != self._original:
            raise PermissionError
        return current[0]

    def check(self, *, layout=True):
        with self.account.authorized():
            if layout:
                self._checked_layout()
            return self.actor

    def read(self, reader, *args):
        self.check()
        try:
            return reader(*args)
        finally:
            self.check(layout=False)
