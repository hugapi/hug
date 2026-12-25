"""Read a bounded snapshot only after explicit local file selection."""

import os
import stat

from PySide6.QtCore import QMimeDatabase, Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import File


def _read(path, limit):
    # Avoid blocking on pipes. Check the opened file and bound the read even
    # when the reported size is stale. No path is kept with the selection.
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Choose a regular file.")
        with os.fdopen(fd, "rb", buffering=limit + 1, closefd=False) as stream:
            return stream.read(limit + 1)
    finally:
        os.close(fd)


class FilePicker(QWidget):
    def __init__(self, label, max_bytes, accept=None):
        super().__init__()
        self._selection = None
        self._limit = max_bytes
        self._accept = accept
        self.setAccessibleName(label)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self._choose = QPushButton("Choose file…")
        self._choose.setAccessibleName(f"Choose file for {label}")
        actions.addWidget(self._choose)
        self._clear = QPushButton("Clear")
        self._clear.setAccessibleName(f"Clear file for {label}")
        self._clear.clicked.connect(self.clear)
        actions.addWidget(self._clear)
        self.setFocusProxy(self._choose)
        self._status = QLabel()
        self._status.setTextFormat(Qt.TextFormat.PlainText)
        self._status.setWordWrap(True)
        layout.addWidget(self._status)
        self.clear()
        if max_bytes is None:
            self.setEnabled(False)
            return
        File(max_bytes=max_bytes, accept=accept)
        hint = f"Up to {max_bytes} bytes."
        if accept:
            hint += f" The picker suggests {accept}."
        note = QLabel(hint)
        note.setWordWrap(True)
        layout.addWidget(note)
        self._choose.clicked.connect(self._pick)

    def setAccessibleDescription(self, description):
        # The form owns the hint and validation state, but focus goes to Choose.
        super().setAccessibleDescription(description)
        self._choose.setAccessibleDescription(description)

    def _pick(self):
        if not self.isEnabled():
            return
        self.clear()
        filters = "All files (*)"
        if self._accept:
            patterns = QMimeDatabase().mimeTypeForName(self._accept).globPatterns()
            if patterns:
                filters = f"{self._accept} ({' '.join(patterns)});;{filters}"
        path, _ = QFileDialog.getOpenFileName(self, "Choose file", "", filters)
        if not path:
            return
        try:
            data = _read(path, self._limit)
        except (OSError, ValueError):
            self._status.setText("Choose a readable regular file.")
            return
        if len(data) > self._limit:
            self._status.setText(f"Choose a file of at most {self._limit} bytes.")
            return
        self._selection = data
        self._clear.setEnabled(True)
        self._status.setText(f"Selected {len(data)} bytes for one submission.")

    def clear(self):
        self._selection = None
        self._clear.setEnabled(False)
        self._status.setText("No file selected.")

    def take(self):
        data = self._selection
        self.clear()
        return data
