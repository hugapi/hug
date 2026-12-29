"""Inert examples and separate, one-use Python and interface checks."""

import json
from itertools import pairwise
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .example_edit import ExampleEdit, SampleInputs, sample_fields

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


def _observed(result):
    """Show only an explicitly released scalar or exception name."""
    match result:
        case {"kind": "raises", "value": str(name)} if name.isidentifier():
            return "Observed exception · " + name
        case {"kind": "returns", "value": value} if value is None or type(value) in (
            str,
            int,
            float,
            bool,
        ):
            return "Observed return · " + json.dumps(value, ensure_ascii=False)
    return "Observed result · Withheld"


class _TestReview(QDialog):
    """Only an explicit decision in this modal can use the approval once."""

    def __init__(self, panel, title, op):
        super().__init__(panel.studio)
        self.title = title
        self.op = op
        self.studio = panel.studio
        self.generation = self.studio.generation
        self.selection = {
            "target": self.studio.target,
            "revision": self.studio.draft.opened["revision"],
        }
        self.approval = None
        self.running = self.closed = False
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(f"Review {title}")
        self.resize(580, 470)
        box = QVBoxLayout(self)
        self.summary = QPlainTextEdit("Checking the saved files…")
        self.summary.setAccessibleName(f"{title} review")
        self.summary.setReadOnly(True)
        self.summary.setUndoRedoEnabled(False)
        self.summary.setTabChangesFocus(True)
        box.addWidget(self.summary)
        self.options = QWidget()
        self.options.setEnabled(False)
        box.addWidget(self.options)
        self.trust = QCheckBox("I trust this project, its imports and this one test.")
        self.trust.setEnabled(False)
        box.addWidget(self.trust)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.cancel = QPushButton("Cancel")
        self.cancel.setDefault(True)
        self.cancel.clicked.connect(self.reject)
        self.run = QPushButton("Run this test")
        self.run.setEnabled(False)
        self.run.setAutoDefault(False)
        self.run.clicked.connect(self.execute)
        self.trust.toggled.connect(self.run.setEnabled)
        buttons.addWidget(self.cancel)
        buttons.addWidget(self.run)
        box.addLayout(buttons)

    def begin(self, *controls):
        for previous, current in pairwise(
            (self.summary, *controls, self.trust, self.run)
        ):
            self.setTabOrder(previous, current)
        self.open()
        self.studio.request(self.op, self.selection, self.receive_review)

    def focusNextPrevChild(self, forward):
        if self.run.isEnabled() and self.run.isVisible():
            if forward and self.trust.hasFocus():
                self.run.setFocus(Qt.TabFocusReason)
                return True
            if not forward and self.run.hasFocus():
                self.trust.setFocus(Qt.BacktabFocusReason)
                return True
        return super().focusNextPrevChild(forward)

    def stale(self):
        return self.generation != self.studio.generation or self.studio.conflict

    def receive_review(self, data, error):
        if self.closed:
            return
        if error or self.stale():
            self.verdict(
                None, error or "Reopen the saved function and review it again."
            )
            return
        self.approval = data["approval"]
        self.options.setEnabled(True)
        self.reviewed(data)

    def execute(self):
        if (
            not self.approval
            or not self.trust.isChecked()
            or not self.trust.isEnabled()
        ):
            return
        approval, self.approval = self.approval, None
        if self.stale():
            self.verdict(None, "Reopen the saved function and review it again.")
            return
        self.running = True
        self.options.setEnabled(False)
        self.trust.setEnabled(False)
        self.run.setEnabled(False)
        self.cancel.setEnabled(False)
        self.summary.setPlainText("Running one test…")
        payload = self.selection | self.chosen() | {"approval": approval, "trust": True}
        self.studio.request(self.op, payload, self.verdict)

    def verdict(self, data, error):
        self.running = False
        self.approval = None
        self.options.hide()
        self.trust.setChecked(False)
        self.trust.hide()
        self.run.hide()
        self.cancel.setText("Close")
        self.cancel.setEnabled(True)
        self.setWindowTitle(f"{self.title} result")
        self.summary.setAccessibleName(f"{self.title} result")
        self.summary.setPlainText(self.result_text(data, error))
        self.cancel.setFocus()

    def reject(self):
        if not self.running:
            self.closed = True
            self.approval = None
            self.summary.clear()
            super().reject()


class ExampleTest(_TestReview):
    def __init__(self, panel, case):
        super().__init__(panel, "Python test", "exampletest")
        self.name = panel.choice.currentText()
        self.selection["id"] = case["id"]
        self.expected = None
        box = QVBoxLayout(self.options)
        box.setContentsMargins(0, 0, 0, 0)
        self.show_result = QCheckBox("Show the observed result for this run")
        self.warning = QLabel(
            "Results may contain private data. Studio shows them here without saving or changing the expectation. "
            "Returned text is shown only when it matches the expected text and the test passes. "
            "For exceptions, only recognized built-in names are shown."
        )
        self.warning.setWordWrap(True)
        self.show_result.setAccessibleDescription(self.warning.text())
        box.addWidget(self.show_result)
        box.addWidget(self.warning)
        self.begin(self.show_result)

    def reviewed(self, data):
        self.expected = _expectation(data["expectation"])
        values = json.dumps(data["inputs"], ensure_ascii=False, indent=2)
        self.summary.setPlainText(
            f"{data['file']} · {data['name']} · {self.name}\n\n{data['review']}\n\n"
            f"{self.expected}\n\nInputs\n{values}"
        )
        self.trust.setEnabled(True)
        self.summary.setFocus()

    def chosen(self):
        if self.show_result.isChecked():
            return {"show_result": True}
        self.expected = None
        return {}

    def result_text(self, data, error):
        expected, self.expected = self.expected, None
        self.show_result.setChecked(False)
        if error:
            self.studio.examples.reset()
            return error + "\n\nReview the saved example before trying again."
        text = "Test passed." if data["passed"] else "Test failed."
        if expected:
            text += f"\n\n{expected}\n\n{_observed(data.get('observed'))}"
        return text

    def reject(self):
        if not self.running:
            self.expected = None
            self.show_result.setChecked(False)
        super().reject()


_ADAPTERS = {
    "python": ("Python", "Call the saved function directly."),
    "cli": ("CLI", "Check command-line input and output."),
    "http": ("HTTP", "Check a request through the HTTP router in the worker."),
    "native": (
        "Native",
        "Check an offscreen Flutter session without a window. Requires hug[app].",
    ),
    "flutter": (
        "Flutter",
        "Check a Flutter session without a window. Requires hug[app].",
    ),
    "flutter_web": (
        "Flutter web",
        "Check the Flutter loopback session without drawing widgets. Requires hug[app].",
    ),
    "tui": ("Terminal", "Check a terminal session without a live terminal."),
    "mcp": ("MCP", "Check a local MCP tool over stdio. Requires hug[mcp]."),
    "browser": (
        "Browser",
        "Use a headless browser. Requires the browser extra and a prepared browser.",
    ),
}


class InterfaceTest(_TestReview):
    """Choose one declared case and one of its adapters without exposing values."""

    def __init__(self, panel):
        super().__init__(panel, "interface test", "interfacetest")
        self.resize(620, 520)
        target = self.studio.targets[self.studio.target]
        self.fixture = f"{Path(target['file']).stem}.{target['name']}.hug.json"
        self.requested = None
        self.options.setObjectName("panel")
        form = QFormLayout(self.options)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.case = QComboBox()
        self.case.setAccessibleName("Interface case")
        self.case.setAccessibleDescription(
            f"Choose one saved case from {self.fixture}."
        )
        self.case.setPlaceholderText("Choose a case…")
        form.addRow("&Case", self.case)
        self.adapter = QComboBox()
        self.adapter.setAccessibleName("Adapter")
        self.adapter.setPlaceholderText("Choose an adapter…")
        self.adapter.setEnabled(False)
        form.addRow("&Adapter", self.adapter)
        self.detail = QLabel("Choose a case to see its declared adapters.")
        self.detail.setTextFormat(Qt.PlainText)
        self.detail.setWordWrap(True)
        form.addRow(self.detail)
        self.case.currentIndexChanged.connect(self.select_case)
        self.adapter.currentIndexChanged.connect(self.select_adapter)
        self.run.setText("Run this check")
        self.begin(self.case, self.adapter)

    def reviewed(self, data):
        suite = []
        self.trust.setAccessibleDescription(data["review"])
        if data["docs"]:
            suite.append("documentation")
        if data["doctest"]:
            suite.append("doctest scan")
        notes = "Separate suite checks · " + (", ".join(suite) or "None")
        settings = "Yes" if data["presentation"] else "No"
        self.summary.setPlainText(
            f"{self.fixture}\n\n{data['review']}\n\n"
            f"Saved form settings · {settings}\n{notes}\n"
            "Only saved files are used. Review the fixture and its resources before running a check."
        )
        for case in data["cases"]:
            source = "Example" if case["source"] == "example" else "Explicit input"
            expect = "return" if case["expectation"] == "returns" else "error"
            self.case.addItem(
                f"Case {case['index']} · {source} · Expected {expect}", case
            )
        self.case.setCurrentIndex(-1)
        self.case.setFocus()

    def select_case(self):
        self.adapter.clear()
        case = self.case.currentData()
        if case:
            for name in case["adapters"]:
                self.adapter.addItem(_ADAPTERS[name][0], name)
        self.adapter.setCurrentIndex(-1)
        self.adapter.setEnabled(bool(case))
        self.select_adapter()

    def select_adapter(self):
        self.trust.setChecked(False)
        name = self.adapter.currentData()
        self.trust.setEnabled(bool(name))
        if name:
            title, detail = _ADAPTERS[name]
            index = self.case.currentData()["index"]
            self.trust.setText(
                f"I trust this project and its imports for case {index} through {title}."
            )
        else:
            detail = (
                "Choose an adapter."
                if self.case.currentData()
                else "Choose a case to see its declared adapters."
            )
            self.trust.setText("I trust this project, its imports and this one test.")
        self.detail.setText(detail)
        self.adapter.setAccessibleDescription(detail)

    def chosen(self):
        self.requested = {
            "case": self.case.currentData()["index"],
            "adapter": self.adapter.currentData(),
        }
        return self.requested

    def result_text(self, data, error):
        self.case.clear()
        self.adapter.clear()
        if error:
            return f"{self.fixture}\n\n{error}\n\nReview the saved files before trying again."
        if (
            data["case"] != self.requested["case"]
            or data["adapter"] != self.requested["adapter"]
        ):
            return "Could not confirm the result for the selected check. Check for external effects before trying again."
        adapter = _ADAPTERS[data["adapter"]][0]
        verdict = "passed" if data["passed"] else "failed"
        return f"{self.fixture}\n\nCase {data['case']} · {adapter} · Test {verdict}."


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
        self.test = QPushButton("Review test…")
        self.test.clicked.connect(self.review_test)
        self.samples = QPushButton("Sample inputs…")
        self.capture = QPushButton("Capture inputs…")
        self.samples.clicked.connect(self.sample_dialog)
        self.capture.clicked.connect(self.sample_dialog)
        tests = QHBoxLayout()
        tests.addWidget(self.test)
        tests.addWidget(self.samples)
        box.addLayout(tests)
        self.interface = QPushButton("Review interface test…")
        self.interface.setAccessibleDescription(
            "Review one case and one adapter from the saved .hug.json fixture."
        )
        self.interface.clicked.connect(self.review_interface)
        box.addWidget(self.interface)
        box.addWidget(self.capture)
        commands = QHBoxLayout()
        self.repair = QPushButton("Repair example inputs")
        self.repair.clicked.connect(self.change)
        box.addWidget(self.repair)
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

    def sample_dialog(self):
        if not self.fields or self.studio.sample.expected is not None:
            return
        self.pending = None
        SampleInputs(self, self.sender() is self.capture)

    def preview_inputs(self, selected):
        self.inputs = selected
        self.studio.sample.manual = True
        self.describe()
        self.studio.render_canvas()
        self.capture.setFocus()

    def review_test(self):
        if not self.cases or self.studio.sample.manual:
            return
        case = self.cases[self.choice.currentIndex()]
        if case["expectation"] in ("returns", "raises"):
            self.pending = None
            ExampleTest(self, case)

    def review_interface(self):
        if (
            self.standalone
            and self.interface.isEnabled()
            and not self.studio.sample.manual
        ):
            self.pending = None
            InterfaceTest(self)

    def change(self):
        self.pending = None
        if self.sender() is self.repair:
            ExampleEdit(self, "repair", self.studio.draft.opened["example_repair"])
        elif self.sender() is self.new:
            ExampleEdit(self, "create", {})
        elif self.sender() is self.reverse:
            ExampleEdit(self, "undo", {})
        else:
            action = "replace" if self.sender() is self.edit else "remove"
            ExampleEdit(self, action, self.cases[self.choice.currentIndex()])

    def install(self, doc):
        self.inputs = self.pending = None
        self.studio.sample.expected = None
        self.studio.sample.manual = False
        self.fields = sample_fields(doc)
        self.cases = doc.get("examples", [])
        self.issues = doc.get("example_issues", [])
        self.editable = doc.get("example_editable", False)
        self.standalone = bool(
            doc.get("name")
            and not doc.get("page")
            and not doc.get("surfaces")
            and not doc.get("source_only")
            and not doc.get("repair")
        )
        self.setVisible(
            bool(self.cases or self.issues or self.editable or self.standalone)
            and not doc.get("page")
        )
        self.repair.setVisible(bool(doc.get("example_repair")))
        self.reverse.setText(
            "Redo example change" if self.redo else "Undo example change"
        )
        self.reverse.setVisible(
            bool(
                (self.editable or doc.get("example_repair"))
                and self.token
                and self.token_target == self.studio.target
            )
        )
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
        manual = self.studio.sample.manual
        self.samples.setVisible(
            bool(self.fields) and self.studio.sample.expected is None
        )
        self.samples.setText("Edit sample inputs…" if manual else "Sample inputs…")
        self.capture.setVisible(manual)
        self.interface.setVisible(self.standalone and not manual)
        self.new.setVisible(self.editable and not manual)
        self.details.setVisible(bool(self.cases or self.issues or manual))
        for button in self.choice, self.load, self.test:
            button.setVisible(bool(self.cases) and not manual)
        self.clear.setVisible(bool(self.cases) or manual)
        self.clear.setAccessibleName(
            "Clear sample inputs" if manual else "Clear example"
        )
        self.clear.setEnabled(self.inputs is not None)
        companion = bool(
            self.editable
            and not manual
            and self.cases
            and self.cases[self.choice.currentIndex()].get("case_id")
        )
        self.edit.setVisible(companion)
        self.remove.setVisible(companion)
        self.new.setText("New" if companion else "New example")
        self.new.setAccessibleName("New example")
        self.test.setEnabled(False)
        lines = []
        if manual:
            lines.append(
                "Manual sample · Not run. Capture selected inputs or clear to return to source examples."
            )
        elif self.cases:
            case = self.cases[self.choice.currentIndex()]
            self.test.setEnabled(case["expectation"] in ("returns", "raises"))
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
            if case["expectation"] == "input":
                lines.append("A test needs an expected return or exception.")
        lines.extend(self.issues)
        self.details.setPlainText("\n".join(lines))
        self.load.setAccessibleDescription(self.details.toPlainText())

    def reset(self):
        self.pending = None
        return_focus = self.studio.focusWidget() is self.clear
        if self.inputs is not None:
            self.inputs = None
            self.studio.sample.expected = None
            self.studio.sample.manual = False
            self.studio.render_canvas()
        self.describe()
        if return_focus:
            (self.load if self.cases else self.samples).setFocus()

    def loaded_selection(self):
        """Identify a loaded source case without forwarding its sample values."""
        w = self.studio
        if (
            self.pending
            or self.inputs is None
            or w.sample.expected is None
            or not self.editable
            or not self.standalone
            or not 0 <= self.choice.currentIndex() < len(self.cases)
        ):
            return None
        case = self.cases[self.choice.currentIndex()]
        target = w.targets[w.target]
        origin = (
            f"{target['file']} · {target['name']} · {case['source']} · "
            f"{self.choice.currentText()}"
        )
        return origin, {
            "target": w.target,
            "revision": w.draft.opened["revision"],
            "id": case["id"],
        }

    def request(self):
        if self.pending or not self.cases or self.studio.sample.manual:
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
        self.manual = False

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
            if self.expected or self.manual:
                origin = "Manual sample inputs" if self.manual else "Source example"
                state = origin + "   ·   Not run"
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
