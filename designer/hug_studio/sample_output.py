"""Local preview text for a standalone form, independent of saved presentation."""

from PySide6.QtCore import QObject, Qt, Slot
from PySide6.QtWidgets import QLabel, QPlainTextEdit

_EXAMPLE = "Example result"
_NOTE = "Preview only. This text is never saved. No application code runs."


class SampleOutput(QObject):
    """Keep the sample across inspector and form rebuilds in the same editor."""

    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.clear()

    def clear(self):
        self._text = ""

    def add_to(self, layout):
        editor = QPlainTextEdit()
        editor.setObjectName("sample-output")
        editor.setAccessibleName("Sample output")
        editor.setAccessibleDescription(_NOTE)
        editor.setPlaceholderText(_EXAMPLE)
        editor.setTabChangesFocus(True)
        editor.setFixedHeight(4 * editor.fontMetrics().lineSpacing() + 24)
        editor.setStyleSheet("""
            QPlainTextEdit {background:white; color:#17324b; border:1px solid #809ab5;
                border-radius:5px; padding:6px}
            QPlainTextEdit:focus {border:2px solid #245c90; padding:5px}
        """)
        editor.setPlainText(self._text)
        editor.textChanged.connect(self._changed)

        caption = QLabel("Sample output", objectName="caption")
        caption.setBuddy(editor)
        layout.addWidget(caption)
        layout.addWidget(editor)
        note = QLabel(_NOTE)
        note.setTextFormat(Qt.PlainText)
        note.setWordWrap(True)
        layout.addWidget(note)

    @Slot()
    def _changed(self):
        self._text = self.sender().toPlainText()
        self.render()

    def render(self):
        """Reapply plain text to the installed result widget after a preview."""
        # A multiline function parameter can itself be named "result".
        value = self._text or _EXAMPLE
        for result in self.canvas.widget().findChildren(QPlainTextEdit, "result"):
            if (
                result.isReadOnly()
                and result.parentWidget().property("hugKey") == "@result"
            ):
                if result.toPlainText() != value:
                    result.setPlainText(value)
                return
