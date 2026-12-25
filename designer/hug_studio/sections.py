"""Place a shared helper from the installed editor's scoped page projection."""

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .insert import _combo, _layers
from .new_page import _note, _public, _row


def _choices(opened):
    # No fallback to the project function list. Only this page's scoped catalog
    # has evidence about the helper, controls, provider and visible uses.
    for section in opened.get("sections", []):
        control = section.get("reader") or section.get("writer")
        if control and control["receives_actor"] and not opened.get("actor"):
            continue
        if _public(section["name"]) and all(
            _public(p["name"]) for p in section["parameters"]
        ):
            yield section


def can_place(opened, selection):
    """Check page eligibility. The shell checks for unsaved edits and pending work."""
    root = (opened.get("page") or {}).get("root") or {}
    if (
        not opened.get("sections")
        or opened.get("source_only")
        or opened.get("repair")
        or opened.get("site_error")
        or opened.get("site_repair")
        or (
            opened.get("readonly") and not (opened.get("shared") or opened.get("actor"))
        )
        or root.get("kind") not in ("row", "column")
        or not root.get("children")
    ):
        return False
    layers = dict(_layers(root))
    return (
        selection in layers
        and all(node["kind"] != "opaque" for node in layers.values())
        and any(_choices(opened))
    )


def _value(node, name):
    return node.get("properties", {}).get(name, {}).get("value")


def _effects(section):
    writer = section.get("writer")
    control = writer or section.get("reader")
    if not control:
        return "This helper displays text on every render. It receives no account or submitted values."
    node = section["root"]["children"][1]
    role = "writer" if writer else "reader"
    location = control["path"]
    if control.get("line"):
        location += f":{control['line']}"
    when = "on submission" if writer else "on page load and refresh"
    lines = [f"The {role} {control['target']} in {location} runs {when}."]
    if control["receives_actor"]:
        lines.append(f"The {role} receives the current account as _actor.")
    else:
        lines.append(f"The {role} receives no account.")
    if writer:
        lines.append("Public inputs · " + (", ".join(node["fields"]) or "None"))
        properties = (
            ("key", "Form key"),
            ("button", "Button"),
            ("clear_on_success", "Clear on success"),
            ("focus_on_success", "Focus on success"),
        )
        warning = "Check who can submit and what the action changes."
    else:
        # Quotes keep a single column such as "area, zone" unambiguous.
        lines.append(
            "Visible columns · " + json.dumps(node["fields"], ensure_ascii=False)
        )
        properties = (
            ("key", "Table key"),
            ("filters", "Filters"),
            ("page_size", "Rows per page"),
        )
        warning = "Check who may see these rows and columns."
    for name, label in properties:
        if value := _value(node, name):
            lines.append(f"{label} · {value}")
    lines.append(warning)
    return "\n".join(lines)


class SectionDialog(QDialog):
    """Collect a single local call with literal arguments. Rust verifies the result."""

    def __init__(self, parent, opened, selection):
        super().__init__(parent)
        self.setWindowTitle("Insert shared section")
        self.resize(570, 595)
        self.opened = opened
        self.selection = selection
        self.eligible = can_place(opened, selection)
        self.inputs = {}
        self.layers = dict(_layers(opened["page"]["root"])) if self.eligible else {}
        box = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        panel = QWidget()
        panel.setObjectName("panel")
        scroll.setWidget(panel)
        box.addWidget(scroll)
        form = QFormLayout(panel)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        title = _note()
        title.setObjectName("heading")
        title.setText(f"{opened.get('name', '')} · {opened.get('settings', '')}")
        form.addRow(title)
        self.section = _row(form, "&Section function", _combo())
        self.section.addItem("Choose a shared section")
        self.helpers = {}
        if self.eligible:
            for section in _choices(opened):
                name = section["name"]
                self.helpers[name] = section
                kind = (
                    "Form"
                    if section.get("writer")
                    else "Table"
                    if section.get("reader")
                    else "Display"
                )
                self.section.addItem(f"{name} · {kind} · line {section['line']}", name)
        self.group = _row(form, "&Parent", _combo())
        self.position = _row(form, "P&osition", _combo())
        for key, node in self.layers.items():
            if node["kind"] in ("row", "column") and node["children"]:
                label = f"{key} · {node['kind'].title()}"
                if binding := _value(node, "key"):
                    label += " · " + binding
                self.group.addItem(label, key)
        if self.eligible:
            index = self.group.findData(selection)
            if index < 0:
                index = self.group.findData(selection.rpartition(".")[0])
            self.group.setCurrentIndex(index)
        self.summary = _note()
        form.addRow(self.summary)
        self.arguments = QFormLayout()
        self.arguments.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.arguments.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        form.addRow(self.arguments)
        self.problem = _note()
        box.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.review = buttons.addButton(
            "Review insertion", QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.review.setDefault(True)
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setAutoDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        QWidget.setTabOrder(self.review, cancel)
        self.group.currentIndexChanged.connect(self._place)
        self.section.currentIndexChanged.connect(self._choose)
        self._place()
        self._choose()
        panel.setEnabled(self.eligible)
        (self.section if self.eligible else cancel).setFocus()

    def _place(self):
        group = self.group.currentData()
        self.position.clear()
        if not group:
            return
        children = self.layers[group]["children"]
        self.position.addItem("First", 0)
        selected = len(children)
        for i, child in enumerate(children):
            title = (
                _value(child, "section")
                or _value(child, "text")
                or child.get("binding")
                or child.get("target")
                or child["kind"]
            )
            self.position.addItem(f"After {title} · {i + 1}", i + 1)
            if self.selection == f"{group}.{i}":
                selected = i + 1
        self.position.setCurrentIndex(selected)

    def _choose(self):
        self.inputs.clear()
        while self.arguments.rowCount():
            self.arguments.removeRow(0)
        helper = self.helpers.get(self.section.currentData())
        lines = []
        previous = self.position
        if helper:
            uses = list(dict.fromkeys(u["page"] for u in helper["uses"]))
            lines.append("Visible uses · " + (", ".join(uses) or "None"))
            if helper.get("partial"):
                lines.append("Other uses are outside the current selection.")
            lines.append("This adds one call. The Python definition stays shared.")
            if actor := self.opened.get("actor"):
                lines.append(f"The page keeps {actor['name']} from {actor['path']}.")
            else:
                lines.append("No access provider is attached to this page.")
            lines.append(_effects(helper))
            # Only explicit, validated Designer directives arrive as help.
            if helper.get("help"):
                lines.append(helper["help"])
            for parameter in helper["parameters"]:
                name = parameter["name"]
                role = "Heading (required)" if parameter["heading"] else "Text"
                value = _row(self.arguments, f"{name} · {role}", QPlainTextEdit())
                value.setTabChangesFocus(True)
                value.setFixedHeight(value.fontMetrics().lineSpacing() * 3 + 12)
                if hint := parameter.get("help"):
                    label = _note()
                    label.setText(hint)
                    value.setAccessibleDescription(hint)
                    self.arguments.addRow(label)
                self.inputs[name] = value
                value.textChanged.connect(self._update)
                QWidget.setTabOrder(previous, value)
                previous = value
        QWidget.setTabOrder(previous, self.review)
        self.summary.setText("\n".join(lines))
        self.review.setAccessibleDescription(self.summary.text())
        self._update()

    def _problem(self):
        if not self.eligible:
            return "Open the full module and select a saved page with a literal row or column and a visible section."
        helper = self.helpers.get(self.section.currentData())
        if not helper:
            return "Choose a section to review its inputs and effects."
        for parameter in helper["parameters"]:
            name = parameter["name"]
            text = self.inputs[name].toPlainText()
            if parameter["heading"] and not text.strip():
                return f"Enter a heading for {name}."
            if "\0" in text or len(text.encode("utf-8")) > 65536:
                return f"Use up to 64 KiB of text without NUL characters for {name}."
        return ""

    def _update(self):
        problem = self._problem()
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self.review.setEnabled(not problem)

    def accept(self):
        if not self._problem():
            super().accept()

    def operation(self):
        if problem := self._problem():
            raise ValueError(problem)
        return {
            "kind": "insert_section",
            "section": self.section.currentData(),
            "arguments": {
                name: field.toPlainText() for name, field in self.inputs.items()
            },
            "parent": [int(i) for i in self.group.currentData().split(".")[1:]],
            "index": self.position.currentData(),
        }
