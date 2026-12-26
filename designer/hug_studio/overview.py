"""Open a field from an import-free overview of a small group of forms."""

from functools import partial

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .canvas import _form


def _label(text, name=""):
    label = QLabel(objectName=name)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    label.setText(text)
    return label


class _Card(QFrame):
    """Keep the rendered form disabled. Only the editor handles take focus."""

    def __init__(self, entry, opened, error, select):
        super().__init__(objectName="formCard")
        self.target = entry["target"]
        name = entry["name"]
        source = f"{entry['file']} · {name}"
        self.setAccessibleName(source)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)
        row = QHBoxLayout()
        row.addWidget(_label(source, "origin"), 1)
        self.edit = QPushButton("Edit form")
        self.edit.setAutoDefault(True)
        self.edit.setAccessibleName("Edit form · " + source)
        self.edit.clicked.connect(partial(select, self.target, "@form"))
        row.addWidget(self.edit)
        layout.addLayout(row)
        self.handles = {}
        if error or any(
            opened.get(key) for key in ("source_only", "repair", "page", "readonly")
        ):
            self.edit.setText("Open")
            self.edit.setAccessibleName("Open · " + source)
            layout.addWidget(
                _label(
                    error
                    or "Open this item individually to review its source or settings."
                )
            )
            return

        from hug._desktop import form_widget

        form = _form(opened, opened.get("overrides", {}))
        self.view = form_widget(form, heading_level=2)
        layout.addWidget(self.view)
        layout.addStretch()
        self.view.findChild(QLabel, "status").hide()
        captions = {
            "@form": "Form title",
            "@button": "Submit button",
            "@result": "Result",
            **{field["name"]: field["label"] for field in form["fields"]},
        }
        for item in self.view.findChildren(QWidget):
            key = item.property("hugKey")
            if key not in captions:
                continue
            handle = QPushButton(self, objectName="editLayer")
            handle.setAutoDefault(True)
            handle.setAccessibleName(f"Edit {captions[key]} · {source}")
            handle.setCursor(Qt.PointingHandCursor)
            handle.clicked.connect(partial(select, self.target, key))
            if key == "@form":
                handle.setFocusPolicy(Qt.ClickFocus)
            self.handles[key] = handle
            item.installEventFilter(self)
        self.view.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Show, QEvent.Move, QEvent.Resize):
            if watched is self.view:
                for child in self.view.findChildren(QWidget):
                    self._place(child)
            else:
                self._place(watched)
        return super().eventFilter(watched, event)

    def _place(self, widget):
        handle = self.handles.get(widget.property("hugKey"))
        if handle:
            corner = widget.mapTo(self, QPoint())
            handle.setGeometry(QRect(corner, widget.size()).adjusted(-3, -3, 3, 3))


class Overview(QScrollArea):
    selected = Signal(int, str)

    def __init__(self, window, plan, documents):
        super().__init__()
        self.setAccessibleName("Form overview")
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.NoFocus)
        self.setWidgetResizable(True)
        self.setStyleSheet(_STYLE)
        body = QWidget(objectName="overview")
        outer = QVBoxLayout(body)
        outer.setContentsMargins(20, 16, 20, 20)
        outer.setSpacing(12)
        header = QHBoxLayout()
        header.addWidget(_label("Form overview", "title"), 1)
        for action in (window.choose_action, window.function_action, window.new_action):
            button = QToolButton()
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonTextOnly)
            header.addWidget(button)
        outer.addLayout(header)
        outer.addWidget(
            _label(
                "Select a form or field to edit. Previews use sample data without running your code.",
                "intro",
            )
        )
        self.grid = QGridLayout()
        self.grid.setSpacing(16)
        outer.addLayout(self.grid)
        self.cards = []
        for entry in plan["entries"]:
            if entry["eligible"]:
                doc, error = documents[entry["target"]]
                card = _Card(entry, doc, error, self.selected.emit)
                self.cards.append(card)
        self.compact = plan["layout"] == "grid"
        self.columns = 0
        self._arrange(1)
        excluded = len(plan["entries"]) - len(self.cards)
        if excluded:
            outer.addWidget(
                _label(
                    f"Other project items ({excluded}) are available through Open.",
                    "intro",
                )
            )
        outer.addStretch()
        self.setWidget(body)

    def _arrange(self, columns):
        if columns != self.columns:
            self.columns = columns
            for i, card in enumerate(self.cards):
                self.grid.addWidget(card, i // columns, i % columns)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, columns - 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        minimum = max(380, *(c.minimumSizeHint().width() for c in self.cards))
        self._arrange(
            2 if self.compact and self.viewport().width() >= minimum * 2 + 56 else 1
        )

    def focus_target(self, target, key):
        card = next((c for c in self.cards if c.target == target), self.cards[0])
        button = card.handles.get(key, card.edit) if key != "@form" else card.edit
        button.setFocus()
        self.ensureWidgetVisible(button)


_STYLE = """
QWidget#overview {background:#f2f7fc}
QLabel#title {color:#143856; font-size:25px; font-weight:650}
QLabel#intro, QLabel#origin {color:#385772; font-size:14px}
QLabel#origin {font-weight:600}
QFrame#formCard {background:white; border:1px solid #bdd1e5; border-radius:10px; color:#17324b}
QFrame#formCard QLabel {color:#17324b}
QFrame#formCard QCheckBox:disabled, QFrame#formCard QLineEdit:disabled,
QFrame#formCard QComboBox:disabled, QFrame#formCard QPlainTextEdit:disabled {color:#435d75}
QFrame#formCard QPushButton:disabled {background:#e4eef9; color:#295375;
    border:1px solid #b3cbe2; border-radius:5px; padding:5px}
QWidget#overview QPushButton:enabled {
    background:#245c90; color:white; border:2px solid transparent;
    border-radius:6px; padding:6px 12px; font-weight:600
}
QWidget#overview QPushButton:enabled:hover, QWidget#overview QPushButton:enabled:focus {
    background:#173f67; border-color:#092b4c; text-decoration:underline
}
QWidget#overview QPushButton#editLayer:enabled {background:transparent; border:2px solid transparent; padding:0}
QWidget#overview QPushButton#editLayer:enabled:hover,
QWidget#overview QPushButton#editLayer:enabled:focus {background:rgba(43,104,161,0.09); border-color:#245c90}
"""
