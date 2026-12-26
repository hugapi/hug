"""Browse a library statically. Review one explicit function before any import."""

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QThreadPool
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .desktop import BUTTON, STYLE, NativeRun, Request, SourceReview, label

ORIGINS = {
    "project": "Project",
    "stdlib": "Standard library",
    "installed": "Installed package",
}


def describe(catalog, call, *, no_matches=False):
    lines = [
        "Static inspection · Browsing does not run library code.",
        *catalog["warnings"],
    ]
    if not call:
        if no_matches:
            lines.append("No matches in this module. Clear the search with Escape.")
        elif catalog["modules"] or catalog["callables"]:
            lines.append("Choose a function or open a submodule with Return.")
        else:
            lines.append(
                "No public functions found in source. Compiled libraries may need a matching type stub."
            )
        return "\n\n".join(lines)

    lines.append(f"Defined by {call['origin']} · {call['evidence']}")
    if call["signature"]:
        lines.append(call["name"] + call["signature"])
    if call["stub_signature"]:
        lines.append("Stub · " + call["name"] + call["stub_signature"])
    lines.extend("Overload · " + sig for sig in call["overloads"])
    if call["doc"]:
        lines.append(call["doc"])
    lines.extend(call["warnings"])
    by_name = {}
    for hint in call["suggestions"]:
        by_name.setdefault(hint["name"], []).append(hint)
    for field in call["fields"]:
        binding = field["binding"].replace("_", " ")
        required = "Required" if field["required"] else "Optional"
        info = [f"{field['name']} · {binding} · {required}"]
        for caption, key in (
            ("Declared type", "type"),
            ("Stub type", "stub_type"),
            ("Inferred type", "inferred_type"),
            ("Default", "default"),
            ("Control", "control"),
        ):
            if field[key] is not None:
                info.append(f"{caption} · {field[key]}")
        if not field["control"] or field.get("inferred_type"):
            info.append(field["reason"] or "Unknown control")
        for hint in by_name.get(field["name"], ()):
            caption = "Conflicting suggestion" if hint["conflict"] else "Suggestion"
            info.append(f"{caption} · {hint['annotation']} — {hint['reason']}")
        lines.append("\n".join(info))
    return "\n\n".join(lines)


class Heading(QLabel):
    """Keep both ends of a dotted name visible in a narrow pane."""

    def __init__(self):
        super().__init__()
        self.setObjectName("heading")
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def show_name(self, text):
        self.setAccessibleName(text)
        self.setToolTip(text)
        self.setText(self.fontMetrics().elidedText(text, Qt.ElideMiddle, self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.show_name(self.accessibleName())


class LibraryWindow(QMainWindow):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.pool = QThreadPool(self)
        self.job = None
        self.pending = {}
        self.data = None
        self.entries = []
        self.history = {}
        self.parent_module = None
        self.setWindowTitle("Library — hug studio")
        self.resize(950, 650)
        self.setStyleSheet(STYLE)
        bar = QToolBar("Library")
        self.addToolBar(bar)
        brand = QLabel("<b>hug</b> studio")
        brand.setObjectName("wordmark")
        bar.addWidget(brand)
        menu = self.menuBar().addMenu("&Library")
        self.parent_action = menu.addAction("Parent module")
        self.parent_action.setShortcut("Alt+Up")
        self.parent_action.triggered.connect(self.up)
        bar.addAction(self.parent_action)
        self.refresh = menu.addAction("Refresh")
        self.refresh.setShortcut(QKeySequence.StandardKey.Refresh)
        self.refresh.triggered.connect(self.reload)
        bar.addAction(self.refresh)
        self.find = menu.addAction("Find")
        self.find.setShortcut(QKeySequence.StandardKey.Find)
        self.find.triggered.connect(self.focus_search)
        self.runner = LibraryRun(self, menu)
        bar.addSeparator()
        bar.addAction(self.runner.action)
        bar.addAction(self.runner.web_action)
        close = menu.addAction("Close")
        close.setShortcut(QKeySequence.StandardKey.Close)
        close.triggered.connect(self.close)

        split = QSplitter()
        split.setChildrenCollapsible(False)
        self.setCentralWidget(split)
        left = QWidget()
        left.setObjectName("panel")
        listing = QVBoxLayout(left)
        self.module = Heading()
        listing.addWidget(self.module)
        self.search = QLineEdit()
        self.search.setAccessibleName("Search this module")
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("Name, signature or documentation")
        label = QLabel("&Search this module")
        label.setBuddy(self.search)
        listing.addWidget(label)
        listing.addWidget(self.search)
        self.results = QListWidget()
        self.results.setAccessibleName("Library results")
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results.setTextElideMode(Qt.ElideMiddle)
        self.results.setStyleSheet("""
            QListWidget {border:1px solid #809ab5; background:white; color:#17324b}
            QListWidget:focus {border:2px solid #245c90}
            QListWidget::item {padding:6px}
            QListWidget::item:selected {background:#245c90; color:white}
        """)
        listing.addWidget(self.results)
        split.addWidget(left)
        right = QWidget()
        right.setObjectName("panel")
        layout = QVBoxLayout(right)
        layout.addWidget(self.runner.running)
        self.heading = Heading()
        layout.addWidget(self.heading)
        self.details = QPlainTextEdit()
        self.details.setAccessibleName("Function details")
        self.details.setReadOnly(True)
        self.details.setTabChangesFocus(True)
        self.details.setStyleSheet("""
            QPlainTextEdit {background:white; color:#17324b; padding:8px; border:1px solid #809ab5}
            QPlainTextEdit:focus {border:2px solid #245c90; padding:7px}
        """)
        layout.addWidget(self.details)
        split.addWidget(right)
        split.setSizes([330, 620])
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.activate)
        self.results.currentRowChanged.connect(self.select)
        self.results.itemActivated.connect(self.activate)
        self.results.installEventFilter(self)
        self.search.installEventFilter(self)
        self.load(None)

    def controls(self):
        self.runner.update("target" in (self.current() or {}))

    def message(self, text):
        self.statusBar().showMessage(text)

    def request(self, op, payload, callback):
        job = Request(self.session, op, payload)
        self.pending[job.reply] = (job, callback)
        job.reply.done.connect(self.receive, Qt.ConnectionType.QueuedConnection)
        self.pool.start(job)
        return job

    def receive(self, data, error):
        _, callback = self.pending.pop(self.sender())
        callback(data, error)

    def eventFilter(self, widget, event):
        if event.type() == QEvent.KeyPress and not event.modifiers():
            if widget is self.search:
                if event.key() == Qt.Key_Down and self.entries:
                    self.results.setCurrentRow(0)
                    self.results.setFocus()
                    return True
                if event.key() == Qt.Key_Escape:
                    self.search.clear()
                    return True
            if widget is self.results:
                if event.key() == Qt.Key_Up and self.results.currentRow() <= 0:
                    self.focus_search()
                    return True
                # itemActivated on Return depends on the platform style.
                if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                    self.activate()
                    return True
        return super().eventFilter(widget, event)

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def reload(self):
        selected = (self.current() or {}).get("name") if self.data else self.selected
        focus = self.focusWidget() if self.data else None
        self.load(self.current_module, selected, self.search.text(), focus)

    def up(self):
        if self.parent_module:
            term = self.history.pop(self.parent_module, "")
            self.load(self.parent_module, self.current_module, term)

    def load(self, module, selected=None, term="", focus=None):
        if self.job:
            return
        self.current_module = module
        self.selected = selected
        self.restore_focus = focus
        for widget in (
            self.results,
            self.search,
            self.refresh,
            self.parent_action,
            self.find,
        ):
            widget.setEnabled(False)
        self.data = None
        self.entries = []
        self.results.clear()
        self.search.setText(term)
        self.module.show_name(module or "Reading source…")
        self.heading.show_name("Reading source…")
        self.details.clear()
        self.details.setAccessibleDescription("Reading source…")
        self.setWindowTitle((module or "Library") + " — hug studio")
        self.statusBar().showMessage("Reading source…")
        self.controls()
        self.job = self.request("library", {"module": module}, self.received)

    def received(self, data, error):
        self.job = None
        self.refresh.setEnabled(True)
        if error:
            name = self.current_module or "Library"
            self.parent_module = name.rpartition(".")[0]
            self.parent_action.setEnabled(bool(self.parent_module))
            self.module.show_name(name)
            self.heading.show_name("Could not read this module")
            message = "Refresh to retry."
            if self.parent_module:
                message += " Use Parent module (Alt+Up) to return."
            self.details.setPlainText(f"{name}\n\n{error}\n\n{message}")
            self.details.setAccessibleDescription(
                "Could not read this module. " + message
            )
            self.statusBar().showMessage(message)
            self.details.setFocus()
            return
        self.data = data
        self.current_module = data["module"]
        self.parent_module = data["parent"]
        self.parent_action.setEnabled(bool(self.parent_module))
        self.module.show_name(f"{data['module']} · {ORIGINS[data['kind']]}")
        self.setWindowTitle(data["module"] + " — hug studio")
        self.results.setEnabled(True)
        self.search.setEnabled(True)
        self.find.setEnabled(True)
        self.filter(wanted=self.selected or data["selected"])
        if self.restore_focus in (self.results, self.details) and self.current():
            self.restore_focus.setFocus()
        else:
            self.focus_search()

    def filter(self, *, wanted=None):
        if not self.data:
            return
        text = self.search.text().strip().casefold()
        self.entries = [
            entry
            for entry in self.data["modules"] + self.data["callables"]
            if any(
                text in (entry.get(k) or "").casefold()
                for k in ("name", "doc", "origin", "signature", "stub_signature")
            )
        ]
        with QSignalBlocker(self.results):
            self.results.clear()
            for i, entry in enumerate(self.entries):
                prefix = "" if "target" in entry else "Module · "
                self.results.addItem(prefix + entry["name"])
                if entry["name"] == wanted or (not wanted and text and i == 0):
                    self.results.setCurrentRow(i)
        self.select(self.results.currentRow())
        count = len(self.entries)
        message = "1 result" if count == 1 else f"{count} results"
        if count:
            message += " · Down to browse · Return to open"
        elif text:
            message = "No matches · Escape clears the search"
        self.search.setAccessibleDescription(message)
        self.results.setAccessibleDescription(message)
        self.statusBar().showMessage(message)

    def current(self):
        i = self.results.currentRow()
        return self.entries[i] if 0 <= i < len(self.entries) else None

    def activate(self):
        if not self.entries or self.job:
            return
        if self.results.currentRow() < 0:
            self.results.setCurrentRow(0)
        chosen = self.current()
        if "target" not in chosen:
            self.history[self.current_module] = self.search.text()
            self.load(chosen["name"])
        elif self.results.hasFocus():
            self.details.setFocus()
        else:
            self.results.setFocus()

    def select(self, row):
        if not self.data:
            return
        item = self.entries[row] if row >= 0 else {}
        title = item.get("target", item.get("name", self.data["module"]))
        self.heading.show_name(title)
        self.details.setAccessibleDescription(title)
        content = describe(
            self.data,
            item if "target" in item else None,
            no_matches=not self.entries and bool(self.search.text().strip()),
        )
        self.details.setPlainText(f"{title}\n\n{content}")
        self.controls()

    def closeEvent(self, event):
        if self.runner.busy or (self.runner.process and not self.runner.confirm_stop()):
            event.ignore()
            return
        self.runner.timer.stop()
        if not self.pool.waitForDone(1500):
            self.session.interrupt()
            if not self.pool.waitForDone(1000):
                self.statusBar().showMessage("Waiting for the library reader to stop…")
                event.ignore()
                return
        super().closeEvent(event)


class LibraryRun(NativeRun):
    """Keep the host's existing process monitor, verified link and scoped Stop."""

    def __init__(self, window, menu):
        super().__init__(window, menu)
        self.running = Heading()
        self.running.hide()
        self.web_action.setText("Run web form…")
        self.identity = None

    def update(self, selected):
        idle = not self.busy and not self.process
        self.action.setText("Stop app" if self.process else "Run desktop form…")
        self.action.setEnabled(not self.busy and bool(self.process or selected))
        self.web_action.setEnabled(idle and selected)
        self.link.setEnabled(not self.busy and bool(self.url))

    def choose(self, surface):
        if self.busy:
            return
        if self.process:
            return super().choose(surface)
        call = self.window.current()
        if not call or "target" not in call:
            return
        self.busy = True
        self.failure = None
        self.window.controls()
        dialog = LibraryForm(self.window, call, surface)
        dialog.finished.connect(self.decision)
        dialog.open()

    def decision(self, accepted):
        dialog = self.sender()
        dialog.deleteLater()
        if not (accepted and dialog.approve.isChecked() and dialog.approval):
            self.busy = False
            self.window.controls()
            return
        self.identity = (dialog.surface, dialog.call["target"], dialog.call["origin"])
        self.reviewed_web = ("web", None) if dialog.surface == "web" else None
        self.window.message("Starting the reviewed form…")
        self.window.request(
            "libraryrun", {"approval": dialog.approval, "trust": True}, self.status
        )
        dialog.approval = None

    def status(self, data, error):
        if not error and data.get("running"):
            if self.identity != (data["kind"], data["target"], data["origin"]) or (
                self.process and self.process != data["id"]
            ):
                self.reviewed_web = None
                error = "Could not verify the running form. Check its status before continuing."
            else:
                name = "Desktop" if data["kind"] == "native" else "Web"
                self.running.show_name(f"{name} form running · {data['target']}")
        super().status(data, error)
        self.running.setVisible(bool(self.process))


def _type_choice(name, inferred=None):
    choice = QComboBox()
    choice.setAccessibleName(name + " type")
    if inferred:
        choice.addItem(f"Inferred · {inferred}", None)
    else:
        choice.setPlaceholderText("Choose a type…")
    for value in ("str", "int", "float", "bool"):
        choice.addItem(value, value)
    choice.setCurrentIndex(0 if inferred else -1)
    return choice


class LibraryForm(SourceReview):
    """Collect explicit types, then bind approval to the returned plan."""

    def __init__(self, window, call, surface):
        super().__init__(window)
        self.host = window
        self.catalog = window.data
        self.call = call
        self.surface = surface
        self.approval = None
        self.checking = False
        title = "Desktop" if surface == "native" else "Web"
        self.setWindowTitle(f"{title} form · {call['target']}")
        self.resize(640, 520)
        box = QVBoxLayout(self)
        self.note = label(
            "Choose a scalar type for each unknown input. Suggestions are only hints. Review the source before starting this form."
        )
        box.addWidget(self.note)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFocusPolicy(Qt.NoFocus)
        panel = QWidget()
        self.scroll.setWidget(panel)
        box.addWidget(self.scroll)
        self.form = QFormLayout(panel)
        self.form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.choices = {}
        self.manual = []
        self.form.addRow(label(call["target"], True))
        for text in call["warnings"]:
            self.form.addRow(label(text))
        hints = {
            item["name"]: item["annotation"]
            for item in call["suggestions"]
            if not item["conflict"]
        }
        for field in call["fields"]:
            key = field["name"]
            if field["type"]:
                self.form.addRow(key, label("Declared · " + field["type"]))
            else:
                choice = self.choices[key] = _type_choice(key, field["inferred_type"])
                self.form.addRow(key, choice)
                if field["stub_type"]:
                    self.form.addRow("", label("Stub · " + field["stub_type"]))
                elif key in hints:
                    self.form.addRow("", label("Suggestion · " + hints[key]))
            if field["default"] is not None:
                self.form.addRow("", label("Default · " + field["default"]))
        if call["evidence"] == "unverified":
            self.form.addRow(
                label(
                    "Enter each Python input name and type. For no inputs, remove the empty row. The worker checks the live signature after import."
                )
            )
            row = QHBoxLayout()
            self.add = QPushButton("Add input")
            self.remove = QPushButton("Remove last input")
            for button, slot in (
                (self.add, self.add_input),
                (self.remove, self.remove_input),
            ):
                button.setAutoDefault(False)
                button.clicked.connect(slot)
                row.addWidget(button)
            self.form.addRow(row)
            self.add_input()

        self.summary = QPlainTextEdit()
        self.summary.setAccessibleName("Library run review")
        self.summary.setReadOnly(True)
        self.summary.setTabChangesFocus(True)
        self.summary.hide()
        box.addWidget(self.summary)
        self.approve.setText("I trust this function, its library and imports.")
        box.addWidget(self.approve)
        self.problem = label("")
        box.addWidget(self.problem)
        self.start = self.buttons.button(BUTTON.Save)
        self.start.setText("Start " + title.lower() + " form")
        self.approve.toggled.connect(self.start.setEnabled)
        self.review = self.buttons.addButton(
            "Review launch", QDialogButtonBox.ActionRole
        )
        self.review.clicked.connect(self.propose)
        self.back = self.buttons.addButton(
            "Back to inputs", QDialogButtonBox.ActionRole
        )
        self.back.clicked.connect(self.inputs)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        for button in self.buttons.buttons():
            button.setAutoDefault(False)
        self.buttons.button(BUTTON.Cancel).setDefault(True)
        box.addWidget(self.buttons)
        self.inputs()

    def add_input(self):
        name = QLineEdit()
        name.setPlaceholderText("Python name")
        title = f"Input {len(self.manual) + 1}"
        name.setAccessibleName(title + " name")
        choice = _type_choice(title)
        pair = QHBoxLayout()
        pair.addWidget(name)
        pair.addWidget(choice)
        self.form.addRow(title, pair)
        self.manual.append((name, choice))
        self.remove.setEnabled(True)
        name.setFocus()

    def remove_input(self):
        if self.manual:
            self.manual.pop()
            self.form.removeRow(self.form.rowCount() - 1)
            self.remove.setEnabled(bool(self.manual))
            self.add.setFocus()

    def inputs(self):
        self.approval = None
        self.approve.setChecked(False)
        self.start.setEnabled(False)
        self.problem.clear()
        self.summary.clear()
        for widget in self.start, self.approve, self.summary, self.back:
            widget.hide()
        for widget in self.note, self.scroll, self.review:
            widget.show()
        if self.manual:
            self.manual[0][0].setFocus()
        else:
            next(iter(self.choices.values()), self.review).setFocus()

    def propose(self):
        if self.checking:
            return
        types = {}
        for key, choice in self.choices.items():
            if choice.currentIndex() < 0:
                self.problem.setText(f"Choose a type for {key}.")
                choice.setFocus()
                return
            if choice.currentData():
                types[key] = choice.currentData()
        for name, choice in self.manual:
            key = name.text().strip()
            if not key or key in types:
                self.problem.setText("Give each input a distinct name.")
                name.setFocus()
                return
            if not choice.currentData():
                self.problem.setText("Choose a type for each input.")
                choice.setFocus()
                return
            types[key] = choice.currentData()
        self.types = types
        self.problem.setText("Checking the saved definition…")
        self.checking = True
        self.setEnabled(False)
        self.host.request(
            "libraryreview",
            {
                "module": self.catalog["module"],
                "name": self.call["name"],
                "revision": self.catalog["revision"],
                "surface": self.surface,
                "types": types,
            },
            self.reviewed,
        )

    def reviewed(self, data, error):
        self.checking = False
        self.setEnabled(True)
        if error:
            self.problem.setText(error)
            self.review.setFocus()
            return
        if (
            data["kind"] != self.surface
            or data["target"] != self.call["target"]
            or data["origin"] != self.call["origin"]
            or data["types"] != self.types
            or data["source"] != self.catalog["kind"]
        ):
            self.problem.setText("Refresh the library before starting this form.")
            return
        self.problem.clear()
        self.approval = data["approval"]
        scope = (
            "The form listens on 127.0.0.1. Other local users and programs can reach it."
            if self.surface == "web"
            else "Opens a desktop form."
        )
        lines = [
            f"{ORIGINS[data['source']]} · {data['target']}",
            f"Defined by {data['origin']}",
            data["review"],
            scope,
            *self.call["warnings"],
        ]
        for field in self.call["fields"]:
            name = field["name"]
            if name not in data["types"]:
                ty = field["type"] or f"inferred {field['inferred_type']}"
                lines.append(f"{name} · {ty}")
            if field["default"] is not None:
                lines.append(f"{name} default · {field['default']}")
        for name, ty in data["types"].items():
            lines.append(f"{name} · {ty} · this run only")
        self.summary.setPlainText("\n\n".join(lines))
        for widget in self.note, self.scroll, self.review:
            widget.hide()
        for widget in self.start, self.approve, self.summary, self.back:
            widget.show()
        self.summary.setFocus()

    def reject(self):
        if not self.checking:
            super().reject()
