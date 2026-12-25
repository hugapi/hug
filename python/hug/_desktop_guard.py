"""Keep an explicitly authorized desktop page bound to its original account."""

from contextlib import contextmanager
from inspect import isawaitable
from threading import Event, Lock

from PySide6.QtCore import QEventLoop, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QDialog, QPushButton, QVBoxLayout, QWidget

from ._components import flatten_with_events
from ._desktop import label, run_task
from ._desktop_login import authorization
from ._desktop_navigation import build_site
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
            table.columns,
            table.filters,
            table.page_size,
            table.refresh_every,
            table._bound,
        )
    if kind == "page_link":
        # Python treats 1, 1.0 and True as equal. A path must retain its type.
        return (*node[:3], tuple((k, type(v), v) for k, v in node[3]))
    if kind in ("link", "image"):
        return node
    if kind == "heading":
        return kind, node[2]
    return kind


def _captions(node):
    if node[0] in ("column", "row"):
        for child in node[1]:
            yield from _captions(child)
    elif node[0] in ("text", "heading"):
        yield node[1]


class _Opening(QDialog):
    """Drain an in-flight Python call on cancel before releasing app resources."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Opening protected page")
        self.setModal(True)
        self.cancelled = Event()
        layout = QVBoxLayout(self)
        self.status = label("Checking access and opening the page…")
        layout.addWidget(self.status)
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(self.reject)
        layout.addWidget(self.cancel)

    def reject(self):
        self.cancelled.set()
        self.cancel.setEnabled(False)
        self.status.setText("Cancelling… Waiting for the application to finish.")


class Account(QObject):
    """One identity and one revocation boundary for every window destination."""

    expired = Signal()

    def __init__(self, provider, value, await_result):
        super().__init__()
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
                self.expired.emit()
                raise PermissionError from None

    def open_root(self, factory):
        # The prompt has closed and the main window loop has not started.
        # Service Qt immediately but avoid flashing a dialog for fast pages.
        dialog = _Opening()
        cancelled = dialog.cancelled
        loop = QEventLoop()
        delay = QTimer(dialog)
        delay.setSingleShot(True)
        delay.timeout.connect(dialog.show)
        result = None

        def prepare():
            with self.authorized():
                if not cancelled.is_set():
                    return Session(self, factory, {})
            return None

        def finish(session):
            nonlocal result
            result = session
            loop.quit()

        delay.start(120)
        run_task(dialog, prepare, finish)
        try:
            loop.exec()
        finally:
            delay.stop()
            dialog.hide()
        if cancelled.is_set():
            return None
        if result is None:
            raise PermissionError
        return result

    def open(self, factory, arguments):
        with self.authorized():
            return Session(self, factory, arguments)

    @property
    def expired_or_closed(self):
        # Never wait for a potentially slow provider from a Qt completion.
        return self._value is None

    def close(self):
        with self._lock:
            self._value = None


class Session:
    """A page's exact arguments and the bindings the user reviewed."""

    def __init__(self, account, factory, arguments):
        self.account = account
        self.actor = account.actor
        self._factory = factory
        self._arguments = dict(arguments)
        self.layout = self._render()
        self._original = _bindings(*self.layout)
        self.captions = []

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

    def revisit(self):
        # No Qt objects are touched while the provider and factory run.
        with self.account.authorized():
            return tuple(_captions(self._checked_layout()))

    def update_captions(self, values):
        for widget, value in zip(self.captions, values, strict=True):
            widget.setText(value)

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


def protected_page(bindings, site, await_result, provider, *, images=None, start="/"):
    value = authorization(start)
    if value is None:
        return None
    account = Account(provider, value, await_result)
    try:
        body = build_site(
            bindings, site, await_result, images=images, account=account, start=start
        )
        if body is None:
            account.close()
            return None
    except Exception:  # noqa: BLE001 - hide exception text from the protected factory
        account.close()
        raise PermissionError from None
    panel = QWidget()
    panel.setWindowTitle("Protected page")
    panel.end_session = account.close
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

    account.setParent(panel)
    account.expired.connect(expire, Qt.ConnectionType.QueuedConnection)
    return panel
