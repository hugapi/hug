"""Review one display string at a saved call site or in its shared definition."""

from dataclasses import dataclass

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .insert import _combo, _layers
from .new_page import _note, _public, _row
from .page_actions import path
from .sections import _choices, _effects, _value


@dataclass
class _Part:
    path: list[int]
    text: str
    heading: bool
    argument: str = ""
    hint: str = ""


def _resolve(opened, selection):
    """Match a unique visible helper and the selected call in the same snapshot."""
    page = opened.get("page") or {}
    if (
        not opened.get("shared")
        or not opened.get("revision")
        or not page.get("root")
        or page.get("name") != opened.get("name")
        or any(
            opened.get(k)
            for k in ("source_only", "repair", "site_error", "site_repair")
        )
    ):
        return None
    layers = dict(_layers(page["root"]))
    node = layers.get(selection, {})
    if node.get("kind") not in ("section", "form_section", "table_section"):
        return None
    if any(n.get("kind") in (None, "opaque") for n in layers.values()):
        return None
    name = _value(node, "section")
    helpers = [s for s in _choices(opened) if s["name"] == name]
    if len(helpers) != 1:
        return None
    helper = helpers[0]
    uses = helper["uses"]
    placement = path(selection)
    if sum(u["page"] == page["name"] and u["path"] == placement for u in uses) != 1:
        return None

    # An unverified guarded placement must never read as a public one.
    actor = opened.get("actor")
    routes = {r["name"]: r for r in opened.get("site_routes", [])}
    route = routes.get(page["name"])
    if (
        not route
        or route["route"] != page.get("route")
        or route.get("guarded") is not bool(actor)
        or (actor and not (actor.get("name") and actor.get("path")))
    ):
        return None
    control = helper.get("writer") or helper.get("reader")
    if control:
        kind = "form" if helper.get("writer") else "table"
        children = helper["root"]["children"]
        if (
            node["kind"] != kind + "_section"
            or len(children) != 2
            or children[1]["kind"] != kind
            or children[1]["target"] != control["target"]
            or (
                actor
                and not any(
                    c["node"] == [*placement, 1]
                    and c["kind"] == kind
                    and all(
                        c.get(k) == control.get(k)
                        for k in ("target", "path", "receives_actor")
                    )
                    for c in opened.get("controls", [])
                )
            )
        ):
            return None
    elif node["kind"] != "section":
        return None

    parts = []
    for p in helper["parameters"]:
        current = _value(node, "arg." + p["name"])
        if not isinstance(current, str):
            return None
        parts.append(
            _Part(placement, current, p["heading"], p["name"], p.get("help", ""))
        )

    # The authoring API can change a display definition only with every call
    # in scope. Reader and writer definitions always stay in Python.
    if (
        not control
        and not helper.get("partial")
        and len(uses) <= 256
        and all(u["page"] in routes for u in uses)
    ):
        for key, child in _layers(helper["root"]):
            if child["kind"] in ("row", "column"):
                continue
            if child["kind"] not in ("heading", "text"):
                return None
            if "parameter" in child["properties"]:
                continue
            value = _value(child, "text")
            if not isinstance(value, str):
                return None
            parts.append(_Part(path(key), value, child["kind"] == "heading"))
    return (helper, parts) if parts else None


def can_edit(opened, selection):
    return _resolve(opened, selection) is not None


class SectionEditDialog(QDialog):
    """Return a typed operation. The shell owns review, cancellation and save."""

    def __init__(self, parent, opened, selection):
        super().__init__(parent)
        self.setWindowTitle("Edit shared section")
        self.resize(565, 490)
        self.helper, self.parts = _resolve(opened, selection) or (None, [])
        box = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        panel = QWidget(objectName="panel")
        scroll.setWidget(panel)
        box.addWidget(scroll)
        self.form = QFormLayout(panel)
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        self.summary = _note()
        self.form.addRow(self.summary)
        self.choice = _row(self.form, "&Text to change", _combo())
        self.scope = _note()
        self.form.addRow(self.scope)
        self.text = QPlainTextEdit()
        self.text.setTabChangesFocus(True)
        self.text.setMinimumHeight(self.text.fontMetrics().lineSpacing() * 5 + 14)
        self.form.addRow(self.text)
        self.reset = QPushButton("&Reset wording")
        self.reset.setAutoDefault(False)
        self.form.addRow(self.reset)
        self.parameterize = QCheckBox("Give each &use its own text")
        self.form.addRow(self.parameterize)
        self.parameter = _row(self.form, "New &Python parameter", QLineEdit())
        self.problem = _note()
        box.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.review = buttons.addButton(
            "Review change", QDialogButtonBox.ButtonRole.AcceptRole
        )
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setAutoDefault(False)
        box.addWidget(buttons)
        self.review.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        QWidget.setTabOrder(self.review, cancel)
        if not self.helper:
            panel.setEnabled(False)
            self.review.setEnabled(False)
            self.problem.setText(self._problem())
            cancel.setFocus()
            return

        helper = self.helper
        lines = [
            f"{helper['name']} · {opened['settings']}:{helper['line']}",
            f"Selected call · {opened['name']} · layer {selection}",
        ]
        if actor := opened.get("actor"):
            lines.append(f"This page keeps {actor['name']} from {actor['path']}.")
        else:
            lines.append("This page has no access provider.")
        if helper.get("partial"):
            lines.append(
                "Other uses are outside this selection. Open the full module for shared changes."
            )
        lines.append(_effects(helper))
        if helper.get("help"):
            lines.append(helper["help"])
        self.summary.setText("\n".join(lines))
        routes = {r["name"]: r for r in opened["site_routes"]}
        self.audience = ", ".join(
            name + (" (guarded)" if routes.get(name, {}).get("guarded") else "")
            for name in dict.fromkeys(u["page"] for u in helper["uses"])
        )
        for i, part in enumerate(self.parts):
            scope = f"This use · {part.argument}" if part.argument else "Every use"
            role = "Heading" if part.heading else "Text"
            sample = " ".join(part.text[:60].split())
            self.choice.addItem(f"{i + 1} · {scope} · {role} · {sample}")

        self.choice.currentIndexChanged.connect(self._restore)
        self.reset.clicked.connect(self._restore)
        self.text.textChanged.connect(self._update)
        self.parameterize.toggled.connect(self._toggle)
        self.parameter.textChanged.connect(self._update)
        self._restore()
        self.choice.setFocus()

    def _restore(self):
        self.part = self.parts[self.choice.currentIndex()]
        with QSignalBlocker(self.text):
            self.text.setPlainText(self.part.text)
        self.original = self._wording()
        self.parameterize.setChecked(False)
        self.parameter.clear()
        self.text.setAccessibleName(
            "Text for this use" if self.part.argument else "Shared text"
        )
        self.text.setAccessibleDescription(self.part.hint)
        self._update()
        if self.sender() is self.reset:
            self.text.setFocus()

    def _toggle(self, enabled):
        self._update()
        if enabled:
            self.parameter.setFocus()
        else:
            self.text.setFocus()

    def _wording(self):
        # toPlainText() converts nonbreaking spaces to regular spaces. Qt
        # represents newlines in its raw document as paragraph separators.
        return self.text.document().toRawText().replace("\u2029", "\n")

    def _problem(self):
        if not self.helper:
            return "Select a verified section on a saved page. Open the full module to review shared changes."
        if self.parameterize.isChecked():
            name = self.parameter.text().strip()
            existing = {p["name"] for p in self.helper["parameters"]}
            if (
                self.part.argument
                or len(existing) >= 32
                or not _public(name)
                or len(name) > 128
                or name in existing | {"hug", self.helper["name"]}
            ):
                return "Choose a new, public Python parameter name of at most 128 characters."
            return ""
        value = self._wording()
        if self.part.heading and not value.strip():
            return "Enter a nonempty heading."
        if "\0" in value or len(value.encode("utf-8")) > 65536:
            return "Use up to 64 KiB of text without NUL characters."
        return "" if value != self.original else "Change the wording to review it."

    def _update(self):
        local = bool(self.part.argument)
        convert = self.parameterize.isChecked()
        dirty = self._wording() != self.original
        self.choice.setEnabled(not dirty and not convert)
        self.reset.setEnabled(dirty or convert)
        self.text.setReadOnly(convert)
        self.parameterize.setVisible(not local and len(self.helper["parameters"]) < 32)
        self.parameterize.setEnabled(not dirty and not local)
        self.form.setRowVisible(self.parameter, convert)
        if local:
            scope = f"Only {self.part.argument} at this call changes. Everyone who can view this page can read the text."
            if self.part.hint:
                scope += "\n" + self.part.hint
            title = "Review this use"
        else:
            scope = "Used on · " + self.audience
            if convert:
                scope += "\nThis adds a required keyword-only input. Each known call keeps its wording. Check external callers."
                title = "Review new parameter"
            else:
                scope += "\nThis changes every call. Check who may read this text and review any external callers."
                title = "Review shared text"
        self.scope.setText(scope)
        self.review.setText(title)
        self.review.setAccessibleDescription(self.summary.text() + "\n" + scope)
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
        if self.part.argument:
            return {
                "kind": "set_section_argument",
                "path": self.part.path,
                "parameter": self.part.argument,
                "value": self._wording(),
            }
        shared = {"section": self.helper["name"], "path": self.part.path}
        if self.parameterize.isChecked():
            return {
                "kind": "parameterize_section",
                **shared,
                "parameter": self.parameter.text().strip(),
            }
        return {"kind": "set_section_text", **shared, "value": self._wording()}
