"""Compare settings after a competing save. The backend must preview again."""

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
)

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
    conflicts.append(path)
    return local


def _shape(node):
    if node["kind"] not in ("column", "row", "heading", "text", "form", "table"):
        raise ValueError("Unsupported layer")
    return (
        node["kind"],
        node.get("target"),
        node.get("binding"),
        bool(node.get("reference")),
        node.get("fields"),
        {k: p["value"] for k, p in node["properties"].items()},
        [_shape(child) for child in node["children"]],
    )


def proposal(before, draft, current):
    """Keep display-only paths only when the public projection still matches."""
    if any(
        before.get(k) != current.get(k) for k in ("settings", "name", "surfaces")
    ) or any(
        doc.get(k)
        for doc in (before, current)
        for k in ("actor", "readonly", "shared", "repair", "source_only", "site_repair")
    ):
        return None, "The target or its access changed. Check the current source."
    if before.get("page") or current.get("page"):
        if (
            before.get("page")
            and current.get("page")
            and before["page"].get("route") == current["page"].get("route")
            and all(
                before.get(k) == current.get(k)
                for k in (
                    "html",
                    "success_inputs",
                    "available_filters",
                    "preview_inputs",
                )
            )
            and draft.get("edits")
            and all(e["op"] in ("text", "level", "button") for e in draft["edits"])
        ):
            try:
                if _shape(before["page"]["root"]) == _shape(current["page"]["root"]):
                    return (
                        draft,
                        "The layout matches. Check the Python behavior before running.",
                    )
            except ValueError:
                pass
        return None, "The layout or placement may have changed. Reopen before editing."
    if before["fields"] != current["fields"]:
        return None, "The inputs changed. Check field names and types before editing."
    conflicts = []
    settings = merge(before["overrides"], draft, current["overrides"], conflicts)
    notice = "Reapplying keeps independent changes from disk."
    if conflicts:
        notice = (
            "Both versions changed "
            + ", ".join(conflicts)
            + ". Reapplying uses your values here."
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


class Comparison(QDialog):
    def __init__(self, parent, before, draft, current):
        super().__init__(parent)
        self.setWindowTitle("Compare with disk")
        self.resize(680, 540)
        layout = QVBoxLayout(self)
        self.candidate, notice = proposal(before, draft, current)
        if self.candidate is not None:
            notice += (
                " Review the diff before saving. Undo will return to the disk version."
            )
        info = QLabel(notice)
        info.setWordWrap(True)
        info.setTextFormat(Qt.PlainText)
        layout.addWidget(info)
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
            layout.addWidget(QLabel(caption))
            layout.addWidget(view)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        cancel = buttons.button(QDialogButtonBox.Cancel)
        cancel.setText("Keep draft")
        if self.candidate is not None:
            apply = buttons.addButton("Reapply and review", QDialogButtonBox.AcceptRole)
            apply.setAutoDefault(False)
        cancel.setDefault(True)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
