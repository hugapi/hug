"""Collect an explicit public page intent. The shell owns preview and save."""

from keyword import iskeyword

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


def _public(name):
    return (
        name.isascii()
        and name.isidentifier()
        and not name.startswith("_")
        and not iskeyword(name)
    )


def _module(path):
    return path.endswith(".py") and _public(path[:-3]) and path.lower() != "hug.py"


def _note():
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class NewPage(QDialog):
    """Choose public siblings from the same project catalog as the web editor."""

    def __init__(self, parent, targets):
        super().__init__(parent)
        self.setWindowTitle("New page")
        self.resize(580, 565)
        box = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        panel = QWidget()
        panel.setObjectName("panel")
        scroll.setWidget(panel)
        box.addWidget(scroll)
        form = QFormLayout(panel)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        def row(caption, control):
            control.setAccessibleName(caption.replace("&", ""))
            form.addRow(caption, control)
            return control

        self.heading = row("Page &heading", QLineEdit("Welcome"))
        self.path = row("New Python &file", QLineEdit("app.py"))
        self.name = row("Page f&unction", QLineEdit("home"))
        self.route = row("&Route", QLineEdit("/"))
        self.text = row("&Text", QLineEdit())
        self.text.setPlaceholderText("Optional instructions below the heading")

        self.writer = row("Form &action", QComboBox())
        self.reader = row("Ta&ble reader", QComboBox())
        self.writer.addItem("No form")
        self.reader.addItem("No table")
        for combo in (self.writer, self.reader):
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
        for t in targets:
            if (
                t.get("removed")
                or t.get("standalone_only")
                or t.get("surfaces")
                or not _module(t["file"])
                or not _public(t["name"])
            ):
                continue
            title = f"{t['name']} · {t['file']}"
            self.writer.addItem(title, t)
            if set(t["fields"]) <= {"cursor", "limit", *t.get("filters", [])}:
                self.reader.addItem(title, t)

        controls = QHBoxLayout()
        self.columns = QLineEdit()
        self.columns.setAccessibleName("Public columns")
        self.columns.setPlaceholderText("Column names separated by commas")
        controls.addWidget(self.columns)
        self.add = QPushButton("Add field")
        self.add.setAutoDefault(False)
        self.add.setMenu(QMenu(self.add))
        self.add.menu().triggered.connect(self._add_column)
        controls.addWidget(self.add)
        label = QLabel("Public &columns")
        label.setBuddy(self.columns)
        form.addRow(label, controls)
        self.link = QCheckBox("Refresh the table after a successful &submission")
        form.addRow(self.link)

        access = QLabel("Access and behavior")
        access.setObjectName("heading")
        form.addRow(access)
        self.summary = _note()
        form.addRow(self.summary)
        self.problem = _note()
        box.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.preview = buttons.addButton(
            "Preview page", QDialogButtonBox.ButtonRole.AcceptRole
        )
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setAutoDefault(False)
        self.preview.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        QWidget.setTabOrder(self.link, self.preview)
        QWidget.setTabOrder(self.preview, cancel)

        self._files = {t["file"].casefold() for t in targets if not t.get("removed")}
        self._choices = {}
        self.reader.currentIndexChanged.connect(self._reader_changed)
        self.writer.currentIndexChanged.connect(self._writer_changed)
        self.link.toggled.connect(self._update)
        for edit in (self.heading, self.path, self.name, self.route, self.columns):
            edit.textChanged.connect(self._update)
        self._reader_changed()
        self.heading.setFocus()
        self.heading.selectAll()

    def _reader_changed(self):
        # Revisit a reader without applying its public columns to a different one.
        reader = self.reader.currentData()
        self.columns.setEnabled(bool(reader))
        self.columns.setText(self._choices.get(self.reader.currentIndex(), ""))
        menu = self.add.menu()
        menu.clear()
        for name in (reader or {}).get("table_columns", []):
            if _public(name):
                menu.addAction(name)
        self.add.setVisible(bool(menu.actions()))
        self._writer_changed()

    def _add_column(self, action):
        existing = self.columns.text().rstrip()
        if existing:
            existing += " " if existing.endswith(",") else ", "
        self.columns.setText(existing + action.text())
        self.columns.setFocus()

    def _writer_changed(self):
        # Never silently transfer a success connection to a different function.
        self.link.setChecked(False)
        self.link.setEnabled(
            bool(self.writer.currentData() and self.reader.currentData())
        )
        self._update()

    def _names(self):
        return [part.strip() for part in self.columns.text().split(",")]

    def _problem(self):
        if not self.heading.text().strip():
            return "Enter a heading for the new page."
        if not _module(self.path.text().strip()):
            return "Use a new sibling file such as app.py. The name hug.py is reserved."
        if self.path.text().strip().casefold() in self._files:
            return "That file already exists in the project. Enter a new filename."
        name = self.name.text().strip()
        if not _public(name) or name == "hug":
            return "Give the page a public Python name such as home."
        names = [name] + [
            t["name"]
            for t in (self.reader.currentData(), self.writer.currentData())
            if t
        ]
        if len(names) != len(set(names)):
            return "Choose different function names for the page, form and table."
        route = self.route.text().strip()
        if not route.startswith("/") or "//" in route:
            return "Start the route with / and use single slashes."
        if self.reader.currentData():
            columns = self._names()
            if not all(map(_public, columns)) or len(set(columns)) != len(columns):
                return "Enter distinct public column names separated by commas."
        return ""

    def _update(self):
        writer, reader = self.writer.currentData(), self.reader.currentData()
        lines = [
            "Public page with no sign-in provider. Check permissions in Python before running."
        ]
        if writer:
            fields = ", ".join(writer["fields"])
            lines.append(
                f"Anyone reaching the page can submit {writer['name']}({fields})."
            )
        if reader:
            self._choices[self.reader.currentIndex()] = self.columns.text()
            names = self._names()
            for action in self.add.menu().actions():
                action.setEnabled(action.text() not in names)
            when = (
                "on load and after a successful submission"
                if self.link.isChecked()
                else "on load"
            )
            lines.append(
                f"The table calls {reader['name']} {when}. All visitors can read the selected columns."
            )
        self.summary.setText("\n".join(lines))
        self.preview.setAccessibleDescription(self.summary.text())
        problem = self._problem()
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self.preview.setEnabled(not problem)

    def accept(self):
        if not self._problem():
            super().accept()

    def payload(self) -> dict:
        """Return the draft for a create request. Rust validates the full proposal."""
        children = [{"kind": "heading", "level": 1, "text": self.heading.text()}]
        if self.text.text().strip():
            children.append({"kind": "text", "text": self.text.text()})
        writer, reader = self.writer.currentData(), self.reader.currentData()
        binding = None
        if writer:
            binding = writer["name"] + "_form"
            children.append(
                {
                    "kind": "form",
                    "target": {"path": writer["file"], "name": writer["name"]},
                    "binding": binding,
                    "button": None,
                    "clear_on_success": [],
                    "focus_on_success": None,
                }
            )
        if reader:
            children.append(
                {
                    "kind": "table",
                    "target": {"path": reader["file"], "name": reader["name"]},
                    "columns": self._names(),
                    "page_size": 20,
                    "refresh_on": binding if self.link.isChecked() else None,
                    "refresh_every": None,
                }
            )
        return {
            "intent": {
                "kind": "create_page",
                "path": self.path.text().strip(),
                "name": self.name.text().strip(),
                "route": self.route.text().strip(),
                "root": {"kind": "column", "children": children},
            },
            "filters": [],
        }
