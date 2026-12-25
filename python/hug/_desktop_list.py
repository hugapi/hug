"""Edit a list of strings without encoding item boundaries in the text."""

from PySide6.QtWidgets import (
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ._native import MAX_ITEMS


class _Item(QWidget):
    def __init__(self, value):
        super().__init__()
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        self.editor = QPlainTextEdit()
        self.editor.setTabChangesFocus(True)
        self.editor.setFixedHeight(self.editor.fontMetrics().lineSpacing() * 2 + 18)
        self.editor.setPlainText(value)
        self.original = value
        self.initial = self.editor.document().toRawText()
        line.addWidget(self.editor, 1)
        buttons = QVBoxLayout()
        self.insert = QPushButton("Insert before")
        self.remove = QPushButton("Remove")
        buttons.addWidget(self.insert)
        buttons.addWidget(self.remove)
        line.addLayout(buttons)

    def value(self):
        # Qt's plain text conversion substitutes spaces for nonbreaking spaces.
        # Preserve untouched defaults exactly, including their line endings.
        raw = self.editor.document().toRawText()
        return self.original if raw == self.initial else raw.replace("\u2029", "\n")


class StringList(QWidget):
    """One editor per value, including duplicates, blank and multiline values."""

    def __init__(self, label, values=()):
        super().__init__()
        if (
            not isinstance(values, (list, tuple))
            or len(values) > MAX_ITEMS
            or not all(isinstance(item, str) for item in values)
        ):
            raise ValueError(f"Expected a list of up to {MAX_ITEMS} strings.")
        self.setAccessibleName(label)
        stack = QVBoxLayout(self)
        stack.setContentsMargins(0, 0, 0, 0)
        self._add = QPushButton("Add item")
        self._add.setAccessibleName(f"Add item to {label}")
        self._add.clicked.connect(lambda: self._insert(self._rows.count()))
        stack.addWidget(self._add)
        self._rows = QVBoxLayout()
        stack.addLayout(self._rows)
        for index, value in enumerate(values):
            self._place(index, value)
        self._refresh()

    def _place(self, index, value):
        item = _Item(value)
        item.insert.clicked.connect(lambda: self._insert(self._rows.indexOf(item)))
        item.remove.clicked.connect(lambda: self._remove(self._rows.indexOf(item)))
        self._rows.insertWidget(index, item)
        return item

    def _at(self, index):
        return self._rows.itemAt(index).widget()

    def _refresh(self):
        room = self._rows.count() < MAX_ITEMS
        self._add.setEnabled(room)
        previous = self._add
        for index in range(self._rows.count()):
            item = self._at(index)
            name = f"{self.accessibleName()} {index + 1}"
            item.editor.setAccessibleName(name)
            item.editor.setAccessibleDescription(
                self.accessibleDescription() if index == 0 else ""
            )
            item.insert.setAccessibleName(f"Insert before {name}")
            item.remove.setAccessibleName(f"Remove {name}")
            item.insert.setEnabled(room)
            for widget in (item.editor, item.insert, item.remove):
                QWidget.setTabOrder(previous, widget)
                previous = widget

    def setAccessibleDescription(self, description):
        super().setAccessibleDescription(description)
        self._add.setAccessibleDescription(description)
        if self._rows.count():
            self._at(0).editor.setAccessibleDescription(description)

    def setFocus(self, *args):
        # A proxy to the first editor would skip Add when tabbing into the list.
        target = self._at(0).editor if self._rows.count() else self._add
        target.setFocus(*args)

    def _insert(self, index):
        if self._rows.count() < MAX_ITEMS:
            item = self._place(index, "")
            self._refresh()
            item.editor.setFocus()

    def _discard(self, index):
        row = self._rows.takeAt(index).widget()
        row.hide()
        row.deleteLater()

    def _remove(self, index):
        self._discard(index)
        self._refresh()
        if self._rows.count():
            self._at(min(index, self._rows.count() - 1)).editor.setFocus()
        else:
            self._add.setFocus()

    def clear(self):
        while self._rows.count():
            self._discard(self._rows.count() - 1)
        self._refresh()

    def values(self):
        return [self._at(i).value() for i in range(self._rows.count())]
