"""Keep the original plain-text result available for Select All and Copy."""

from PySide6.QtCore import QMimeData
from PySide6.QtWidgets import QPlainTextEdit


class Result(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        self._original = None
        self.textChanged.connect(self._forget)

    def _forget(self):
        self._original = None

    def clear(self):
        self._forget()
        super().clear()

    def setPlainText(self, text):
        self._forget()
        super().setPlainText(text)
        self._original = text

    def createMimeDataFromSelection(self):
        cursor = self.textCursor()
        # Qt counts UTF-16 units and includes a final paragraph separator.
        # Comparing document positions avoids slicing Python strings with them.
        if (
            self._original is not None
            and cursor.hasSelection()
            and cursor.selectionStart() == 0
            and cursor.selectionEnd() == self.document().characterCount() - 1
        ):
            text = self._original
        else:
            # Qt's default plain-text copy replaces nonbreaking spaces too.
            text = cursor.selectedText().replace("\u2029", "\n")
        data = QMimeData()
        data.setText(text)
        return data
