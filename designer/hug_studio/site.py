"""Edit a complete site declaration. The shell requests Rust review and save."""

import re

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .new_page import _note, _row

NOTICE = (
    "Everyone who sees the menu can read its labels and paths. "
    "Guarded pages still check access. Hiding a link does not protect a page."
)


def _button(layout, title, action):
    button = QPushButton(title)
    button.setAutoDefault(False)
    button.clicked.connect(action)
    layout.addWidget(button)
    return button


class SiteDialog(QDialog):
    """Select explicit, verified destinations from an opened page's module."""

    def __init__(self, parent, doc):
        super().__init__(parent)
        self.setWindowTitle("Site appearance")
        self.resize(620, 645)
        self.saved = doc.get("site")
        self.cleared = False
        self.routes = {r["route"]: r for r in doc.get("site_routes", [])}
        self.missing = set(doc.get("site_repair", []))
        self.blocked = ""
        if doc.get("name") not in {r["name"] for r in self.routes.values()}:
            self.blocked = (
                doc.get("site_unavailable")
                or "Open a verified composed page to edit the site."
            )
        if doc.get("site_error") and not self.missing:
            self.blocked = doc["site_error"]
        for _, path in (self.saved or {}).get("navigation", []):
            if path not in self.routes and path not in self.missing:
                self.blocked = "A saved link is outside this selection. Reopen the full file to edit the site."

        box = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        panel = QWidget(objectName="panel")
        scroll.setWidget(panel)
        box.addWidget(scroll)
        form = QFormLayout(panel)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        scope = _note()
        scope.setText(
            f"Applies to all composed pages in {doc['settings']}. Style changes keep your links."
        )
        form.addRow(scope)
        presets = QHBoxLayout()
        self.classic = _button(presets, "&Classic blue", self._classic)
        _button(presets, "Default st&yle", self._default)
        presets.addStretch()
        form.addRow(presets)
        color = QHBoxLayout()
        self.accent = QLineEdit()
        self.accent.setPlaceholderText("Default blue · or enter #RRGGBB")
        self.accent.setAccessibleName("Accent color")
        color.addWidget(self.accent)
        self.pick = _button(color, "Pick color…", self._pick)
        color_label = QLabel("Acce&nt color")
        color_label.setBuddy(self.accent)
        form.addRow(color_label, color)
        self.typography = _row(form, "&Typography", QComboBox())
        self.spacing = _row(form, "&Spacing", QComboBox())
        for picker, values in [
            (self.typography, ["system", "serif-headings", "serif", "mono"]),
            (self.spacing, ["compact", "comfortable", "spacious"]),
        ]:
            picker.addItem("Default")
            for value in values:
                picker.addItem(value.replace("-", " ").capitalize(), value)

        form.addRow(QLabel("Navigation", objectName="heading"))
        description = _note()
        description.setText(NOTICE)
        form.addRow(description)
        self.links = QTreeWidget()
        self.links.setAccessibleName("Navigation links")
        self.links.setAccessibleDescription(NOTICE)
        self.links.setRootIsDecorated(False)
        self.links.setHeaderLabels(["Label", "Destination", "Access"])
        header = self.links.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.links.setMinimumHeight(115)
        self.links.setMaximumHeight(142)
        form.addRow(self.links)
        moves = QHBoxLayout()
        self.up = _button(moves, "Move &up", self._up)
        self.down = _button(moves, "Move &down", self._down)
        self.remove = _button(moves, "Re&move link", self._remove)
        moves.addStretch()
        form.addRow(moves)
        self.title = _row(form, "Link &label", QLineEdit())
        self.destination = _row(form, "&Page to link", QComboBox())
        self.destination.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        actions = QHBoxLayout()
        self.add = _button(actions, "&Add link", self._add)
        self.replace = _button(actions, "&Replace selected", self._replace)
        self.replace.setAccessibleDescription(
            "Keep the selected label and position. Change only its destination."
        )
        actions.addStretch()
        form.addRow(actions)

        self.status = _note()
        box.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        for name, callback in [
            ("Restore saved", self._restore),
            ("Clear site", self._clear),
        ]:
            button = buttons.addButton(name, QDialogButtonBox.ButtonRole.ResetRole)
            button.setAutoDefault(False)
            button.clicked.connect(callback)
            button.setEnabled(not self.blocked)
        self.review = buttons.addButton(
            "Review site changes", QDialogButtonBox.ButtonRole.AcceptRole
        )
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setAutoDefault(False)
        self.review.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        QWidget.setTabOrder(self.replace, self.review)
        QWidget.setTabOrder(self.review, cancel)
        self.links.currentItemChanged.connect(self._selection)
        self.title.textChanged.connect(self._rename)
        self.accent.textChanged.connect(self._swatch)
        self._swatch()
        for picker in (self.typography, self.spacing, self.destination):
            picker.currentIndexChanged.connect(self._update)
        self._restore()
        panel.setEnabled(not self.blocked)

    def _swatch(self):
        self.color = QColor(self.accent.text().strip() or "#225e98")
        swatch = QPixmap(16, 16)
        swatch.fill(self.color if self.color.isValid() else Qt.GlobalColor.transparent)
        self.pick.setIcon(QIcon(swatch))
        self._update()

    def _pick(self):
        color = QColorDialog.getColor(
            self.color,
            self,
            "Accent color",
            QColorDialog.ColorDialogOption.DontUseNativeDialog,
        )
        if color.isValid():
            self.accent.setText(color.name())

    def _classic(self):
        self._style("#245c90", "serif-headings", "comfortable")

    def _default(self):
        self._style(None, None, None)

    def _style(self, color, font, spacing):
        self.accent.setText(color or "")
        for picker, value in [(self.typography, font), (self.spacing, spacing)]:
            picker.setCurrentIndex(picker.findData(value) if value else 0)

    def _clear(self):
        self.cleared = True
        self._load({})

    def _restore(self):
        self.cleared = False
        self._load(self.saved or {})

    def _load(self, site):
        self._style(site.get("accent"), site.get("font"), site.get("spacing"))
        self.links.clear()
        selected = 0
        for i, (label, path) in enumerate(site.get("navigation", [])):
            QTreeWidgetItem(self.links, [label, path, self._access(path)])
            if path in self.missing:
                selected = i
        self._refresh(selected)
        (self.links if self.missing and site else self.classic).setFocus()

    def _access(self, path):
        if path in self.routes:
            return "Guarded" if self.routes[path]["guarded"] else "Public"
        return "Missing" if path in self.missing else "Outside selection"

    def _navigation(self):
        links = []
        for i in range(self.links.topLevelItemCount()):
            item = self.links.topLevelItem(i)
            links.append([item.text(0), item.text(1)])
        return links

    def _refresh(self, index):
        self.links.setCurrentItem(self.links.topLevelItem(index))
        used = {path for _, path in self._navigation()}
        with QSignalBlocker(self.destination):
            self.destination.clear()
            self.destination.addItem(
                "Choose a page" if self.routes.keys() - used else "No unused pages"
            )
            for path, route in self.routes.items():
                if path not in used:
                    self.destination.addItem(
                        f"{self._access(path)} · {route['name']} · {path}", path
                    )
            self.destination.setEnabled(self.destination.count() > 1)
        self._selection()

    def _selection(self):
        item = self.links.currentItem()
        self.title.setEnabled(bool(item))
        self.title.setAccessibleDescription(
            f"{item.text(1)} · {item.text(2)}" if item else ""
        )
        with QSignalBlocker(self.title):
            self.title.setText(item.text(0) if item else "")
        self._update()

    def _rename(self, label):
        self.links.currentItem().setText(0, label)
        self._update()

    def _up(self):
        self._move(-1)

    def _down(self):
        self._move(1)

    def _move(self, delta):
        index = self.links.currentIndex().row()
        item = self.links.takeTopLevelItem(index)
        self.links.insertTopLevelItem(index + delta, item)
        self.links.setCurrentItem(item)
        self.links.setFocus()

    def _remove(self):
        index = self.links.currentIndex().row()
        self.links.takeTopLevelItem(index)
        count = self.links.topLevelItemCount()
        self._refresh(min(index, count - 1))
        (self.links if count else self.destination).setFocus()

    def _replace(self):
        path = self.destination.currentData()
        item = self.links.currentItem()
        item.setText(1, path)
        item.setText(2, self._access(path))
        self._edit_label(self.links.currentIndex().row())

    def _add(self):
        path = self.destination.currentData()
        label = self.routes[path]["name"].replace("_", " ")
        QTreeWidgetItem(self.links, [label, path, self._access(path)])
        self._edit_label(self.links.topLevelItemCount() - 1)

    def _edit_label(self, index):
        self._refresh(index)
        self.title.setFocus()
        self.title.selectAll()

    def operation(self):
        site = {
            "navigation": self._navigation(),
            "accent": self.accent.text().strip() or None,
            "font": self.typography.currentData(),
            "spacing": self.spacing.currentData(),
        }
        # An existing hug.site() is distinct from no declaration. Only
        # propose its removal if the user explicitly clears it.
        if not any(site.values()) and (self.cleared or site != self.saved):
            site = None
        return {"kind": "site", "site": site}

    def _update(self):
        index = self.links.currentIndex().row()
        chosen = bool(self.destination.currentData())
        self.up.setEnabled(index > 0)
        self.down.setEnabled(0 <= index < self.links.topLevelItemCount() - 1)
        self.remove.setEnabled(index >= 0)
        self.add.setEnabled(chosen)
        self.replace.setEnabled(chosen and index >= 0)

        site = self.operation()["site"]
        nav = (site or {}).get("navigation", [])
        labels = [" ".join(title.split()) for title, _ in nav]
        color = (site or {}).get("accent")
        if self.blocked:
            reason = self.blocked
        elif any(path not in self.routes for _, path in nav):
            reason = "Select each missing link. Choose a page and Replace selected, or remove the link."
        elif not all(labels) or len(labels) != len(set(labels)):
            reason = "Give each link a distinct, nonempty label."
        elif color and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            reason = "Use a six-digit color such as #225e98, or leave the accent empty."
        elif site == self.saved:
            reason = (
                "Showing saved settings."
                if site
                else "Choose a style or select a page to add your first link."
            )
        else:
            reason = ""
        guarded = [path for _, path in nav if self.routes.get(path, {}).get("guarded")]
        summary = (
            "Remove the site declaration."
            if not site
            else "Review the changes before saving."
        )
        if len(guarded) == 1:
            summary = f"Everyone can see the link to {guarded[0]}. The destination still checks access."
        elif guarded:
            summary = f"Everyone can see links to {len(guarded)} guarded pages. Each page still checks access."
        self.status.setText(reason or summary)
        self.review.setEnabled(not reason)
        self.review.setAccessibleDescription(reason or summary + " " + NOTICE)

    def accept(self):
        if self.review.isEnabled():
            super().accept()
