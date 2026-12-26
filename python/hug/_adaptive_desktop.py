"""Present a reviewed selection of ordinary forms in one native window."""

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QBoxLayout,
    QGridLayout,
    QLineEdit,
    QListWidget,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import _desktop


class _Grid(QWidget):
    def __init__(self, forms, *, stack):
        super().__init__()
        self.forms = forms
        self.limit = 1 if stack else min(len(forms), 3)
        self.preferred_width = (0, 580, 940, 1200)[self.limit]
        self.grid = QGridLayout(self)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.columns = 0
        self.reflow(self.preferred_width)

    def resizeEvent(self, event):
        self.reflow(event.size().width())
        super().resizeEvent(event)

    def reflow(self, width):
        minimum = max(320, *(form.minimumSizeHint().width() for form in self.forms))
        columns = min(self.limit, max(1, (width - 24) // (minimum + 12)))
        if columns == self.columns:
            return
        # Move the existing widgets in place. Reparenting them would hide
        # controls and lose focus and keyboard traversal order.
        for form in self.forms:
            self.grid.removeWidget(form)
        for col in range(self.limit):
            self.grid.setColumnStretch(col, int(col < columns))
        for index, form in enumerate(self.forms):
            self.grid.addWidget(form, *divmod(index, columns))
        self.columns = columns
        # A focused result can move below the viewport without a focus event.
        current = self.focusWidget()
        if current is not None and current.hasFocus():
            _desktop._focus(current)


class _Sidebar(QWidget):
    preferred_width = 940

    def __init__(self, forms):
        super().__init__()
        self.box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        nav = QVBoxLayout()
        self.box.addLayout(nav, 1)
        search = QLineEdit()
        search.setPlaceholderText("Find a function")
        search.setAccessibleName("Find a function")
        search.setClearButtonEnabled(True)
        nav.addWidget(search)
        self.names = QListWidget()
        self.full_height = self.names.maximumHeight()
        self.names.setAccessibleName("Functions")
        nav.addWidget(self.names)
        self.empty = _desktop.label("No matching functions.")
        self.empty.hide()
        nav.addWidget(self.empty)
        self.pages = QStackedWidget()
        self.box.addWidget(self.pages, 3)
        self.search_text = []
        for plan, settings in forms:
            form = _desktop._planned_form(plan, settings)
            # Index only display metadata once. Widget text can contain drafts,
            # defaults, validation errors and results.
            description = _desktop._describe(*plan[1:], json.loads(settings))
            terms = [form.windowTitle(), form.objectName(), description["description"]]
            for field in description["fields"]:
                terms.extend((field["name"], field["label"]))
            self.search_text.append(" ".join(terms).casefold())
            self.names.addItem(form.windowTitle())
            self.pages.addWidget(form)
        self.names.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.names.setCurrentRow(0)
        search.textChanged.connect(self.filter_names)
        search.returnPressed.connect(self.choose_first)

    def filter_names(self, text):
        query = text.strip().casefold()
        found = False
        for index, terms in enumerate(self.search_text):
            match = query in terms
            self.names.setRowHidden(index, not match)
            found = found or match
        self.empty.setVisible(not found)

    def choose_first(self):
        for index in range(self.names.count()):
            if not self.names.isRowHidden(index):
                self.names.setCurrentRow(index)
                self.names.setFocus()
                return

    def resizeEvent(self, event):
        narrow = event.size().width() < 640
        self.box.setDirection(
            QBoxLayout.Direction.TopToBottom
            if narrow
            else QBoxLayout.Direction.LeftToRight
        )
        self.names.setMaximumHeight(
            self.fontMetrics().height() * 6 if narrow else self.full_height
        )
        super().resizeEvent(event)


def launch(forms, layout) -> int:
    if not forms or layout not in ("stack", "grid", "sidebar"):
        raise ValueError("Choose forms and a stack, grid or sidebar layout.")

    def build():
        if layout == "sidebar":
            body = _Sidebar(forms)
        else:
            widgets = [
                _desktop._planned_form(plan, settings) for plan, settings in forms
            ]
            body = _Grid(widgets, stack=layout == "stack")
        body.setWindowTitle("Tools")
        return body

    return _desktop._show(build)
