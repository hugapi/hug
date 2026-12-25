"""Local navigation for an explicit, trusted application's component pages."""

from collections import deque

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from . import _native
from ._desktop import label, run_task
from ._desktop_page import build_page
from ._desktop_theme import apply_theme

_MAX_DYNAMIC_PAGES = 100


def build_site(bindings, site, await_result, *, images=None, account=None):
    """Use only declared destinations. Construct each visited page once per window."""
    routes = {
        item.name: item
        for item in bindings
        if item.kind == "page"
        and not item.template
        and (account.accepts(item) if account is not None else not item.provide)
    }
    if "/" not in routes:
        raise ValueError("Use a public page without parameters at '/'.")

    panel = QWidget()
    apply_theme(panel, site)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(0, 0, 0, 0)
    menu = QGridLayout()
    layout.addLayout(menu)
    back = QPushButton("Back")
    back.setObjectName("back")
    back.hide()
    layout.addWidget(back)
    status = label("")
    status.setObjectName("navigationStatus")
    status.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
    status.hide()
    layout.addWidget(status)
    stack = QStackedWidget()
    layout.addWidget(stack)
    pages = {}
    sessions = {}
    menu_links = []
    history = deque(maxlen=100)

    def link(text, path, binding=None, kwargs=None):
        if binding is None:
            try:
                _native.check_route(path, "page", None)
            except _native.PlanError:
                supported = False
            else:
                supported = path in routes and "{" not in path
            binding = routes.get(path)
        else:
            # Use the validated registration and its typed arguments. Never
            # reinterpret the web href or put resource values in widget names.
            supported = routes.get(binding.name) is binding
            kwargs = dict(kwargs)
        if not supported:
            text += " (unavailable on desktop)"
        button = QPushButton(text.replace("&", "&&"))
        button.setAccessibleName(text)
        button.setEnabled(supported)
        if supported:
            button.setObjectName("link.page" if kwargs else "link." + path)
            button.clicked.connect(lambda: visit(path, binding, kwargs))
        else:
            button.setObjectName("link.unavailable")
        return button

    def page(path, item, arguments=None, session=None):
        # The validated, canonical href distinguishes concrete resources.
        # Keep the widget and its draft even when its history entry expires.
        if path not in pages:
            body = build_page(
                item.function,
                await_result,
                session=session,
                navigate=link,
                images=images,
                destinations=bindings,
                arguments=arguments,
            )
            apply_theme(body, site)
            if body.layout() and not body.findChild(QTableWidget):
                body.layout().setAlignment(Qt.AlignmentFlag.AlignTop)
            if item.title:
                body.setWindowTitle(item.title)
            stack.addWidget(body)
            pages[path] = body
            if session is not None:
                sessions[body] = session
        return pages[path]

    def display(body):
        stack.setCurrentWidget(body)
        panel.setWindowTitle(body.windowTitle())
        for path, button in menu_links:
            active = pages.get(path) is body
            button.setFlat(active)
            button.setAccessibleDescription("Current page" if active else "")

    def explain(message):
        status.setText(message)
        status.show()
        status.setFocus()

    def visit(path=None, item=None, arguments=None):
        if not panel.isEnabled() or (path is None and not history):
            return
        current = stack.currentWidget()
        # The submit control stays disabled from validation through any
        # confirmation and the completion of the write on the UI thread.
        if any(
            not button.isEnabled()
            for button in current.findChildren(QPushButton, "submit")
        ):
            explain("Wait for the result before changing pages.")
            return
        if (
            arguments
            and path not in pages
            and sum(p not in routes for p in pages) >= _MAX_DYNAMIC_PAGES
        ):
            explain(
                "Page limit reached. Save your drafts before closing and reopening this window."
            )
            return
        cached = history[-1] if path is None else pages.get(path)

        def finish(result):
            if account is not None:
                if account.expired_or_closed or not panel.isVisible():
                    return
                panel.setEnabled(True)
            try:
                session, captions = result
                if cached is None:
                    destination = page(path, item, arguments, session)
                else:
                    destination = cached
                    if captions is not None:
                        session.update_captions(captions)
            except Exception:  # noqa: BLE001 - keep private application failures out of Qt
                explain(
                    "Could not open this page. Check the application or use the web interface."
                )
                return
            status.hide()
            if destination is current:
                current.setFocus()
                return
            if path is None:
                history.pop()
            else:
                history.append(current)
            back.setVisible(bool(history))
            display(destination)
            destination.setFocus()

        if account is None:
            finish((None, None))
            return

        source = sessions[current]
        target = sessions.get(cached)

        def prepare():
            source.check()
            if target is not None:
                return target, target.revisit()
            return account.open(item.function, arguments or {}), None

        # Serialize transitions with writes without blocking the event loop
        # on a provider or a background reader's account check.
        explain("Opening page…")
        panel.setEnabled(False)
        run_task(panel, prepare, finish)

    for i, (text, path) in enumerate(site[0] if site else ()):
        button = link(text, path)
        menu_links.append((path, button))
        menu.addWidget(button, i // 2, i % 2)
    back.clicked.connect(lambda: visit())
    root = routes["/"]
    session = None
    if account is not None:
        session = account.open_root(root.function)
        if session is None:
            return None
    display(page("/", root, session=session))
    return panel
