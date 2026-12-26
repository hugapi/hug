"""Keyboard browser for static, launcher-selected library data."""

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QPlainTextEdit,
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


def describe(catalog, call):
    lines = ["Static inspection · No library code has run.", *catalog["warnings"]]
    if not call:
        if catalog["modules"] or catalog["callables"]:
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
    for field in call["fields"]:
        binding = field["binding"].replace("_", " ")
        required = "Required" if field["required"] else "Optional"
        info = [f"{field['name']} · {binding} · {required}"]
        for label, key in (
            ("Declared type", "type"),
            ("Stub type", "stub_type"),
            ("Default", "default"),
            ("Control", "control"),
        ):
            if field[key] is not None:
                info.append(f"{label} · {field[key]}")
        if not field["control"] or field.get("inferred_type"):
            info.append(field["reason"] or "Unknown control")
        for hint in call["suggestions"]:
            if hint["name"] == field["name"]:
                label = "Conflicting suggestion" if hint["conflict"] else "Suggestion"
                info.append(f"{label} · {hint['annotation']} — {hint['reason']}")
        lines.append("\n".join(info))
    return "\n\n".join(lines)


class LibraryWindow(QMainWindow):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.pool = QThreadPool(self)
        self.job = None
        self.data = None
        self.entries = []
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
        self.parent_action.triggered.connect(lambda: self.load(self.data["parent"]))
        bar.addAction(self.parent_action)
        self.refresh = menu.addAction("Refresh")
        self.refresh.setShortcut(QKeySequence.StandardKey.Refresh)
        self.refresh.triggered.connect(self.reload)
        bar.addAction(self.refresh)
        find = menu.addAction("Find")
        find.setShortcut(QKeySequence.StandardKey.Find)
        find.triggered.connect(self.focus_search)
        close = menu.addAction("Close")
        close.setShortcut(QKeySequence.StandardKey.Close)
        close.triggered.connect(self.close)

        split = QSplitter()
        self.setCentralWidget(split)
        left = QWidget()
        left.setObjectName("panel")
        listing = QVBoxLayout(left)
        self.module = QLabel("Reading source…")
        self.module.setTextFormat(Qt.TextFormat.PlainText)
        self.module.setWordWrap(True)
        self.module.setObjectName("heading")
        listing.addWidget(self.module)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Name, signature or documentation")
        label = QLabel("&Search this module")
        label.setBuddy(self.search)
        listing.addWidget(label)
        listing.addWidget(self.search)
        self.results = QListWidget()
        self.results.setAccessibleName("Library results")
        listing.addWidget(self.results)
        split.addWidget(left)
        right = QWidget()
        right.setObjectName("panel")
        layout = QVBoxLayout(right)
        self.heading = QLabel()
        self.heading.setObjectName("heading")
        self.heading.setTextFormat(Qt.TextFormat.PlainText)
        self.heading.setWordWrap(True)
        layout.addWidget(self.heading)
        self.details = QPlainTextEdit()
        self.details.setAccessibleName("Function details")
        self.details.setReadOnly(True)
        self.details.setTabChangesFocus(True)
        layout.addWidget(self.details)
        split.addWidget(right)
        split.setSizes([330, 620])
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.activate)
        self.results.currentRowChanged.connect(self.select)
        self.results.itemActivated.connect(self.activate)
        self.load(None)

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def reload(self):
        call = self.current()
        self.load(self.current_module, call.get("name") if call else None, keep=True)

    def load(self, module, selected=None, keep=False):
        if self.job:
            return
        self.current_module = module
        self.keep = keep
        self.selected = selected
        for widget in (self.results, self.search, self.refresh, self.parent_action):
            widget.setEnabled(False)
        self.statusBar().showMessage("Reading source…")
        self.job = Request(self.session, "library", {"module": module})
        self.job.reply.done.connect(self.received, Qt.ConnectionType.QueuedConnection)
        self.pool.start(self.job)

    def received(self, data, error):
        self.job = None
        self.refresh.setEnabled(True)
        if error:
            self.statusBar().showMessage(error)
            self.heading.setText("Could not read this module")
            self.details.setPlainText(error)
            self.results.clear()
            self.entries = []
            self.data = None
            return
        self.data = data
        self.parent_action.setEnabled(bool(data["parent"]))
        self.module.setText(f"{data['module']} · {ORIGINS[data['kind']]}")
        self.setWindowTitle(data["module"] + " — hug studio")
        self.results.setEnabled(True)
        self.search.setEnabled(True)
        if not self.keep:
            self.search.clear()
        self.filter()
        wanted = self.selected or data["selected"]
        for i, entry in enumerate(self.entries):
            if "target" in entry and entry["name"] == wanted:
                self.results.setCurrentRow(i)
                break
        self.focus_search()

    def filter(self):
        if not self.data:
            return
        text = self.search.text().strip().casefold()
        self.results.clear()
        self.entries = []
        for entry in self.data["modules"] + self.data["callables"]:
            if any(
                text in (entry.get(k) or "").casefold()
                for k in ("name", "doc", "origin", "signature", "stub_signature")
            ):
                self.entries.append(entry)
                prefix = "" if "target" in entry else "Module · "
                self.results.addItem(prefix + entry["name"])
        self.select(-1)
        count = len(self.entries)
        self.statusBar().showMessage(
            f"{count} result" if count == 1 else f"{count} results"
        )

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
            self.load(chosen["name"])
        else:
            self.results.setFocus()

    def select(self, row):
        if not self.data:
            return
        item = self.entries[row] if row >= 0 else {}
        self.heading.setText(item.get("target", self.data["module"]))
        self.details.setPlainText(
            describe(self.data, item if "target" in item else None)
        )

    def closeEvent(self, event):
        self.pool.waitForDone()
        super().closeEvent(event)
