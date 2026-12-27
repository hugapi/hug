"""Attach the native window lifecycle to the shared page session."""

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ._desktop import label
from ._desktop_login import authorization
from ._desktop_navigation import build_site
from ._desktop_open import open_page
from ._page_guard import PageAccount, PageSession


def _captions(node):
    if node[0] in ("column", "row"):
        for child in node[1]:
            yield from _captions(child)
    elif node[0] in ("text", "heading"):
        yield node[1]


class Session(PageSession):
    def __init__(self, *args):
        super().__init__(*args)
        self.captions = []

    def revisit(self):
        # No Qt objects are touched while the provider and factory run.
        with self.account.authorized():
            return tuple(_captions(self._checked_layout()))

    def update_captions(self, values):
        for widget, value in zip(self.captions, values, strict=True):
            widget.setText(value)


class Account(PageAccount, QObject):
    expired = Signal()
    session_type = Session

    def __init__(self, provider, value, await_result):
        QObject.__init__(self)
        PageAccount.__init__(self, provider, value, await_result)

    def revoked(self):
        self.expired.emit()

    def open_root(self, factory):
        def prepare(cancelled):
            with self.authorized():
                if not cancelled.is_set():
                    return Session(self, factory, {})
            return None

        return open_page(prepare, protected=True)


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
