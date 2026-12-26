"""Edit only companion cases. The editor validates, proposes and applies each diff."""

import json
import math
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .new_page import _note, _row

_MISSING = object()
_TYPES = {"str": "text", "int": "integer", "float": "number"}
_VALUES = {"true": True, "false": False, "null": None, "omit": _MISSING}


class Scalar(QWidget):
    """Discriminate omitted inputs, nulls and empty strings before JSON encoding."""

    def __init__(self, field=None):
        super().__init__()
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.kind = QComboBox()
        self.kind.setPlaceholderText("Choose…")
        self.text = QLineEdit()
        box.addWidget(self.kind)
        box.addWidget(self.text, 1)
        self.label = field["name"] if field else "Expectation"
        self.kind.setAccessibleName(self.label + " type")
        self.text.setAccessibleName(self.label + " value")
        add = self.kind.addItem
        if not field:
            add("Inputs only", "input")
            for key in ("number", "text", "true", "false", "null"):
                add("Return " + key, key)
            add("Raise exception", "raises")
        else:
            if not field["required"]:
                add("Omit input", "omit")
            if field["binding"] in ("positional_or_keyword", "keyword_only"):
                ty = (field.get("type") or "").removesuffix(" | None")
                if field.get("choices"):
                    for choice in field["choices"]:
                        add(json.dumps(choice, ensure_ascii=False), "choice")
                elif ty == "bool":
                    add("True", "true")
                    add("False", "false")
                elif ty in _TYPES:
                    key = _TYPES[ty]
                    add(key.title(), key)
                if field["control"].startswith("nullable_"):
                    add("Null", "null")
        if not self.kind.count():
            self.kind.setPlaceholderText("Unsupported input")
        self.kind.currentIndexChanged.connect(self.show_value)
        self.kind.setCurrentIndex(
            0 if field and (not field["required"] or self.kind.count() == 1) else -1
        )
        self.show_value()

    def show_value(self):
        prompt = {
            "text": "Plain text, blank for an empty string",
            "raises": "Exception name, e.g. ValueError",
            "number": "Number, e.g. 12.5",
            "integer": "Whole number, e.g. 0",
        }.get(self.kind.currentData())
        self.text.setVisible(bool(prompt))
        self.text.setPlaceholderText(prompt or "")

    def set_value(self, value, expectation=None):
        if expectation in ("raises", "input"):
            key = expectation
        elif value is None:
            key = "null"
        elif type(value) is bool:
            key = "true" if value else "false"
        elif isinstance(value, str):
            if self.kind.findData("choice") >= 0:
                self.kind.setCurrentText(json.dumps(value, ensure_ascii=False))
                return
            key = "text"
        else:
            key = "integer" if self.kind.findData("integer") >= 0 else "number"
        self.kind.setCurrentIndex(self.kind.findData(key))
        if key not in _VALUES and key != "input":
            self.text.setText(str(value))

    def value(self):
        try:
            return self._parse()
        except ValueError as error:
            (self.kind if self.text.isHidden() else self.text).setFocus()
            raise ValueError(f"{self.label} · {error}") from None

    def _parse(self):
        key = self.kind.currentData()
        if not self.kind.count():
            raise ValueError("Use a named scalar input in Python.")
        if key in _VALUES:
            return _VALUES[key]
        if key == "choice":
            return json.loads(self.kind.currentText())
        if key == "text":
            return self.text.text()
        text = self.text.text().strip()
        if key == "raises":
            if not re.fullmatch(r"[A-Za-z][A-Za-z_0-9]{0,79}", text):
                raise ValueError("Enter an exception name such as ValueError.")
            return text
        if key in ("integer", "number"):
            try:
                if re.fullmatch(r"[+-]?\d+", text):
                    value = int(text)
                    if abs(value) < 2**53:
                        return value
                elif key == "number" and "_" not in text:
                    value = float(text)
                    if math.isfinite(value):
                        return value
            except ValueError:
                pass
            raise ValueError(
                f"Enter a finite {key}. Use whole numbers between −9007199254740991 and 9007199254740991."
            )
        raise ValueError("Choose an option.")


class ExampleEdit(QDialog):
    """The same modal holds the unsaved inputs and the immutable review."""

    def __init__(self, panel, action, case):
        super().__init__(panel.studio)
        self.panel = panel
        self.studio = panel.studio
        self.doc = self.studio.draft.opened
        self.target = self.studio.target
        self.action = action
        self.case = case
        self.busy = False
        self.editable = action in ("create", "replace")
        self.op = "exampleundo" if action == "undo" else "examplechange"
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        title = {
            "create": "New example",
            "replace": "Edit example",
            "remove": "Delete example",
            "repair": "Repair example inputs",
            "undo": panel.reverse.text(),
        }[action]
        self.setWindowTitle(f"{title} · {self.doc['name']}")
        self.resize(650, 510)
        box = QVBoxLayout(self)
        self.notice = _note()
        box.addWidget(self.notice)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFocusPolicy(Qt.NoFocus)
        self.scroll.hide()
        box.addWidget(self.scroll, 1)
        self.diff = QPlainTextEdit()
        self.diff.setReadOnly(True)
        self.diff.setAccessibleName("Exact companion diff")
        self.diff.setTabChangesFocus(True)
        self.diff.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.diff.hide()
        box.addWidget(self.diff, 1)
        self.approve = QCheckBox(
            "I checked the expectations and these values are safe to share."
        )
        self.approve.hide()
        box.addWidget(self.approve)
        self.problem = _note()
        box.addWidget(self.problem)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.cancel = QPushButton("Cancel")
        self.back = QPushButton("Back to edit")
        self.review = QPushButton("Review example")
        self.save = QPushButton("Save example")
        for button, callback in (
            (self.cancel, self.reject),
            (self.back, self.form),
            (self.review, self.propose),
            (self.save, self.commit),
        ):
            button.setAutoDefault(False)
            button.clicked.connect(callback)
            buttons.addWidget(button)
            button.setVisible(button is self.cancel)
        box.addLayout(buttons)
        self.approve.toggled.connect(self.save.setEnabled)
        self.setTabOrder(self.approve, self.save)
        self.open()
        if action == "repair":
            panel = QWidget()
            fields = QFormLayout(panel)
            self.moves = {}
            for name in case["previous"]:
                combo = QComboBox()
                combo.addItem("Choose a field", "")
                for new in case["missing"]:
                    combo.addItem(new, new)
                self.moves[name] = _row(fields, f"Move {name} to", combo)
            self.scroll.setWidget(panel)
            self.form()
        elif action == "create":
            self.fields({})
        elif action == "replace":
            self.send(
                "examplepreview",
                {
                    "target": self.target,
                    "revision": self.doc["revision"],
                    "id": case["id"],
                },
                self.fields,
            )
        else:
            self.propose()

    def focusNextPrevChild(self, forward):
        # Some native button policies skip a newly enabled Save.
        if self.save.isVisible() and self.save.isEnabled():
            if forward and self.approve.hasFocus():
                self.save.setFocus(Qt.TabFocusReason)
                return True
            if not forward and self.save.hasFocus():
                self.approve.setFocus(Qt.BacktabFocusReason)
                return True
        return super().focusNextPrevChild(forward)

    def fields(self, loaded):
        panel = QWidget()
        form = QFormLayout(panel)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.identifier = _row(
            form, "Example &ID", QLineEdit(self.case.get("case_id", ""))
        )
        self.identifier.setReadOnly(self.action == "replace")
        self.identifier.setPlaceholderText("Unique ID, e.g. zero-weight")
        self.name = _row(
            form, "&Name (optional)", QLineEdit(self.case.get("name") or "")
        )
        self.inputs = {}
        for field in self.doc["fields"]:
            key = field["name"]
            row = self.inputs[key] = Scalar(field)
            form.addRow(key + (" (required)" if field["required"] else ""), row)
            if key in loaded.get("inputs", {}):
                row.set_value(loaded["inputs"][key])
        self.expected = Scalar()
        form.addRow("Expectation", self.expected)
        if expected := loaded.get("expectation"):
            self.expected.set_value(expected.get("value"), expected["kind"])
        self.scroll.setWidget(panel)
        self.form()

    def form(self):
        self.notice.setText(
            "Use public, invented inputs. Choose an independent expectation or inputs only. "
            "Only the companion JSON file changes. No application code runs."
        )
        self.problem.clear()
        self.approve.setChecked(False)
        self.diff.hide()
        self.diff.clear()
        self.approve.hide()
        self.back.hide()
        self.save.hide()
        self.scroll.show()
        self.review.show()
        if self.action == "repair":
            self.notice.setText(
                f"Match every old input in {self.case['case_id']} to a different required field. Review saved values and expectation in the diff."
            )
            next(iter(self.moves.values())).setFocus()
        else:
            (self.name if self.identifier.isReadOnly() else self.identifier).setFocus()

    def draft(self):
        values = {
            name: value
            for name, row in self.inputs.items()
            if (value := row.value()) is not _MISSING
        }
        kind = self.expected.kind.currentData()
        expectation = {"kind": "input"}
        if kind != "input":
            expectation = {
                "kind": "raises" if kind == "raises" else "returns",
                "value": self.expected.value(),
            }
        return {
            "name": self.name.text() or None,
            "inputs": values,
            "expectation": expectation,
        }

    def propose(self):
        self.payload = {"target": self.target}
        if self.action == "undo":
            self.payload["token"] = self.panel.token
        else:
            edit = {"kind": self.action}
            if self.action == "create":
                identifier = self.identifier.text()
                if not re.fullmatch(r"[a-zA-Z_0-9-]{1,80}", identifier):
                    self.problem.setText(
                        "Use 1–80 letters A–Z, digits, underscores or hyphens for the ID."
                    )
                    self.identifier.setFocus()
                    return
                edit["id"] = identifier
            else:
                edit["selection"] = self.case["id"]
            if self.action == "repair":
                names = {}
                for old, combo in self.moves.items():
                    new = combo.currentData()
                    if not new or new in names.values():
                        combo.setFocus()
                        self.problem.setText(
                            "Choose a different required field for each input."
                        )
                        return
                    names[old] = new
                edit["names"] = names
            if self.editable:
                try:
                    edit["case"] = self.draft()
                except ValueError as error:
                    self.problem.setText(str(error))
                    return
            self.payload.update(
                revision=self.doc["revision"],
                example_revision=self.doc.get("example_revision"),
                edit=edit,
            )
        self.send(self.op, self.payload, self.reviewed)

    def reviewed(self, data):
        self.digest = data["digest"]
        change = "Delete file" if data["delete"] else "Write file"
        self.notice.setText(f"{change} · {data['file']}\n{data['review']}")
        self.scroll.hide()
        self.review.hide()
        self.diff.setPlainText(data["diff"])
        self.diff.show()
        self.approve.setChecked(False)
        self.approve.show()
        self.back.setVisible(self.editable or self.action == "repair")
        self.save.setText("Delete file" if data["delete"] else "Save changes")
        self.save.setEnabled(False)
        self.save.show()
        self.diff.setFocus()

    def commit(self):
        if self.approve.isChecked() and self.save.isVisible():
            self.send(
                self.op,
                self.payload | {"digest": self.digest, "acknowledged": True},
                self.saved,
            )

    def saved(self, data):
        self.panel.token = data["reverse"]
        self.panel.token_target = self.target
        self.panel.redo = self.action == "undo" and not self.panel.redo
        self.send("open", {"target": self.target}, self.reopened)

    def reopened(self, data):
        w = self.studio
        if data["revision"] != self.doc["revision"]:
            w.conflict = True
            w.controls()
            w.message(
                "Example saved. Source changed during refresh. Reload to check the file."
            )
            self.accept()
            return
        # Only companion metadata changed. Preserve manual output, layer and draft history.
        w.draft.opened = data
        self.panel.install(data)
        if self.editable:
            for index, item in enumerate(self.panel.cases):
                if item.get("case_id") == self.identifier.text():
                    self.panel.choice.setCurrentIndex(index)
                    break
        w.render_canvas()
        w.message("Companion examples updated. No application code ran.")
        self.accept()
        if data.get("example_repair"):
            self.panel.repair.setFocus()
        else:
            (self.panel.choice if self.panel.cases else self.panel.new).setFocus()

    def send(self, op, args, callback):
        self.busy = True
        self.setEnabled(False)
        self.problem.setText("Checking files…")

        def done(data, error):
            self.busy = False
            self.setEnabled(True)
            self.problem.clear()
            if not error:
                callback(data)
            elif op == "open":
                self.studio.conflict = True
                self.studio.controls()
                self.studio.message(
                    "Example saved. Reload to check the files. " + error
                )
                self.accept()
            else:
                self.problem.setText(error)
                self.approve.hide()
                self.save.hide()
                self.panel.reset()
                if self.scroll.isVisible():
                    if self.action == "repair":
                        next(iter(self.moves.values())).setFocus()
                    else:
                        self.name.setFocus()
                else:
                    (self.back if self.back.isVisible() else self.cancel).setFocus()

        self.studio.request(op, args, done)

    def reject(self):
        if not self.busy:
            super().reject()
