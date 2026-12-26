"""Browse a library statically. Review one explicit function before any import."""

from PySide6.QtCore import QEvent, QMimeData, QSignalBlocker, Qt, QThreadPool
from PySide6.QtGui import QDrag, QKeySequence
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
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .canvas import PagePreviews
from .desktop import BUTTON, STYLE, NativeRun, Request, SourceReview, label
from .new_page import PageFields, _row

ORIGINS = {
    "project": "Project",
    "stdlib": "Standard library",
    "installed": "Installed package",
}
SCALARS = ("str", "int", "float", "bool")


def _observed(field):
    requirement = "Required" if field["required"] else "Optional"
    binding = field["binding"].replace("_", " ")
    annotation = field["annotation"] or "No scalar annotation"
    return f"{binding} · {requirement} · {annotation}"


def describe(catalog, call, *, no_matches=False, inspection=None):
    intro = (
        "Observed signature · One trusted import. Running or saving needs a separate review."
        if inspection
        else "Static inspection · Browsing does not run library code."
    )
    lines = [intro, *catalog["warnings"]]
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

    evidence = "initially unverified" if inspection else call["evidence"]
    lines.append(f"Defined by {call['origin']} · {evidence}")
    if inspection:
        if not inspection["fields"]:
            lines.append("No inputs.")
        for field in inspection["fields"]:
            lines.append(field["name"] + " · " + _observed(field))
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


class LibraryResults(QListWidget):
    """A local gesture carries no source, callable name or authority."""

    mime = "application/x-hug-studio-function"
    dragging = None

    def startDrag(self, actions):
        if not self.currentItem():
            return
        self.dragging = self.currentItem()
        drag = QDrag(self)
        marker = QMimeData()
        marker.setData(self.mime, b"")
        drag.setMimeData(marker)
        try:
            drag.exec(Qt.CopyAction)
        finally:
            self.dragging = None
            drag.deleteLater()


class PageDrop(QPushButton):
    def __init__(self, results):
        super().__init__("Add to page…")
        self.results = results
        self.setAcceptDrops(True)
        self.setShortcut("Ctrl+I")

    def accepts(self, event):
        source = self.results
        return (
            self.isEnabled()
            and event.source() is source
            and source.dragging is not None
            and source.dragging is source.currentItem()
            and event.mimeData().hasFormat(source.mime)
        )

    def dragEnterEvent(self, event):
        if self.accepts(event):
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self.accepts(event):
            event.acceptProposedAction()
            self.click()


def _page_help(call, inspection):
    if "target" not in call:
        return "Select a function to add it to a page."
    if call["evidence"] == "unverified" and not inspection:
        return "Compiled member. Inspect the signature of a trusted standard library or installed function before adding it to a page."
    if call["evidence"] == "stub":
        return "Adding to a page needs a definition. A type stub alone cannot be saved."
    if not 1 <= len((inspection or call)["fields"]) <= 32:
        return "Adding to a page needs between 1 and 32 scalar inputs."
    if any(f["type"] and f["type"] not in SCALARS for f in call["fields"]):
        return "Saved library forms accept str, int, float and bool inputs only."
    return ""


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
        self.composing = False
        self.inspecting = False
        self.inspection = None
        self.reverse = None
        self.redo = False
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
        search_label = QLabel("&Search this module")
        search_label.setBuddy(self.search)
        listing.addWidget(search_label)
        listing.addWidget(self.search)
        self.results = LibraryResults()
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
        self.page_hint = label("")
        layout.addWidget(self.page_hint)
        actions = QHBoxLayout()
        self.inspect = QPushButton("Inspect signature…")
        self.inspect.clicked.connect(lambda: self.inspect_signature())
        actions.addWidget(self.inspect)
        self.add_page = PageDrop(self.results)
        self.add_page.clicked.connect(self.compose)
        self.undo_page = QPushButton("Undo page change")
        self.undo_page.clicked.connect(lambda: self.compose(True))
        actions.addWidget(self.add_page)
        actions.addWidget(self.undo_page)
        layout.addLayout(actions)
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
        call = self.current() or {}
        self.runner.update(
            not self.composing and not self.inspecting and "target" in call
        )
        idle = not (
            self.composing
            or self.inspecting
            or self.runner.busy
            or self.runner.process
            or self.job
        )
        inspectable = self.inspectable()
        self.inspect.setVisible(inspectable)
        self.inspect.setEnabled(idle and inspectable)
        reason = _page_help(call, self.inspection)
        if self.runner.process:
            reason = "Stop the running form before changing a page."
        hint = reason or "Drag this function onto Add to page, or press Ctrl+I."
        self.page_hint.setText(hint)
        self.add_page.setAccessibleDescription(hint)
        self.add_page.setEnabled(idle and not reason)
        self.results.setDragEnabled(self.add_page.isEnabled())
        self.undo_page.setVisible(bool(self.reverse))
        self.undo_page.setEnabled(idle and bool(self.reverse))
        self.undo_page.setText("Redo page change" if self.redo else "Undo page change")

    def inspectable(self):
        call = self.current() or {}
        return (
            not self.inspection
            and call.get("evidence") == "unverified"
            and self.data["kind"] in {"stdlib", "installed"}
            and call["origin"] == call["target"]
        )

    def inspect_signature(self, run=None):
        if (
            self.inspecting
            or not self.inspectable()
            or (not run and not self.inspect.isEnabled())
        ):
            return
        self.inspecting = True
        self.controls()
        dialog = SignatureReview(self, run)
        dialog.finished.connect(self.inspected)
        dialog.open()
        dialog.load()

    def inspected(self, accepted):
        dialog = self.sender()
        self.inspecting = False
        if accepted and dialog.result_data:
            self.inspection = dialog.result_data
            self.select(self.results.currentRow())
            if dialog.run_form:
                dialog.run_form.use_observed()
            else:
                self.details.setFocus()
            self.message(
                "Signature inspected. Choose a type for every input before running or saving."
            )
        else:
            self.controls()
        dialog.deleteLater()

    def compose(self, undo=False):
        if not (self.undo_page if undo else self.add_page).isEnabled():
            return
        self.composing = True
        self.controls()
        dialog = PageForm(self, undo)
        dialog.finished.connect(self.composed)
        dialog.open()
        dialog.load()

    def composed(self, accepted):
        dialog = self.sender()
        self.composing = False
        if accepted and dialog.saved:
            saved = dialog.saved
            self.reverse = saved["reverse"]
            self.redo = dialog.undo and not self.redo
            action = ("Undid" if self.redo else "Redid") if dialog.undo else "Saved"
            self.message(
                f"{action} change to {saved['file']} · {saved['page']}. No app ran."
            )
        self.controls()
        (self.undo_page if dialog.undo else self.results).setFocus()
        dialog.deleteLater()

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
        self.inspection = None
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
        if self.inspection and self.inspection["target"] != item.get("target"):
            self.inspection = None
        title = item.get("target", item.get("name", self.data["module"]))
        self.heading.show_name(title)
        self.details.setAccessibleDescription(title)
        content = describe(
            self.data,
            item if "target" in item else None,
            no_matches=not self.entries and bool(self.search.text().strip()),
            inspection=self.inspection,
        )
        self.details.setPlainText(f"{title}\n\n{content}")
        self.controls()

    def closeEvent(self, event):
        if (
            self.composing
            or self.inspecting
            or self.runner.busy
            or (self.runner.process and not self.runner.confirm_stop())
        ):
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


class SignatureReview(SourceReview):
    """Require a fresh approval for one import and signature check."""

    def __init__(self, host, run_form):
        super().__init__(run_form or host)
        self.host = host
        self.run_form = run_form
        self.call = host.current()
        self.catalog = host.data
        self.approval = self.result_data = None
        self.checking = False
        self.setWindowTitle("Inspect signature")
        self.resize(560, 350)
        box = QVBoxLayout(self)
        self.summary = QPlainTextEdit()
        self.summary.setAccessibleName("Signature inspection review")
        self.summary.setReadOnly(True)
        self.summary.setTabChangesFocus(True)
        box.addWidget(self.summary)
        self.approve.setText("I trust this library for one import and signature check.")
        self.approve.setEnabled(False)
        box.addWidget(self.approve)
        self.problem = label("Checking the selected library…")
        box.addWidget(self.problem)
        self.inspect = self.buttons.button(BUTTON.Save)
        self.inspect.setText("Trust and inspect")
        self.inspect.setEnabled(False)
        self.approve.toggled.connect(self.inspect.setEnabled)
        self.buttons.accepted.connect(self.confirm)
        self.buttons.rejected.connect(self.reject)
        for button in self.buttons.buttons():
            button.setAutoDefault(False)
        self.buttons.button(BUTTON.Cancel).setDefault(True)
        box.addWidget(self.buttons)

    def load(self):
        self.checking = True
        self.host.request(
            "libraryinspectreview",
            {
                "module": self.catalog["module"],
                "revision": self.catalog["revision"],
                "name": self.call["name"],
            },
            self.received,
        )

    def received(self, data, error):
        self.checking = False
        self.buttons.button(BUTTON.Cancel).setEnabled(True)
        if not error and (
            self.host.data is not self.catalog
            or self.host.current() is not self.call
            or data["source"] != self.catalog["kind"]
            or data["target"] != self.call["target"]
            or data["origin"] != self.call["origin"]
        ):
            error = "The selection changed. Refresh the library before inspecting."
        if error:
            self.problem.setText(error)
            self.buttons.button(BUTTON.Cancel).setFocus()
            return
        if "approval" in data:
            self.approval = data["approval"]
            self.summary.setPlainText(
                f"{ORIGINS[data['source']]} · {data['target']}\nDefined by {data['origin']}\n\n"
                + data["review"]
            )
            self.problem.clear()
            self.approve.setEnabled(True)
            self.summary.setFocus()
        else:
            self.result_data = data
            self.accept()

    def confirm(self):
        if self.checking or not self.approval or not self.approve.isChecked():
            return
        approval, self.approval = self.approval, None
        self.approve.setChecked(False)
        self.approve.setEnabled(False)
        if self.host.data is not self.catalog or self.host.current() is not self.call:
            self.received(
                None, "The selection changed. Refresh the library before inspecting."
            )
            return
        self.buttons.button(BUTTON.Cancel).setEnabled(False)
        self.problem.setText(
            "Importing in a separate Python process. Wait for inspection to finish…"
        )
        self.checking = True
        self.host.request(
            "libraryinspect", {"approval": approval, "trust": True}, self.received
        )

    def reject(self):
        if not self.checking:
            self.approval = None
            super().reject()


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


def _type_choice(name, inferred=None, declared=None):
    choice = QComboBox()
    choice.setAccessibleName(name + " type")
    if inferred:
        choice.addItem(f"Inferred · {inferred}", None)
    else:
        choice.setPlaceholderText("Choose a type…")
    for value in (declared,) if declared else SCALARS:
        choice.addItem(value, value)
    choice.setCurrentIndex(0 if inferred else -1)
    return choice


def _inputs(form, call, *, confirm=False, inspection=None):
    choices = {}
    form.addRow(label(call["target"], True))
    if inspection:
        form.addRow(label("Observed signature · Confirm each input type."))
        for field in inspection["fields"]:
            key = field["name"]
            choice = choices[key] = _type_choice(key, declared=field["annotation"])
            form.addRow(key, choice)
            form.addRow("", label(_observed(field)))
        return choices
    for text in call["warnings"]:
        form.addRow(label(text))
    hints = {
        item["name"]: item["annotation"]
        for item in call["suggestions"]
        if not item["conflict"]
    }
    for field in call["fields"]:
        key = field["name"]
        declared = field["type"]
        inferred = field["inferred_type"]
        if declared and not confirm:
            form.addRow(key, label("Declared · " + declared))
        else:
            choice = choices[key] = _type_choice(
                key, None if confirm else inferred, declared
            )
            form.addRow(key, choice)
            notes = []
            if declared:
                notes.append("Declared · " + declared)
            if inferred and confirm:
                notes.append("Inferred · " + inferred)
            if field["stub_type"]:
                notes.append("Stub · " + field["stub_type"])
            elif not declared and key in hints:
                notes.append("Suggestion · " + hints[key])
            if notes:
                form.addRow("", label("   ".join(notes)))
        if field["default"] is not None:
            form.addRow("", label("Default · " + field["default"]))
    return choices


def _types(choices, problem):
    types = {}
    for key, choice in choices.items():
        if choice.currentIndex() < 0:
            problem.setText(f"Choose a type for {key}.")
            choice.setFocus()
            return None
        if choice.currentData():
            types[key] = choice.currentData()
    return types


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
        self.choices = _inputs(self.form, call, inspection=window.inspection)
        self.manual = []
        if call["evidence"] == "unverified" and not window.inspection:
            if window.inspectable():
                self.inspect = QPushButton("Inspect signature…")
                self.inspect.setAutoDefault(False)
                self.inspect.clicked.connect(self.inspect_signature)
                self.form.addRow(self.inspect)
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

    def inspect_signature(self):
        if any(name.text() or choice.currentData() for name, choice in self.manual):
            self.problem.setText(
                "Clear your manual inputs first. Inspection replaces those rows with observed names."
            )
            return
        self.problem.clear()
        self.host.inspect_signature(self)

    def use_observed(self):
        self.scroll.hide()
        self.manual.clear()
        while self.form.rowCount():
            self.form.removeRow(0)
        self.choices = _inputs(self.form, self.call, inspection=self.host.inspection)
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
        types = _types(self.choices, self.problem)
        if types is None:
            return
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
        if self.host.inspection:
            for field in self.host.inspection["fields"]:
                lines.append(f"Observed {field['name']} · {_observed(field)}")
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


class PageForm(SourceReview):
    """Review a library placement or its one-step reversal without importing."""

    def __init__(self, host, undo):
        super().__init__(host)
        self.host = host
        self.undo = undo
        self.op = "libraryundo" if undo else "libraryform"
        if undo:
            self.draft = {"token": host.reverse}
        else:
            self.call = host.current()
            self.draft = {
                "module": host.data["module"],
                "revision": host.data["revision"],
                "name": self.call["name"],
            }
            if host.inspection:
                self.draft["inspection"] = host.inspection["inspection"]
        self.digest = self.saved = None
        self.checking = False
        direction = "Redo" if host.redo else "Undo"
        self.setWindowTitle(direction + " page change" if undo else "Add to page")
        self.resize(680, 655)
        box = QVBoxLayout(self)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFocusPolicy(Qt.NoFocus)
        box.addWidget(self.scroll)
        self.tabs = QTabWidget()
        self.summary = QPlainTextEdit()
        self.summary.setAccessibleName("Access, effects and Python diff")
        self.summary.setReadOnly(True)
        self.summary.setTabChangesFocus(True)
        self.tabs.addTab(self.summary, "&Review and diff")
        box.addWidget(self.tabs)
        self.approve.setText(
            "I reviewed the Python change, imports, access and effects."
        )
        box.addWidget(self.approve)
        self.problem = label("")
        box.addWidget(self.problem)
        self.review = self.buttons.addButton(
            "Review page change", QDialogButtonBox.ActionRole
        )
        self.review.clicked.connect(self.propose)
        self.back = self.buttons.addButton("Back to form", QDialogButtonBox.ActionRole)
        self.back.clicked.connect(self.edit)
        self.save = self.buttons.button(BUTTON.Save)
        self.save.setText("Save " + direction.lower() if undo else "Save page")
        self.approve.toggled.connect(self.save.setEnabled)
        self.buttons.accepted.connect(self.commit)
        self.buttons.rejected.connect(self.reject)
        for button in self.buttons.buttons():
            button.setAutoDefault(False)
        box.addWidget(self.buttons)
        self.scroll.hide()
        self.review.hide()
        self.show_review(False)

    def load(self):
        if self.undo:
            self.request(self.op, self.draft, self.reviewed)
        else:
            self.request("librarypages", {}, self.editor)

    def request(self, op, payload, callback):
        self.checking = True
        self.setEnabled(False)
        self.problem.setText(
            "Saving…" if payload.get("acknowledged") else "Checking source…"
        )

        def received(data, error):
            self.checking = False
            self.setEnabled(True)
            self.problem.setText(error or "")
            if error:
                if self.digest:
                    self.digest = None
                    self.approve.setChecked(False)
                    self.approve.setEnabled(False)
                if self.review.isVisible():
                    self.review.setFocus()
                elif self.back.isVisible():
                    self.back.setFocus()
                else:
                    self.buttons.button(BUTTON.Cancel).setFocus()
                return
            callback(data)

        self.host.request(op, payload, received)

    def editor(self, data):
        call = self.call
        panel = QWidget()
        panel.setObjectName("panel")
        self.scroll.setWidget(panel)
        self.form = form = QFormLayout(panel)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.destination = _row(form, "&Destination", QComboBox())
        self.destination.setPlaceholderText("Choose a page…")
        self.destination.addItem("New page · Public", "new")
        for page in data["pages"]:
            access = "Guarded" if page["guarded"] else "Public"
            title = f"{page['path']} · {page['page']} · {page['route']} · {access}"
            self.destination.addItem(title, page)
        self.destination.setCurrentIndex(-1)
        self.placement = _row(form, "&Placement", QComboBox())
        self.placement.setPlaceholderText("Choose a position…")
        self.page = PageFields(form)
        self.page.heading.clear()
        self.access = label("")
        form.addRow(self.access)
        self.action = _row(form, "&Action name", QLineEdit(call["name"] + "_action"))
        self.binding = _row(form, "Form &name", QLineEdit(call["name"] + "_form"))
        self.button = _row(form, "Button &text", QLineEdit())
        self.button.setPlaceholderText("Optional")
        form.addRow(
            label(
                "Confirm each input type. The saved form asks for every value, even if Python has a default."
            )
        )
        self.choices = _inputs(
            form, call, confirm=True, inspection=self.host.inspection
        )
        self.destination.currentIndexChanged.connect(self.choose)
        self.choose()
        self.edit()

    def choose(self):
        page = self.destination.currentData()
        self.placement.clear()
        insert = isinstance(page, dict)
        if insert:
            for place in page["placements"]:
                self.placement.addItem(place["label"], place)
            self.placement.setCurrentIndex(-1)
        self.form.setRowVisible(self.placement, insert)
        for field in (
            self.page.heading,
            self.page.path,
            self.page.name,
            self.page.route,
        ):
            self.form.setRowVisible(field, page == "new")
        if not page:
            text = "Choose where this form will appear. Saving changes Python without starting the app."
        elif insert and page["guarded"]:
            text = "Guarded page. Check who the provider admits. The library function receives no account."
        else:
            text = "Public page. Anyone reaching it can submit the form and see its result."
        self.access.setText(text)

    def show_review(self, visible):
        self.approve.setChecked(False)
        self.approve.setEnabled(visible)
        self.save.setEnabled(False)
        # Return in a text input may request a review. It must never discard
        # a draft or submit an acknowledged change through a default button.
        self.review.setDefault(not visible and not self.undo)
        for widget in self.tabs, self.save, self.approve:
            widget.setVisible(visible)
        self.back.setVisible(visible and not self.undo)
        self.save.setDefault(False)

    def edit(self):
        self.digest = None
        self.show_review(False)
        self.problem.clear()
        self.summary.clear()
        if self.tabs.count() > 1:
            self.tabs.widget(1).deleteLater()
            self.tabs.removeTab(1)
        self.scroll.show()
        self.review.show()
        self.destination.setFocus()

    def propose(self):
        page = self.destination.currentData()
        if not page:
            self.problem.setText("Choose a destination.")
            self.destination.setFocus()
            return
        if page == "new":
            if error := self.page.problem(set()):
                self.problem.setText(error)
                self.page.heading.setFocus()
                return
            fields = self.page.payload()
            destination = {
                "kind": "new",
                "path": fields["path"],
                "page": fields["name"],
                "title": fields["heading"],
                "route": fields["route"],
            }
        else:
            place = self.placement.currentData()
            if place is None:
                self.problem.setText("Choose a position on the page.")
                self.placement.setFocus()
                return
            destination = {
                "kind": "insert",
                "path": page["path"],
                "page": page["page"],
                "parent": place["parent"],
                "index": place["index"],
            }
        types = _types(self.choices, self.problem)
        if types is None:
            return
        self.route = destination["route"] if page == "new" else page["route"]
        self.guarded = False if page == "new" else page["guarded"]
        self.draft.update(
            types=types,
            destination=destination,
            action=self.action.text().strip(),
            binding=self.binding.text().strip(),
        )
        if self.button.text().strip():
            self.draft["button"] = self.button.text()
        else:
            self.draft.pop("button", None)
        self.request(self.op, self.draft | {"mode": "review"}, self.reviewed)

    def reviewed(self, data):
        if not self.undo:
            destination = self.draft["destination"]
            if (
                data["file"] != destination["path"]
                or data["page"] != destination["page"]
                or data["layout"]["route"] != self.route
                or data.get("guarded") is not self.guarded
            ):
                self.problem.setText(
                    "The destination, route or access changed. Cancel and open Add to page again to review the current choices."
                )
                self.destination.setFocus()
                return
        self.scroll.hide()
        self.review.hide()
        self.summary.setPlainText(
            f"{data['file']} · {data['page']}\n\n"
            + "\n\n".join(data["review"])
            + "\n\n"
            + data["diff"]
        )
        if not self.undo:
            preview = {
                "page": data["layout"],
                "site": data["site"],
                "sections": data["sections"],
            }
            self.tabs.addTab(PagePreviews(preview), "Disabled &preview")
        self.tabs.setCurrentIndex(0)
        self.digest = data["digest"]
        self.show_review(True)
        self.summary.setFocus()

    def commit(self):
        if self.checking or not self.digest or not self.approve.isChecked():
            return
        payload = self.draft | {"digest": self.digest, "acknowledged": True}
        if not self.undo:
            payload["mode"] = "save"
        self.request(self.op, payload, self.committed)

    def committed(self, data):
        self.saved = data
        self.accept()

    def reject(self):
        if not self.checking:
            super().reject()
