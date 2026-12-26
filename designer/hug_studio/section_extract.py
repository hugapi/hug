"""Name one saved, nested display group for reviewed section extraction."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .insert import _layers
from .new_page import _note, _public, _row
from .page_actions import path


def _group(opened, selection):
    page = opened.get("page") or {}
    root = page.get("root") or {}
    name = page.get("name")
    route = page.get("route")
    if (
        not opened.get("revision")
        or not opened.get("settings")
        or not name
        or name != opened.get("name")
        or not route
        or selection == "0"
        or root.get("kind") not in ("column", "row")
        or opened.get("actor") is not None
        or (opened.get("readonly") and not opened.get("shared"))
        or any(
            opened.get(k)
            for k in ("site_error", "site_repair", "source_only", "repair")
        )
    ):
        return None

    # Theme authoring can be unavailable solely because of import placement.
    # The managed review checks the actual decorator and provider in all cases.
    if "site_routes" in opened:
        matches = [
            r
            for r in opened["site_routes"]
            if r.get("name") == name or r.get("route") == route
        ]
        if (
            len(matches) != 1
            or matches[0].get("name") != name
            or matches[0].get("route") != route
            or matches[0].get("guarded") is not False
        ):
            return None
    elif not opened.get("site_unavailable"):
        return None

    layers = dict(_layers(root))
    group = layers.get(selection)
    if (
        not group
        or group.get("kind") not in ("row", "column")
        or any(n.get("kind") in (None, "opaque") for n in layers.values())
    ):
        return None
    for _, node in _layers(group):
        if any(node.get(k) is not None for k in ("target", "binding", "reference")):
            return None
        props = node.get("properties")
        if node.get("kind") in ("row", "column"):
            if props != {} or not node.get("children"):
                return None
        elif node.get("kind") in ("heading", "text"):
            if (
                not props
                or not isinstance(props.get("text", {}).get("value"), str)
                or node.get("children")
            ):
                return None
        else:
            return None
    return group


def can_extract(opened, selection):
    """The shell separately checks for a clean, idle editor."""
    return _group(opened, selection) is not None


class SectionExtractDialog(QDialog):
    """Collect a public name only. Rust verifies the source and builds the diff."""

    def __init__(self, parent, opened, selection):
        super().__init__(parent)
        self.setWindowTitle("Create reusable section")
        self.resize(515, 330)
        self.selection = selection
        self.group = _group(opened, selection)
        self.taken = {opened.get("name")}
        for key in ("site_routes", "sections"):
            self.taken.update(item["name"] for item in opened.get(key, []))

        box = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        panel = QWidget(objectName="panel")
        scroll.setWidget(panel)
        box.addWidget(scroll)
        form = QFormLayout(panel)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.summary = _note()
        if self.group:
            self.summary.setText(
                f"{opened['name']} · {opened['settings']} · {self.group['kind']} at layer {selection}"
            )
        form.addRow(self.summary)
        self.name = _row(form, "Section &function name", QLineEdit())
        self.name.setPlaceholderText("pickup")
        self.effects = _note()
        self.effects.setText(
            "Review checks that the page has no access provider. This group moves into "
            "a public Python function in the same file. The page calls it in place. "
            "No route is added. Check the wording and comments before making the "
            "function available to other importers."
        )
        form.addRow(self.effects)
        self.problem = _note()
        box.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.review = buttons.addButton(
            "Review section", QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.review.setAccessibleDescription(self.effects.text())
        self.review.setDefault(True)
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setAutoDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        QWidget.setTabOrder(self.name, self.review)
        QWidget.setTabOrder(self.review, cancel)
        self.name.textChanged.connect(self._update)
        self._update()
        self.name.setEnabled(bool(self.group))
        (self.name if self.group else cancel).setFocus()

    def _problem(self):
        if not self.group:
            return "Select a nested, unkeyed row or column of literal headings and text on a saved public page."
        name = self.name.text()
        if not _public(name) or name == "hug":
            return "Use a public Python name starting with a letter, such as pickup."
        if name in self.taken:
            return "Choose a name that is not already used in this file."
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
            "kind": "extract_section",
            "path": path(self.selection),
            "name": self.name.text(),
        }
