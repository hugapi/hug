"""Collect a typed signature. Only the Rust editor produces or writes Python."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QFontDatabase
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
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .new_page import _module, _note, _public

_TYPES = ["str", "int", "float", "bool", "list[str]"]


def _combo(options, selected=None):
    control = QComboBox()
    control.addItems(options)
    if selected:
        control.setCurrentText(selected)
    return control


def _row(form, title, widget):
    widget.setAccessibleName(title.replace("&", ""))
    form.addRow(title, widget)
    return widget


class _Input(QWidget):
    """Keep a draft per input, including the values of temporarily hidden controls."""

    changed = Signal()

    def __init__(self, name, kind, mode):
        super().__init__()
        self.form = QFormLayout(self)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.name = _row(self.form, "Input &name", QLineEdit(name))
        self.kind = _row(self.form, "Python &type", _combo(_TYPES, kind))
        self.nullable = QCheckBox("Allow None")
        self.form.addRow(self.nullable)
        self.choices = _row(self.form, "&Choices", QPlainTextEdit())
        self.choices.setPlaceholderText("One per line. Leave empty for free text.")
        self.choices.setTabChangesFocus(True)
        self.choices.setMaximumHeight(86)
        self.mode = _row(
            self.form, "&Default", _combo(["Required", "Use a value", "None"], mode)
        )
        self.value = _row(self.form, "Default &value", QLineEdit())
        self.flag = _row(self.form, "Default &value", _combo(["False", "True"]))
        self.choice = _row(self.form, "Default &value", QComboBox())
        self.choice.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._chosen = None
        self.choice.currentIndexChanged.connect(self._select)
        self.flag.currentIndexChanged.connect(lambda: self.changed.emit())
        self.value.textChanged.connect(lambda: self.changed.emit())
        self.name.textChanged.connect(lambda: self.changed.emit())
        self.choices.textChanged.connect(self._options)
        self.kind.currentIndexChanged.connect(self._options)
        self.nullable.toggled.connect(self._options)
        self.mode.currentIndexChanged.connect(self._options)
        self._options()

    def _select(self):
        self._chosen = self.choice.currentData()
        self.changed.emit()

    def _choices(self):
        text = self.choices.toPlainText()
        if self.kind.currentText() == "str" and text:
            return text.removesuffix("\n").split("\n")
        return []

    def _options(self):
        kind = self.kind.currentText()
        items = self._choices()
        if items:
            with QSignalBlocker(self.choice):
                self.choice.clear()
                self.choice.addItem("Select a choice")
                for item in items:
                    self.choice.addItem(item, item)
                if self._chosen in items:
                    self.choice.setCurrentIndex(items.index(self._chosen) + 1)
        fixed = self.mode.currentIndex() == 1 and kind != "list[str]"
        self.form.setRowVisible(self.choices, kind == "str")
        self.form.setRowVisible(self.choice, fixed and bool(items))
        self.form.setRowVisible(self.flag, fixed and kind == "bool")
        self.form.setRowVisible(self.value, fixed and not items and kind != "bool")
        self.changed.emit()

    def payload(self):
        kind = self.kind.currentText()
        mode = ("required", "value", "none")[self.mode.currentIndex()]
        initial = {"kind": mode}
        field = {
            "name": self.name.text(),
            "kind": kind,
            "nullable": self.nullable.isChecked(),
            "initial": initial,
        }
        choices = self._choices()
        if choices:
            field["choices"] = choices
        if mode == "value":
            if choices:
                initial["value"] = self.choice.currentData()
            elif kind == "bool":
                initial["value"] = self.flag.currentText().lower()
            else:
                # Numeric defaults stay strings until Rust parses the exact value.
                initial["value"] = self.value.text()
        return field


def _problem(field):
    if not _public(field["name"]):
        return "Enter a public Python name."
    choices = field.get("choices", [])
    if len(choices) != len(set(choices)) or any(not item.strip() for item in choices):
        return "Use a different nonempty choice on each line."
    default = field["initial"]
    if default["kind"] == "none" and not field["nullable"]:
        return "Check Allow None before using None as a default."
    if default["kind"] == "value":
        if field["kind"] == "list[str]":
            return "Choose Required or allow None. A list cannot use a shared default."
        if choices and default["value"] is None:
            return "Select a default from the current choices."
    return ""


class NewFunction(QDialog):
    """Keep the draft open during review. Only an acknowledged save can accept."""

    def __init__(self, parent, targets, request):
        super().__init__(parent)
        self.request = request
        self.target = self.body_line = self.reverse = self.saved = None
        self.saving = False
        self._pending = self._review = None
        self._files = {t["file"].casefold() for t in targets if not t.get("removed")}
        self.finished.connect(self._closed)
        self.setWindowTitle("New function")
        self.resize(685, 585)
        box = QVBoxLayout(self)
        self.steps = QStackedWidget()
        box.addWidget(self.steps)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.steps.addWidget(scroll)
        panel = QWidget()
        panel.setObjectName("panel")
        scroll.setWidget(panel)
        form = QVBoxLayout(panel)
        info = QFormLayout()
        form.addLayout(info)
        self.path = _row(info, "New Python &file", QLineEdit("actions.py"))
        self.name = _row(info, "F&unction name", QLineEdit("calculate_shipping"))
        self.return_type = _row(
            info, "&Return type", _combo(["No annotation", *_TYPES], "float")
        )

        bar = QHBoxLayout()
        form.addLayout(bar)
        heading = QLabel("Inputs")
        heading.setObjectName("heading")
        bar.addWidget(heading)
        bar.addStretch()

        def button(title, callback):
            control = QPushButton(title)
            control.setAutoDefault(False)
            control.clicked.connect(callback)
            bar.addWidget(control)
            return control

        self.add = button("&Add input", lambda: self._add())
        self.up = button("Move up", lambda: self._move(-1))
        self.down = button("Move down", lambda: self._move(1))
        self.remove = button("Remove", self._remove)
        parts = QHBoxLayout()
        form.addLayout(parts, 1)
        self.inputs = QListWidget()
        self.inputs.setAccessibleName("Inputs in signature order")
        self.inputs.setMinimumWidth(160)
        self.inputs.setSpacing(2)
        parts.addWidget(self.inputs, 2)
        self.fields = QStackedWidget()
        parts.addWidget(self.fields, 3)
        self.inputs.currentRowChanged.connect(self._select)
        note = _note()
        note.setText(
            "No route is registered. Write the function body in Python after saving. Use only public defaults and choices."
        )
        form.addWidget(note)

        review = QWidget()
        self.steps.addWidget(review)
        details = QVBoxLayout(review)
        self.warning = _note()
        details.addWidget(self.warning)
        tabs = QTabWidget()
        details.addWidget(tabs)
        for title in ("Python changes", "New file"):
            area = QPlainTextEdit()
            area.setAccessibleName(title)
            area.setReadOnly(True)
            area.setTabChangesFocus(True)
            area.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            area.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            tabs.addTab(area, title)
        self.tabs = tabs
        self.acknowledge = QCheckBox(
            "I reviewed the Python and will implement the function body."
        )
        details.addWidget(self.acknowledge)
        self.problem = _note()
        box.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.back = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self.back.clicked.connect(self.reject)
        self.primary = buttons.addButton(
            "Review function", QDialogButtonBox.ButtonRole.ActionRole
        )
        self.primary.clicked.connect(self._submit)
        self.acknowledge.toggled.connect(self._update)
        box.addWidget(buttons)
        self._add("weight", "float")
        self._add("international", "bool", "Use a value")
        self.inputs.setCurrentRow(0)
        self.name.textChanged.connect(self._update)
        self.path.textChanged.connect(self._update)
        self.return_type.currentIndexChanged.connect(self._update)
        self._edit()
        self.path.setFocus()
        self.path.selectAll()

    def _add(self, name="", kind="str", mode="Required"):
        editor = _Input(name, kind, mode)
        editor.changed.connect(self._update)
        self.fields.addWidget(editor)
        QWidget.setTabOrder(editor.choice, self.primary)
        QWidget.setTabOrder(self.primary, self.back)
        self.inputs.addItem("")
        self.inputs.setCurrentRow(self.inputs.count() - 1)
        editor.name.setFocus()

    def _select(self, row):
        self.fields.setCurrentIndex(row)
        self._update()

    def _move(self, step):
        row = self.inputs.currentRow()
        index = row + step
        if not 0 <= index < self.inputs.count():
            return
        editor = self.fields.widget(row)
        with QSignalBlocker(self.inputs):
            item = self.inputs.takeItem(row)
            self.inputs.insertItem(index, item)
            self.fields.removeWidget(editor)
            self.fields.insertWidget(index, editor)
            self.inputs.setCurrentRow(index)
        self._select(index)
        self.inputs.setFocus()

    def _remove(self):
        row = self.inputs.currentRow()
        editor = self.fields.widget(row)
        with QSignalBlocker(self.inputs):
            self.inputs.takeItem(row)
            self.fields.removeWidget(editor)
            editor.deleteLater()
            self.inputs.setCurrentRow(min(row, self.inputs.count() - 1))
        self._select(self.inputs.currentRow())
        (self.inputs if self.inputs.count() else self.add).setFocus()

    def payload(self):
        return {
            "signature": {
                "path": self.path.text(),
                "name": self.name.text(),
                "result": self.return_type.currentText()
                if self.return_type.currentIndex()
                else None,
                "fields": [
                    self.fields.widget(i).payload() for i in range(self.fields.count())
                ],
            }
        }

    def _issue(self):
        if not _module(self.path.text()):
            return "Use a new sibling Python file such as actions.py."
        if self.path.text().casefold() in self._files:
            return "That file already exists. Choose another filename."
        if not _public(self.name.text()):
            return "Enter a public Python function name."
        names = set()
        for index, field in enumerate(self.payload()["signature"]["fields"], 1):
            reason = _problem(field)
            if reason:
                return f"Input {index}. {reason}"
            if field["name"] in names:
                return f"Input {index}. Choose a distinct name."
            names.add(field["name"])
        return ""

    def _update(self):
        count = self.fields.count()
        row = self.inputs.currentRow()
        self.up.setEnabled(row > 0)
        self.down.setEnabled(0 <= row < count - 1)
        self.remove.setEnabled(row >= 0)
        self.add.setEnabled(count < 512)
        for i in range(count):
            field = self.fields.widget(i)
            self.inputs.item(i).setText(
                f"{i + 1}. {field.name.text() or 'New input'} · {field.kind.currentText()}"
            )
        issue = self._issue()
        self.problem.setText(issue)
        self.problem.setVisible(bool(issue))
        self.primary.setAccessibleDescription(issue)
        self.primary.setEnabled(
            not issue
            and self._pending is None
            and (not self._review or self.acknowledge.isChecked())
        )

    def _edit(self, error=""):
        self._review = None
        self.steps.setCurrentIndex(0)
        self.steps.setEnabled(True)
        self.primary.setText("Review function")
        self.primary.setDefault(True)
        self.back.setText("Cancel")
        self.back.setEnabled(True)
        self.acknowledge.setChecked(False)
        self._update()
        if error:
            self.problem.setText(error)
            self.problem.show()
            self.primary.setAccessibleDescription(error)
        self.name.setFocus()

    def _submit(self):
        if self._pending is not None or self._issue():
            return
        payload = self.payload()
        self.saving = self._review is not None
        if self.saving:
            signature, review = self._review
            if not self.acknowledge.isChecked() or payload != signature:
                self.saving = False
                self._edit("The draft changed. Review it again before saving.")
                return
            payload.update(mode="save", digest=review["digest"], acknowledged=True)
        else:
            payload["mode"] = "review"
        self._pending = ticket = object()
        self.primary.setEnabled(False)
        self.back.setEnabled(not self.saving)
        self.steps.setEnabled(False)
        self.problem.setText("Saving…" if self.saving else "Checking the signature…")
        self.problem.show()

        def finished(data, error):
            if self._pending is not ticket:
                return
            self._pending = None
            saving, self.saving = self.saving, False
            if error:
                self._edit(error)
            elif saving:
                self._saved(data)
            elif payload["signature"] != self.payload()["signature"]:
                self._edit("The draft changed. Review the current inputs.")
            else:
                self._reviewed(data)

        self.request("stub", payload, finished)

    def _reviewed(self, data):
        if not (
            isinstance(data, dict)
            and data.get("name") == self.name.text()
            and data.get("settings") == self.path.text()
            and all(
                isinstance(data.get(k), str) and data[k]
                for k in ("digest", "source", "diff")
            )
            and type(data.get("body_line")) is int
            and data["body_line"] > 0
            and isinstance(data.get("review"), list)
            and data["review"]
            and all(isinstance(note, str) for note in data["review"])
        ):
            self._edit(
                "Could not verify the proposed Python. Review the inputs and try again."
            )
            return
        self._review = (self.payload(), data)
        self.warning.setText(
            f"{data['settings']} · Implement at line {data['body_line']}\n"
            + "\n".join(data["review"])
        )
        self.tabs.widget(0).setPlainText(data["diff"])
        self.tabs.widget(1).setPlainText(data["source"])
        self.tabs.setCurrentIndex(0)
        self.steps.setCurrentIndex(1)
        self.steps.setEnabled(True)
        self.back.setText("Back to inputs")
        self.primary.setText("Save function")
        self.back.setDefault(True)
        self._update()
        self.back.setFocus()

    def _saved(self, data):
        if not (
            isinstance(data, dict)
            and type(data.get("target")) is int
            and data["target"] >= 0
            and type(data.get("body_line")) is int
            and data["body_line"] == self._review[1]["body_line"]
            and isinstance(data.get("reverse"), str)
            and data["reverse"]
            and data.get("redo") is False
        ):
            self._edit(
                "Could not verify the save. Check the project files before reviewing again."
            )
            return
        self.target = data["target"]
        self.body_line = data["body_line"]
        self.reverse = data["reverse"]
        self.saved = data
        super().accept()

    def _closed(self):
        self._pending = None

    def accept(self):
        # An implicit dialog acceptance cannot stand in for a reviewed save.
        if self.primary.isEnabled():
            self._submit()

    def reject(self):
        if self.saving:
            return
        if self._review is not None:
            self._edit()
        else:
            super().reject()
