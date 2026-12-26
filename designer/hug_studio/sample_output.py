"""Inert example inputs and sample output, independent of saved presentation."""

import json
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Slot
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .example_edit import ExampleEdit

_EXAMPLE = "Example result"
_NOTE = "Preview only. This text is never saved. No application code runs."
_KIND = {
    "input": "Inputs only",
    "returns": "Expected return",
    "raises": "Expected exception",
}


def _expectation(expected):
    if expected["kind"] == "input":
        return "Inputs only. No expected result."
    if expected["kind"] == "raises":
        return f"Expected exception · {expected['value']}"
    return "Expected return · " + json.dumps(expected["value"], ensure_ascii=False)


class Examples(QWidget):
    """The catalog contains only metadata until a deliberate preview request."""

    def __init__(self, window):
        super().__init__()
        self.studio = window
        self.inputs = None
        self.pending = None
        self.cases = []
        self.issues = []
        self.token = self.token_target = None
        self.redo = False
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        caption = QLabel("Source examples", objectName="caption")
        self.choice = QComboBox()
        self.choice.setAccessibleName("Source examples")
        self.choice.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        caption.setBuddy(self.choice)
        box.addWidget(caption)
        box.addWidget(self.choice)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setTabChangesFocus(True)
        self.details.setAccessibleName("Example source and eligibility")
        self.details.setFixedHeight(self.details.fontMetrics().lineSpacing() * 4 + 16)
        box.addWidget(self.details)
        buttons = QHBoxLayout()
        self.load = QPushButton("Load example")
        self.clear = QPushButton("Clear")
        self.clear.setAccessibleName("Clear example")
        buttons.addWidget(self.load)
        buttons.addWidget(self.clear)
        box.addLayout(buttons)
        commands = QHBoxLayout()
        self.new = QPushButton("New example")
        self.edit = QPushButton("Edit")
        self.remove = QPushButton("Delete")
        self.reverse = QPushButton()
        for button in self.new, self.edit, self.remove:
            button.clicked.connect(self.change)
            commands.addWidget(button)
        self.edit.setAccessibleName("Edit selected companion example")
        self.remove.setAccessibleName("Delete selected companion example")
        self.reverse.clicked.connect(self.change)
        box.addLayout(commands)
        box.addWidget(self.reverse)
        self.choice.currentIndexChanged.connect(self.reset)
        self.load.clicked.connect(self.request)
        self.clear.clicked.connect(self.reset)
        self.install({})

    def change(self):
        self.pending = None
        if self.sender() is self.new:
            ExampleEdit(self, "create", {})
        elif self.sender() is self.reverse:
            ExampleEdit(self, "undo", {})
        else:
            action = "replace" if self.sender() is self.edit else "remove"
            ExampleEdit(self, action, self.cases[self.choice.currentIndex()])

    def install(self, doc):
        self.inputs = self.pending = None
        self.studio.sample.expected = None
        self.cases = doc.get("examples", [])
        self.issues = doc.get("example_issues", [])
        self.editable = doc.get("example_editable", False)
        self.setVisible(
            bool(self.cases or self.issues or self.editable) and not doc.get("page")
        )
        self.new.setVisible(self.editable)
        self.reverse.setText(
            "Redo example change" if self.redo else "Undo example change"
        )
        self.reverse.setVisible(
            bool(
                self.editable and self.token and self.token_target == self.studio.target
            )
        )
        self.details.setVisible(bool(self.cases or self.issues))
        for button in self.choice, self.load, self.clear:
            button.setVisible(bool(self.cases))
        self.choice.blockSignals(True)
        self.choice.clear()
        for index, case in enumerate(self.cases, 1):
            self.choice.addItem(
                case.get("name") or case.get("case_id") or f"Example {index}"
            )
        self.choice.blockSignals(False)
        self.choice.setEnabled(bool(self.cases))
        self.load.setEnabled(bool(self.cases))
        self.describe()

    def describe(self):
        self.clear.setEnabled(self.inputs is not None)
        companion = bool(
            self.editable
            and self.cases
            and self.cases[self.choice.currentIndex()].get("case_id")
        )
        self.edit.setVisible(companion)
        self.remove.setVisible(companion)
        self.new.setText("New" if companion else "New example")
        self.new.setAccessibleName("New example")
        lines = []
        if self.cases:
            case = self.cases[self.choice.currentIndex()]
            target = self.studio.targets[self.studio.target]
            location = Path(target["file"]).name
            if case["line"]:
                location += f" · line {case['line']}"
            elif case["source"] == "companion":
                location = f"{Path(location).stem}.{target['name']}.examples.json"
            lines.append(f"{case['source']} · {location}")
            lines.append(
                self.studio.sample.expected
                or f"{_KIND[case['expectation']]} · Ready to preview."
            )
        lines.extend(self.issues)
        self.details.setPlainText("\n".join(lines))
        self.load.setAccessibleDescription(self.details.toPlainText())

    def reset(self):
        self.pending = None
        if self.clear.hasFocus():
            self.load.setFocus()
        if self.inputs is not None:
            self.inputs = None
            self.studio.sample.expected = None
            self.studio.render_canvas()
        self.describe()

    def request(self):
        if self.pending or not self.cases:
            return
        w = self.studio
        case = self.cases[self.choice.currentIndex()]
        token = self.pending = object()
        generation = w.generation

        def loaded(data, error):
            if self.pending is not token:
                return
            self.pending = None
            if generation != w.generation or not self.isEnabled():
                return
            if error:
                self.reset()
                w.message(error)
                return
            self.inputs = data["inputs"]
            w.sample.expected = _expectation(data["expectation"])
            self.describe()
            w.render_canvas()

        w.request(
            "examplepreview",
            {
                "target": w.target,
                "revision": w.draft.opened["revision"],
                "id": case["id"],
            },
            loaded,
        )


class SampleOutput(QObject):
    """Keep the sample across inspector and form rebuilds in the same editor."""

    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.clear()

    def clear(self):
        self._text = ""
        self.expected = None

    def add_to(self, layout):
        editor = QPlainTextEdit()
        editor.setObjectName("sample-output")
        editor.setAccessibleName("Sample output")
        editor.setAccessibleDescription(_NOTE)
        editor.setPlaceholderText(_EXAMPLE)
        editor.setTabChangesFocus(True)
        editor.setFixedHeight(4 * editor.fontMetrics().lineSpacing() + 24)
        editor.setStyleSheet("""
            QPlainTextEdit {background:white; color:#17324b; border:1px solid #809ab5;
                border-radius:5px; padding:6px}
            QPlainTextEdit:focus {border:2px solid #245c90; padding:5px}
        """)
        editor.setPlainText(self._text)
        editor.textChanged.connect(self._changed)

        caption = QLabel("Sample output", objectName="caption")
        caption.setBuddy(editor)
        layout.addWidget(caption)
        layout.addWidget(editor)
        note = QLabel(_NOTE)
        note.setTextFormat(Qt.PlainText)
        note.setWordWrap(True)
        layout.addWidget(note)

    @Slot()
    def _changed(self):
        self._text = self.sender().toPlainText()
        self.render()

    def render(self):
        """Reapply plain text to the installed result widget after a preview."""
        # A multiline function parameter can itself be named "result".
        value = self._text or self.expected or _EXAMPLE
        note = self.canvas.widget().findChild(QLabel, "previewNote")
        if note:
            if self.expected:
                state = "Source example   ·   Not run"
                if self._text:
                    state += "   ·   Showing manual sample output"
            else:
                state = "Sample data only"
            note.setText("Design preview   ·   " + state)
        for result in self.canvas.widget().findChildren(QPlainTextEdit, "result"):
            if (
                result.isReadOnly()
                and result.parentWidget().property("hugKey") == "@result"
            ):
                if result.toPlainText() != value:
                    result.setPlainText(value)
                return
