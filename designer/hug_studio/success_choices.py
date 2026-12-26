"""Explicit form success choices from the native editor's verified input list."""

from keyword import iskeyword

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QListWidget,
    QListWidgetItem,
    QWidget,
)


def _public_input(name):
    return isinstance(name, str) and all(
        part.isidentifier() and not part.startswith("_") and not iskeyword(part)
        for part in name.split(".")
    )


class SuccessChoices(QWidget):
    """Choose exact controls, never an unresolved parameter or an inferred child."""

    changed = Signal()

    def __init__(self, parent=None, *, mnemonics=False):
        super().__init__(parent)
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.clear = QListWidget()
        self.clear.setAccessibleName("Clear after success")
        self.clear.setAccessibleDescription(
            "Use the arrow keys to move and Space to check or uncheck inputs. "
            "Clearing an input leaves stored data intact."
        )
        self.clear.setUniformItemSizes(True)
        self.clear.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.clear.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        form.addRow(
            "&Clear after success" if mnemonics else self.clear.accessibleName(),
            self.clear,
        )

        self.focus = QComboBox()
        self.focus.setAccessibleName("Focus after success")
        self.focus.setAccessibleDescription(
            "Choose an input or leave the default focus unchanged."
        )
        self.focus.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.focus.setMinimumContentsLength(15)
        form.addRow(
            "&Focus after success" if mnemonics else self.focus.accessibleName(),
            self.focus,
        )
        self._writer = None
        self.set_writer(None)
        self.clear.itemChanged.connect(self.changed)
        self.focus.currentIndexChanged.connect(self.changed)

    def set_writer(self, target: dict | None, *, cleared=(), focused=None):
        """Populate silently. An unchanged writer keeps choices across unrelated edits."""
        target = target or {}
        inputs = target.get("success_inputs")
        names = (
            tuple(dict.fromkeys(filter(_public_input, inputs)))
            if isinstance(inputs, list)
            else ()
        )
        writer = (target.get("file"), target.get("name"), names)
        if self._writer == writer and not cleared and focused is None:
            return
        self._writer = writer
        # Keep authored order on focus-only edits. New checks follow the declaration.
        self._order = tuple(dict.fromkeys((*cleared, *names)))
        with QSignalBlocker(self.clear), QSignalBlocker(self.focus):
            self.clear.clear()
            self.focus.clear()
            self.focus.addItem("No explicit focus", None)
            selected = set(cleared)
            for name in names:
                item = QListWidgetItem(name, self.clear)
                item.setToolTip(name)
                item.setCheckState(
                    Qt.CheckState.Checked
                    if name in selected
                    else Qt.CheckState.Unchecked
                )
                self.focus.addItem(name, name)
            if names:
                self.clear.setCurrentRow(0)
                self.clear.setFixedHeight(
                    min(len(names), 4) * self.clear.sizeHintForRow(0)
                    + 2 * self.clear.frameWidth()
                )
                if focused in names:
                    self.focus.setCurrentIndex(self.focus.findData(focused))
        self.setVisible(bool(names))

    def clear_names(self) -> list[str]:
        selected = {
            self.clear.item(i).text()
            for i in range(self.clear.count())
            if self.clear.item(i).checkState() == Qt.CheckState.Checked
        }
        return [name for name in self._order if name in selected]

    def focus_name(self) -> str | None:
        return self.focus.currentData()
