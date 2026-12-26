"""Read the verified native preview's public metadata without inspecting widgets."""

import json

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QListWidget,
    QPlainTextEdit,
    QVBoxLayout,
)

from .canvas import _placements, _public
from .new_page import _note, _row

_STYLE = """
QDialog {background:#f2f7fc}
QLabel {color:#17324b}
QLabel#title {font-size:17px; font-weight:650}
QLabel#tip {color:#385772}
QComboBox, QListWidget, QPlainTextEdit {
    color:#17324b; background:white; border:2px solid #bdcfe1; border-radius:5px;
    selection-background-color:#245c90; selection-color:white;
}
QComboBox {padding:6px 8px}
QListWidget::item {padding:9px; border-bottom:1px solid #e5f0fb}
QListWidget::item:hover {background:#e5f0fb}
QListWidget::item:selected {background:#245c90; color:white}
QPlainTextEdit {padding:8px; font-size:14px}
QComboBox:focus, QListWidget:focus, QPlainTextEdit:focus {border-color:#245c90}
QPushButton {padding:7px 14px; border:2px solid #bdcfe1; border-radius:5px;
    color:#19456c; background:white; font-weight:600}
QPushButton#select {background:#245c90; color:white; border-color:#245c90}
QPushButton:hover {background:#e5f0fb}
QPushButton#select:hover {background:#19456c}
QPushButton:focus, QPushButton#select:focus {border:2px dashed #17324b;
    background:#dcecff; color:#17324b}
QPushButton#select:disabled {background:#e5f0fb; color:#536e86; border-color:#bdcfe1}
"""


def _form(opened, overrides, issues, order):
    defaults = opened["defaults"]
    labels = {}
    for name in overrides.get("order", defaults["order"]["value"]):
        if not _public(name):
            continue
        field = overrides.get("fields", {}).get(name, {})
        value = field.get("label", defaults["fields"][name]["label"]["value"])
        label = " ".join(value.split())
        order.append((name, label or "Missing label", f"Input · {name}"))
        if not label:
            issues.append((name, "Missing label", f"Give {name} a descriptive label."))
        elif other := labels.get(label.casefold()):
            issues.append(
                (
                    name,
                    f"Repeated label · {label}",
                    f"Check whether {other} and {name} need different labels.",
                )
            )
        else:
            labels[label.casefold()] = name
    button = overrides.get("button", defaults["button"]["value"])
    order.append(("@button", button, "Submit button"))


def _control(node, props, scope, key, control, order, effects):
    writer = node["kind"] == "form"
    name = node["target"]
    title = name + (" · " + ".".join(scope) if scope else "")
    fields = [f for f in node["fields"] if _public(f)]
    if writer:
        order.append(
            (key, "Form · " + title, "Inputs · " + (", ".join(fields) or "None shown"))
        )
        action = "Submit · " + (node.get("binding") or title)
        lines = [f"Calls {name}."]
        clear, focus = props.get("clear_on_success"), props.get("focus_on_success")
        lines.append(f"Clear {clear}." if clear else "No explicit reset.")
        lines.append(f"Focus {focus}." if focus else "No explicit focus target.")
    else:
        # A single column can contain a comma.
        order.append(
            (
                key,
                "Table · " + title,
                "Columns · " + json.dumps(fields, ensure_ascii=False),
            )
        )
        action = "Read · " + title
        lines = ["Reads on page load."]
        if filters := props.get("filters"):
            lines.append(f"Visitor filters · {filters}.")
        if event := props.get("refresh_on"):
            lines.append(f"Refresh after {event}.")
        if event := props.get("invalidate_on"):
            lines.append(f"Mark stale after {event}.")
        lines.append(f"Page size {props.get('page_size', 20)}.")
        poll = props.get("refresh_every")
        lines.append(f"Poll every {poll} seconds." if poll else "No scheduled refresh.")
    if control and control["target"] == name:
        lines.append(
            "Receives the current account as _actor."
            if control["receives_actor"]
            else "Receives no account."
        )
    lines.append(
        "Verify submission permissions in Python."
        if writer
        else "Verify row access in Python."
    )
    effects.append((key, action, " ".join(lines)))


def _page(opened, projected, issues, headings, order, effects):
    placements = _placements(opened, projected)
    controls = {
        "0" + "".join(f".{i}" for i in c["node"]): c for c in opened.get("controls", [])
    }
    previous = 0
    first = False

    def visit(node, key, scope=(), section=None, arguments=None):
        nonlocal previous, first
        kind = node["kind"]
        props = {k: v["value"] for k, v in node["properties"].items()}
        if local := props.get("key"):
            scope = (*scope, local)
        if kind in ("column", "row"):
            for i, child in enumerate(node["children"]):
                # Only the call itself has a layer in this page.
                visit(
                    child, key if section else f"{key}.{i}", scope, section, arguments
                )
        elif kind in ("section", "form_section", "table_section"):
            helper = placements.get(key)
            if section or not helper or helper["name"] != props.get("section"):
                issues.append(
                    (
                        key,
                        "Check shared section in Python",
                        "Open the full module to inspect this helper and its behavior.",
                    )
                )
            else:
                visit(helper["root"], key, scope, helper, props)
        elif kind == "heading":
            level = int(props.get("level", 1))
            text = props.get("text", "")
            if param := props.get("parameter"):
                text = (arguments or {}).get("arg." + param, "")
            headings.append(
                (key, f"H{level} · {text}", "Shared section" if section else "Heading")
            )
            if level == 1 and first:
                issues.append(
                    (
                        key,
                        "Another top-level heading",
                        "Check whether this belongs under the existing page title.",
                    )
                )
            if level > previous + 1:
                detail = (
                    f"H{previous} is followed by H{level}. Check the nesting."
                    if previous
                    else f"The first visible heading is H{level}. Consider a page title at H1."
                )
                issues.append((key, "Check heading level · " + text, detail))
            first = first or level == 1
            previous = level
        elif kind in ("form", "table"):
            control = (
                section.get("writer" if kind == "form" else "reader")
                if section
                else controls.get(key)
            )
            _control(node, props, scope, key, control, order, effects)
        elif kind == "opaque":
            issues.append(
                (
                    key,
                    "Check this layer in Python",
                    "The preview cannot determine its headings, controls or behavior.",
                )
            )

    visit(projected["page"]["root"], "0")
    if not first:
        issues.append(
            (
                "0",
                "No visible H1 in the preview",
                "Check the running page for a generated title or dynamic headings.",
            )
        )


def collect(opened, overrides, projected):
    """Return groups of (layer, label, explanation) in the current reading order."""
    issues, headings, order, effects = [], [], [], []
    if projected.get("page"):
        _page(opened, projected, issues, headings, order, effects)
        title = "Forms and tables in reading order"
    else:
        _form(opened, overrides, issues, order)
        title = "Form order"
    return {
        "Items to review": issues,
        "Heading order": headings,
        title: order,
        "Actions and updates": effects,
    }


class NativeChecks(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("Accessibility and behavior")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setStyleSheet(_STYLE)
        self.resize(min(580, window.width()), min(500, window.height()))
        self.generation = window.generation
        draft = window.draft
        self.groups = collect(draft.opened, draft.overrides, window.projected)
        box = QVBoxLayout(self)
        box.setSpacing(10)
        box.setContentsMargins(16, 16, 16, 16)
        self.summary = _note()
        self.summary.setObjectName("title")
        count = len(self.groups["Items to review"])
        status = "1 item to review" if count == 1 else f"{count} items to review"
        self.summary.setText(
            status if count else "No issues found by these preview checks"
        )
        box.addWidget(self.summary)
        note = _note()
        note.setObjectName("tip")
        note.setText(
            "Verify focus, announcements and permissions in the running app. This review submits no data."
        )
        box.addWidget(note)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.group = _row(form, "Review &group", QComboBox())
        self.group.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        for title, entries in self.groups.items():
            if entries:
                self.group.addItem(f"{title} · {len(entries)}", title)
        if not count and self.groups["Actions and updates"]:
            self.group.setCurrentIndex(self.group.findData("Actions and updates"))
        box.addLayout(form)
        self.listing = QListWidget()
        self.listing.setUniformItemSizes(True)
        self.listing.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.listing.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.listing.installEventFilter(self)
        box.addWidget(self.listing, 1)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setTabChangesFocus(True)
        self.detail.setAccessibleName("Review details")
        box.addWidget(self.detail, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.jump = buttons.addButton(
            "Select layer", QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.jump.setObjectName("select")
        self.jump.setDefault(True)
        self.close_button = buttons.button(QDialogButtonBox.StandardButton.Close)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self.group.currentIndexChanged.connect(self._populate)
        self.listing.currentRowChanged.connect(self._explain)
        self.listing.itemActivated.connect(self.accept)
        self.finished.connect(self._finish)
        self._populate()
        if self.listing.count():
            self.listing.setFocus()

    def eventFilter(self, watched, event):
        # QListWidget activation varies by desktop platform.
        if (
            watched is self.listing
            and event.type() == QEvent.Type.KeyPress
            and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        ):
            if self.jump.isEnabled():
                self.accept()
            return True
        return super().eventFilter(watched, event)

    def _populate(self):
        self.listing.clear()
        title = self.group.currentData()
        if title is None:
            self.jump.setEnabled(False)
            self.group.setEnabled(False)
            self.listing.hide()
            self.detail.setPlainText(
                "No headings or controls to select in this preview."
            )
            self.close_button.setFocus()
            return
        self.listing.setAccessibleName(title)
        for key, name, detail in self.groups[title]:
            self.listing.addItem(name)
            item = self.listing.item(self.listing.count() - 1)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, detail)
        self.listing.setCurrentRow(0)

    def _explain(self, row):
        self.jump.setEnabled(row >= 0)
        if row >= 0:
            key, title, detail = self.groups[self.group.currentData()][row]
            self.detail.setPlainText(f"{title} · Layer {key}\n\n{detail}")

    def _finish(self, answer):
        window = self.parent()
        window.activateWindow()
        if not answer:
            return
        current = self.listing.currentItem()
        key = current and current.data(Qt.ItemDataRole.UserRole)
        if (
            self.generation != window.generation
            or key not in window.rows
            or not window.checks_action.isEnabled()
        ):
            window.message("Preview changed. Open the review again.")
            return
        ancestor = window.rows[key].parent()
        while ancestor:
            ancestor.setExpanded(True)
            ancestor = ancestor.parent()
        window.trace(key)
        window.tree.scrollToItem(window.rows[key])


def show_checks(window):
    if window.checks_action.isEnabled():
        NativeChecks(window).open()
