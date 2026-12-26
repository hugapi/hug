"""Review a project layout preference without importing the project."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .overview import _label, origins


def _identities(plan):
    return {
        e["target"]: f"{e['file']} · {e['name']}"
        for e in plan["entries"]
        if e["eligible"]
    }


class Settings(QDialog):
    def __init__(self, studio, plan, history):
        super().__init__(studio)
        self.resize(660, 530)
        self.request = studio.request
        self.scope = plan.get("scope", "project")
        self.child = self.scope != "project"
        self.history = plan["history"] if history else None
        self.setWindowTitle(
            self.history.capitalize() + " layout"
            if history
            else "Group layout"
            if self.child
            else "Project layout"
        )
        self.op = "adaptive_undo" if history else "adaptive_layout"
        self.payload = {}
        self.busy = False
        self.digest = None
        outer = QVBoxLayout(self)
        self.steps = QStackedWidget()
        outer.addWidget(self.steps)
        self.status = _label("")
        outer.addWidget(self.status)
        if not history:
            self.build_editor(plan)
        review = QWidget()
        self.steps.addWidget(review)
        column = QVBoxLayout(review)
        self.summary = QPlainTextEdit()
        self.summary.setAccessibleName("Proposed layout and order")
        self.summary.setReadOnly(True)
        self.summary.setTabChangesFocus(True)
        self.summary.setVisible(not history)
        column.addWidget(self.summary)
        self.diff = QPlainTextEdit()
        self.diff.setReadOnly(True)
        self.diff.setAccessibleName("Exact changes to hug.layout.toml")
        self.diff.setTabChangesFocus(True)
        column.addWidget(self.diff, 2)
        self.ack = QCheckBox("I reviewed the changes to hug.layout.toml.")
        self.ack.setEnabled(False)
        column.addWidget(self.ack)
        self.save = QPushButton("Save " + (self.history or "layout"))
        self.save.setEnabled(False)
        self.ack.toggled.connect(self.save.setEnabled)
        buttons = QHBoxLayout()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        if not history:
            back = QPushButton("Back")
            back.clicked.connect(self.back)
            buttons.addWidget(back)
        self.save.clicked.connect(self.commit)
        buttons.addWidget(self.save)
        column.addLayout(buttons)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        if history:
            QTimer.singleShot(0, self.review)

    def build_editor(self, plan):
        draft = QWidget()
        self.steps.addWidget(draft)
        column = QVBoxLayout(draft)
        column.addWidget(_label(f"{self.scope}    ·    {origins(plan)}", "origin"))
        column.addWidget(
            _label(
                "Use the parent layout to follow future changes. Automatic adapts to this group alone."
                if self.child
                else "Choose how the project opens. This changes presentation only."
            )
        )
        self.layout_choice = QComboBox()
        self.layout_choice.setAccessibleName(
            "Group layout" if self.child else "Project layout"
        )
        if self.child:
            self.layout_choice.addItem("Use parent layout", "inherit")
        for value, title in (
            ("auto", "Automatic"),
            ("grid", "Grid"),
            ("stack", "Stack"),
            ("sidebar", "Sidebar"),
        ):
            self.layout_choice.addItem(title, value)
        self.layout_choice.setCurrentIndex(
            self.layout_choice.findData(plan["preference"])
        )
        column.addWidget(self.layout_choice)
        column.addWidget(QLabel("Function order"))
        self.names = _identities(plan)
        self.order = list(plan["order"])
        self.ids = list(self.names)
        self.listing = QListWidget()
        self.listing.setAccessibleName("Function order")
        self.listing.addItems(list(self.names.values()))
        column.addWidget(self.listing)
        actions = QHBoxLayout()
        self.up = QPushButton("Move up")
        self.down = QPushButton("Move down")
        self.up.clicked.connect(lambda: self.move(-1))
        self.down.clicked.connect(lambda: self.move(1))
        self.listing.currentRowChanged.connect(self.changed)
        self.listing.setCurrentRow(0)
        discovery = QPushButton(
            "Use inherited order" if self.child else "Use discovery order"
        )
        discovery.clicked.connect(self.discovery)
        for b in (self.up, self.down, discovery):
            actions.addWidget(b)
        column.addLayout(actions)
        buttons = QHBoxLayout()
        reset = QPushButton(
            "Reset to parent settings" if self.child else "Reset layout and order"
        )
        reset.clicked.connect(self.reset)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.propose = QPushButton("Review layout")
        self.propose.clicked.connect(self.review)
        for b in (reset, cancel, self.propose):
            buttons.addWidget(b)
        column.addLayout(buttons)

    def changed(self, index):
        self.up.setEnabled(index > 0)
        self.down.setEnabled(0 <= index < len(self.ids) - 1)

    def move(self, step):
        i = self.listing.currentRow()
        j = i + step
        self.ids.insert(j, self.ids.pop(i))
        self.listing.insertItem(j, self.listing.takeItem(i))
        self.listing.setCurrentRow(j)
        self.order = self.ids[: max(len(self.order), i + 1, j + 1)]
        self.listing.setFocus()

    def discovery(self):
        self.order = []
        self.listing.clear()
        self.status.setText("Review the layout to see the resulting order.")

    def reset(self):
        self.layout_choice.setCurrentIndex(0)
        self.discovery()

    def back(self):
        self.digest = None
        self.ack.setChecked(False)
        self.steps.setCurrentIndex(0)
        self.status.clear()
        self.layout_choice.setFocus()

    def review(self):
        if self.busy or not self.isVisible():
            return
        if not self.history:
            self.payload = {
                "scope": self.scope,
                "layout": self.layout_choice.currentData(),
                "order": self.order,
            }
        self.ask(self.payload)

    def commit(self):
        if self.digest and self.ack.isChecked() and not self.busy:
            self.ask(dict(self.payload, digest=self.digest))

    def ask(self, payload):
        self.busy = True
        self.steps.setEnabled(False)
        saving = "digest" in payload
        self.status.setText("Saving…" if saving else "Checking the current files…")

        def completed(data, error):
            self.busy = False
            self.steps.setEnabled(True)
            if error:
                self.digest = None
                self.ack.setChecked(False)
                self.ack.setEnabled(False)
                self.status.setText(error)
                return
            if saving:
                if data.get("saved") is True:
                    self.accept()
                return
            if not self.history:
                plan = data["adaptive"]
                if plan.get("scope", "project") != self.scope:
                    self.status.setText(
                        "The selected group changed. Refresh the project before editing."
                    )
                    return
                self.summary.setPlainText(
                    f"{self.scope} · {plan['layout']}    ·    {origins(plan)}\n"
                    + "\n".join(_identities(plan).values())
                )
                self.steps.setCurrentIndex(1)
            self.digest = data["digest"]
            self.diff.setPlainText(data["diff"])
            self.status.clear()
            self.ack.setEnabled(True)
            self.ack.setFocus()

        self.request(self.op, payload, completed)

    def reject(self):
        if not self.busy:
            super().reject()
