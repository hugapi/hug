"""Local navigation for an explicit, trusted application's fixed public pages."""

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
from ._desktop import label
from ._desktop_page import build_page
from ._desktop_theme import apply_theme


def build_site(bindings, site, await_result):
    """Use only declared destinations. Construct each visited page once per window."""
    routes = {
        item.name: item
        for item in bindings
        if item.kind == "page"
        and not item.template
        and not item.provide
        and "{" not in item.name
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
    menu_links = []
    history = deque(maxlen=100)

    def link(text, path):
        try:
            _native.check_route(path, "page", None)
        except _native.PlanError:
            supported = False
        else:
            supported = path in routes
        if not supported:
            text += " (unavailable on desktop)"
        button = QPushButton(text.replace("&", "&&"))
        button.setAccessibleName(text)
        button.setObjectName("link." + path if supported else "link.unavailable")
        button.setEnabled(supported)
        if supported:
            button.clicked.connect(lambda: visit(path))
        return button

    def page(path):
        if path not in pages:
            item = routes[path]
            body = build_page(item.function, await_result, navigate=link)
            apply_theme(body, site)
            if body.layout() and not body.findChild(QTableWidget):
                body.layout().setAlignment(Qt.AlignmentFlag.AlignTop)
            if item.title:
                body.setWindowTitle(item.title)
            stack.addWidget(body)
            pages[path] = body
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

    def visit(path=None):
        current = stack.currentWidget()
        # The submit control stays disabled from validation through any
        # confirmation and the completion of the write on the UI thread.
        if any(
            not button.isEnabled()
            for button in current.findChildren(QPushButton, "submit")
        ):
            explain("Wait for the result before changing pages.")
            return
        try:
            destination = history[-1] if path is None else page(path)
        except Exception:  # noqa: BLE001 - keep private application failures out of Qt
            explain(
                "Could not open this page. Check the application or use the web interface."
            )
            return
        status.hide()
        if destination is current:
            return
        if path is None:
            history.pop()
        else:
            history.append(current)
        back.setVisible(bool(history))
        display(destination)
        destination.setFocus()

    for i, (text, path) in enumerate(site[0] if site else ()):
        button = link(text, path)
        menu_links.append((path, button))
        menu.addWidget(button, i // 2, i % 2)
    back.clicked.connect(lambda: visit())
    display(page("/"))
    return panel
