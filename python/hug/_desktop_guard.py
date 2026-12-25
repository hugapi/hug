"""Keep an explicitly authorized desktop page bound to its original account."""

from threading import Lock

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ._components import flatten
from ._desktop import label
from ._desktop_login import authorization
from ._desktop_page import build_page
from ._providers import identify


def _bindings(node, events=None):
    """Ignore changing display text. Keep callable identity and placement policy."""
    if events is None:
        events = {}

        def collect(item):
            if item[0] in ("row", "column"):
                for child in item[1]:
                    collect(child)
            elif item[0] == "form":
                events[item[2].success] = item[1]

        collect(node)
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
            table.columns,
            table.filters,
            table.page_size,
            table.refresh_every,
            table._bound,
        )
    return kind


class Session(QObject):
    expired = Signal()

    def __init__(self, provider, value, factory, await_result):
        super().__init__()
        from inspect import isawaitable

        self._lock = Lock()
        self._value = value
        self._provider = provider
        self.actor = identify(provider, value)

        def render():
            page = factory(_actor=self.actor)
            return await_result(page) if isawaitable(page) else page

        self._render = render
        self.tree = render()
        self._original = _bindings(flatten(self.tree))

    def check(self, *, layout=True):
        # A stale account must never acquire access again in the same window.
        with self._lock:
            if self._value is None:
                raise PermissionError
            try:
                if identify(self._provider, self._value) != self.actor:
                    raise PermissionError
                if layout and _bindings(flatten(self._render())) != self._original:
                    raise PermissionError
            except Exception:  # noqa: BLE001 - a provider failure must close the session
                self._value = None
                self.expired.emit()
                raise PermissionError from None
            return self.actor

    def close(self):
        with self._lock:
            self._value = None

    def read(self, reader, *args):
        self.check()
        try:
            return reader(*args)
        finally:
            self.check(layout=False)


def protected_page(factory, await_result, provider):
    value = authorization()
    if value is None:
        return None
    try:
        session = Session(provider, value, factory, await_result)
        body = build_page(factory, await_result, session=session)
    except Exception:  # noqa: BLE001 - hide exception text from the protected factory
        raise PermissionError from None
    panel = QWidget()
    panel.setWindowTitle("Protected page")
    panel.end_session = session.close
    layout = QVBoxLayout(panel)
    layout.addWidget(body)
    status = label(
        "Access required. Close this window and sign in again. Check pending writes before retrying."
    )
    status.setObjectName("accessStatus")
    status.hide()
    layout.addWidget(status)

    def expire():
        body.hide()
        body.setDisabled(True)
        panel.setWindowTitle("Access required")
        status.show()

    session.setParent(panel)
    session.expired.connect(expire, Qt.ConnectionType.QueuedConnection)
    return panel
