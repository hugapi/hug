"""Browse public Python source one module at a time before opening the editor."""

from PySide6.QtCore import QEvent, QSignalBlocker, Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .desktop import label
from .overview import _label


def eligible_target(project, identity):
    """Match both the editor target and the independently derived form model."""

    def matches(entry):
        return (entry["file"].replace("\\", "/"), entry["name"]) == identity

    targets = [
        i
        for i, entry in enumerate(project["targets"])
        if matches(entry) and not entry.get("removed") and not entry.get("surfaces")
    ]
    entries = (project.get("adaptive") or {}).get("entries", ())
    eligible = [e["target"] for e in entries if e["eligible"] and matches(e)]
    return targets[0] if len(targets) == 1 and targets == eligible else None


def _direct(view, item):
    return (
        item.get("evidence") == "source"
        and item.get("origin") == f"{view['module']}.{item['name']}"
    )


def _registrations(view, item):
    return item.get("authored_surfaces", ()) if _direct(view, item) else ()


class Registration(QComboBox):
    """The same direct registration choices in a module or the full project."""

    def __init__(self, layout, scope):
        super().__init__()
        self.setAccessibleName("Registration")
        self.setAccessibleDescription(f"Filter this {scope} by direct registrations.")
        self.title = label("&Registration")
        self.title.setBuddy(self)
        row = QHBoxLayout()
        row.addWidget(self.title)
        row.addWidget(self, 1)
        layout.addLayout(row)

    def fill(self, surfaces, selected=None):
        with QSignalBlocker(self):
            self.clear()
            if surfaces:
                self.addItem("All entries")
                self.addItem("Direct registrations", "direct")
                for surface in sorted(surfaces):
                    self.addItem(surface.upper(), surface)
                if selected and self.findData(selected) >= 0:
                    self.setCurrentIndex(self.findData(selected))

    def display(self, enabled=True):
        visible = enabled and self.count() > 0
        self.setVisible(visible)
        self.title.setVisible(visible)
        return self.currentData() if visible else None

    @staticmethod
    def matches(selected, surfaces):
        return not selected or (
            bool(surfaces) if selected == "direct" else selected in surfaces
        )


def _source(view, item):
    module, name = view["module"], item["name"]
    if (
        not module
        or not _direct(view, item)
        or item.get("authored_surfaces")
        or any(child["name"] == item["origin"] for child in view["modules"])
    ):
        return None
    suffix = {"source": ".py", "package": "/__init__.py"}.get(view["module_kind"])
    return (module.replace(".", "/") + suffix, name) if suffix else None


class ProjectTree(QWidget):
    def __init__(self, studio):
        super().__init__(objectName="panel")
        self.studio = studio
        self.data = {"module": "", "modules": [], "callables": []}
        self.matches = None
        self.rows = []
        self.setAccessibleName("Project browser")
        self.setStyleSheet("""
            QListWidget, QPlainTextEdit {background:white; color:#17324b; border:1px solid #809ab5}
            QListWidget:focus, QPlainTextEdit:focus {border:2px solid #245c90}
            QListWidget::item {padding:6px}
            QListWidget::item:selected {background:#245c90; color:white}
        """)
        layout = QVBoxLayout(self)
        heading = QHBoxLayout()
        heading.addWidget(label("Browse project", True), 1)
        self.project = QPushButton("Edit project")
        self.project.clicked.connect(lambda: self.expand())
        heading.addWidget(self.project)
        layout.addLayout(heading)
        layout.addWidget(
            label(
                "Browse public modules without importing code. Edit project and Edit function scan the full project."
            )
        )
        path = QHBoxLayout()
        self.up = QPushButton("Up")
        self.up.clicked.connect(self.parent_module)
        path.addWidget(self.up)
        self.path = QComboBox()
        self.path.setAccessibleName("Project and parent modules")
        self.path.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.path.setMinimumContentsLength(8)
        self.path.currentIndexChanged.connect(self.describe)
        path.addWidget(self.path, 1)
        self.go = QPushButton("Go")
        self.go.setAccessibleName("Go to or refresh the selected module")
        self.go.clicked.connect(lambda: self.browse(self.path.currentData()))
        path.addWidget(self.go)
        layout.addLayout(path)
        bar = QHBoxLayout()
        self.filter = QLineEdit()
        self.filter.setClearButtonEnabled(True)
        self.filter.setPlaceholderText("Filter names, signatures and docs")
        self.filter.setAccessibleName("Filter this module or enter a project search")
        self.filter.textChanged.connect(self.populate)
        self.filter.returnPressed.connect(self.focus_results)
        bar.addWidget(self.filter, 1)
        self.search = QPushButton("Search project")
        self.search.clicked.connect(self.find)
        bar.addWidget(self.search)
        layout.addLayout(bar)
        self.registration = Registration(layout, "module")
        self.registration.currentIndexChanged.connect(self.populate)
        self.status = _label("", "origin")
        layout.addWidget(self.status)
        self.panes = QHBoxLayout()
        self.results = QListWidget()
        self.results.setAccessibleName("Public modules and functions")
        self.results.setUniformItemSizes(True)
        self.results.setTextElideMode(Qt.ElideMiddle)
        self.results.currentRowChanged.connect(self.describe)
        self.results.itemDoubleClicked.connect(self.enter)
        self.results.installEventFilter(self)
        self.panes.addWidget(self.results)
        self.details = QPlainTextEdit()
        self.details.setAccessibleName("Source details and warnings")
        self.details.setReadOnly(True)
        self.details.setTabChangesFocus(True)
        self.panes.addWidget(self.details)
        layout.addLayout(self.panes, 1)
        self.open = QPushButton("Open module")
        self.open.clicked.connect(self.activate)
        layout.addWidget(self.open)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(True)
        for key, callback in (
            (QKeySequence.StandardKey.Find, self.filter.setFocus),
            (QKeySequence("Alt+Left"), self.parent_module),
            (QKeySequence("Alt+Home"), lambda: self.browse("")),
        ):
            QShortcut(key, self, callback, context=Qt.WidgetWithChildrenShortcut)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.panes.setDirection(
            QBoxLayout.TopToBottom if self.width() < 700 else QBoxLayout.LeftToRight
        )

    def request(self, op, payload, callback):
        if not self.isEnabled():
            return
        self.setEnabled(False)
        self.studio.message(
            "Scanning the full project…" if op == "project" else "Reading source…"
        )

        def done(data, error):
            if not self.isVisible():
                return
            self.setEnabled(True)
            self.studio.message("")
            if error:
                self.failed(error)
            elif data.get("recovery"):
                self.studio.catalog(data, None)
            else:
                callback(data)

        self.studio.request(op, payload, done)

    def failed(self, error):
        # The caption can elide a long filename. Keep a copyable full diagnostic.
        self.status.setText(error)
        self.describe()
        self.details.setPlainText(error + "\n\n" + self.details.toPlainText())
        self.filter.setFocus()

    def expand(self, identity=None):
        self.request(
            "project",
            {},
            lambda data: self.studio.catalog(data, None, identity=identity),
        )

    def browse(self, module, hit=None):
        def loaded(data):
            if data.get("deferred") is False:
                # Discovery found a recovery marker after the initial browse.
                self.expand()
            elif data.get("module") != module:
                self.status.setText("The module changed. Refresh before continuing.")
            else:
                self.show_module(data, hit=hit)

        self.request("project_tree", {"module": module}, loaded)

    def show_module(self, data, error=None, hit=None):
        self.studio.message("Alt+Left goes up. Alt+Home opens the project root.")
        previous = self.data["module"]
        if data:
            self.data = data
        module = self.data["module"]
        self.path.clear()
        self.path.addItem("Project", "")
        parts = module.split(".") if module else []
        for i in range(len(parts)):
            crumb = ".".join(parts[: i + 1])
            self.path.addItem(crumb, crumb)
        self.path.setCurrentIndex(self.path.count() - 1)
        surfaces = {
            surface
            for item in self.data["callables"]
            for surface in _registrations(self.data, item)
        }
        self.registration.fill(surfaces)
        self.matches = None
        with QSignalBlocker(self.filter):
            self.filter.clear()
        self.populate()
        self.filter.setFocus()
        if error:
            self.failed(error)
        elif hit:
            selected = [
                i
                for i, entry in enumerate(self.rows)
                if entry.get("evidence") in {"source", "alias"}
                and entry["name"] == hit["name"]
                and (entry.get("signature") or "") == hit["signature"]
            ]
            if len(selected) != 1:
                self.results.setCurrentRow(-1)
                self.status.setText("The selected function changed. Search again.")
                return
            self.results.setCurrentRow(selected[0])
            self.results.setFocus()
        elif previous and (not module or previous.startswith(module + ".")):
            # The parent has been read again. Resolve the child by name, never row.
            child = ".".join(previous.split(".")[: len(parts) + 1])
            row = next(
                (
                    i
                    for i, e in enumerate(self.rows)
                    if "kind" in e and e["name"] == child
                ),
                -1,
            )
            self.results.setCurrentRow(row)
            if row >= 0:
                self.results.setFocus()
            else:
                self.status.setText("The previous module is no longer listed.")

    def parent_module(self):
        if self.matches is not None:
            # Search leaves the module snapshot intact, including its row order.
            text, row = self.before_search
            self.path.setCurrentIndex(self.path.count() - 1)
            self.matches = None
            with QSignalBlocker(self.filter):
                self.filter.setText(text)
            self.populate()
            self.results.setCurrentRow(row)
            self.filter.setFocus()
        elif module := self.data["module"]:
            self.browse(module.rpartition(".")[0])

    def find(self):
        def found(data):
            if self.matches is None:
                self.before_search = self.filter.text(), self.results.currentRow()
            self.matches = data
            with QSignalBlocker(self.filter):
                self.filter.clear()
            self.populate()
            self.focus_results()

        self.request("project_search", {"query": self.filter.text().strip()}, found)

    def populate(self):
        words = self.filter.text().casefold().split()
        self.search.setEnabled(bool(words))
        searching = self.matches is not None
        selected = self.registration.display(not searching)
        self.up.setText("Back" if searching else "Up")
        self.up.setEnabled(searching or bool(self.data["module"]))
        entries = (
            self.matches["matches"]
            if searching
            else self.data["modules"] + self.data["callables"]
        )
        self.rows = []
        captions = []
        for item in entries:
            surfaces = _registrations(self.data, item)
            if not Registration.matches(selected, surfaces):
                continue
            name = item["name"]
            if searching:
                name = item["module"] + "." + name
            title = name + (item.get("signature") or "")
            if "kind" in item:
                title += " · " + item["kind"]
            elif surfaces:
                title += " · " + ", ".join(surfaces).upper()
            terms = (title + " " + (item.get("doc") or "")).casefold()
            if all(word in terms for word in words):
                self.rows.append(item)
                captions.append(title)
        with QSignalBlocker(self.results):
            self.results.clear()
            self.results.addItems(captions)
            self.results.setCurrentRow(0 if self.rows else -1)
        self.describe()
        count = len(self.rows)
        if searching:
            text = "1 project match" if count == 1 else f"{count} project matches"
        else:
            text = (
                "1 item in this module"
                if count == 1
                else f"{count} items in this module"
            )
        if searching and self.matches.get("truncated"):
            text += " · Results limited. Narrow the search."
        if searching and (skipped := self.matches.get("skipped")):
            text += (
                " · 1 file skipped" if skipped == 1 else f" · {skipped} files skipped"
            )
        if not searching and self.data.get("warnings"):
            text += " · Check source warnings"
        self.status.setText(text)

    def current(self):
        index = self.results.currentRow()
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def describe(self):
        item = self.current()
        heading = self.data["module"] or "Project"
        button = "Open module"
        enabled = False
        if self.path.currentData() != self.data["module"]:
            lines = [heading, "Choose Go to browse the selected module."]
        elif not item:
            lines = [
                heading,
                "No selection. Change the filter, open a parent or choose Edit project.",
            ]
        elif self.matches is not None:
            button, enabled = "Show function", True
            lines = [
                item["module"] + "." + item["name"] + (item.get("signature") or ""),
                item.get("doc"),
                "Open the module to check this function against current source.",
            ]
        elif "kind" in item:
            enabled = item["kind"] in ("source", "namespace", "package")
            lines = [
                item["name"],
                item["kind"],
                "Press Enter to browse."
                if enabled
                else "No unambiguous Python source. Choose Edit project to check all files.",
            ]
        else:
            button = "Edit function"
            enabled = bool(_source(self.data, item))
            # Keep the way forward visible even above a long signature or docstring.
            lines = []
            if surfaces := _registrations(self.data, item):
                lines.append(
                    "Read-only here. Choose Edit project to inspect access rules."
                )
                lines.append("Direct registrations · " + ", ".join(surfaces).upper())
            elif not enabled:
                kind = {"alias": "alias", "reexport": "re-export"}.get(
                    item["evidence"], "here"
                )
                lines.append(
                    f"Read-only {kind}. Browse its definition or choose Edit project."
                )
            lines.extend(
                [
                    heading + "." + item["name"] + (item.get("signature") or ""),
                    f"Defined by {item['origin']} · {item['evidence']}",
                    item.get("doc"),
                ]
            )
            if enabled:
                lines.append("Editing checks eligibility in the full project.")
        if self.matches is None:
            lines.extend(self.data.get("warnings", ()))
        self.details.setPlainText("\n\n".join(line for line in lines if line))
        self.open.setText(button)
        self.open.setEnabled(enabled)

    def focus_results(self):
        (self.results if self.rows else self.filter).setFocus()

    def activate(self):
        if not self.open.isEnabled() or not (item := self.current()):
            return
        if self.matches is not None:
            self.browse(item["module"], item)
        elif "kind" in item:
            self.browse(item["name"])
        elif identity := _source(self.data, item):
            self.expand(identity)

    def enter(self):
        if not self.open.isEnabled():
            self.details.moveCursor(QTextCursor.Start)
            self.details.setFocus()
        elif self.matches is None and "evidence" in (self.current() or {}):
            self.open.setFocus()
        else:
            self.activate()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.KeyPress and event.key() in (
            Qt.Key_Return,
            Qt.Key_Enter,
        ):
            self.enter()
            return True
        return super().eventFilter(watched, event)
