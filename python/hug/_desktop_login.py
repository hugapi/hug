"""Prompt explicitly for one trusted application's local desktop session."""

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLineEdit, QVBoxLayout

from ._desktop import label

_MAX = 8192
_HELP = (
    "Only continue if you trust this application. Its sign-in provider receives "
    "the full Authorization value for this session. Include the scheme if needed, "
    "such as Bearer followed by a space and your token. "
    "Hug checks access before each action and does not save this value to disk."
)


def authorization(start="/") -> str | None:
    """Return the exact supplied value on explicit acceptance, or None on dismissal."""
    dialog = QDialog()
    dialog.setWindowTitle("Sign in" if start == "/" else f"Sign in to {start}")
    layout = QVBoxLayout(dialog)
    layout.addWidget(label(_HELP))
    caption = label("Authorization")
    layout.addWidget(caption)
    entry = QLineEdit()
    entry.setObjectName("authorization")
    entry.setAccessibleName("Authorization")
    entry.setAccessibleDescription(_HELP)
    entry.setEchoMode(QLineEdit.EchoMode.Password)
    # Leave room for an overflow marker. Capping at _MAX would silently
    # accept a valid-looking prefix after an oversized paste.
    entry.setMaxLength(_MAX + 1)
    caption.setBuddy(entry)
    layout.addWidget(entry)
    status = label("")
    status.setObjectName("status")
    layout.addWidget(status)
    standard = QDialogButtonBox.StandardButton
    buttons = QDialogButtonBox(standard.Ok | standard.Cancel)
    submit = buttons.button(standard.Ok)
    submit.setObjectName("continue")
    submit.setText("Sign in")
    submit.setDefault(True)
    buttons.button(standard.Cancel).setObjectName("cancel")
    layout.addWidget(buttons)

    def check():
        value = entry.text()
        if len(value) > _MAX:
            message = f"Use at most {_MAX} characters."
        elif not value.strip():
            message = "Enter an Authorization value."
        elif not value.isascii() or not value.isprintable():
            message = "Use printable ASCII on one line without control characters."
        else:
            dialog.accept()
            return
        status.setText(message)
        entry.setAccessibleDescription(message)
        entry.setFocus()
        entry.selectAll()

    buttons.accepted.connect(check)
    buttons.rejected.connect(dialog.reject)
    entry.setFocus()
    dialog.resize(440, dialog.sizeHint().height())
    try:
        if dialog.exec() == QDialog.DialogCode.Accepted:
            return entry.text()
        return None
    finally:
        # Reset the editor's undo history as well as its visible contents.
        entry.setText("")
