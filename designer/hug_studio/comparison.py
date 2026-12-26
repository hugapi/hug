"""Compare settings after a competing save. The backend must preview again."""

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .canvas import _public

_MISSING = object()


def merge(base, local, disk, conflicts, path=""):
    """Merge independent properties. Order and other lists are indivisible."""
    if local == base or local == disk:
        return disk
    if disk == base:
        return local
    versions = base, local, disk
    if all(isinstance(v, dict) or v is _MISSING for v in versions):
        parts = [v if isinstance(v, dict) else {} for v in versions]
        result = {}
        for key in sorted(set().union(*parts)):
            value = merge(
                *(v.get(key, _MISSING) for v in parts),
                conflicts,
                f"{path}.{key}" if path else key,
            )
            if value is not _MISSING:
                result[key] = value
        return result or _MISSING
    conflicts.append((path, disk, local))
    return local


def _changed_name(before, current):
    """Name a changed public control only when it has the same place and name."""
    for old, new in zip(before or (), current or ()):
        if old != new:
            name = old.get("name", "")
            if name and len(name) <= 60 and name == new.get("name") and _public(name):
                return f" “{name}”"
            break
    return ""


def _layer_change(before, current, path="0"):
    """Compare the public layer model, ignoring offsets and line numbers."""
    kind = before["kind"]
    layer = f"Layer {path}"
    if kind != current["kind"]:
        return f"{layer} changed type."
    if kind not in ("column", "row", "heading", "text", "form", "table"):
        return f"{layer} cannot be reapplied."
    # Native responses omit HTML. Compare the controls on each layer.
    for key, label in (
        ("preview_inputs", "form input"),
        ("preview_filters", "table filter"),
    ):
        old, new = before.get(key), current.get(key)
        if old != new:
            return f"The {label}{_changed_name(old, new)} changed on layer {path}."
    if any(
        before.get(k) != current.get(k) for k in ("target", "binding", "fields")
    ) or bool(before.get("reference")) != bool(current.get("reference")):
        return f"{layer} has different inputs or connections."
    old, new = before["properties"], current["properties"]
    for key in sorted(old.keys() | new.keys()):
        if key not in old or key not in new or old[key]["value"] != new[key]["value"]:
            label = key.replace("_", " ")
            return f"The {label} changed on layer {path} ({kind})."
    if len(before["children"]) != len(current["children"]):
        return f"{layer} has a different number of children."
    for index, (a, b) in enumerate(zip(before["children"], current["children"])):
        if change := _layer_change(a, b, f"{path}.{index}"):
            return change
    return None


def _page_change(before, current):
    if not before.get("page") or not current.get("page"):
        return "The type of target changed."
    if before["page"].get("route") != current["page"].get("route"):
        return "The page route changed."
    if before.get("site") != current.get("site"):
        old, new = before.get("site") or {}, current.get("site") or {}
        for key in ("navigation", "accent", "font", "spacing"):
            if old.get(key) != new.get(key):
                return f"The site {key} changed."
        return "The site settings changed."
    if change := _layer_change(before["page"]["root"], current["page"]["root"]):
        return change
    if any(
        before.get(k) != current.get(k)
        for k in ("html", "success_inputs", "available_filters")
    ):
        return "The page preview or its controls changed."
    return None


def proposal(before, draft, current, conflicts=None):
    """Keep display-only paths only when the public projection still matches."""
    if any(doc.get("actor") or doc.get("shared") for doc in (before, current)):
        return (
            None,
            "Reopen guarded pages and pages with shared sections to edit.",
        )
    if any(
        before.get(k) != current.get(k) for k in ("settings", "name", "surfaces")
    ) or any(
        doc.get(k)
        for doc in (before, current)
        for k in ("readonly", "repair", "source_only", "site_repair", "site_error")
    ):
        return (
            None,
            "Check the current Python source and access before editing.",
        )
    if before.get("page") or current.get("page"):
        if change := _page_change(before, current):
            return None, change + " Reopen before editing."
        if not draft.get("edits") or any(
            e["op"] not in ("text", "level", "button") for e in draft["edits"]
        ):
            return None, "Only wording, captions and heading levels can be reapplied."
        return draft, "The layout matches. Check the Python behavior before running."
    if before["fields"] != current["fields"] or any(
        before.get(k) != current.get(k) for k in ("preview_choices", "preview_rows")
    ):
        name = _changed_name(before["fields"], current["fields"])
        return (
            None,
            f"The input{name} changed. Check the function signature before editing.",
        )
    if conflicts is None:
        conflicts = []
    settings = merge(before["overrides"], draft, current["overrides"], conflicts)
    notice = "Reapplying keeps independent changes from disk."
    if conflicts:
        first = conflicts[0][0]
        detail = first if len(first) <= 60 else "one setting"
        if len(conflicts) > 1:
            detail = f"{len(conflicts)} settings"
        notice = (
            f"Both versions changed {detail}. Reapplying uses your draft for the "
            "conflicts and keeps other disk edits. Open All settings for long values."
        )
    return ({} if settings is _MISSING else settings), notice


def _values(doc):
    if not doc.get("page"):
        return doc.get("overrides")
    result = {"route": doc["page"].get("route")}

    def visit(node, path):
        result[path + " " + node["kind"]] = {
            k: p["value"]
            for k, p in node["properties"].items()
            if k in ("text", "level", "button")
        }
        for index, child in enumerate(node["children"]):
            visit(child, path + "." + str(index))

    visit(doc["page"]["root"], "0")
    return result


def _conflict_table(conflicts):
    table = QTableWidget(len(conflicts), 3)
    table.setAccessibleName("Conflicting settings")
    table.setAccessibleDescription("Open All settings to read long values in full.")
    table.setHorizontalHeaderLabels(["Property", "On disk", "Your draft"])
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.setTabKeyNavigation(False)
    table.setAlternatingRowColors(True)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.verticalHeader().hide()
    table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    for row, (path, disk, local) in enumerate(conflicts):
        table.setItem(row, 0, QTableWidgetItem(path))
        for col, value in enumerate((disk, local), start=1):
            text = (
                "Removed"
                if value is _MISSING
                else json.dumps(value, ensure_ascii=False)
            )
            table.setItem(row, col, QTableWidgetItem(text))
    return table


class Comparison(QDialog):
    def __init__(self, parent, before, draft, current):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("Compare with disk")
        self.resize(680, 540)
        layout = QVBoxLayout(self)
        conflicts = []
        self.candidate, notice = proposal(before, draft, current, conflicts)
        action = "Reapply and review"
        if self.candidate is not None and self.candidate == current.get("overrides"):
            action = "Use saved settings"
            notice = (
                "The saved settings include your changes. Using them refreshes "
                "the editor without another review or file write."
            )
        elif self.candidate is not None:
            notice += " Review the diff before saving. Undo restores the disk version."
        info = QLabel()
        info.setWordWrap(True)
        info.setTextFormat(Qt.PlainText)
        info.setText(notice)
        layout.addWidget(info)
        details = layout
        if conflicts:
            tabs = QTabWidget()
            tabs.addTab(_conflict_table(conflicts), "Conflicts")
            panel = QWidget()
            details = QVBoxLayout(panel)
            tabs.addTab(panel, "All settings")
            layout.addWidget(tabs)
        for caption, value in (
            ("When opened", _values(before)),
            ("On disk", _values(current)),
            ("Your draft", draft),
        ):
            view = QPlainTextEdit()
            view.setPlainText(json.dumps(value, indent=2, ensure_ascii=False))
            view.setAccessibleName(caption)
            view.setTabChangesFocus(True)
            view.setReadOnly(True)
            details.addWidget(QLabel(caption))
            details.addWidget(view)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        cancel = buttons.button(QDialogButtonBox.Cancel)
        cancel.setText("Keep draft")
        if self.candidate is not None:
            apply = buttons.addButton(action, QDialogButtonBox.AcceptRole)
            apply.setAutoDefault(False)
        cancel.setDefault(True)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
