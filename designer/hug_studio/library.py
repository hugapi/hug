"""Keyboard browser for static, launcher-selected library data."""

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QThreadPool
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QPlainTextEdit,
    QSizePolicy,
    QSplitter,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .desktop import STYLE, Request

ORIGINS = {
    "project": "Project",
    "stdlib": "Standard library",
    "installed": "Installed package",
}


def describe(catalog, call, *, no_matches=False):
    lines = ["Static inspection · No library code has run.", *catalog["warnings"]]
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
        for label, key in (
            ("Declared type", "type"),
            ("Stub type", "stub_type"),
            ("Inferred type", "inferred_type"),
            ("Default", "default"),
            ("Control", "control"),
        ):
            if field[key] is not None:
                info.append(f"{label} · {field[key]}")
        if not field["control"] or field.get("inferred_type"):
            info.append(field["reason"] or "Unknown control")
        for hint in by_name.get(field["name"], ()):
            label = "Conflicting suggestion" if hint["conflict"] else "Suggestion"
            info.append(f"{label} · {hint['annotation']} — {hint['reason']}")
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
        self.job = Request(self.session, "library", {"module": module})
        self.job.reply.done.connect(self.received, Qt.ConnectionType.QueuedConnection)
        self.pool.start(self.job)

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

    def closeEvent(self, event):
        if not self.pool.waitForDone(1500):
            self.session.interrupt()
            if not self.pool.waitForDone(1000):
                self.statusBar().showMessage("Waiting for the library reader to stop…")
                event.ignore()
                return
        super().closeEvent(event)
