"""Native choices for the saved-page operations understood by hug-author."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)


def path(key):
    return [int(part) for part in key.split(".")[1:]]


class PageCommand(QDialog):
    """Produce one operation for review. The editor owns every file change."""

    def __init__(self, parent, kind):
        super().__init__(parent)
        self.kind = kind
        self.key = parent.selection
        self.setMinimumWidth(430)
        self.setWindowTitle(
            {
                "route": "Change route",
                "duplicate": "Duplicate page",
                "rename": "Rename page function",
                "remove": "Remove page",
                "copy_component": "Copy layer",
                "move_component": "Move layer",
                "remove_component": "Remove layer",
            }[kind]
        )
        layout = QVBoxLayout(self)
        data = parent.draft.opened["page"]
        title = QLabel()
        title.setTextFormat(Qt.PlainText)
        title.setWordWrap(True)
        title.setText(f"{data['name']} · {data.get('route') or 'Address unknown'}")
        layout.addWidget(title)
        fields = QFormLayout()
        layout.addLayout(fields)
        if kind in ("rename", "duplicate"):
            self.name = QLineEdit(data["name"] if kind == "rename" else "")
            fields.addRow("Page &function", self.name)
        if kind in ("route", "duplicate"):
            self.route = QLineEdit(data.get("route") or "" if kind == "route" else "")
            self.route.setPlaceholderText("/archive")
            fields.addRow("&Route", self.route)
        if kind in ("move_component", "copy_component"):
            self.group = QComboBox()
            self.gap = QComboBox()
            fields.addRow("Destination &group", self.group)
            fields.addRow("Insert &before", self.gap)
            for key, node in parent.nodes.items():
                if node["kind"] in ("column", "row") and not (
                    kind == "move_component"
                    and (key == self.key or key.startswith(self.key + "."))
                ):
                    self.group.addItem(key + " · " + parent.rows[key].text(0), key)

            def positions():
                self.gap.clear()
                group = self.group.currentData()
                if group is None:
                    return
                for i in range(len(parent.nodes[group]["children"])):
                    key = f"{group}.{i}"
                    self.gap.addItem(key + " · " + parent.rows[key].text(0), i)
                self.gap.addItem("End of group", self.gap.count())
                self.gap.setCurrentIndex(self.gap.count() - 1)

            self.group.currentIndexChanged.connect(positions)
            self.group.setCurrentIndex(
                max(0, self.group.findData(self.key.rpartition(".")[0]))
            )
            positions()
        if kind in ("remove", "remove_component"):
            warning = QLabel(
                "Review links and callers outside this project before removing anything."
            )
            warning.setWordWrap(True)
            layout.addWidget(warning)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        review = box.addButton("Review Python", QDialogButtonBox.ButtonRole.AcceptRole)
        review.setEnabled(not hasattr(self, "group") or self.group.count() > 0)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def operation(self):
        op = {"kind": self.kind}
        if hasattr(self, "name"):
            op["name"] = self.name.text().strip()
        if hasattr(self, "route"):
            op["route"] = self.route.text().strip()
        if self.kind.endswith("_component"):
            op["path"] = path(self.key)
        if hasattr(self, "group"):
            op.update(
                parent=path(self.group.currentData()), index=self.gap.currentData()
            )
        return op
