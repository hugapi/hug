"""Present a reviewed selection of ordinary forms in one native window."""

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QBoxLayout,
    QGridLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import _desktop


class _Grid(QWidget):
    def __init__(self, forms, *, stack, groups):
        super().__init__()
        self.forms = forms
        self.headings = {}
        previous = None
        for index, form in enumerate(forms):
            group = groups[form.objectName()] if groups else None
            if group != previous:
                self.headings[index] = _desktop.label(group, level=1)
                previous = group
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
        while self.grid.count():
            self.grid.takeAt(0)
        for col in range(self.limit):
            self.grid.setColumnStretch(col, int(col < columns))
        row = col = 0
        for index, form in enumerate(self.forms):
            if index in self.headings:
                if col:
                    row += 1
                    col = 0
                self.grid.addWidget(self.headings[index], row, 0, 1, columns)
                row += 1
            self.grid.addWidget(form, row, col)
            col += 1
            if col == columns:
                row += 1
                col = 0
        self.columns = columns


class _ToolList(QListWidget):
    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() in (
            Qt.FocusReason.TabFocusReason,
            Qt.FocusReason.BacktabFocusReason,
        ):
            current = self.currentItem()
            if current is None or current.isHidden():
                self.setCurrentIndex(
                    self.moveCursor(
                        self.CursorAction.MoveHome, Qt.KeyboardModifier.NoModifier
                    )
                )

    def moveCursor(self, action, modifiers):
        target = super().moveCursor(action, modifiers)
        move = self.CursorAction
        if action in (move.MoveHome, move.MovePageDown):
            step = 1
        elif action in (move.MoveEnd, move.MovePageUp):
            step = -1
        else:
            return target
        # Qt can land on a heading or stay put in a one-row viewport.
        # Skip ahead to a tool, falling back at the ends of the list.
        start = target.row()
        if (
            action in (move.MovePageUp, move.MovePageDown)
            and start == self.currentRow()
        ):
            start = max(0, min(self.count() - 1, start + step))
        for direction in (step, -step):
            row = start
            while 0 <= row < self.count():
                item = self.item(row)
                if not item.isHidden() and item.flags() & Qt.ItemFlag.ItemIsSelectable:
                    return self.indexFromItem(item)
                row += direction
        return self.currentIndex()


class _Sidebar(QWidget):
    preferred_width = 940

    def __init__(self, forms, groups):
        super().__init__()
        self.box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        nav = QVBoxLayout()
        self.box.addLayout(nav, 1)
        search = QLineEdit()
        search.setPlaceholderText("Find a function")
        search.setAccessibleName("Find a function")
        search.setClearButtonEnabled(True)
        nav.addWidget(search)
        self.names = _ToolList()
        self.full_height = self.names.maximumHeight()
        self.names.setAccessibleName("Functions")
        nav.addWidget(self.names)
        self.empty = _desktop.label("No matching functions.")
        self.empty.hide()
        nav.addWidget(self.empty)
        self.pages = QStackedWidget()
        self.box.addWidget(self.pages, 3)
        self.tools = {}
        self.headings = []
        previous = header = None
        for plan, settings in forms:
            form = _desktop._planned_form(plan, settings, adaptive=True)
            group = groups[form.objectName()] if groups else ""
            if group and group != previous:
                header = self.names.count()
                self.headings.append(header)
                item = QListWidgetItem(group, self.names)
                item.setFlags(Qt.ItemFlag.NoItemFlags)
                font = item.font()
                font.setBold(True)
                item.setFont(font)
                previous = group
            # Index only display metadata once. Widget text can contain drafts,
            # defaults, validation errors and results.
            description = _desktop._describe(*plan[1:], json.loads(settings))
            terms = [
                group,
                form.windowTitle(),
                form.objectName(),
                description["description"],
            ]
            for field in description["fields"]:
                terms.extend((field["name"], field["label"]))
            self.tools[self.names.count()] = (
                self.pages.addWidget(form),
                header,
                " ".join(terms).casefold(),
            )
            self.names.addItem(form.windowTitle())
        self.names.currentRowChanged.connect(self.select_tool)
        self.names.setCurrentRow(next(iter(self.tools)))
        search.textChanged.connect(self.filter_names)
        search.returnPressed.connect(self.choose_first)

    def select_tool(self, row):
        if row in self.tools:
            self.pages.setCurrentIndex(self.tools[row][0])

    def filter_names(self, text):
        query = text.strip().casefold()
        found = set()
        for index, (_, header, terms) in self.tools.items():
            match = query in terms
            self.names.setRowHidden(index, not match)
            if match:
                found.add(header)
        for header in self.headings:
            self.names.setRowHidden(header, header not in found)
        self.empty.setVisible(not found)
        self.names.setEnabled(bool(found))

    def choose_first(self):
        for index in self.tools:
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


def launch(forms, layout, *, groups=None) -> int:
    if not forms or layout not in ("stack", "grid", "sidebar"):
        raise ValueError("Choose forms and a stack, grid or sidebar layout.")

    def build():
        if layout == "sidebar":
            body = _Sidebar(forms, groups)
        else:
            widgets = [
                _desktop._planned_form(plan, settings, adaptive=True)
                for plan, settings in forms
            ]
            body = _Grid(widgets, stack=layout == "stack", groups=groups)
        body.setWindowTitle("Tools")
        return body

    return _desktop._show(build)
