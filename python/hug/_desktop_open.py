"""Keep Qt responsive while preparing a trusted application's first page."""

from threading import Event

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QDialog, QPushButton, QVBoxLayout

from ._desktop import label, run_task


class _Opening(QDialog):
    """Drain an in-flight Python call on cancel before releasing app resources."""

    def __init__(self, protected):
        super().__init__()
        self.setWindowTitle("Opening protected page" if protected else "Opening page")
        self.setModal(True)
        self.cancelled = Event()
        layout = QVBoxLayout(self)
        self.status = label(
            "Checking access and opening the page…"
            if protected
            else "Opening the page…"
        )
        layout.addWidget(self.status)
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(self.reject)
        layout.addWidget(self.cancel)

    def reject(self):
        self.cancelled.set()
        self.cancel.setEnabled(False)
        self.status.setText("Cancelling… Waiting for the application to finish.")


def open_page(prepare, *, protected=False):
    # Service events immediately without flashing a dialog on fast starts.
    dialog = _Opening(protected)
    cancelled = dialog.cancelled
    loop = QEventLoop()
    delay = QTimer(dialog)
    delay.setSingleShot(True)
    delay.timeout.connect(dialog.show)
    drained = Event()
    pending = object()
    result = pending

    def run():
        try:
            if not cancelled.is_set():
                return prepare(cancelled)
        except Exception as exc:  # noqa: BLE001 - preserve the launcher's diagnostics
            return exc
        finally:
            drained.set()
        return None

    def finish(value):
        nonlocal result
        result = value
        loop.quit()

    delay.start(120)
    run_task(dialog, run, finish)
    try:
        loop.exec()
    finally:
        delay.stop()
        dialog.hide()
    if result is pending:
        # QApplication.exit() can end the local loop before the queued
        # callback. Never tear down the lifespan under a running factory.
        cancelled.set()
        drained.wait()
    if cancelled.is_set():
        return None
    if isinstance(result, Exception):
        raise result
    if result is None:
        if protected:
            raise PermissionError
        raise ValueError("Could not open the selected page.")
    return result
