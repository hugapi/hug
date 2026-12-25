"""One placement on a saved page. The shell owns review, revision and save."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .new_page import _note, _row


def _walk(node, path):
    yield path, node
    for index, child in enumerate(node["children"]):
        yield from _walk(child, [*path, index])


def _number(value, maximum):
    # Polling accepts a full u32, including values beyond a QSpinBox's range.
    digits = value.strip().lstrip("0")
    if digits.isascii() and digits.isdecimal() and len(digits) <= 10:
        number = int(digits)
        if 1 <= number <= maximum:
            return number
    return None


def options_for(parent, doc, key):
    """Use only the saved projection, including its verified individual inputs."""
    if not doc.get("page") or doc.get("site_repair") or doc.get("repair"):
        return None
    if doc.get("shared"):
        # A public display section leaves its neighboring controls editable.
        # The page marks shared content read-only to protect the definition.
        public = any(
            route["name"] == doc["name"]
            and route["route"] == doc["page"]["route"]
            and route.get("guarded") is False
            for route in doc.get("site_routes", [])
        )
        if not public or doc.get("actor") or not doc.get("edit_display"):
            return None
    elif doc.get("readonly") and not doc.get("actor"):
        return None
    root = doc["page"]["root"]
    for path, node in _walk(root, []):
        if key == "0" + "".join(f".{i}" for i in path):
            break
    else:
        return None
    if node["kind"] not in ("form", "table") or not node.get("target"):
        return None
    props = {k: p["value"] for k, p in node["properties"].items()}
    if node["kind"] == "form":
        names = doc.get("success_inputs", {}).get(key, [])
        clear = props.get("clear_on_success") or ""
        cleared = clear.split(", ") if clear else []
        focused = props.get("focus_on_success") or None
        if (
            not names
            or not set(names).issubset(node["fields"])
            or not set(cleared).issubset(names)
            or (focused and focused not in names)
        ):
            return None
        return FormSuccess(parent, doc, node, path, names, cleared, focused)

    columns = node["fields"]
    size = _number(props.get("page_size", "20"), 100)
    interval = _number(props.get("refresh_every", ""), 4294967295)
    if (
        not columns
        or len(set(columns)) != len(columns)
        or not size
        or ("refresh_every" in props and not interval)
    ):
        return None
    bindings = [
        form["binding"]
        for _, form in _walk(root, [])
        if form["kind"] == "form" and form.get("binding")
    ]
    return TableOptions(parent, doc, node, path, props, size, interval, bindings)


class _Options(QDialog):
    def __init__(self, parent, doc, node, path, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.path = path
        self.box = QVBoxLayout(self)
        role = "Action" if node["kind"] == "form" else "Reader"
        name = node["target"]
        placement = node.get("binding") or node["properties"].get("key", {}).get(
            "value"
        )
        if placement:
            name += f" ({placement})"
        summary = f"{doc['name']} · {doc['settings']}\n{role}  {name}"
        if actor := doc.get("actor"):
            summary += f"\nIdentity provider  {actor['name']} · {actor['path']}"
        self.summary = _note()
        self.summary.setText(summary)
        self.box.addWidget(self.summary)

    def finish(self, title):
        self.problem = _note()
        self.box.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.review = buttons.addButton(title, QDialogButtonBox.ButtonRole.AcceptRole)
        self.review.setDefault(True)
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setAutoDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.box.addWidget(buttons)
        QWidget.setTabOrder(self.review, cancel)
        self.resize(510, self.sizeHint().height())


class FormSuccess(_Options):
    def __init__(self, parent, doc, node, path, names, cleared, focused):
        super().__init__(parent, doc, node, path, "After successful submission")
        self.cleared = cleared
        self.focused = focused
        form = QFormLayout()
        self.box.addLayout(form)
        self.clear = _row(form, "&Clear after success", QListWidget())
        self.clear.setMaximumHeight(128)
        self.focus = _row(form, "&Focus after success", QComboBox())
        self.focus.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.focus.addItem("No explicit focus", None)
        for name in names:
            item = QListWidgetItem(name, self.clear)
            item.setCheckState(
                Qt.CheckState.Checked if name in cleared else Qt.CheckState.Unchecked
            )
            self.focus.addItem(name, name)
        self.clear.setCurrentRow(0)
        if focused:
            self.focus.setCurrentText(focused)
        text = "Clearing inputs after success leaves stored data and browser autofill history intact."
        if len(names) != len(node["fields"]):
            text += " Review nested or unresolved inputs in Python."
        self.notice = _note()
        self.notice.setText(text)
        form.addRow(self.notice)
        self.finish("Review success settings")
        self.clear.itemChanged.connect(self.changed)
        self.focus.currentIndexChanged.connect(self.changed)
        self.changed()

    def operation(self):
        selected = [
            self.clear.item(i).text()
            for i in range(self.clear.count())
            if self.clear.item(i).checkState() == Qt.CheckState.Checked
        ]
        # Preserve the source order of retained inputs, even on focus-only edits.
        ordered = [n for n in self.cleared if n in selected]
        ordered.extend(n for n in selected if n not in self.cleared)
        return {
            "kind": "set_form_success",
            "path": self.path,
            "clear_on_success": ordered,
            "focus_on_success": self.focus.currentData(),
        }

    def changed(self):
        op = self.operation()
        self.review.setEnabled(
            op["clear_on_success"] != self.cleared
            or op["focus_on_success"] != self.focused
        )


class TableOptions(_Options):
    def __init__(self, parent, doc, node, path, props, size, interval, bindings):
        super().__init__(parent, doc, node, path, "Table options")
        self.settings = QWidget()
        self.box.addWidget(self.settings)
        form = QFormLayout(self.settings)
        form.setContentsMargins(0, 0, 0, 0)
        self.columns = _row(form, "&Column order", QListWidget())
        self.columns.addItems(node["fields"])
        self.columns.setCurrentRow(0)
        self.columns.setMaximumHeight(128)
        moves = QHBoxLayout()
        self.up = QPushButton("Move &up")
        self.down = QPushButton("Move &down")
        for button in self.up, self.down:
            button.setAutoDefault(False)
            moves.addWidget(button)
        form.addRow("", moves)
        hint = _note()
        hint.setText("To add or remove public columns, review the reader in Python.")
        form.addRow(hint)
        self.rows = _row(form, "&Rows per page", QLineEdit(str(size)))
        self.polling = QCheckBox("&Automatic refresh")
        self.polling.setChecked(interval is not None)
        form.addRow("", self.polling)
        self.seconds = _row(
            form, "Refresh interval in &seconds", QLineEdit(str(interval or ""))
        )
        self.seconds.setEnabled(self.polling.isChecked())
        self.connection = QComboBox(self)
        self.connection.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.connection.addItem("Disconnect", None)
        for name in bindings:
            self.connection.addItem(name + ".success", name)
        event = props.get("refresh_on")
        text = "Automatic refresh requests data while the page is visible. Manual refresh stays available."
        if "invalidate_on" in props:
            self.connection.hide()
            text += (
                f" Change the invalidation event {props['invalidate_on']} in Python."
            )
        elif bindings and (not event or self.connection.findText(event) >= 1):
            if event:
                self.connection.setCurrentText(event)
            link = QFormLayout()
            self.box.addLayout(link)
            _row(link, "Refresh &after", self.connection)
            text += " A successful submission can trigger a read. Review this connection separately. Polling and permissions stay unchanged."
        else:
            self.connection.hide()
            if event:
                text += f" Review the refresh event {event} in Python."
        self.notice = _note()
        self.notice.setText(text)
        self.box.addWidget(self.notice)
        self.finish("Review table")
        self.original = self.table()
        self.initial_link = self.connection.currentIndex()

        # Bound methods let Qt release closed dialogs, including their hidden controls.
        self.up.clicked.connect(self.move_column)
        self.down.clicked.connect(self.move_column)
        self.columns.currentRowChanged.connect(self.changed)
        self.rows.textChanged.connect(self.changed)
        self.seconds.textChanged.connect(self.changed)
        self.polling.toggled.connect(self.toggle)
        self.connection.currentIndexChanged.connect(self.changed)
        self.changed()

    def toggle(self, enabled):
        self.seconds.setEnabled(enabled)
        if enabled:
            self.seconds.setFocus()
        self.changed()

    def move_column(self):
        delta = -1 if self.sender() is self.up else 1
        i = self.columns.currentRow()
        self.columns.insertItem(i + delta, self.columns.takeItem(i))
        self.columns.setCurrentRow(i + delta)
        self.columns.setFocus()
        self.changed()

    def table(self):
        return {
            "kind": "set_table_options",
            "path": self.path,
            "columns": [
                self.columns.item(i).text() for i in range(self.columns.count())
            ],
            "page_size": _number(self.rows.text(), 100),
            "refresh_every": _number(self.seconds.text(), 4294967295)
            if self.polling.isChecked()
            else None,
        }

    def operation(self):
        if self.connection.currentIndex() != self.initial_link:
            return {
                "kind": "connect",
                "path": self.path,
                "binding": self.connection.currentData(),
            }
        return self.table()

    def changed(self):
        i = self.columns.currentRow()
        self.up.setEnabled(i > 0)
        self.down.setEnabled(0 <= i < self.columns.count() - 1)
        table = self.table()
        problem = ""
        if not table["page_size"]:
            problem = "Enter a whole number from 1 to 100 rows."
        elif self.polling.isChecked() and not table["refresh_every"]:
            problem = "Enter a whole number from 1 to 4294967295 seconds."
        # Each operation has its own review. Keep both visible, never silently
        # drop one set of edits when the other is submitted.
        wiring = self.connection.currentIndex() != self.initial_link
        invalid = bool(problem)
        editing = table != self.original or invalid
        if not problem and not self.connection.isHidden():
            if wiring:
                problem = (
                    "Review or restore this connection before editing table options."
                )
            elif editing:
                problem = (
                    "Review or restore table options before changing the connection."
                )
        self.problem.setText(problem)
        self.connection.setEnabled(not editing)
        self.settings.setEnabled(not wiring)
        self.review.setText("Review connection" if wiring else "Review table")
        self.review.setEnabled(not invalid and (wiring or editing))
