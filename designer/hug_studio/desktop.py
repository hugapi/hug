"""Native hug studio. All source reads, validation and writes go through Rust."""

from __future__ import annotations

import re
import signal
from contextlib import contextmanager
from functools import partial

from PySide6.QtCore import (
    QMimeData,
    QObject,
    QRunnable,
    Qt,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QAction, QDesktopServices, QDrag, QFontDatabase, QKeySequence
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
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .canvas import Canvas, PagePreviews
from .home import Commands, Welcome, studio_icon
from .keyboard_help import install_help
from .layer_clipboard import LayerClipboard
from .native_checks import show_checks
from .sample_output import Examples, SampleOutput
from .session import Draft, Session, StudioError
from .workspace import Workspace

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
QWidget#panel QLabel#caption {color:#48637d; font-weight:600; padding-top:5px}
QWidget#panel QPushButton {background:#eff6fd; border:1px solid #aac4db; color:#19456c; padding:6px 8px; border-radius:5px}
QWidget#panel QPushButton:disabled {background:#f5f7f9; color:#74818e; border-color:#d9e2eb}
QWidget#panel QPushButton:focus,QWidget#panel QPushButton:hover {border:2px solid #245c90; padding:5px 7px}
QToolButton#run:enabled {color:white; background:#245c90}
QToolButton#run:focus,QToolButton#run:hover {background:#173b5c}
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


class SourceReview(QDialog):
    """Keep newly enabled Save reachable even when Qt skips native buttons."""

    def __init__(self, parent):
        super().__init__(parent)
        self.approve = QCheckBox("I reviewed the route, access, imports and effects.")
        self.buttons = QDialogButtonBox(BUTTON.Save | BUTTON.Cancel)

    def focusNextPrevChild(self, forward):
        # macOS can skip enabled buttons even after setTabOrder. Traverse
        # the visible action row directly, delegating the rest to Qt.
        current = self.focusWidget()
        actions = sorted(
            (b for b in self.buttons.buttons() if b.isEnabled() and b.isVisible()),
            key=lambda b: b.x(),
            reverse=self.buttons.isRightToLeft(),
        )
        chain = [self.approve, *actions]
        preview = self.findChild(PagePreviews)
        if preview is not None:
            for handle in preview.canvas.findChildren(QPushButton, "canvasLayer"):
                if handle.isChecked() and handle.isVisible() and handle.isEnabled():
                    chain.append(handle)
                    break
        if current in chain:
            index = chain.index(current) + (1 if forward else -1)
            if 0 <= index < len(chain):
                reason = (
                    Qt.FocusReason.TabFocusReason
                    if forward
                    else Qt.FocusReason.BacktabFocusReason
                )
                chain[index].setFocus(reason)
                return True
        return super().focusNextPrevChild(forward)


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


class Layers(QTreeWidget):
    """Request placement without letting Qt rewrite a source-backed tree."""

    place = Signal(str, str, str)

    def __init__(self):
        super().__init__()
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.guide = QWidget(self.viewport())
        self.guide.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.guide.setStyleSheet("border:2px solid #245c90; background:#d4eaff55")
        self.guide.hide()
        self._moving = None

    def startDrag(self, _actions):
        item = self.currentItem()
        if not item:
            return
        self._moving = item.data(0, ROLE)
        if self._moving == "0" or self._moving.startswith("@"):
            self._moving = None
            return
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData("application/x-hug-layer", b"1")
        drag.setMimeData(mime)
        drag.setPixmap(self.viewport().grab(self.visualItemRect(item)))
        try:
            drag.exec(Qt.DropAction.CopyAction)
        finally:
            self.guide.hide()
            self._moving = None
            drag.deleteLater()

    def dragEnterEvent(self, event):
        if self._moving and event.source() is self:
            event.acceptProposedAction()

    def destination(self, event):
        if not self._moving or event.source() is not self:
            return None
        pos = event.position().toPoint()
        item = self.itemAt(pos)
        if not item:
            return None
        key = item.data(0, ROLE)
        if key.startswith(("@", self._moving + ".")) or key == self._moving:
            return None
        rect = self.visualItemRect(item)
        offset = (pos.y() - rect.top()) / max(1, rect.height())
        if item.childCount() and (key == "0" or 0.25 < offset < 0.75):
            return key, "inside", rect
        if key == "0":
            return None
        before = offset < 0.5
        y = rect.top() if before else rect.bottom()
        rect.setHeight(3)
        rect.moveTop(max(0, y - 1))
        return key, "before" if before else "after", rect

    def dragMoveEvent(self, event):
        target = self.destination(event)
        if target is None:
            self.guide.hide()
            event.ignore()
            return
        self.guide.setGeometry(target[2])
        self.guide.show()
        self.guide.raise_()
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.guide.hide()
        event.accept()

    def dropEvent(self, event):
        self.guide.hide()
        target = self.destination(event)
        if target is None:
            event.ignore()
            return
        self.place.emit(self._moving, target[0], target[1])
        event.acceptProposedAction()

    def keyPressEvent(self, event):
        item = self.currentItem()
        if (
            item
            and event.modifiers() == Qt.KeyboardModifier.AltModifier
            and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down)
        ):
            key = item.data(0, ROLE)
            self.place.emit(key, key, "up" if event.key() == Qt.Key.Key_Up else "down")
            return
        super().keyPressEvent(event)


def _web_address(url, route):
    """Only link to the literal loopback origin and path approved for this run."""
    if not isinstance(url, str):
        return None
    match = re.fullmatch(
        r"http://127\.0\.0\.1:([1-9][0-9]{3,4})(/[A-Za-z0-9/._~-]*)", url
    )
    if not match:
        return None
    port, path = match.groups()
    if (
        1024 <= int(port) <= 65535
        and path == (route or "/")
        and "//" not in path
        and not {".", ".."}.intersection(path.split("/"))
    ):
        return url
    return None


class NativeRun(QObject):
    """Approve one saved selection and supervise only its own process."""

    def __init__(self, window, menu):
        super().__init__(window)
        self.window = window
        # Like the other shared toolbar commands, Run must survive a
        # rebuild of the More menu when a small window becomes wider.
        self.action = QAction("Run app", window)
        menu.addAction(self.action)
        self.action.setShortcut("Ctrl+Return")
        self.action.triggered.connect(lambda: self.choose("native"))
        self.web_action = menu.addAction("Run web app")
        self.web_action.triggered.connect(lambda: self.choose("web"))
        self.link = QPushButton()
        self.link.setObjectName("openWebApp")
        self.link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.link.setAccessibleName("Open web app in browser")
        self.link.setStyleSheet(
            "QPushButton { color: #245c90; text-decoration: underline; padding: 3px 8px; }"
            "QPushButton:focus { border: 2px solid #245c90; }"
        )
        self.link.clicked.connect(self.open_web)
        window.statusBar().addPermanentWidget(self.link)
        self.link.hide()
        self.process = None
        self.reviewed_web = None
        self.url = None
        self.failure = None
        self.busy = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.setInterval(1000)

    def update(self, clean):
        running = self.process is not None
        ready = clean and self.window.target is not None and not self.window.conflict
        self.action.setText("Stop app" if running else "Run app")
        self.action.setEnabled(not self.busy and (running or ready))
        self.web_action.setEnabled(not self.busy and not running and ready)
        self.link.setEnabled(not self.busy and self.url is not None)

    def choose(self, surface, overview=None):
        w = self.window
        if self.busy:
            return
        if overview and (
            w.stack.currentWidget() is not overview
            or not overview.run_scope
            or self.process
        ):
            return
        if self.process:
            active = self.process
            if self.confirm_stop() and self.process == active:
                self.busy = True
                w.controls()
                w.request("stop", {"id": self.process}, self.status)
            return
        self.busy = True
        self.failure = None
        w.controls()
        token = w.generation
        if overview:
            selection = {"scope": overview.run_scope}
        else:
            selection = {"target": w.target, "revision": w.draft.opened["revision"]}

        def cancelled():
            self.busy = False
            w.controls()
            if overview and w.stack.currentWidget() is overview:
                button = overview.web_run if surface == "web" else overview.desktop_run
                button.setFocus()

        def review(data, error):
            allowed = ("native",) if surface == "native" else ("web", "dev")
            if (
                error
                or token != w.generation
                or w.conflict
                or data.get("kind") not in allowed
                or (overview and not overview.matches(data, surface))
            ):
                cancelled()
                w.message(error or "Select a current saved target and review it again.")
                return
            web = surface == "web"
            route = data.get("route")
            dialog = SourceReview(w)
            dialog.setWindowTitle("Run local web app" if web else "Run saved Python")
            dialog.setMinimumWidth(min(420, w.width()))
            box = QVBoxLayout(dialog)
            box.addWidget(label(f"{data['file']} · {data['name']}", True))
            if overview:
                box.addWidget(label("Functions available in this application"))
                functions = QPlainTextEdit()
                functions.setAccessibleName("Functions to expose")
                functions.setReadOnly(True)
                functions.setTabChangesFocus(True)
                functions.setPlainText("\n".join(data["functions"]))
                functions.setMaximumHeight(140)
                box.addWidget(functions)
                box.addWidget(
                    label(
                        "Package initializers and imports can execute before a form opens. "
                        "Discovery does not verify access or the effects of these functions."
                    )
                )
            elif route:
                box.addWidget(label(f"Page address  {route}"))
            for name in data.get("libraries", ()):
                box.addWidget(label(f"Library import  {name}"))
            if data.get("unfinished"):
                box.addWidget(label(data["unfinished"], True))
            if data.get("sign_in"):
                box.addWidget(
                    label(
                        "This page requests sign-in. The Python provider checks access."
                    )
                )
            box.addWidget(
                label(
                    "Running imports the saved module and its dependencies with your account’s permissions. This can change files, contact services or expose data. Review the project first."
                )
            )
            if web:
                if overview:
                    scope = "All listed functions will be available on the local server. Restart to load saved changes."
                elif data["kind"] == "dev":
                    scope = "The development server exposes all registered routes in this module. It automatically reloads saved changes and can run new code without another prompt."
                elif route:
                    scope = "This opens the module’s pages and mounted assets to local requests. Restart to load saved changes."
                else:
                    scope = "This runs the selected form on a local server. Restart to load saved changes."
                box.addWidget(label(scope))
                box.addWidget(
                    label(
                        "Other local users and programs can reach the server on 127.0.0.1. Opening a page can read data. Submitting a form can change data."
                    )
                )
            else:
                box.addWidget(
                    label("Opens a desktop window. Restart to load saved changes.")
                )
            consent = dialog.approve
            consent.setText("I trust this project and its imports.")
            box.addWidget(consent)
            buttons = dialog.buttons
            start = buttons.button(BUTTON.Save)
            start.setText("Run web app" if web else "Run app")
            start.setEnabled(False)
            consent.toggled.connect(start.setEnabled)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            box.addWidget(buttons)
            buttons.button(BUTTON.Cancel).setDefault(True)
            consent.setFocus()
            if w.width() < 420:
                dialog.resize(w.width(), box.totalHeightForWidth(w.width()))

            def decide(result):
                dialog.deleteLater()
                if (
                    result
                    and consent.isChecked()
                    and token == w.generation
                    and not w.conflict
                    and (not overview or w.stack.currentWidget() is overview)
                ):
                    self.reviewed_web = (data["kind"], route) if web else None
                    w.request(
                        "adaptive_run" if overview else "run",
                        selection | {"approval": data["approval"], "trust": True},
                        self.status,
                    )
                else:
                    cancelled()

            dialog.finished.connect(decide)
            dialog.open()

        w.request(
            "adaptive_run_review" if overview else "runreview",
            selection | {"surface": surface},
            review,
        )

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
        def received(data, error):
            if not self.busy:
                self.status(data, error)

        if self.process and not self.busy and not self.window.pending:
            self.window.request("runstatus", {}, received)

    def open_web(self):
        # A server can exit between polls. Recheck before invoking the browser.
        process, url = self.process, self.url
        if self.busy or not process or not url:
            return
        self.busy = True
        self.window.controls()

        def checked(data, error):
            self.status(data, error)
            if self.process != process or self.url != url:
                return
            if not QDesktopServices.openUrl(QUrl(url)):
                self.window.message(f"Could not open a browser. Open {url} manually.")

        self.window.request("runstatus", {}, checked)

    def status(self, data, error):
        w = self.window
        self.busy = False
        url = None
        if error:
            self.failure = error
            w.message(error)
            if self.process:
                self.timer.start()
        elif data.get("running"):
            if self.reviewed_web:
                if (
                    self.reviewed_web == (data.get("kind"), data.get("route"))
                    and (not self.process or self.process == data["id"])
                    and (not self.url or self.url == data.get("url"))
                ):
                    url = _web_address(data.get("url"), data.get("route"))
                if not url:
                    self.reviewed_web = None
                    w.message(
                        "No verified web address. Stop the app and review it again."
                    )
                elif not self.process:
                    w.message("Web app running.")
            elif not self.process:
                w.message(
                    "Application process started. Check its window for readiness."
                )
            self.process = data["id"]
            self.timer.start()
        else:
            self.timer.stop()
            self.process = self.reviewed_web = None
            w.message(self.failure or "Application process stopped.")
        if url != self.url:
            self.url = url
            self.link.setText(
                self.link.fontMetrics().elidedText(url or "", Qt.ElideRight, 280)
            )
            self.link.setToolTip(url or "")
            self.link.setAccessibleDescription(url or "")
            self.link.setVisible(bool(url))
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
        self.preview_generation = -1
        self.checking = True
        self.saving = False
        self.conflict = False
        self.draft = None
        self.previous = None
        self.projected = {}
        self.target = None
        self.overview = None
        self.browser = None
        self.selection = None
        self.targets = []
        self.created = None
        self.page_token = None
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
        self.toolbar = Commands(self)
        self.addToolBar(self.toolbar)
        file = self.menuBar().addMenu("&File")
        edit = self.menuBar().addMenu("&Edit")
        page = self.menuBar().addMenu("&Page")
        self.commands = {}
        for kind, title in (
            ("attach", "Add page to this file"),
            ("insert", "Insert component"),
            ("section", "Insert shared section"),
            ("edit_section", "Edit section text"),
            ("extract_section", "Create reusable section"),
            ("repair", "Repair form inputs"),
            ("options", "Form or table options"),
            ("settings", "Layer settings"),
            ("move_component", "Move layer"),
            ("copy_component", "Copy layer"),
            ("remove_component", "Remove layer"),
            ("site", "Site appearance"),
            ("route", "Change route"),
            ("rename", "Rename page function"),
            ("duplicate", "Duplicate page"),
            ("remove", "Remove page"),
        ):
            item = page.addAction(title)
            item.triggered.connect(lambda checked=False, k=kind: self.page_command(k))
            self.commands[kind] = item

        def action(menu, title, shortcut, callback):
            item = QAction(title, self)
            item.setShortcut(shortcut)
            item.triggered.connect(lambda: callback())
            menu.addAction(item)
            return item

        keys = QKeySequence.StandardKey
        self.choose_action = action(file, "Open", keys.Open, self.choose)
        self.overview_action = action(
            file,
            "Overview",
            "Alt+Home",
            self.refresh_overview,
        )
        self.overview_action.setVisible(False)
        self.new_action = action(file, "New page", keys.New, self.new_page)
        self.function_action = action(
            file, "New function", "Ctrl+Shift+N", self.new_function
        )
        self.reverse_function = file.addAction("Undo function creation")
        self.reverse_function.triggered.connect(
            lambda: self.page_review("reverse", {"token": self.function_token})
        )
        self.source_action = action(file, "Python source", "F4", self.source)
        self.panels_action = action(
            file, "Extension panels", "F8", self.extension_panels
        )
        self.recovery_action = file.addAction("Recovery")
        self.recovery_action.triggered.connect(self.recovery)
        self.reverse_page = edit.addAction("Undo page change")
        self.reverse_page.triggered.connect(
            lambda: self.page_review(
                "reverse", {"token": self.page_token}, managed=True
            )
        )
        self.reverse_action = file.addAction("Undo page creation")
        self.reverse_action.triggered.connect(
            lambda: self.page_review("history", {"target": self.created})
        )
        self.compare_action = action(
            file, "Compare with disk", "Ctrl+Shift+R", self.compare
        )
        self.reload_action = action(file, "Reload", keys.Refresh, self.reload)
        self.undo_action = action(edit, "Undo", keys.Undo, lambda: self.history("undo"))
        self.redo_action = action(edit, "Redo", keys.Redo, lambda: self.history("redo"))
        self.reset_action = action(
            edit, "Reset", "Ctrl+Shift+Backspace", lambda: self.history("reset")
        )
        self.review_action = action(file, "Review changes", keys.Save, self.review)
        self.checks_action = action(
            edit,
            "Accessibility and behavior",
            "Ctrl+Shift+A",
            lambda: show_checks(self),
        )
        self.runner = NativeRun(self, file)
        file.addSeparator()
        file.addAction("Close", self.close, QKeySequence(keys.Close))
        self.toolbar.bind(
            self.choose_action,
            self.review_action,
            self.runner.action,
            self.undo_action,
            self.redo_action,
            self.function_action,
            self.new_action,
            self.source_action,
            self.reload_action,
            self.compare_action,
            self.reset_action,
        )
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self.welcome = Welcome(self)
        for button in self.welcome.buttons:
            button.setAutoDefault(True)  # Return activates the focused choice.
        self.stack.addWidget(self.welcome)
        self.toolbar.hide()
        left, layout = panel()
        layout.addWidget(label("Layers", True))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search layers")
        self.search.setAccessibleName("Search layers")
        self.search.textChanged.connect(self.filter_layers)
        layout.addWidget(self.search)
        self.tree = Layers()
        self.tree.place.connect(self.place)
        self.tree.setAccessibleDescription(
            "Drag layers to move them or use Alt+Up and Alt+Down."
        )
        self.tree.setAccessibleName("Layers")
        self.tree.setHeaderHidden(True)
        self.tree.currentItemChanged.connect(self.chosen)
        layout.addWidget(self.tree)
        self.tree.setContextMenuPolicy(Qt.ActionsContextMenu)
        self.layer_actions = {}
        for kind in (
            "options",
            "settings",
            "edit_section",
            "extract_section",
            "repair",
            "insert",
            "section",
            "move_component",
            "copy_component",
            "remove_component",
        ):
            command = self.commands[kind]
            self.tree.addAction(command)
            if kind in ("options", "settings", "edit_section", "repair", "insert"):
                button = QPushButton(command.text())
                button.setObjectName("layer-" + kind)
                button.clicked.connect(command.trigger)
                layout.addWidget(button)
                self.layer_actions[kind] = button
        self.commands["insert"].setShortcut("Ctrl+I")
        self.fix_settings = QPushButton("Repair form settings")
        self.fix_settings.clicked.connect(self.repair_settings)
        layout.addWidget(self.fix_settings)
        self.canvas = Canvas(movable=True)
        self.sample = SampleOutput(self.canvas)
        self.examples = Examples(self)
        layout.addWidget(self.examples)
        self.canvas.place.connect(self.place)
        self.canvas.selected.connect(self.select)
        self.inspector = QScrollArea()
        self.inspector.setWidgetResizable(True)
        self.inspector.setAccessibleName("Properties")
        self.workspace = Workspace(left, self.canvas, self.inspector)
        self.stack.addWidget(self.workspace)
        self.rows = {}
        self.clip = LayerClipboard(self)
        self.help_action = install_help(self)
        self.controls()
        self.statusBar().showMessage("Reading project…")
        self.request("project_tree", {"module": ""}, self.bootstrap)

    def bootstrap(self, data, error):
        if not self.isVisible():
            return
        if not error and (data.get("recovery") or data.get("deferred") is False):
            self.request("project", {}, self.catalog)
            return
        from .project_tree import ProjectTree

        self.browser = ProjectTree(self)
        self.stack.addWidget(self.browser)
        self.stack.setCurrentWidget(self.browser)
        self.browser.show_module(data, error)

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
        self.checks_action.setEnabled(
            bool(
                idle
                and self.draft
                and self.rows
                and not self.conflict
                and not self.draft.opened.get("repair")
                and self.generation == self.preview_generation
            )
        )
        clean = idle and not self.conflict and not (self.draft and self.draft.dirty)
        self.runner.update(clean)
        clean = clean and not self.runner.process and not self.runner.busy
        self.overview_action.setEnabled(clean and self.overview_action.isVisible())
        if self.overview:
            self.overview.setEnabled(idle and not self.runner.busy)
            self.overview.update_tools()
        self.new_action.setEnabled(clean)
        self.function_action.setEnabled(clean)
        self.source_action.setEnabled(
            idle and self.target is not None and not self.conflict
        )
        self.reverse_page.setEnabled(clean and self.page_token is not None)
        self.reverse_function.setEnabled(clean and self.function_token is not None)
        self.recovery_action.setEnabled(
            not self.checking and not self.saving and not self.loading
        )
        self.reverse_action.setEnabled(clean and self.created is not None)
        self.compare_action.setEnabled(
            bool(idle and self.conflict and self.draft and self.draft.dirty)
        )
        self.reload_action.setEnabled(self.target is not None and idle)
        self.choose_action.setEnabled(idle)
        self.inspector.setEnabled(editable)
        self.examples.setEnabled(
            editable and self.generation == self.preview_generation
        )
        if self.conflict:
            self.examples.reset()
        self.fix_settings.setVisible(
            bool(self.draft and self.draft.opened.get("repair"))
        )
        self.fix_settings.setEnabled(clean)
        self.page_controls()

    def repair_settings(self):
        from .presentation_repair import PresentationRepair

        if (
            not self.draft
            or not self.draft.opened.get("repair")
            or not self.fix_settings.isEnabled()
        ):
            return
        dialog = PresentationRepair(self, self.target, self.draft.opened)
        dialog.accepted.connect(lambda: self.install(dialog.saved))
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def editable(self):
        doc = self.draft.opened
        return not (
            doc.get("source_only")
            or doc.get("repair")
            or (doc.get("readonly") and not doc.get("edit_display"))
        )

    def catalog(self, data, error, *, identity=None):
        self.checking = False
        self.controls()
        if not self.isVisible():
            return
        if error:
            self.welcome.title.setText("Could not open the project")
            self.welcome.detail.setText(error)
            self.message(error)
            return
        if self.browser:
            self.stack.setCurrentWidget(self.welcome)
            self.stack.removeWidget(self.browser)
            self.browser.deleteLater()
            self.browser = None
        self.targets = data["targets"]
        if data.get("recovery"):
            self.show_recovery(data["recovery"])
            return
        self.ready = True
        self.controls()
        self.welcome.ready(bool(self.targets))
        if identity is not None:
            from .project_tree import eligible_target

            self.update_overview(data)
            target = eligible_target(data, identity)
            if target is None:
                self.message(
                    "The selected function changed or is unavailable. Choose a current target."
                )
                self.choose()
            else:
                self.load(target)
        elif len(self.targets) == 1:
            self.load(0)
        elif self.targets:
            self.show_overview(data)
        else:
            self.message(
                "Choose New function or New page to start. Use Open to refresh the project."
            )

    def clear_target(self):
        self.generation += 1
        self.preview_timer.stop()
        self.target = self.draft = self.previous = None
        self.selection = None
        self.projected = {}
        self.nodes = {}
        self.tree.clear()
        self.rows.clear()
        self.search.clear()
        self.inspector.setWidget(QWidget())
        self.canvas.clear_view()
        self.sample.clear()
        self.examples.install({})

    def refresh_overview(self, scope=None):
        if not self.overview_action.isEnabled():
            return
        # From a form, return to its containing group. From a group, go home.
        if (
            scope is None
            and self.overview
            and self.draft
            and any(e["target"] == self.target for e in self.overview.forms)
        ):
            scope = self.overview.scope

        def rescanned(project):
            plan = project.get("adaptive") or {}
            if (
                scope
                and scope != plan.get("scope", "project")
                and any(
                    item["scope"] == scope and item["count"]
                    for item in plan.get("scopes", ())
                )
            ):

                def scoped(data):
                    data["adaptive"]["scopes"] = plan["scopes"]
                    self.show_overview(data)

                self.refresh_choices(
                    "adaptive_scope",
                    scoped,
                    {"scope": scope, "scope_revision": plan["scope_revision"]},
                )
            else:
                self.show_overview(project)

        self.refresh_choices("rescan", rescanned)

    def update_overview(self, data):
        plan = data.get("adaptive") or {}
        child = plan.get("scope", "project") != "project"
        available = plan.get("layout") in (
            "single",
            "grid",
            "stack",
            "sidebar",
        ) and sum(e["eligible"] for e in plan.get("entries", ())) >= (1 if child else 2)
        if available and not self.overview_action.isVisible():
            self.toolbar.bind(self.overview_action, first=True)
        elif not available and self.overview_action.isVisible():
            self.toolbar.unbind(self.overview_action)
        self.overview_action.setVisible(available)
        if self.overview:
            if self.stack.currentWidget() == self.overview:
                self.stack.setCurrentWidget(self.welcome)
                self.welcome.ready(any(not t.get("removed") for t in self.targets))
            self.stack.removeWidget(self.overview)
            self.overview.deleteLater()
            self.overview = None
        self.controls()
        return available

    def show_overview(self, data):
        from .overview import Overview

        if not self.update_overview(data):
            self.choose()
            return
        target, key = self.target, self.selection
        if self.draft:
            self.clear_target()
        self.overview = Overview(self, data["adaptive"])
        self.overview.selected.connect(self.load)
        self.stack.addWidget(self.overview)
        self.stack.setCurrentWidget(self.overview)
        self.toolbar.hide()
        self.setWindowTitle("Form overview — hug studio")
        self.controls()
        self.overview.focus_target(target, key)
        self.message("Tab between fields. Press Enter to edit.")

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
        if not self.recovery_action.isEnabled() or self.active_modal_child():
            return
        self.checking = True
        self.controls()

        def ready(data, error):
            self.checking = False
            self.controls()
            if (
                not self.isVisible()
                or self.active_modal_child()
                or self.saving
                or self.loading
            ):
                return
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
                self.checking = True
                self.controls()
                self.request("project", {}, self.catalog)

        dialog.accepted.connect(resolved)
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def extension_panels(self):
        """Show wheel-declared help and related capabilities without importing tools."""
        from hug.extensions import Kind, documentation, inventory

        hooks, issues = inventory()
        panels = sorted(
            (h for h in hooks if h.kind == Kind.PANEL),
            key=lambda h: (h.distribution, h.name),
        )
        dialog = QDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle("Extension panels")
        dialog.resize(520, 380)
        layout = QVBoxLayout(dialog)
        layout.addWidget(label("Installed extensions in this interpreter", True))
        choices = QComboBox()
        choices.setAccessibleName("Choose an extension panel")
        choices.addItems([f"{h.distribution} · {h.name}" for h in panels])
        choices.setVisible(bool(panels))
        layout.addWidget(choices)
        details = QPlainTextEdit()
        details.setAccessibleName("Panel contents")
        details.setReadOnly(True)
        details.setTabChangesFocus(True)
        layout.addWidget(details)

        def select(index):
            if index < 0:
                details.setPlainText("No extension panels available.")
                return
            panel = panels[index]
            related = [
                h
                for h in hooks
                if h.distribution == panel.distribution and h.target == panel.target
            ]
            try:
                (page,) = [h for h in related if h.kind == Kind.DOCS]
                content = documentation(panel.distribution)[page.name]
            except (KeyError, OSError, SyntaxError, ValueError):
                details.setPlainText("Panel unavailable. Run hug extensions check.")
                return
            lines = [panel.description, content]
            lines.extend(
                f"{h.kind.value} · {h.name}"
                for h in related
                if h.kind not in (Kind.PANEL, Kind.DOCS)
            )
            details.setPlainText("\n\n".join(line for line in lines if line))

        choices.currentIndexChanged.connect(select)
        select(choices.currentIndex())
        if issues:
            layout.addWidget(
                label("Some extensions need attention. Run hug extensions check.")
            )
        buttons = QDialogButtonBox(BUTTON.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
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
            if data["line"] == self.draft.opened.get("body_line"):
                next_step = (
                    "In your editor, replace “raise NotImplementedError” with your Python "
                    "code and save the file before running it. If you created a page "
                    "too, use Open to select it."
                )
                location.setAccessibleDescription(next_step)
                box.addWidget(label(next_step))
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
            box.addWidget(buttons)
            buttons.button(BUTTON.Close).setDefault(True)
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

        dialog = NewFunction(
            self, self.targets, self.request, example=self.examples.loaded_selection()
        )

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

    def refresh_choices(self, operation, ready, payload=None):
        self.loading = True
        self.controls()
        generation = self.generation

        def choices(data, error):
            self.loading = False
            self.controls()
            if error:
                self.message(error)
                return
            if (
                generation != self.generation
                or self.conflict
                or (self.draft and self.draft.dirty)
            ):
                self.message("The selection changed. Check it before continuing.")
                return
            if operation != "adaptive_scope":
                self.targets = data["targets"]
            if data.get("recovery"):
                self.show_recovery(data["recovery"])
                return
            ready(data)

        self.request(operation, payload or {}, choices)

    def new_page(self, *, attach=False):
        from .new_page import NewPage

        if self.loading or self.saving or (attach and not self.can_manage()):
            return

        def start(data):
            dialog = NewPage(
                self,
                self.targets,
                actors=data["actors"],
                opened=self.draft.opened if attach else None,
            )

            def ready(result):
                if not result:
                    dialog.deleteLater()
                elif attach:
                    self.manage(dialog.operation(), dialog)
                else:
                    self.page_review(
                        "create", dict(dialog.payload(), mode="review"), dialog
                    )

            dialog.finished.connect(ready)
            dialog.open()

        self.refresh_choices("actors", start)

    def page_command(self, kind):
        if not self.can_manage():
            return
        if kind == "attach":
            return self.new_page(attach=True)
        if kind == "insert":
            selection = self.selection

            def insert(_data):
                if self.can_manage() and self.selection == selection:
                    self.open_page_command(kind)

            self.refresh_choices("rescan", insert)
            return
        self.open_page_command(kind)

    def open_page_command(self, kind):
        if kind == "site":
            from .site import SiteDialog

            form = SiteDialog(self, self.draft.opened)
        elif kind == "settings":
            from .layer_settings import LayerSettings

            form = LayerSettings(self, self.draft.opened, self.selection)
        elif kind == "options":
            from .options import options_for

            form = options_for(self, self.draft.opened, self.selection)
            if form is None:
                self.message(
                    "No verified options for this layer. Check its saved Python definition."
                )
                return
        elif kind == "repair":
            from .repair import RepairDialog

            form = RepairDialog(self, self.draft.opened, self.targets, self.previous)
        elif kind == "extract_section":
            from .section_extract import SectionExtractDialog

            form = SectionExtractDialog(self, self.draft.opened, self.selection)
        elif kind == "edit_section":
            from .section_edit import SectionEditDialog

            form = SectionEditDialog(self, self.draft.opened, self.selection)
        elif kind == "section":
            from .sections import SectionDialog

            form = SectionDialog(self, self.draft.opened, self.selection)
        elif kind == "insert":
            from .insert import InsertDialog

            form = InsertDialog(self, self.draft.opened, self.selection, self.targets)
        else:
            from .page_actions import PageCommand

            form = PageCommand(self, kind)
        diagnostic = label("")
        diagnostic.setAccessibleName("Review error")
        diagnostic.hide()
        form.layout().addWidget(diagnostic)
        form.review_error = diagnostic

        def accepted():
            diagnostic.hide()
            self.manage(form.operation(), form)

        form.accepted.connect(accepted)
        form.rejected.connect(form.deleteLater)
        form.open()

    def page_controls(self):
        self.clip.update()
        enabled = self.can_manage()
        doc = self.draft.opened if self.draft else {}
        node = self.nodes.get(self.selection, {}) if enabled else {}
        from .layer_settings import can_configure
        from .repair import can_repair
        from .section_edit import can_edit
        from .section_extract import can_extract
        from .sections import can_place

        for kind, action in self.commands.items():
            allowed = enabled
            if kind == "attach":
                allowed = allowed and not any(
                    doc.get(k) for k in ("source_only", "site_error", "repair")
                )
            if kind == "repair":
                allowed = allowed and can_repair(doc, self.targets, self.previous)
            if kind == "extract_section":
                allowed = (
                    allowed
                    and node.get("kind") in ("row", "column")
                    and can_extract(doc, self.selection)
                )
            if kind == "edit_section":
                allowed = (
                    allowed
                    and node.get("kind") in ("section", "form_section", "table_section")
                    and can_edit(doc, self.selection)
                )
            if kind == "section":
                allowed = allowed and can_place(doc, self.selection)
            if kind == "site":
                allowed = allowed and any(
                    r["name"] == doc.get("name") for r in doc.get("site_routes", [])
                )
            if kind == "settings":
                allowed = (
                    allowed
                    and node.get("kind") in ("form", "table", "link", "image")
                    and can_configure(doc, self.selection)
                )
                action.setText(
                    {
                        "form": "Form key",
                        "table": "Table key and filters",
                        "link": "Edit link",
                        "image": "Edit image",
                    }.get(node.get("kind"), "Layer settings")
                )
            if kind == "options":
                allowed = allowed and node.get("kind") in ("table", "form")
            if kind.endswith("_component"):
                allowed = (
                    allowed
                    and self.selection != "0"
                    and node.get("kind") not in (None, "opaque")
                )
            action.setEnabled(allowed)
            if kind in self.layer_actions:
                button = self.layer_actions[kind]
                button.setText(action.text())
                button.setVisible(allowed)

    def manage(self, operation, dialog=None):
        self.page_review(
            "manage",
            {
                "target": self.target,
                "revision": self.draft.opened["revision"],
                "operation": operation,
                "mode": "review",
            },
            dialog,
            managed=True,
        )

    def place(self, key, target, where):
        if (
            not self.draft
            or self.conflict
            or self.loading
            or self.saving
            or key not in self.rows
            or target not in self.rows
        ):
            return
        if self.search.text():
            self.message("Clear the layer search before moving items.")
            return
        direction = {"up": -1, "down": 1}.get(where)
        if not self.nodes:
            if not self.editable() or key.startswith("@") or target.startswith("@"):
                return
            order = self.draft.overrides.get(
                "order", self.draft.opened["defaults"]["order"]["value"]
            )
            start = order.index(key)
            if direction:
                end = start + direction
            else:
                gap = order.index(target) + (where == "after")
                end = gap - (start < gap)
            if start != end and 0 <= end < len(order):
                self.move(key, end - start)
            return
        if not self.can_manage() or key == "0":
            self.message(
                "Save or reset the draft and stop any running app before moving a page layer."
            )
            return
        path = [int(i) for i in key.split(".")[1:]]
        if direction:
            parent = path[:-1]
            group = self.nodes[key.rsplit(".", 1)[0]]
            if not 0 <= path[-1] + direction < len(group["children"]):
                return
            index = path[-1] + (2 if direction > 0 else -1)
        elif where == "inside":
            parent = [int(i) for i in target.split(".")[1:]]
            index = len(self.nodes[target]["children"])
        elif target != "0":
            parts = [int(i) for i in target.split(".")[1:]]
            parent, index = parts[:-1], parts[-1] + (where == "after")
        else:
            return
        self.manage(
            {"kind": "move_component", "path": path, "parent": parent, "index": index}
        )

    def can_manage(self):
        return bool(
            self.draft
            and self.draft.opened.get("page")
            and not self.draft.dirty
            and not self.conflict
            and not self.saving
            and not self.loading
            and not self.runner.process
            and not self.runner.busy
        )

    def page_review(self, operation, payload, form=None, *, managed=False):
        placement = form is None and payload.get("operation", {}).get("kind") in {
            "move_component",
            "copy_component",
        }
        self.saving = True
        self.controls()

        def finish(error=None):
            self.saving = False
            self.controls()
            if error:
                self.message(error)

        def back(error=None):
            finish(error)
            if placement:
                self.workspace.reveal(self.tree)
                self.tree.setFocus()
            if form is not None:
                if error:
                    note = form.review_error if managed else form.problem
                    note.setText(error)
                    note.show()
                form.open()

        def saved(result, error):
            if error:
                back(error)
                return
            if form is not None:
                form.deleteLater()
            target = result["target"]
            if managed:
                self.page_token = result["reverse"]
                self.reverse_page.setText(
                    "Redo page change" if result["redo"] else "Undo page change"
                )
                removed = target is None
            elif operation == "reverse":
                target = result.get("function_target", target)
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
                    self.clear_target()
                    self.stack.setCurrentWidget(self.welcome)
                    self.toolbar.hide()
                    self.welcome.ready(any(not t.get("removed") for t in self.targets))
                    self.setWindowTitle("hug studio")
                    self.message(
                        "Page removed. Use Edit to review restoration."
                        if managed
                        else "File removed. Use File to review restoration."
                    )
                else:
                    self.load(target)
                finish()

            self.request("project", {}, refreshed)

        def reviewed(data, error):
            if error:
                back(error)
                return
            dialog = SourceReview(self)
            dialog.setWindowTitle("Review " + data["settings"])
            dialog.resize(860, 650)
            layout = QVBoxLayout(dialog)
            split = QSplitter()
            if data.get("page"):
                split.addWidget(PagePreviews(data))
            details = QSplitter(Qt.Orientation.Vertical)
            review_notes = list(data["review"])
            if actor := data.get("actor"):
                review_notes.insert(
                    0,
                    f"Page provider · {actor['name']} from {actor['path']}. Check who can see the page and perform each action.",
                )
            for title, value in [
                ("Access and effects", "\n\n".join(review_notes)),
                ("Python changes", data["diff"]),
            ]:
                area = QPlainTextEdit()
                area.setAccessibleName(title)
                area.setReadOnly(True)
                area.setPlainText(value)
                details.addWidget(area)
            split.addWidget(details)
            layout.addWidget(split)
            approve = dialog.approve
            layout.addWidget(approve)
            buttons = dialog.buttons
            buttons.rejected.connect(dialog.reject)
            buttons.accepted.connect(dialog.accept)
            save = buttons.button(BUTTON.Save)
            save.setEnabled(False)
            if managed:
                save.setText(
                    ("Redo page change" if data["redo"] else "Undo page change")
                    if operation == "reverse"
                    else "Save page change"
                )
            elif operation == "reverse":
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
            layout.addWidget(buttons)
            buttons.button(BUTTON.Cancel).setDefault(True)
            for button in buttons.buttons():
                button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            details.widget(0).setFocus()

            def decision(result):
                if result and approve.isChecked():
                    args = dict(payload, digest=data["digest"])
                    if operation in ("create", "manage"):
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
        from .chooser import Chooser

        dirty = bool(self.draft and self.draft.dirty)
        dialog = Chooser(
            self,
            self.targets,
            self.target,
            self.request,
            allow_new=self.new_action.isEnabled(),
            dirty=dirty,
        )
        result = dialog.exec()
        self.targets = dialog.targets
        selected = dialog.selected
        rescanned = dialog.rescanned
        dialog.deleteLater()
        if rescanned and self.stack.currentWidget() != self.overview:
            self.update_overview(rescanned)
        if result == Chooser.NEW_FUNCTION:
            self.new_function()
        elif result == Chooser.NEW_PAGE:
            self.new_page()
        elif result == Chooser.RECOVERY:
            self.show_recovery(dialog.recovery)
        elif (
            result
            and selected is not None
            and not (dirty and selected == self.target)
            and self.discard_ok()
        ):
            if rescanned and self.overview:
                self.update_overview(rescanned)
            self.load(selected)
        elif rescanned and self.overview:
            if rescanned.get("adaptive"):
                self.show_overview(rescanned)
            else:
                self.update_overview(rescanned)

    def compare(self):
        from .comparison import Comparison

        if not self.compare_action.isEnabled():
            return
        self.loading = True
        self.controls()
        selection = self.selection
        previous = self.draft

        def stop(error):
            self.loading = False
            self.controls()
            self.message(error)

        def opened(current, error):
            if error:
                stop(error)
                return
            dialog = Comparison(self, previous.opened, previous.overrides, current)

            def decision(answer):
                candidate = dialog.candidate
                if not answer or candidate is None:
                    stop("Draft kept. Compare again or Reload to discard it.")
                    return
                payload = {"target": self.target, "revision": current["revision"]}
                if current.get("page"):
                    operation = "layout"
                    payload.update(mode="preview", edits=candidate["edits"])
                else:
                    operation = "preview"
                    payload["overrides"] = candidate

                def checked(result, error):
                    if error:
                        stop("Draft kept. " + error)
                        return
                    self.loading = False
                    self.install(current)
                    self.draft.set(candidate)
                    self.projected = result
                    self.refresh()
                    self.select(selection)
                    self.controls()
                    if self.draft.dirty:
                        self.review()
                    else:
                        self.message("The saved settings include your changes.")

                self.request(operation, payload, checked)

            dialog.finished.connect(decision)
            dialog.open()

        self.request("open", {"target": self.target}, opened)

    def reload(self):
        if self.discard_ok():
            self.load(self.target)

    def load(self, target, field=None, revision=None):
        self.loading = True
        self.controls()
        self.generation += 1
        token = self.generation

        def opened(data, error):
            nonlocal field
            if token != self.generation:
                return
            self.loading = False
            if error:
                if self.draft and self.target == target:
                    self.conflict = True
                    self.preview_timer.stop()
                    error += (
                        " Check the saved source, then Reload or open another target."
                    )
                self.controls()
                self.message(error)
                return
            self.install(data, target=target)
            if revision and data["revision"] != revision:
                self.message(
                    "The form changed. Check the current inputs before editing."
                )
                field = "@form"
            if field in self.rows and self.editable():
                self.select(field)
                editor = self.inspector.widget().findChild(QLineEdit)
                if editor:
                    self.workspace.reveal(editor)
                    editor.setFocus()
                    editor.selectAll()

        self.request("open", {"target": target}, opened)

    def install(self, doc, *, target=None):
        # An automatic refresh of just the example catalog keeps manual output.
        if target is not None and not (
            target == self.target
            and self.draft
            and self.draft.opened["revision"] == doc["revision"]
            and self.draft.opened.get("example_revision") != doc.get("example_revision")
        ):
            self.sample.clear()
        if target is not None and target != self.target:
            self.previous = None
            self.target = target
        elif self.draft and self.draft.opened["revision"] != doc["revision"]:
            self.previous = self.draft.opened if doc.get("page") else None
        self.generation += 1
        self.conflict = False
        self.preview_timer.stop()
        self.stack.setCurrentWidget(self.workspace)
        self.toolbar.show()
        self.draft = Draft(doc)
        self.projected = doc
        self.examples.install(doc)
        self.preview_generation = self.generation
        self.setWindowTitle(doc["name"] + " — hug studio")
        self.selection = None
        self.search.clear()
        self.refresh()
        if self.commands["repair"].isEnabled():
            self.message(
                "Form inputs changed. Choose Page → Repair form inputs to review the saved references."
            )
            return
        self.message(
            doc.get("source_only")
            or (
                "Inputs changed. Choose Repair form settings to review the saved labels and order."
                if doc.get("repair")
                else doc.get("readonly") or self.saved_status()
            )
        )

    def saved_status(self):
        doc = self.draft.opened
        if line := doc.get("body_line"):
            return f"Implement {doc['name']} at line {line}. Press F4 for the Python source."
        return "Up to date"

    def filter_layers(self, text):
        self.clip.update()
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
            self.page_controls()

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
            self.render_canvas()
            self.tree.setCurrentItem(self.rows[self.selection])
        else:
            self.canvas.clear_view()
            self.canvas.hide()
            self.properties()
        self.controls()

    def render_canvas(self):
        self.canvas.show_model(
            self.draft.opened,
            self.draft.overrides,
            self.projected,
            self.selection,
            example_inputs=self.examples.inputs,
        )
        if not self.nodes:
            self.sample.render()

    def trace(self, destination):
        self.select(destination)
        self.workspace.reveal(self.tree)
        self.tree.setFocus()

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
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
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

        def choice(caption, prop, options, current):
            control = QComboBox()
            control.setObjectName("prop-" + prop)
            control.setAccessibleName(caption)
            for value, text in options:
                control.addItem(text, value)
                if type(value) is type(current) and value == current:
                    control.setCurrentIndex(control.count() - 1)
            control.currentIndexChanged.connect(
                lambda _: self.change(key, prop, control.currentData())
            )
            form.addRow(caption, control)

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
            if node.get("library_target"):
                form.addRow("Library import", label(node["library_target"]))
            if kind == "form":
                entry("Button", "button", props.get("button", ""), "Use function name")
            if node.get("fields"):
                form.addRow("Fields", label(", ".join(node["fields"])))
            for name, value in props.items():
                if name not in {"text", "button", "level"}:
                    form.addRow(name.replace("_", " ").capitalize(), label(value))
            if doc.get("actor"):
                layout.addWidget(label("Guarded page · Check access in Python."))
            links = self.canvas.connections.get(key, {})
            if links:
                layout.addWidget(label("Connections", True))
                for destination, effect in links.items():
                    other = self.nodes[destination]
                    peer = other.get("target") or other["kind"]
                    placement = other["properties"].get("key", {}).get(
                        "value"
                    ) or other.get("binding")
                    if placement:
                        peer += " · " + placement
                    refresh = effect == "refresh_on"
                    if kind == "form":
                        detail = (
                            "Refresh after success"
                            if refresh
                            else "Mark stale after success"
                        )
                    else:
                        detail = "Refreshed by" if refresh else "Marked stale by"
                    layout.addWidget(
                        label(
                            detail
                            + " · "
                            + ("dashed outline" if refresh else "dotted outline")
                        )
                    )
                    jump = QPushButton("Select " + peer.replace("&", "&&"))
                    jump.setAccessibleName(f"{detail}. Select {peer}")
                    jump.setObjectName("connection-" + destination)
                    jump.clicked.connect(partial(self.trace, destination))
                    layout.addWidget(jump)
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
            choice(
                "Line wrapping",
                "wrap_result",
                [
                    (None, "Wrap by default"),
                    (False, "Keep lines together"),
                    (True, "Always wrap"),
                ],
                data.get("wrap_result"),
            )
            self.sample.add_to(layout)
        else:
            field = next(f for f in doc["fields"] if f["name"] == key)
            defaults = doc["defaults"]["fields"][key]
            overrides = data.get("fields", {}).get(key, {})
            form.addRow("Parameter", label(key))
            form.addRow("Type", label(field.get("type") or "Unknown"))
            form.addRow("Required", label("Yes" if field["required"] else "No"))
            for prop in ("label", "hint"):
                entry(
                    prop.capitalize(),
                    prop,
                    overrides.get(prop, defaults[prop]["value"]) or "",
                )
            if field["control"] in ("text", "nullable_text"):
                choice(
                    "Visible rows",
                    "rows",
                    [(None, "Default"), *((n, f"{n} rows") for n in range(2, 41))],
                    overrides.get("rows"),
                )
            if field.get("reason"):
                layout.addWidget(label(field["reason"]))
            order = data.get("order", doc["defaults"]["order"]["value"])
            for delta, title in [(-1, "Move up"), (1, "Move down")]:
                move = QPushButton(title)
                move.setEnabled(0 <= order.index(key) + delta < len(order))
                move.clicked.connect(partial(self.move, key, delta))
                layout.addWidget(move)
        for i in range(form.rowCount()):
            item = form.itemAt(i, QFormLayout.ItemRole.LabelRole)
            if item and item.widget():
                item.widget().setObjectName("caption")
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
            if value is not None and value != "":
                data[prop] = value
            else:
                data.pop(prop, None)
        else:
            fields = data.setdefault("fields", {})
            item = fields.setdefault(key, {})
            default = (
                self.draft.opened["defaults"]["fields"][key].get(prop, {}).get("value")
            )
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
        self.message("Unsaved changes" if self.draft.dirty else self.saved_status())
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
            self.preview_generation = token
            if self.rebuild:
                self.refresh()
            else:
                self.render_canvas()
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

            self.controls()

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
                self.workspace.reveal(self.tree)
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
                self.workspace.reveal(field or self.tree)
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
            box.addWidget(buttons)
            cancel.setDefault(True)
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
            or self.loading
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
            if (
                error
                or data["revision"] != revision
                or data.get("example_revision")
                != self.draft.opened.get("example_revision")
            ):
                if not error and not self.draft.dirty:
                    self.load(self.target)
                    return
                self.conflict = True
                self.controls()
                self.message(
                    error
                    or "Files changed outside hug studio. Choose File → Compare with disk to review your draft, or Reload to discard it."
                )

        self.request("status", {"target": self.target}, checked)

    def active_modal_child(self):
        dialog = QApplication.activeModalWidget()
        # QWidget.isAncestorOf stops at the boundary of a separate window.
        while dialog is not None:
            if dialog is self:
                return True
            dialog = dialog.parentWidget()
        return False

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


@contextmanager
def terminal_close(window):
    """Route Ctrl+C through the same checks as closing the main window."""
    if signal.getsignal(signal.SIGINT) != signal.default_int_handler:
        # Respect explicit ignore or a handler installed by the host.
        yield
        return
    requested = False

    def interrupt(*_):
        nonlocal requested
        requested = True

    def check():
        nonlocal requested
        if requested:
            requested = False
            window.close()

    timer = QTimer()
    timer.timeout.connect(check)
    previous = signal.signal(signal.SIGINT, interrupt)
    try:
        timer.start(200)
        yield
    finally:
        signal.signal(signal.SIGINT, previous)
        timer.stop()


def run(binary, args):
    app = QApplication(["hug studio"])
    app.setApplicationName("hug studio")
    app.setWindowIcon(studio_icon())
    with Session(binary, args, native=True) as session:
        if args[2:3] == ["--library"]:
            from .library import LibraryWindow

            window = LibraryWindow(session)
        else:
            window = Studio(session)
        with terminal_close(window):
            window.show()
            return app.exec()
