"""Collect an explicit page intent. The shell owns preview and save."""

from keyword import iskeyword

from PySide6.QtCore import QEvent, QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .success_choices import SuccessChoices


def _number(value, maximum):
    # Polling accepts a full u32, including values beyond a QSpinBox's range.
    digits = value.strip().lstrip("0")
    if digits.isascii() and digits.isdecimal() and len(digits) <= 10:
        number = int(digits)
        if 1 <= number <= maximum:
            return number
    return None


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

    def __init__(self, form, *, paired=False, existing=None):
        self.heading = _row(form, "Page &heading", QLineEdit("Welcome"))
        file_label = "Page fi&le" if paired else "New Python &file"
        if existing is not None:
            file_label = "Existing Python &file"
        self.path = _row(form, file_label, QLineEdit(existing or "app.py"))
        self.name = _row(
            form, "Page funct&ion" if paired else "Page f&unction", QLineEdit("home")
        )
        self.route = _row(form, "R&oute" if paired else "&Route", QLineEdit("/"))
        if existing is not None:
            self.path.setReadOnly(True)
            self.name.clear()
            self.name.setPlaceholderText("archive")
            self.route.clear()
            self.route.setPlaceholderText("/archive")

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

    def __init__(self, parent, targets, *, actors=(), opened=None):
        super().__init__(parent)
        self.opened = opened
        existing = opened["settings"] if opened is not None else None
        self.setWindowTitle(f"Add page to {existing}" if existing else "New page")
        self.resize(580, 620)
        box = QVBoxLayout(self)
        self.scroll = scroll = QScrollArea()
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

        self.page = PageFields(form, existing=existing)
        self.heading = self.page.heading
        self.path = self.page.path
        self.name = self.page.name
        self.route = self.page.route
        self.text = _row(form, "&Text", QLineEdit())
        self.text.setPlaceholderText("Optional instructions below the heading")

        self.access = _row(form, "Page acc&ess", QComboBox())
        # A new route never inherits a provider from its neighbors. When there
        # is an access decision, require the author to make it explicitly.
        if actors or existing is not None:
            self.access.addItem("Choose page access")
        self.access.addItem("Public · no provider", "public")
        providers = {a["target"]: a for a in actors}
        self.writer = _row(form, "Form &action", QComboBox())
        self.caption = _row(form, "Button caption", QLineEdit())
        self.caption.setPlaceholderText("Use the function’s default")
        self.success = SuccessChoices()
        form.addRow(self.success)
        self.reader = _row(form, "Ta&ble reader", QComboBox())
        self.writer.addItem("No form")
        self.reader.addItem("No table")
        for combo in (self.access, self.writer, self.reader):
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
        for index, t in enumerate(targets):
            if (
                t.get("removed")
                or t.get("standalone_only")
                or t.get("surfaces")
                or not _module(t["file"])
                or not _public(t["name"])
            ):
                continue
            title = f"{t['name']} · {t['file']}"
            # Use only actors explicitly verified in this session. A visible
            # request parameter by itself proves nothing about authentication.
            if actor := providers.get(index):
                if (
                    actor["file"] == t["file"]
                    and actor["name"] == t["name"]
                    and t["fields"] == ["request"]
                ):
                    self.access.addItem(
                        f"{title}:{actor['line']}",
                        {"name": t["name"], "path": t["file"]},
                    )
                continue
            self.writer.addItem(title, t)
            if set(t["fields"]) <= {"cursor", "limit", *t.get("filters", [])}:
                self.reader.addItem(title, t)

        self.access.setEnabled(self.access.count() > 1)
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
        self.page_size = _row(form, "Rows per page", QSpinBox())
        self.page_size.setRange(1, 100)
        self.page_size.setValue(20)
        self.poll = _row(form, "Refresh interval in seconds", QLineEdit())
        self.poll.setPlaceholderText("Leave blank to turn off polling")
        self.poll.setAccessibleDescription(
            "Optional. Polling repeats the read while the page is visible."
        )
        self.visitor_filters = _row(form, "Visitor filters", QListWidget())
        self.visitor_filters.setAccessibleDescription(
            "Press Space to offer filters in the order you check them. Choices and defaults will be public."
        )
        self.visitor_filters.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.visitor_filters.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._filter_order = []
        self.form = form
        self.link = QCheckBox("Refresh table after &success")
        self.link.setAccessibleDescription(
            "Refresh the table after a successful submission."
        )
        self.reset_note = _note()
        self.reset_note.hide()
        form.addRow(self.reset_note)
        form.addRow(self.link)

        access = QLabel("Access and behavior")
        access.setObjectName("heading")
        form.addRow(access)
        self.summary = QPlainTextEdit()
        self.summary.setAccessibleName(access.text())
        self.summary.setReadOnly(True)
        self.summary.setTabChangesFocus(True)
        self.summary.setFixedHeight(self.summary.fontMetrics().lineSpacing() * 7 + 16)
        form.addRow(self.summary)
        self.summary.installEventFilter(self)
        self.problem = self.review_error = _note()
        box.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.preview = self.review = buttons.addButton(
            "Preview page", QDialogButtonBox.ButtonRole.AcceptRole
        )
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setAutoDefault(False)
        self.preview.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        QWidget.setTabOrder(self.link, self.summary)
        QWidget.setTabOrder(self.summary, self.preview)
        QWidget.setTabOrder(self.preview, cancel)

        self._files = {t["file"].casefold() for t in targets if not t.get("removed")}
        self._existing_names = {
            t["name"] for t in targets if t["file"] == existing and not t.get("removed")
        }
        self._choices = {}
        self.caption.textChanged.connect(self._update)
        self.success.changed.connect(self._update)
        self.page_size.valueChanged.connect(self._update)
        self.poll.textChanged.connect(self._update)
        self.visitor_filters.itemChanged.connect(self._filter_changed)
        self.access.currentIndexChanged.connect(self._reader_changed)
        self.reader.currentIndexChanged.connect(self._reader_changed)
        self.writer.currentIndexChanged.connect(self._writer_changed)
        self.link.toggled.connect(self._update)
        for edit in (self.heading, self.path, self.name, self.route, self.columns):
            edit.textChanged.connect(self._update)
        self._writer_changed()
        self._reader_changed()
        self.heading.setFocus()
        self.heading.selectAll()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.FocusIn and watched is self.summary:
            # Qt reveals only the caret. Show the final row so the end of
            # the access notes can be read without a mouse in a small window.
            bar = self.scroll.verticalScrollBar()
            bar.setValue(bar.maximum())
        return super().eventFilter(watched, event)

    def _reader_changed(self):
        # Revisit a reader without applying its public columns to a different one.
        reader = self.reader.currentData()
        # A different reader or provider requires a new decision about
        # repeated reads and public filters. Never carry these over.
        if (
            self.page_size.value() != 20
            or self.poll.text()
            or self._filter_order
            or self.link.isChecked()
        ):
            self.reset_note.setText(
                "Changing the reader or access reset the page size, filters and refresh settings."
            )
            self.reset_note.show()
        for field in (self.page_size, self.poll):
            self.form.setRowVisible(field, bool(reader))
        with (
            QSignalBlocker(self.page_size),
            QSignalBlocker(self.poll),
            QSignalBlocker(self.visitor_filters),
        ):
            self.page_size.setValue(20)
            self.poll.clear()
            self._filter_order.clear()
            self.visitor_filters.clear()
            for name in (reader or {}).get("filters", []):
                if _public(name):
                    item = QListWidgetItem(name, self.visitor_filters)
                    item.setToolTip(name)
                    item.setCheckState(Qt.CheckState.Unchecked)
            if count := self.visitor_filters.count():
                self.visitor_filters.setFixedHeight(
                    min(count, 4) * self.visitor_filters.sizeHintForRow(0)
                    + 2 * self.visitor_filters.frameWidth()
                )
            self.visitor_filters.setCurrentRow(0)
        self.form.setRowVisible(
            self.visitor_filters, bool(self.visitor_filters.count())
        )
        self.columns.setEnabled(bool(reader))
        self.columns.setText(self._choices.get(self.reader.currentIndex(), ""))
        menu = self.add.menu()
        menu.clear()
        for name in (reader or {}).get("table_columns", []):
            if _public(name):
                menu.addAction(name)
        self.add.setVisible(bool(menu.actions()))
        self._reset_connection()

    def _add_column(self, action):
        existing = self.columns.text().rstrip()
        if existing:
            existing += " " if existing.endswith(",") else ", "
        self.columns.setText(existing + action.text())
        self.columns.setFocus()

    def _writer_changed(self):
        writer = self.writer.currentData()
        self.form.setRowVisible(self.caption, bool(writer))
        self.caption.clear()
        self.success.set_writer(writer)
        self._reset_connection()

    def _reset_connection(self):
        # Never silently transfer a success connection to a different function.
        self.link.setChecked(False)
        self.link.setEnabled(
            bool(self.writer.currentData() and self.reader.currentData())
        )
        self._update()

    def _filter_changed(self, item):
        name = item.text()
        if item.checkState() == Qt.CheckState.Checked:
            if name not in self._filter_order:
                self._filter_order.append(name)
        elif name in self._filter_order:
            self._filter_order.remove(name)
        self._update()

    def _interval(self):
        return _number(self.poll.text(), 4294967295)

    def _names(self):
        return [part.strip() for part in self.columns.text().split(",")]

    def _provider(self):
        choice = self.access.currentData()
        return choice if isinstance(choice, dict) else None

    def _problem(self):
        if self.opened is not None:
            if (
                not self.opened.get("page")
                or self.opened["name"] not in self._existing_names
                or self.path.text() != self.opened["settings"]
            ):
                return (
                    "Reopen the selected application module before adding another page."
                )
            if self.name.text().strip() in self._existing_names:
                return "Choose a new page function name in this module."
            if self.route.text().strip() in {
                self.opened["page"]["route"],
                *(r["route"] for r in self.opened.get("site_routes", [])),
            }:
                return "That route already exists. Enter a new route."
        if problem := self.page.problem(self._files if self.opened is None else set()):
            return problem
        if self.access.currentData() is None:
            return "Choose public access or select an identity provider."
        names = [self.name.text().strip()] + [
            t["name"]
            for t in (
                self.reader.currentData(),
                self.writer.currentData(),
                self._provider(),
            )
            if t
        ]
        if len(names) != len(set(names)):
            return "Choose different function names for the page, provider, form and table."
        if (
            self.writer.currentData()
            and self.caption.text()
            and not self.caption.text().strip()
        ):
            return "Enter a button caption or leave it empty."
        if self.reader.currentData():
            columns = self._names()
            if not all(map(_public, columns)) or len(set(columns)) != len(columns):
                return "Enter distinct public column names separated by commas."
            if self.poll.text().strip() and not self._interval():
                return "Enter 1 to 4294967295 whole seconds or leave the refresh interval blank."
        return ""

    def _update(self):
        writer, reader = self.writer.currentData(), self.reader.currentData()
        actor = self._provider()
        lines = []
        if self.opened is not None:
            lines.append(
                "This adds a route to the existing file. Each page has its own access rules."
            )
        if actor:
            lines.append(
                f"Bind _actor through {actor['name']} in {actor['path']}. Verify that it authenticates each request and raises PermissionError on denial. Check access in every action and reader."
            )
        elif self.access.currentData() == "public":
            lines.append(
                "Public page with no sign-in provider. Anyone reaching this page can use its controls."
            )
        else:
            lines.append("Choose access for this route before reviewing it.")
        if writer:
            fields = ", ".join(writer["fields"])
            lines.append(
                f"Submitting calls {writer['name']}({fields}). Review its effects in Python."
            )
            if cleared := self.success.clear_names():
                lines.append(f"Clear {', '.join(cleared)} after success.")
            if focused := self.success.focus_name():
                lines.append(f"Focus {focused} after success.")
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
                f"The table calls {reader['name']} {when}. Check access to every row."
            )
            size = self.page_size.value()
            lines.append(
                f"Show up to {size} {'row' if size == 1 else 'rows'} per page."
            )
            if seconds := self._interval():
                interval = "second" if seconds == 1 else f"{seconds} seconds"
                lines.append(f"Repeat the read every {interval} while visible.")
            if selected := self._filter_order:
                lines.append(
                    f"Visitors can filter by {', '.join(selected)}. Choices and defaults are public. Check URL visibility before sharing."
                )
            if all(map(_public, names)):
                lines.append(
                    f"Visitors admitted to the page can read {', '.join(names)}."
                )
        self.summary.setPlainText("\n".join(lines))
        self.preview.setAccessibleDescription(self.summary.toPlainText())
        problem = self._problem()
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self.preview.setEnabled(not problem)

    def accept(self):
        if not self._problem():
            super().accept()

    def payload(self) -> dict:
        """Collect the registration and its explicitly selected provider."""
        if problem := self._problem():
            raise ValueError(problem)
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
                    "button": self.caption.text() or None,
                    "clear_on_success": self.success.clear_names(),
                    "focus_on_success": self.success.focus_name(),
                }
            )
        filters = []
        if reader:
            if selected := self._filter_order:
                filters.append({"path": [len(children)], "names": selected.copy()})
            children.append(
                {
                    "kind": "table",
                    "target": {"path": reader["file"], "name": reader["name"]},
                    "columns": self._names(),
                    "page_size": self.page_size.value(),
                    "refresh_on": binding if self.link.isChecked() else None,
                    "refresh_every": self._interval(),
                }
            )
        payload = {
            "intent": {
                "kind": "create_page",
                **page,
                "root": {"kind": "column", "children": children},
            },
            "filters": filters,
        }
        if actor := self._provider():
            payload["actor"] = actor
        return payload

    def operation(self):
        """Attach only to the saved module selected by the shell."""
        if self.opened is None:
            raise ValueError("Select an existing application module first.")
        return {"kind": "attach", **self.payload()}
