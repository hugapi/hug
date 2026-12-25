"""Propose one change to a saved placement. The shell owns review and writes."""

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .insert import _combo, _layers
from .new_page import _note, _row
from .page_actions import path


def _placement(opened, selection):
    root = (opened.get("page") or {}).get("root")
    if (
        not root
        or any(
            opened.get(k)
            for k in ("shared", "source_only", "repair", "site_error", "site_repair")
        )
        or (opened.get("readonly") and not opened.get("actor"))
    ):
        return None
    selected = None
    for key, node in _layers(root):
        if node["kind"] in ("opaque", "section", "form_section", "table_section"):
            return None
        if key == selection:
            selected = node
    if not selected:
        return None
    kind = selected["kind"]
    if kind in ("form", "table") and selected.get("target"):
        return selected
    props = selected["properties"]
    if (
        kind == "link"
        and opened.get("site_routes")
        and {"path", "label"} <= props.keys()
    ):
        return selected
    if (
        kind == "image"
        and opened.get("asset_prefixes")
        and {"path", "alt"} <= props.keys()
    ):
        return selected
    return None


def can_configure(opened, selection):
    """Check the visible projection. The shell checks for unsaved work."""
    return _placement(opened, selection) is not None


def _text(value):
    field = QLineEdit()
    # Preserve saved literals longer than the default Qt input limit.
    field.setMaxLength(max(field.maxLength(), 2 * len(value)))
    field.setText(value)
    return field


class LayerSettings(QDialog):
    """Configure a link, image, component key or explicit visitor filters."""

    def __init__(self, parent, opened, selection):
        super().__init__(parent)
        self.setWindowTitle("Layer settings")
        box = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        panel = QWidget()
        panel.setObjectName("panel")
        scroll.setWidget(panel)
        box.addWidget(scroll)
        self.form = form = QFormLayout(panel)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.summary = _note()
        self.summary.setObjectName("heading")
        form.addRow(self.summary)
        self.notice = _note()
        self.problem = _note()
        box.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.review = buttons.addButton(
            "Review", QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.review.setDefault(True)
        self.review.setEnabled(False)
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setAutoDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

        node = _placement(opened, selection)
        if not node:
            self.problem.setText(
                "Select a verified link, image, form or table on a saved page."
            )
            return
        self.path = path(selection)
        self.kind = node["kind"]
        self.saved = {k: p["value"] for k, p in node["properties"].items()}
        summary = f"{opened['name']} · {opened['settings']} · {self.kind.capitalize()} {selection}"
        if actor := opened.get("actor"):
            summary += f"\nIdentity provider  {actor['name']} · {actor['path']}"
        self.summary.setText(summary)
        if self.kind == "link":
            self._link(opened["site_routes"])
        elif self.kind == "image":
            self._image(opened["asset_prefixes"])
        else:
            self._control(
                node["target"], opened.get("available_filters", {}).get(selection, [])
            )
        form.addRow(self.notice)
        QWidget.setTabOrder(self.review, cancel)
        self._update()
        self.resize(
            540,
            450
            if self.kind == "table" and self.filters
            else 305
            if self.kind == "image"
            else 245,
        )

    def _link(self, routes):
        self.label = _row(self.form, "Link &text", _text(self.saved["label"]))
        self.route = _row(self.form, "&Destination page", _combo())
        self.route.addItem("Choose a page")
        for route in routes:
            suffix = " · Guarded" if route["guarded"] else ""
            self.route.addItem(f"{route['name']} · {route['route']}{suffix}", route)
            if route["route"] == self.saved["path"]:
                self.route.setCurrentIndex(self.route.count() - 1)
        self.label.textChanged.connect(self._update)
        self.route.currentIndexChanged.connect(self._update)
        self.review.setText("Review link")
        self.label.setFocus()

    def _image(self, mounts):
        self.mount = _row(self.form, "Asset &mount", _combo())
        self.mount.addItem("Choose a mount")
        file = ""
        for prefix in mounts:
            self.mount.addItem(prefix, prefix)
            if self.saved["path"].startswith(prefix + "/"):
                self.mount.setCurrentIndex(self.mount.count() - 1)
                file = self.saved["path"][len(prefix) + 1 :]
        self.filename = _row(self.form, "Image &file", _text(file))
        self.filename.setPlaceholderText("photos/desk.png")
        self.alt = _row(self.form, "Text &alternative", _text(self.saved["alt"]))
        self.decorative = QCheckBox("&Decorative image")
        self.form.addRow(self.decorative)
        self.decorative.setChecked(not self.saved["alt"])
        self.mount.currentIndexChanged.connect(self._update)
        self.filename.textChanged.connect(self._update)
        self.alt.textChanged.connect(self._update)
        self.decorative.toggled.connect(self._update)
        self.notice.setText(
            "The page guard does not protect publicly mounted files. No image is loaded or verified."
        )
        self.review.setText("Review image")
        self.filename.setFocus()

    def _control(self, target, available):
        self.original = self.saved.get("key", "")
        current = self.original or f"{target} · inferred"
        self.summary.setText(
            self.summary.text() + f"\nFunction  {target} · Current key  {current}"
        )
        self.key = _row(self.form, "New &key", _text(self.original))
        if not self.original:
            self.key.setPlaceholderText("Type the inferred key to make it explicit")
        self.key.textChanged.connect(self._update)
        self.key.setFocus()
        hint = _note()
        hint.setText(
            "Changing the key can break saved pagination links."
            if self.kind == "table"
            else "After changing the key, reload open forms. Pending feedback stays with the previous key."
        )
        self.form.addRow(hint)
        self.filters = None
        names = self.saved.get("filters")
        self.current = names.split(", ") if names else []
        self.selected = self.current.copy()
        if self.kind != "table" or not available:
            return
        if not set(self.current).issubset(f["name"] for f in available):
            self.notice.setText("Check unresolved filters in Python.")
            return
        self.filters = _row(self.form, "Visitor &filters", QListWidget())
        self.filters.setFixedHeight(96)
        for f in available:
            item = QListWidgetItem(f["name"], self.filters)
            item.setCheckState(
                Qt.CheckState.Checked
                if f["name"] in self.current
                else Qt.CheckState.Unchecked
            )
            choices = f["choices"]
            item.setData(
                Qt.ItemDataRole.AccessibleDescriptionRole,
                f"Default · {choices[f['selected']]}  ·  Choices · {', '.join(choices)}",
            )
        self.detail = _note()
        self.form.addRow(self.detail)
        self.filters.currentItemChanged.connect(
            lambda item: self.detail.setText(
                item.data(Qt.ItemDataRole.AccessibleDescriptionRole) if item else ""
            )
        )
        self.filters.setCurrentRow(0)
        self.filters.itemChanged.connect(self._toggle)
        self.order = _note()
        self.form.addRow(self.order)
        self.notice.setText(
            "Check filters in display order. Visitors see choices and defaults. "
            "Selections appear in URLs, bookmarks and logs. Check access for every choice in the reader."
        )

    def _toggle(self, item):
        if item.checkState() == Qt.CheckState.Checked:
            self.selected.append(item.text())
        else:
            self.selected.remove(item.text())
        self._update()

    def _update(self):
        problem = advice = ""
        if self.kind == "link":
            route = self.route.currentData()
            label = self.label.text()
            self.notice.setText(
                (
                    "This destination declares an identity provider. "
                    if route and route["guarded"]
                    else ""
                )
                + "Everyone viewing this page sees the link and address. Check access at the destination."
            )
            if not route:
                problem = "Choose a visible destination page."
            elif not label.strip() or not label.isprintable():
                problem = "Enter printable link text."
            changed = label != self.saved["label"] or (
                route and route["route"] != self.saved["path"]
            )
        elif self.kind == "image":
            self.alt.setDisabled(self.decorative.isChecked())
            file = self.filename.text()
            mount = self.mount.currentData()
            alt = "" if self.decorative.isChecked() else self.alt.text()
            if not mount:
                problem = "Choose a declared asset mount."
            elif not re.fullmatch(
                r"[A-Za-z0-9_./-]+\.(?:png|jpg|jpeg|gif|webp)",
                file,
                re.ASCII | re.IGNORECASE,
            ) or any(
                not p or p.startswith(".") or p.endswith(".") for p in file.split("/")
            ):
                problem = "Enter a relative PNG, JPEG, GIF or WebP path such as photos/desk.png."
            elif not self.decorative.isChecked() and (
                not alt.strip() or not alt.isprintable()
            ):
                problem = "Describe the image or mark it as decorative."
            changed = (
                alt != self.saved["alt"] or f"{mount}/{file}" != self.saved["path"]
            )
        else:
            filtering = self.selected != self.current
            key = self.key.text()
            editing = key != self.original
            if editing and not re.fullmatch(r"[A-Za-z0-9_-]+", key):
                problem = (
                    "Use ASCII letters, digits, underscores or hyphens for the key."
                )
            elif self.filters:
                if filtering:
                    advice = "Review or restore the filters before editing the key."
                elif editing:
                    advice = "Review or restore the key before editing filters."
            if self.filters:
                self.filters.setDisabled(editing)
                self.key.setDisabled(filtering)
                self.order.setText(
                    "Display order · " + ", ".join(self.selected)
                    if self.selected
                    else "No filters. The reader uses its defaults."
                )
            self.review.setText("Review filters" if filtering else "Review key")
            changed = filtering != editing
        self.problem.setText(problem or advice)
        self.problem.setVisible(bool(problem or advice))
        self.review.setEnabled(bool(changed) and not problem)

    def accept(self):
        if self.review.isEnabled():
            super().accept()

    def operation(self):
        if not self.review.isEnabled():
            raise ValueError("Choose one valid layer change to review.")
        if self.kind == "link":
            return {
                "kind": "set_link",
                "path": self.path,
                "label": self.label.text(),
                "destination": self.route.currentData()["route"],
            }
        if self.kind == "image":
            return {
                "kind": "set_image",
                "path": self.path,
                "image_path": self.mount.currentData() + "/" + self.filename.text(),
                "alt": "" if self.decorative.isChecked() else self.alt.text(),
            }
        if self.selected != self.current:
            return {
                "kind": "set_table_filters",
                "path": self.path,
                "filters": self.selected.copy(),
            }
        return {"kind": "set_component_key", "path": self.path, "key": self.key.text()}
