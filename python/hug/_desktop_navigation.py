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
from ._desktop_open import open_page
from ._desktop_page import prepare_page, render_page
from ._desktop_theme import apply_theme

_MAX_DYNAMIC_PAGES = 100


def build_site(bindings, site, await_result, *, images=None, account=None, start="/"):
    """Use only declared destinations. Construct each visited page once per window."""
    routes = {
        item.name: item
        for item in bindings
        if item.kind == "page"
        and not item.template
        and (account.accepts(item) if account is not None else not item.provide)
    }
    if start not in routes:
        raise ValueError("Select an available component page for this session.")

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

    def prepare_layout(item, session, arguments=None):
        return prepare_page(
            item.function,
            await_result,
            session=session,
            destinations=bindings,
            arguments=arguments,
        )

    def page(path, item, session, root):
        # The validated, canonical href distinguishes concrete resources.
        # Keep the widget and its draft even when its history entry expires.
        body = render_page(root, session=session, navigate=link, images=images)
        apply_theme(body, site)
        if body.layout() and not body.findChild(QTableWidget):
            body.layout().setAlignment(Qt.AlignmentFlag.AlignTop)
        if item.title:
            body.setWindowTitle(item.title)
        stack.addWidget(body)
        pages[path] = body
        if session is not None:
            sessions[body] = session
        return body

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

        def arrive(destination):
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

        if account is None and cached is not None:
            arrive(cached)
            return

        def finish(result):
            if not panel.isVisible() or (
                account is not None and account.expired_or_closed
            ):
                return
            panel.setEnabled(True)
            try:
                session, content = result
                if cached is None:
                    destination = page(path, item, session, content)
                else:
                    destination = cached
                    session.update_captions(content)
            except Exception:  # noqa: BLE001 - keep private application failures out of Qt
                explain(
                    "Could not open this page. Check the application or use the web interface."
                )
                return
            arrive(destination)

        source = sessions.get(current)
        target = sessions.get(cached)

        def prepare():
            session = None
            if account is not None:
                source.check()
                if target is not None:
                    return target, target.revisit()
                session = account.open(item.function, arguments or {})
            return session, prepare_layout(item, session, arguments)

        # Serialize transitions with writes while application code runs off
        # the Qt thread. A cached public visit runs no application code.
        explain("Opening page…")
        panel.setEnabled(False)
        run_task(panel, prepare, finish)

    for i, (text, path) in enumerate(site[0] if site else ()):
        button = link(text, path)
        menu_links.append((path, button))
        menu.addWidget(button, i // 2, i % 2)
    back.clicked.connect(lambda: visit())
    root = routes[start]
    session = None
    if account is None:
        content = open_page(lambda _: prepare_layout(root, None))
        if content is None:
            return None
    else:
        session = account.open_root(root.function)
        if session is None:
            return None
        content = prepare_layout(root, session)
    display(page(start, root, session, content))
    return panel
