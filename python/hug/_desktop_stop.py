"""Handle Ctrl+C even when the Qt event loop has no Python callbacks queued."""

import signal
from contextlib import contextmanager

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QWidget


@contextmanager
def interrupts(window):
    # Leave an application's own handler (or explicit SIG_IGN) intact.
    previous = signal.getsignal(signal.SIGINT)
    if previous != signal.default_int_handler:
        yield
        return
    requested = False

    def request(*_):
        nonlocal requested
        requested = True

    def poll():
        if not requested:
            return
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QDialog):
            modal.reject()
            return
        if any(w.property("hugPending") for w in window.findChildren(QWidget)):
            return
        if window.isVisible():
            window.close()

    # CPython dispatches pending signals on the main thread. A short timer
    # lets it run even on an idle platform event loop and during dialog.exec.
    timer = QTimer(window)
    timer.timeout.connect(poll)
    signal.signal(signal.SIGINT, request)
    try:
        timer.start(150)
        yield
    finally:
        timer.stop()
        signal.signal(signal.SIGINT, previous)
