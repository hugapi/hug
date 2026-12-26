"""Guide manual recovery using only the marker names from the editor."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
)


def _display(name):
    # Keep each name on one logical line, including bidirectional controls.
    def escape(ch):
        if ch.isprintable():
            return ch
        code = ord(ch)
        return f"\\u{code:04x}" if code <= 0xFFFF else f"\\U{code:08x}"

    return "".join(map(escape, name))


def _instructions(names):
    steps = [
        (
            "Wait for active saves to finish. Stop running apps, automatic reload and "
            "other writers. Privately back up the whole project, including hidden files."
        ),
        (
            "Check the actual names in your file manager. Paths below are relative to "
            "the project. Control characters appear as Unicode escapes. Never follow "
            "links or run commands from these items."
        ),
    ]
    groups = [_display(name) for name in names if name.endswith(".recovery")]
    files = [_display(name) for name in names if name.endswith(".tmp")]
    if groups:
        steps.extend(
            [
                "Grouped saves\n" + "\n".join(groups),
                (
                    "Compare every affected module with a trusted copy or version history. "
                    "Treat review.json as a clue only. It may be incomplete or wrong. "
                    "Numbered .old, .new and .retracted files can contain different versions. "
                    "Reconcile the group by hand in a separate copy. Never replay a recovery folder."
                ),
            ]
        )
    if files:
        steps.extend(
            [
                "Temporary files\n" + "\n".join(files),
                (
                    "Compare each temporary file with the Python and .hug.toml files in its folder. "
                    "The temporary name says nothing about the destination or which version "
                    "is newer. Keep both copies until you have reconciled the changes."
                ),
            ]
        )
    steps.append(
        "Keep newer edits and review the full project diff. After verifying the "
        "result, move the recovery items into private storage outside the project. "
        "Choose Refresh list. A clear scan checks only for pending saves. "
        "Review your changes again before saving or running."
    )
    return "\n\n".join(steps)


class Recovery(QDialog):
    """Refresh via the shared Rust catalog. No marker contents enter this dialog."""

    def __init__(self, parent, names, request):
        super().__init__(parent)
        self.setWindowTitle("Review interrupted saves")
        self.resize(600, 510)
        self._request = request
        self._pending = None
        self._resolved = False
        layout = QVBoxLayout(self)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.steps = QPlainTextEdit()
        self.steps.setAccessibleName("Recovery steps and project-relative paths")
        self.steps.setReadOnly(True)
        self.steps.setTabChangesFocus(True)
        layout.addWidget(self.steps)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        self.refresh = buttons.addButton(
            "Refresh list", QDialogButtonBox.ButtonRole.ActionRole
        )
        self.refresh.clicked.connect(self._scan)
        layout.addWidget(buttons)
        close = buttons.button(QDialogButtonBox.StandardButton.Close)
        close.setAutoDefault(False)
        self.setTabOrder(self.steps, self.refresh)
        self.setTabOrder(self.refresh, close)
        self.finished.connect(self._stop)
        self._show_pending(names)
        self.steps.setFocus()

    def _show_pending(self, names):
        note = (
            "One save needs review."
            if len(names) == 1
            else f"{len(names)} saves need review."
        )
        self.status.setText(note + " New saves and runs are blocked.")
        self.steps.setAccessibleDescription(self.status.text())
        self.steps.setPlainText(_instructions(names))

    def _stop(self, _result):
        self._pending = None

    def accept(self):
        if self._resolved:
            super().accept()

    def _scan(self):
        if self._pending is not None:
            return
        token = self._pending = object()
        self.refresh.setEnabled(False)
        self.status.setText("Checking for pending saves…")

        def checked(data, error):
            # Closing the guide while the request is in flight cancels this reply.
            if self._pending is not token:
                return
            self._pending = None
            names = data.get("recovery") if isinstance(data, dict) else None
            if error is not None:
                self.status.setText(
                    error or "The recovery check failed. Refresh the list again."
                )
            elif not isinstance(names, list) or not all(
                isinstance(n, str) for n in names
            ):
                self.status.setText(
                    "Could not verify the recovery list. Reopen the project."
                )
            elif names:
                self._show_pending(names)
            else:
                self._resolved = True
                self.accept()
                return
            self.refresh.setEnabled(True)
            self.refresh.setAccessibleDescription(self.status.text())
            self.refresh.setFocus()

        self._request("rescan", {}, checked)
