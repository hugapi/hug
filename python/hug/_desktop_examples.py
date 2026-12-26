"""Explicit loading into standalone native forms. Never invoke the action."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
)

from ._desktop import Choice, _value, label


def _supported(field, value):
    kind = field["control"]
    if value is None:
        return field.get("nullable")
    if kind == "checkbox" or field.get("boolean"):
        return type(value) is bool
    if kind == "integer":
        return type(value) is int
    if kind == "number":
        return type(value) is float or (type(value) is int and float(value) == value)
    if type(value) is not str:
        return False
    if kind == "select":
        return value in field["choices"]
    if kind == "textarea":
        return "\r" not in value and "\u2029" not in value
    return kind in ("text", "email") and value.isprintable()


def picker(stack, fields, cases):
    """Offer only complete scalar cases that the controls can represent."""
    if not fields or any(
        field["control"]
        not in ("text", "textarea", "email", "number", "integer", "checkbox", "select")
        for field in fields
    ):
        return None
    choices = Choice()
    choices.setObjectName("@examples")
    choices.setAccessibleName("Example")
    names = {field["name"] for field in fields}
    options = []
    for index, case in enumerate(cases, 1):
        inputs = case["inputs"]
        if not inputs.keys() <= names:
            continue
        if not all(
            _supported(field, inputs[field["name"]])
            if field["name"] in inputs
            else not field["required"]
            for field in fields
        ):
            continue
        choices.addItem(case.get("name") or f"Example {index}")
        options.append(inputs)
    if not options:
        return None
    row = QHBoxLayout()
    caption = label("Example")
    caption.setBuddy(choices)
    row.addWidget(caption)
    row.addWidget(choices, 1)
    button = QPushButton("Load example")
    button.setObjectName("@loadExample")
    row.addWidget(button)
    stack.addLayout(row)
    return button, choices, options


def connect(picker, form, controls, nulls, loaded):
    button, choices, options = picker

    def snapshot():
        return {
            key: (_value(control), key in nulls and nulls[key].isChecked())
            for key, control in controls.items()
        }

    defaults = pristine = snapshot()

    def apply(inputs):
        nonlocal pristine
        if not form.isEnabled():
            return
        for key, control in controls.items():
            wire, null = defaults[key]
            if key in inputs:
                value = inputs[key]
                null = value is None
                if not null:
                    wire = str(value).lower() if type(value) is bool else str(value)
            if key in nulls:
                nulls[key].setChecked(null)
            if isinstance(control, QCheckBox):
                control.setChecked(wire == "true")
            elif isinstance(control, QComboBox):
                control.setCurrentIndex(-1 if wire is None else control.findData(wire))
            elif isinstance(control, QPlainTextEdit):
                with QSignalBlocker(control):
                    control.setPlainText(wire)
            else:
                control.setText(wire)
        pristine = snapshot()
        loaded()
        QAccessible.updateAccessibility(
            QAccessibleAnnouncementEvent(form, "Example loaded.")
        )

    def load():
        inputs = options[choices.currentIndex()]
        if snapshot() == pristine:
            apply(inputs)
            return
        from ._desktop_page import _confirm

        _confirm(
            "Replace current inputs", form, lambda accepted: accepted and apply(inputs)
        )

    button.clicked.connect(load)
