"""Select a stable target from the editor's project catalog."""

from PySide6.QtCore import QEvent, QSignalBlocker, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .new_page import _note
from .project_tree import Registration
from .recovery import _display

ROLE = Qt.ItemDataRole.UserRole
BUTTON = QDialogButtonBox.StandardButton


def _complete(data, previous):
    """A rescan can retire or append IDs. It cannot move or reassign them."""
    if (
        not isinstance(data, dict)
        or type(data.get("version")) is not int
        or data["version"] != 1
    ):
        return False
    targets = data.get("targets")
    recovery = data.get("recovery")
    if (
        not isinstance(targets, list)
        or len(targets) < len(previous)
        or not isinstance(recovery, list)
        or any(not isinstance(s, str) for s in recovery)
    ):
        return False
    identities = set()
    for i, item in enumerate(targets):
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("removed"), bool)
            or not isinstance(item.get("name"), str)
            or not isinstance(item.get("file"), str)
            or type(item.get("line")) is not int
            or item["line"] < 1
            or not item["file"]
            or not item["name"]
        ):
            return False
        for key in ("surfaces", "fields", "filters", "success_inputs", "table_columns"):
            values = item.get(key, [] if key == "table_columns" else None)
            if not isinstance(values, list) or not all(
                isinstance(v, str) for v in values
            ):
                return False
        if not item["removed"]:
            identity = (item["file"], item["name"])
            if identity in identities:
                return False
            identities.add(identity)
        if i < len(previous) and any(
            item[key] != previous[i][key] for key in ("file", "name")
        ):
            return False
    return True


class Chooser(QDialog):
    """Search locally. Only Refresh requests discovery and only Open selects a target."""

    NEW_PAGE, NEW_FUNCTION, RECOVERY = 2, 3, 4

    def __init__(
        self, parent, targets, active, request, *, allow_new=False, dirty=False
    ):
        super().__init__(parent)
        self.setWindowTitle("Open a function or page")
        self.resize(705, 465)
        self.targets = targets
        self.active = self.preferred = active
        self.dirty = dirty
        self.recovery = []
        self.rescanned = None
        self._request = request
        self._pending = None
        self._usable = True
        self._items = {}
        self._summary = "Refresh after adding, renaming or removing Python functions."
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setAccessibleName("Search project")
        self.search.setPlaceholderText("Search files and functions")
        self.search.setClearButtonEnabled(True)
        bar.addWidget(self.search)
        self.refresh = QPushButton("Refresh list")
        self.refresh.clicked.connect(self._scan)
        QShortcut(QKeySequence.StandardKey.Refresh, self, self._scan)
        bar.addWidget(self.refresh)
        layout.addLayout(bar)
        self.registration = Registration(layout, "project")
        self.registration.currentIndexChanged.connect(
            lambda: self._filter(self.search.text())
        )
        self.status = _note()
        layout.addWidget(self.status)
        self.listing = QTreeWidget()
        self.listing.setAccessibleName("Project files and functions")
        self.listing.setHeaderLabels(["Function or page", "Source", "Kind", "Status"])
        self.listing.setRootIsDecorated(False)
        self.listing.setUniformRowHeights(True)
        self.listing.setColumnWidth(0, 220)
        self.listing.header().setStretchLastSection(False)
        self.listing.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.listing)
        self.preview = _note()
        layout.addWidget(self.preview)
        buttons = QDialogButtonBox(BUTTON.Open | BUTTON.Cancel)
        self.open_button = buttons.button(BUTTON.Open)
        self.open_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._create = []
        if allow_new and not dirty:
            for title, code in (
                ("New page", self.NEW_PAGE),
                ("New function", self.NEW_FUNCTION),
            ):
                button = buttons.addButton(
                    title, QDialogButtonBox.ButtonRole.ActionRole
                )
                button.clicked.connect(lambda _checked, result=code: self.done(result))
                self._create.append(button)
        layout.addWidget(buttons)
        QWidget.setTabOrder(self.search, self.registration)
        QWidget.setTabOrder(self.registration, self.listing)
        QWidget.setTabOrder(self.listing, self.refresh)
        QWidget.setTabOrder(self.refresh, self.open_button)
        self.search.textChanged.connect(self._filter)
        self.listing.currentItemChanged.connect(self._changed)
        self.listing.itemSelectionChanged.connect(self._changed)
        self.listing.itemActivated.connect(self.accept)
        self.listing.installEventFilter(self)
        self.finished.connect(self._closed)
        self._populate({})
        self.search.setFocus()

    @property
    def selected(self):
        if not self._usable:
            return None
        current = self.listing.currentItem()
        if current is None or current.isHidden() or not current.isSelected():
            return None
        return current.data(0, ROLE)

    def accept(self):
        if self.selected is not None:
            super().accept()

    def eventFilter(self, watched, event):
        # macOS trees can consume Return without emitting itemActivated.
        if (
            event.type() == QEvent.Type.KeyPress
            and watched is self.listing
            and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and not (event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier)
        ):
            self.accept()
            return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event):
        if (
            event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and self.search.hasFocus()
        ):
            self.accept()
            return
        super().keyPressEvent(event)

    def _closed(self):
        # A reply may arrive after Escape and even after another picker opens.
        self._pending = None

    def _populate(self, changes):
        surfaces = set()
        with QSignalBlocker(self.listing):
            self._items.clear()
            self.listing.clear()
            for i, target in enumerate(self.targets):
                if target.get("removed"):
                    continue
                name = _display(target["name"])
                file = _display(target["file"])
                surfaces.update(target["surfaces"])
                kind = ", ".join(target["surfaces"]) or "Function"
                state = []
                if i == self.active:
                    state.append("Draft" if self.dirty else "Open")
                if i in changes:
                    state.append(changes[i])
                item = QTreeWidgetItem(
                    self.listing,
                    [name, f"{file}:{target['line']}", kind, " · ".join(state)],
                )
                item.setData(0, ROLE, i)
                self._items[i] = (item, (name + " " + file).casefold())
        previous = self.registration.currentData()
        self.registration.fill(surfaces, previous)
        current = self.registration.display()
        self._filter(self.search.text(), restore=True, lost=current != previous)

    def _filter(self, text, *, restore=False, lost=False):
        if not self._usable:
            return
        query = text.strip().casefold()
        selected = self.registration.currentData()
        first = chosen = None
        count = 0
        with QSignalBlocker(self.listing):
            for i, (item, key) in self._items.items():
                match = query in key and Registration.matches(
                    selected, self.targets[i]["surfaces"]
                )
                item.setHidden(not match)
                if match:
                    count += 1
                    if first is None:
                        first = item
                    if i == self.preferred:
                        chosen = item
            # A lost filter must not silently broaden what Return will open.
            if lost:
                chosen = None
            elif chosen is None and (not restore or self.preferred is None):
                chosen = first
            self.listing.setCurrentItem(chosen)
        lines = [f"{count} of {len(self._items)} · {self._summary}"]
        if lost:
            lines.append("That registration is no longer available. Choose an entry.")
        if self.active is not None and self.active not in self._items:
            lines.append("The open item is no longer in the project list.")
        if self.dirty:
            lines.append("Search and refresh keep the current draft.")
        self.status.setText("\n".join(lines))
        self.listing.setAccessibleDescription(self.status.text())
        self._describe()

    def _changed(self):
        if self.selected is not None:
            self.preferred = self.selected
        self._describe()

    def _describe(self):
        selected = self.selected
        self.open_button.setEnabled(selected is not None)
        if selected is None:
            text = (
                "Select a listed item to open."
                if self._items
                else "No functions or pages are listed."
            )
        else:
            item = self.listing.currentItem()
            text = f"{item.text(0)} · {item.text(1)}"
            if item.text(3):
                text += " · " + item.text(3)
        self.preview.setText(text)
        self.open_button.setAccessibleDescription(text)

    def _enable(self, usable):
        self._usable = usable
        for control in (self.search, self.registration, self.listing, *self._create):
            control.setEnabled(usable)
        self.open_button.setEnabled(usable and self.selected is not None)

    def _scan(self):
        if self._pending is not None:
            return
        token = self._pending = object()
        if self.selected is not None:
            self.preferred = self.selected
        self._enable(False)
        self.refresh.setEnabled(False)
        self.status.setText("Checking Python files…")

        def checked(data, error):
            if self._pending is not token:
                return
            self._pending = None
            self.refresh.setEnabled(True)
            if error is not None or not _complete(data, self.targets):
                self._items.clear()
                self.listing.clear()
                self.preview.clear()
                self.open_button.setAccessibleDescription("")
                self.status.setText(
                    error
                    or "Could not verify the project list. Refresh again or reopen the project."
                )
                self.listing.setAccessibleDescription(self.status.text())
                self.refresh.setAccessibleDescription(self.status.text())
                self.refresh.setFocus()
                return
            self.rescanned = data
            self.recovery = data["recovery"]
            previous, self.targets = self.targets, data["targets"]
            if self.recovery:
                self.done(self.RECOVERY)
                return
            # A prior canceled request may already have updated Rust's catalog.
            # Compare the visible snapshot instead of trusting its delta alone.
            changes = {}
            removed = 0
            for i, target in enumerate(self.targets):
                old = previous[i] if i < len(previous) else None
                if target["removed"]:
                    if old and not old.get("removed"):
                        removed += 1
                elif not old or old.get("removed"):
                    changes[i] = "New"
                elif old != target:
                    changes[i] = "Updated"
            added = list(changes.values()).count("New")
            self._summary = (
                f"{added} added · {len(changes) - added} updated · {removed} removed"
            )
            self.refresh.setAccessibleDescription("")
            self._enable(True)
            self._populate(changes)
            self.search.setFocus()

        self._request("rescan", {}, checked)
