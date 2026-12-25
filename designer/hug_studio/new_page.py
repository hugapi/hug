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


def _row(form, title, widget):
    widget.setAccessibleName(title.replace("&", ""))
    form.addRow(title, widget)
    return widget


class PageFields:
    """The registration is explicit in both standalone and paired creation."""

    def __init__(self, form, *, paired=False):
        self.heading = _row(form, "Page &heading", QLineEdit("Welcome"))
        self.path = _row(
            form, "Page fi&le" if paired else "New Python &file", QLineEdit("app.py")
        )
        self.name = _row(
            form, "Page funct&ion" if paired else "Page f&unction", QLineEdit("home")
        )
        self.route = _row(form, "R&oute" if paired else "&Route", QLineEdit("/"))

    def payload(self):
        return {
            "heading": self.heading.text(),
            "path": self.path.text().strip(),
            "name": self.name.text().strip(),
            "route": self.route.text().strip(),
        }

    def problem(self, files):
        page = self.payload()
        if not page["heading"].strip():
            return "Enter a heading for the new page."
        if not _module(page["path"]):
            return "Use a new sibling file such as app.py. The name hug.py is reserved."
        if page["path"].casefold() in files:
            return "That file already exists in the project. Enter a new filename."
        if not _public(page["name"]) or page["name"] == "hug":
            return "Give the page a public Python name such as home."
        if not page["route"].startswith("/") or "//" in page["route"]:
            return "Start the route with / and use single slashes."
        return ""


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

        self.page = PageFields(form)
        self.heading = self.page.heading
        self.path = self.page.path
        self.name = self.page.name
        self.route = self.page.route
        self.text = _row(form, "&Text", QLineEdit())
        self.text.setPlaceholderText("Optional instructions below the heading")

        self.writer = _row(form, "Form &action", QComboBox())
        self.reader = _row(form, "Ta&ble reader", QComboBox())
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
        if problem := self.page.problem(self._files):
            return problem
        name = self.name.text().strip()
        names = [name] + [
            t["name"]
            for t in (self.reader.currentData(), self.writer.currentData())
            if t
        ]
        if len(names) != len(set(names)):
            return "Choose different function names for the page, form and table."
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
        page = self.page.payload()
        children = [{"kind": "heading", "level": 1, "text": page.pop("heading")}]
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
                **page,
                "root": {"kind": "column", "children": children},
            },
            "filters": [],
        }
