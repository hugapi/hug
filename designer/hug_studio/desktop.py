"""Native hug studio. All source reads, validation and writes go through Rust."""

from __future__ import annotations

from functools import partial

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QFontDatabase, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .canvas import Canvas
from .session import Draft, Session, StudioError

ROLE = Qt.ItemDataRole.UserRole
BUTTON = QDialogButtonBox.StandardButton
STYLE = """
QMainWindow, QSplitter {background:#e4edf6}
QToolBar {background:#eaf4ff; spacing:8px; padding:9px; border:0}
QToolButton {padding:6px 11px; border-radius:5px; color:#19456c}
QToolButton:disabled {color:#637789}
QToolButton:hover,QToolButton:focus {background:#cce3fa}
QLabel#wordmark {font-size:20px; padding:0 12px; color:#245c90}
QWidget#panel {background:white; color:#17324b}
QWidget#panel QLabel {color:#17324b}
QLabel#heading {font-size:16px; font-weight:600; padding:8px 0}
QWidget#panel QLineEdit, QWidget#panel QComboBox {background:white; color:#17324b; border:1px solid #809ab5; border-radius:5px; padding:6px}
QWidget#panel QLineEdit:focus, QWidget#panel QComboBox:focus {border:2px solid #245c90; padding:5px}
QTreeWidget {background:white; color:#17324b; border:0; outline:0}
QTreeWidget::item {padding:6px 3px}
QTreeWidget::item:selected {background:#dcecff; color:#163e65}
QTreeWidget::item:focus {border:2px solid #245c90}
QStatusBar {background:#f2f7fc; color:#17324b; padding:5px}
"""


def label(text, heading=False):
    item = QLabel()
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setText(text)
    item.setWordWrap(True)
    if heading:
        item.setObjectName("heading")
    return item


def panel():
    widget = QWidget()
    widget.setObjectName("panel")
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(16, 12, 16, 12)
    return widget, layout


class Reply(QObject):
    done = Signal(object, object)


class Request(QRunnable):
    def __init__(self, session, op, payload):
        super().__init__()
        self.session = session
        self.op = op
        self.payload = payload
        self.reply = Reply()

    def run(self):
        try:
            result = self.session.request(self.op, **self.payload)
        except StudioError as exc:
            self.reply.done.emit(None, str(exc))
        else:
            self.reply.done.emit(result, None)


class NativeRun(QObject):
    """Approve one saved selection and supervise only its own process."""

    def __init__(self, window, menu):
        super().__init__(window)
        self.window = window
        self.action = menu.addAction("Run app")
        self.action.setShortcut("Ctrl+Return")
        window.toolbar.addAction(self.action)
        self.action.triggered.connect(self.choose)
        self.process = None
        self.failure = None
        self.busy = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.setInterval(1000)

    def update(self, clean):
        self.action.setText("Stop app" if self.process else "Run app")
        self.action.setEnabled(
            not self.busy
            and (
                self.process is not None
                or (
                    clean
                    and self.window.target is not None
                    and not self.window.conflict
                )
            )
        )

    def choose(self):
        w = self.window
        if self.process:
            if self.confirm_stop():
                self.busy = True
                w.controls()
                w.request("stop", {"id": self.process}, self.status)
            return
        self.busy = True
        self.failure = None
        w.controls()
        token = w.generation
        selection = {"target": w.target, "revision": w.draft.opened["revision"]}

        def review(data, error):
            if (
                error
                or token != w.generation
                or w.conflict
                or data.get("kind") != "native"
            ):
                self.busy = False
                w.controls()
                w.message(
                    error or "Select a current saved native target before running."
                )
                return
            dialog = QDialog(w)
            dialog.setWindowTitle("Run saved Python")
            dialog.setMinimumWidth(460)
            box = QVBoxLayout(dialog)
            box.addWidget(label(f"{data['file']} · {data['name']}", True))
            if data.get("sign_in"):
                box.addWidget(
                    label(
                        "The root page requests sign-in. The Python provider checks access."
                    )
                )
            box.addWidget(
                label(
                    "Running imports the saved module and its dependencies with your account’s permissions. This can change files, contact services or expose data. Review the project first. Changes made later require a restart."
                )
            )
            consent = QCheckBox("I trust this project and its imports.")
            box.addWidget(consent)
            buttons = QDialogButtonBox(BUTTON.Cancel)
            start = buttons.addButton("Run app", QDialogButtonBox.ButtonRole.AcceptRole)
            start.setEnabled(False)
            consent.toggled.connect(start.setEnabled)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            buttons.button(BUTTON.Cancel).setDefault(True)
            box.addWidget(buttons)

            def decide(result):
                dialog.deleteLater()
                if result and consent.isChecked() and token == w.generation:
                    w.request(
                        "run",
                        selection | {"approval": data["approval"], "trust": True},
                        self.status,
                    )
                else:
                    self.busy = False
                    w.controls()

            dialog.finished.connect(decide)
            dialog.open()

        w.request("runreview", selection, review)

    def confirm_stop(self):
        return (
            QMessageBox.question(
                self.window,
                "Stop application?",
                "Stopping can force the application to quit and interrupt writes. Check pending work before continuing.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            == QMessageBox.StandardButton.Yes
        )

    def poll(self):
        if self.process and not self.busy and not self.window.pending:
            self.window.request("runstatus", {}, self.status)

    def status(self, data, error):
        w = self.window
        self.busy = False
        if error:
            self.failure = error
            w.message(error)
            if self.process:
                self.timer.start()
        elif data.get("running"):
            if not self.process:
                w.message(
                    "Application process started. Check its window for readiness."
                )
            self.process = data["id"]
            self.timer.start()
        else:
            self.timer.stop()
            self.process = None
            w.message(self.failure or "Application process stopped.")
        w.controls()


class Studio(QMainWindow):
    """One local project. Serialize work without blocking Qt's event loop."""

    def __init__(self, session):
        super().__init__()
        self.session = session
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.pending = {}
        self.generation = 0
        self.checking = False
        self.saving = False
        self.conflict = False
        self.draft = None
        self.projected = {}
        self.target = None
        self.selection = None
        self.targets = []
        self.created = None
        self.function_token = None
        self.ready = False
        self.loading = False
        self.setWindowTitle("hug studio")
        self.resize(1180, 760)
        self.setStyleSheet(STYLE)
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.timeout.connect(self.preview)
        self.watch = QTimer(self)
        self.watch.timeout.connect(self.poll)
        self.watch.start(1100)
        self.toolbar = QToolBar("Design")
        self.toolbar.setMovable(False)
        self.addToolBar(self.toolbar)
        wordmark = QLabel("<b>hug</b> studio")
        wordmark.setObjectName("wordmark")
        self.toolbar.addWidget(wordmark)
        file = self.menuBar().addMenu("&File")
        edit = self.menuBar().addMenu("&Edit")

        def action(menu, title, shortcut, callback):
            item = QAction(title, self)
            item.setShortcut(shortcut)
            item.triggered.connect(lambda: callback())
            menu.addAction(item)
            self.toolbar.addAction(item)
            return item

        keys = QKeySequence.StandardKey
        self.choose_action = action(file, "Open", keys.Open, self.choose)
        self.new_action = action(file, "New page", keys.New, self.new_page)
        self.function_action = action(
            file, "New function", "Ctrl+Shift+N", self.new_function
        )
        self.reverse_function = file.addAction("Undo function creation")
        self.reverse_function.triggered.connect(
            lambda: self.page_review("reverse", {"token": self.function_token})
        )
        self.source_action = action(file, "Python source", "F4", self.source)
        self.recovery_action = file.addAction("Recovery")
        self.recovery_action.triggered.connect(self.recovery)
        self.reverse_action = file.addAction("Undo page creation")
        self.reverse_action.triggered.connect(
            lambda: self.page_review("history", {"target": self.created})
        )
        self.reload_action = action(file, "Reload", keys.Refresh, self.reload)
        self.undo_action = action(edit, "Undo", keys.Undo, lambda: self.history("undo"))
        self.redo_action = action(edit, "Redo", keys.Redo, lambda: self.history("redo"))
        self.reset_action = action(
            edit, "Reset", "Ctrl+Shift+Backspace", lambda: self.history("reset")
        )
        self.review_action = action(file, "Review changes", keys.Save, self.review)
        self.runner = NativeRun(self, file)
        file.addSeparator()
        file.addAction("Close", self.close, QKeySequence(keys.Close))
        split = QSplitter()
        self.setCentralWidget(split)
        left, layout = panel()
        layout.addWidget(label("Layers", True))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search layers")
        self.search.setAccessibleName("Search layers")
        self.search.textChanged.connect(self.filter_layers)
        layout.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setAccessibleName("Layers")
        self.tree.setHeaderHidden(True)
        self.tree.currentItemChanged.connect(self.chosen)
        layout.addWidget(self.tree)
        split.addWidget(left)
        self.canvas = Canvas()
        self.canvas.selected.connect(self.select)
        split.addWidget(self.canvas)
        self.inspector = QScrollArea()
        self.inspector.setWidgetResizable(True)
        self.inspector.setAccessibleName("Properties")
        split.addWidget(self.inspector)
        split.setSizes([245, 635, 300])
        split.setStretchFactor(1, 1)
        self.rows = {}
        self.controls()
        self.statusBar().showMessage("Reading project…")
        self.request("project", {}, self.catalog)

    def request(self, op, payload, callback):
        job = Request(self.session, op, payload)
        self.pending[job.reply] = (job, callback)
        job.reply.done.connect(self.receive, Qt.ConnectionType.QueuedConnection)
        self.pool.start(job)

    def receive(self, result, error):
        _, callback = self.pending.pop(self.sender())
        callback(result, error)

    def message(self, text):
        self.statusBar().showMessage(text)

    def controls(self):
        editable = bool(
            self.draft
            and not self.saving
            and not self.loading
            and not self.conflict
            and self.editable()
        )
        self.review_action.setEnabled(editable and self.draft.dirty)
        self.undo_action.setEnabled(editable and self.draft.can_undo)
        self.redo_action.setEnabled(editable and self.draft.can_redo)
        self.reset_action.setEnabled(
            editable
            and bool(
                self.draft.overrides.get("edits")
                if self.draft.opened.get("page")
                else self.draft.overrides
            )
        )
        idle = self.ready and not self.saving and not self.loading
        clean = idle and not (self.draft and self.draft.dirty)
        self.runner.update(clean)
        clean = clean and not self.runner.process and not self.runner.busy
        self.new_action.setEnabled(clean)
        self.function_action.setEnabled(clean)
        self.source_action.setEnabled(
            idle and self.target is not None and not self.conflict
        )
        self.reverse_function.setEnabled(clean and self.function_token is not None)
        self.recovery_action.setEnabled(not self.saving and not self.loading)
        self.reverse_action.setEnabled(clean and self.created is not None)
        self.reload_action.setEnabled(self.target is not None and idle)
        self.choose_action.setEnabled(idle)
        self.inspector.setEnabled(editable)

    def editable(self):
        doc = self.draft.opened
        return not (
            doc.get("source_only")
            or doc.get("repair")
            or (doc.get("readonly") and not doc.get("edit_display"))
        )

    def catalog(self, data, error):
        if error:
            self.message(error)
            return
        self.targets = data["targets"]
        if data.get("recovery"):
            self.show_recovery(data["recovery"])
            return
        self.ready = True
        self.controls()
        if len(self.targets) == 1:
            self.load(0)
        else:
            self.choose()

    def discard_ok(self):
        return (
            not (self.draft and self.draft.dirty)
            or QMessageBox.question(
                self,
                "Unsaved changes",
                "Discard your unsaved changes?",
                QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            == QMessageBox.StandardButton.Discard
        )

    def recovery(self):
        def ready(data, error):
            if error:
                self.message(error)
            elif data.get("recovery"):
                self.show_recovery(data["recovery"])
            else:
                self.message("No interrupted saves found.")
                if not self.ready:
                    self.catalog(data, None)

        self.request("project", {}, ready)

    def show_recovery(self, names):
        from .recovery import Recovery

        self.message("Review the interrupted save before continuing.")
        dialog = Recovery(self, names, self.request)

        def resolved():
            if self.ready:
                self.message("No interrupted saves remain. Check your saved files.")
                self.poll()
            else:
                self.request("project", {}, self.catalog)

        dialog.accepted.connect(resolved)
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def source(self):
        selection = {"target": self.target, "revision": self.draft.opened["revision"]}
        token = self.generation

        def located(data, error):
            if token != self.generation:
                return
            if error:
                self.message(error)
                return
            dialog = QDialog(self)
            dialog.setWindowTitle("Python source")
            dialog.setMinimumWidth(440)
            box = QVBoxLayout(dialog)
            location = QLineEdit(f"{data['file']}:{data['line']}")
            location.setReadOnly(True)
            location.setAccessibleName("Project file and line")
            box.addWidget(location)
            help_text = label(
                "Opening an editor can load project settings and extensions. Only open trusted code."
                if data["editor"]
                else "Copy the location or configure a trusted editor with HUG_DESIGNER_EDITOR and HUG_DESIGNER_EDITOR_KIND before starting hug studio."
            )
            box.addWidget(help_text)
            buttons = QDialogButtonBox(BUTTON.Close)
            buttons.rejected.connect(dialog.reject)
            if data["editor"]:
                launch = buttons.addButton(
                    "Open in " + data["editor"], QDialogButtonBox.ButtonRole.ActionRole
                )

                def opened(_result, error):
                    if not dialog.isVisible():
                        dialog.deleteLater()
                        return
                    launch.setEnabled(True)
                    help_text.setText(
                        error or "Sent the saved location to your editor."
                    )

                def jump():
                    launch.setEnabled(False)
                    self.request("jump", selection, opened)

                launch.clicked.connect(jump)
            buttons.button(BUTTON.Close).setDefault(True)
            box.addWidget(buttons)
            dialog.finished.connect(
                lambda: (
                    dialog.deleteLater()
                    if not data["editor"] or launch.isEnabled()
                    else None
                )
            )
            dialog.open()
            location.setFocus()
            location.selectAll()

        self.request("location", selection, located)

    def new_function(self):
        from .new_function import NewFunction

        dialog = NewFunction(self, self.targets, self.request)

        def saved():
            self.function_token = dialog.reverse
            self.reverse_function.setText("Undo function creation")
            self.saving = True
            self.controls()
            target = (
                dialog.target
                if dialog.function_target is None
                else dialog.function_target
            )

            def refresh(project, error):
                self.saving = False
                self.controls()
                if error:
                    self.message(error)
                    return
                self.targets = project["targets"]
                self.load(target)

            self.request("project", {}, refresh)

        dialog.accepted.connect(saved)
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def new_page(self):
        from .new_page import NewPage

        dialog = NewPage(self, self.targets)

        def ready(result):
            if result:
                self.page_review(
                    "create", dict(dialog.payload(), mode="review"), dialog
                )
            else:
                dialog.deleteLater()

        dialog.finished.connect(ready)
        dialog.open()

    def page_review(self, operation, payload, form=None):
        self.saving = True
        self.controls()

        def finish(error=None):
            self.saving = False
            self.controls()
            if error:
                self.message(error)

        def back(error=None):
            finish(error)
            if form is not None:
                if error:
                    form.problem.setText(error)
                    form.problem.show()
                form.open()

        def saved(result, error):
            if error:
                back(error)
                return
            if form is not None:
                form.deleteLater()
            target = result["target"]
            if operation == "reverse":
                self.function_token = result["reverse"]
                removed = result["redo"]
                self.reverse_function.setText(
                    "Restore function" if removed else "Undo function creation"
                )
            else:
                self.created = target
                removed = result.get("removed", False)
                self.reverse_action.setText(
                    "Restore page" if removed else "Undo page creation"
                )

            def refreshed(project, error):
                if error:
                    finish(error)
                    return
                self.targets = project["targets"]
                if removed:
                    self.generation += 1
                    self.preview_timer.stop()
                    self.target = self.draft = None
                    self.tree.clear()
                    self.rows.clear()
                    self.inspector.setWidget(QWidget())
                    self.canvas.clear_view()
                    self.setWindowTitle("hug studio")
                    self.message("File removed. Use File to review restoration.")
                else:
                    self.load(target)
                finish()

            self.request("project", {}, refreshed)

        def reviewed(data, error):
            if error:
                back(error)
                return
            dialog = QDialog(self)
            dialog.setWindowTitle("Review " + data["settings"])
            dialog.resize(860, 650)
            layout = QVBoxLayout(dialog)
            split = QSplitter()
            if data.get("page"):
                canvas = Canvas()
                canvas.show_model(data, {}, data, "0")
                split.addWidget(canvas)
            details = QSplitter(Qt.Orientation.Vertical)
            for title, value in [
                ("Access and effects", "\n\n".join(data["review"])),
                ("Python changes", data["diff"]),
            ]:
                area = QPlainTextEdit()
                area.setAccessibleName(title)
                area.setReadOnly(True)
                area.setPlainText(value)
                details.addWidget(area)
            split.addWidget(details)
            layout.addWidget(split)
            approve = QCheckBox("I reviewed the route, access, imports and effects.")
            layout.addWidget(approve)
            buttons = QDialogButtonBox(BUTTON.Save | BUTTON.Cancel)
            buttons.rejected.connect(dialog.reject)
            buttons.accepted.connect(dialog.accept)
            save = buttons.button(BUTTON.Save)
            save.setEnabled(False)
            if operation == "reverse":
                save.setText("Restore function" if data["redo"] else "Remove function")
                if data.get("files"):
                    approve.setText(
                        "I reviewed both files, the public route and the function."
                    )
                    save.setText(
                        "Restore both files" if data["redo"] else "Remove both files"
                    )
                else:
                    approve.setText(
                        "I reviewed the function and the exact file change."
                    )
            else:
                save.setText("Remove page" if data.get("removing") else "Save page")
            approve.toggled.connect(save.setEnabled)
            buttons.button(BUTTON.Cancel).setDefault(True)
            layout.addWidget(buttons)

            def decision(result):
                if result and approve.isChecked():
                    args = dict(payload, digest=data["digest"])
                    if operation == "create":
                        args.update(mode="save", acknowledged=True)
                    elif operation == "reverse":
                        args.update(acknowledged=True)
                    self.request(operation, args, saved)
                else:
                    back()
                dialog.deleteLater()

            dialog.finished.connect(decision)
            dialog.open()

        self.request(operation, payload, reviewed)

    def choose(self):
        if not self.targets:
            self.message("Choose New function or New page to start.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Open a function or page")
        dialog.resize(520, 400)
        box = QVBoxLayout(dialog)
        search = QLineEdit()
        search.setAccessibleName("Search project")
        search.setPlaceholderText("Search project")
        box.addWidget(search)
        listing = QTreeWidget()
        listing.setHeaderLabels(["Function or page", "File"])
        listing.setColumnWidth(0, 260)
        for i, t in enumerate(self.targets):
            if not t.get("removed"):
                item = QTreeWidgetItem(listing, [t["name"], t["file"]])
                item.setData(0, ROLE, i)

        def filter_names(text):
            first = None
            for i in range(listing.topLevelItemCount()):
                item = listing.topLevelItem(i)
                item.setHidden(
                    text.casefold()
                    not in (item.text(0) + " " + item.text(1)).casefold()
                )
                if not item.isHidden() and first is None:
                    first = item
            listing.setCurrentItem(first)

        search.textChanged.connect(filter_names)
        filter_names("")
        box.addWidget(listing)
        buttons = QDialogButtonBox(BUTTON.Open | BUTTON.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        if self.new_action.isEnabled():
            create = buttons.addButton(
                "New page", QDialogButtonBox.ButtonRole.ActionRole
            )
            create.clicked.connect(lambda: dialog.done(2))
            function = buttons.addButton(
                "New function", QDialogButtonBox.ButtonRole.ActionRole
            )
            function.clicked.connect(lambda: dialog.done(3))
        listing.itemActivated.connect(dialog.accept)
        box.addWidget(buttons)
        result = dialog.exec()
        if result == 3:
            self.new_function()
        elif result == 2:
            self.new_page()
        elif result and listing.currentItem() and self.discard_ok():
            self.load(listing.currentItem().data(0, ROLE))
        dialog.deleteLater()

    def reload(self):
        if self.discard_ok():
            self.load(self.target)

    def load(self, target):
        self.loading = True
        self.controls()
        self.generation += 1
        token = self.generation

        def opened(data, error):
            self.loading = False
            self.controls()
            if token != self.generation:
                return
            if error:
                self.message(error)
                return
            self.target = target
            self.install(data)

        self.request("open", {"target": target}, opened)

    def install(self, doc):
        self.generation += 1
        self.conflict = False
        self.preview_timer.stop()
        self.draft = Draft(doc)
        self.projected = doc
        self.setWindowTitle(doc["name"] + " — hug studio")
        self.selection = None
        self.search.clear()
        self.refresh()
        self.message(
            doc.get("source_only")
            or (
                "Review field changes in hug design --web."
                if doc.get("repair")
                else doc.get("readonly") or "Up to date"
            )
        )

    def filter_layers(self, text):
        for item in self.rows.values():
            item.setHidden(text.casefold() not in item.text(0).casefold())
        for item in self.rows.values():
            if not item.isHidden():
                parent = item.parent()
                while parent:
                    parent.setHidden(False)
                    parent = parent.parent()

    def chosen(self, item, _old):
        if item:
            self.draft.end_group()
            self.selection = item.data(0, ROLE)
            self.canvas.select(self.selection)
            self.properties()

    def select(self, key):
        if key in self.rows:
            self.search.clear()
            self.tree.setCurrentItem(self.rows[key])

    def refresh(self):
        doc = self.draft.opened
        data = self.draft.overrides
        self.rows = {}
        self.nodes = {}
        self.tree.blockSignals(True)
        self.tree.clear()

        def add(parent, key, title):
            item = QTreeWidgetItem(parent, [title])
            item.setData(0, ROLE, key)
            self.rows[key] = item
            return item

        if doc.get("page"):

            def visit(node, key, parent):
                self.nodes[key] = node
                props = node["properties"]
                title = next(
                    (
                        props[name]["value"]
                        for name in ("text", "button", "label", "section")
                        if name in props
                    ),
                    node.get("target") or node["kind"].capitalize(),
                )
                item = add(parent, key, title)
                for i, child in enumerate(node["children"]):
                    visit(child, key + "." + str(i), item)

            visit(self.projected["page"]["root"], "0", self.tree)
        elif not doc.get("source_only") and not doc.get("repair"):
            add(self.tree, "@form", data.get("title", doc["name"]))
            for key in data.get("order", doc["defaults"]["order"]["value"]):
                inferred = doc["defaults"]["fields"][key]["label"]["value"]
                add(
                    self.tree,
                    key,
                    data.get("fields", {}).get(key, {}).get("label", inferred),
                )
            add(
                self.tree,
                "@button",
                data.get("button", doc["defaults"]["button"]["value"]),
            )
            add(self.tree, "@result", data.get("result_label", "Result"))
        self.tree.expandAll()
        self.tree.blockSignals(False)
        self.filter_layers(self.search.text())
        if self.rows:
            if self.selection not in self.rows:
                self.selection = (
                    next(iter(self.rows))
                    if self.nodes or not doc["fields"]
                    else doc["fields"][0]["name"]
                )
            self.canvas.show()
            self.canvas.show_model(doc, data, self.projected, self.selection)
            self.tree.setCurrentItem(self.rows[self.selection])
        else:
            self.canvas.clear_view()
            self.canvas.hide()
            self.properties()
        self.controls()

    def properties(self):
        widget, layout = panel()
        self.inspector.setWidget(widget)
        layout.addWidget(label("Properties", True))
        doc = self.draft.opened
        data = self.draft.overrides
        key = self.selection
        if not key:
            layout.addWidget(
                label(doc.get("source_only") or "This target needs source repair.")
            )
            return
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        layout.addLayout(form)

        def entry(caption, prop, value, placeholder=""):
            edit = QLineEdit()
            edit.setMaxLength(65536)
            edit.setObjectName("prop-" + prop)
            edit.setAccessibleName(caption)
            edit.setText(str(value))
            edit.setPlaceholderText(placeholder)
            edit.textChanged.connect(lambda value: self.change(key, prop, value))
            edit.editingFinished.connect(self.draft.end_group)
            form.addRow(caption, edit)

        if self.nodes:
            node = self.nodes[key]
            kind = node["kind"]
            props = {k: v["value"] for k, v in node["properties"].items()}
            form.addRow("Layer", label(kind.capitalize()))
            if kind in ("heading", "text") and "text" in props:
                entry("Text", "text", props["text"])
            if kind == "heading":
                level = QComboBox()
                level.addItems([str(i) for i in range(1, 7)])
                level.setAccessibleName("Heading level")
                level.setCurrentText(str(props.get("level", 1)))
                level.currentIndexChanged.connect(
                    lambda i: self.change(key, "level", i + 1)
                )
                form.addRow("Heading level", level)
            if node.get("target"):
                form.addRow("Function", label(node["target"]))
            if kind == "form":
                entry("Button", "button", props.get("button", ""), "Use function name")
            if node.get("fields"):
                form.addRow("Fields", label(", ".join(node["fields"])))
            for name, value in props.items():
                if name not in {"text", "button", "level"}:
                    form.addRow(name.replace("_", " ").capitalize(), label(value))
            if doc.get("actor"):
                layout.addWidget(label("Guarded page · Check access in Python."))
        elif key == "@form":
            entry("Title", "title", data.get("title", ""), doc["name"])
        elif key == "@button":
            entry(
                "Button",
                "button",
                data.get("button", doc["defaults"]["button"]["value"]),
            )
        elif key == "@result":
            entry(
                "Result label", "result_label", data.get("result_label", ""), "Result"
            )
            entry("Result hint", "result_hint", data.get("result_hint", ""))
        else:
            field = next(f for f in doc["fields"] if f["name"] == key)
            defaults = doc["defaults"]["fields"][key]
            overrides = data.get("fields", {}).get(key, {})
            form.addRow("Parameter", label(key))
            form.addRow("Type", label(field.get("type") or "Unspecified"))
            form.addRow("Required", label("Yes" if field["required"] else "No"))
            for prop in ("label", "hint"):
                entry(
                    prop.capitalize(),
                    prop,
                    overrides.get(prop, defaults[prop]["value"]) or "",
                )
            if field.get("reason"):
                layout.addWidget(label(field["reason"]))
            order = data.get("order", doc["defaults"]["order"]["value"])
            for delta, title in [(-1, "Move up"), (1, "Move down")]:
                move = QPushButton(title)
                move.setEnabled(0 <= order.index(key) + delta < len(order))
                move.clicked.connect(partial(self.move, key, delta))
                layout.addWidget(move)
        layout.addStretch()
        layout.addWidget(label(doc["settings"]))

    def move(self, key, delta):
        data = self.draft.overrides
        base = self.draft.opened["defaults"]["order"]["value"]
        order = list(data.get("order", base))
        index = order.index(key)
        order.insert(index + delta, order.pop(index))
        if order == base:
            data.pop("order", None)
        else:
            data["order"] = order
        self.draft.set(data)
        self.changed(True)

    def change(self, key, prop, value):
        if self.saving or self.conflict:
            return
        data = self.draft.overrides
        if self.nodes:
            path = [int(i) for i in key.split(".")[1:]]
            edits = data["edits"]
            if edits and edits[-1]["op"] == prop and edits[-1]["path"] == path:
                edits.pop()
            edits.append({"op": prop, "path": path, "value": value})
        elif key.startswith("@"):
            if value:
                data[prop] = value
            else:
                data.pop(prop, None)
        else:
            fields = data.setdefault("fields", {})
            item = fields.setdefault(key, {})
            default = self.draft.opened["defaults"]["fields"][key][prop]["value"]
            if not value or default == value:
                item.pop(prop, None)
            else:
                item[prop] = value
            if not item:
                fields.pop(key)
            if not fields:
                data.pop("fields")
        self.draft.set(data, key + "." + prop)
        self.changed(False)

    def history(self, operation):
        getattr(self.draft, operation)()
        self.changed(True)

    def changed(self, rebuild):
        self.generation += 1
        self.message("Unsaved changes" if self.draft.dirty else "Up to date")
        self.controls()
        self.rebuild = rebuild
        self.preview_timer.start(100 if not rebuild else 0)

    def submit(self, mode, callback, **extra):
        doc = self.draft.opened
        payload = {"target": self.target, "revision": doc["revision"], **extra}
        if doc.get("page"):
            args = {"mode": mode, "edits": self.draft.overrides["edits"]}
            if actor := doc.get("actor"):
                args["actor"] = {k: actor[k] for k in ("name", "path")}
            self.request("layout", payload | args, callback)
        else:
            self.request(mode, payload | {"overrides": self.draft.overrides}, callback)

    def preview(self):
        token = self.generation

        def show(data, error):
            if token != self.generation:
                return
            if error:
                self.message("Preview out of date. " + error)
                return
            self.projected = data
            if self.rebuild:
                self.refresh()
            else:
                self.canvas.show_model(
                    self.draft.opened, self.draft.overrides, data, self.selection
                )
                for key, item in self.rows.items():
                    if self.nodes:
                        node = data["page"]["root"]
                        for index in key.split(".")[1:]:
                            node = node["children"][int(index)]
                        self.nodes[key] = node
                        for prop in ("text", "button"):
                            if prop in node["properties"]:
                                item.setText(0, node["properties"][prop]["value"])
                    elif key == self.selection:
                        overrides = self.draft.overrides
                        defaults = self.draft.opened["defaults"]
                        if not key.startswith("@"):
                            item.setText(
                                0,
                                overrides.get("fields", {})
                                .get(key, {})
                                .get(
                                    "label", defaults["fields"][key]["label"]["value"]
                                ),
                            )
                        elif key == "@button":
                            item.setText(
                                0, overrides.get("button", defaults["button"]["value"])
                            )
                        elif key == "@form":
                            item.setText(
                                0, overrides.get("title", self.draft.opened["name"])
                            )
                        else:
                            item.setText(0, overrides.get("result_label", "Result"))

        self.submit("preview", show)

    def review(self):
        if not self.review_action.isEnabled():
            return
        selection = self.selection
        focused = self.focusWidget()
        prop = (
            focused.objectName()
            if focused and self.inspector.isAncestorOf(focused)
            else ""
        )
        self.saving = True
        self.controls()
        self.draft.end_group()

        def finish(data, error):
            self.saving = False
            if error:
                self.message(error)
                self.controls()
            elif data:
                self.install(data)
                self.select(selection)
                self.tree.setFocus()
                self.message("Saved")
                return
            else:
                self.controls()

            def restore_focus():
                field = (
                    self.inspector.findChild(QWidget, prop)
                    if prop and self.selection == selection
                    else None
                )
                (field or self.tree).setFocus()

            QTimer.singleShot(0, restore_focus)

        def reviewed(data, error):
            if error:
                finish(None, error)
                return
            dialog = QDialog(self)
            dialog.setWindowTitle("Review changes")
            dialog.resize(680, 440)
            box = QVBoxLayout(dialog)
            box.addWidget(label(self.draft.opened["settings"], True))
            diff = QPlainTextEdit()
            diff.setAccessibleName("Proposed changes")
            diff.setReadOnly(True)
            diff.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            diff.setPlainText(data["diff"])
            box.addWidget(diff)
            buttons = QDialogButtonBox(BUTTON.Save | BUTTON.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            save = buttons.button(BUTTON.Save)
            save.setText("Save changes")
            save.setEnabled(bool(data["diff"]))
            cancel = buttons.button(BUTTON.Cancel)
            cancel.setText("Back to design")
            cancel.setDefault(True)
            box.addWidget(buttons)
            cancel.setFocus()

            def decision(accepted):
                if accepted:
                    self.submit("save", finish, digest=data["digest"])
                else:
                    finish(None, None)
                dialog.deleteLater()

            dialog.finished.connect(decision)
            dialog.open()

        self.submit("review", reviewed)

    def poll(self):
        if (
            self.pending
            or self.saving
            or not self.draft
            or QApplication.activeModalWidget()
            or self.conflict
        ):
            return
        token = self.generation
        revision = self.draft.opened["revision"]

        def checked(data, error):
            if (
                token != self.generation
                or self.saving
                or QApplication.activeModalWidget()
            ):
                return
            if error or data["revision"] != revision:
                if not error and not self.draft.dirty:
                    self.load(self.target)
                    return
                self.conflict = True
                self.controls()
                self.message(
                    error
                    or "Files changed outside hug studio. Your draft is preserved. Reload to discard it."
                )

        self.request("status", {"target": self.target}, checked)

    def active_modal_child(self):
        dialog = QApplication.activeModalWidget()
        return dialog is not None and self.isAncestorOf(dialog)

    def closeEvent(self, event):
        if (
            self.saving
            or self.runner.busy
            or self.active_modal_child()
            or not self.discard_ok()
            or (self.runner.process and not self.runner.confirm_stop())
        ):
            event.ignore()
            return
        self.runner.timer.stop()
        self.watch.stop()
        self.preview_timer.stop()
        self.pool.clear()
        if not self.pool.waitForDone(1500):
            if not self.session.interrupt():
                QMessageBox.warning(
                    self,
                    "Closing hug studio",
                    "The editor stopped responding. Check any running application before continuing.",
                )
            if not self.pool.waitForDone(1000):
                event.ignore()
                self.message("Waiting for the editor to stop…")
                QTimer.singleShot(500, self.close)
                return
        event.accept()


def run(binary, args):
    app = QApplication(["hug studio"])
    app.setApplicationName("hug studio")
    with Session(binary, args, native=True) as session:
        window = Studio(session)
        window.show()
        return app.exec()
