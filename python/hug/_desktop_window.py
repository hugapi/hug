"""Keep a pending write's outcome visible on an ordinary window close."""

from PySide6.QtWidgets import QLabel, QScrollArea, QWidget


class Window(QScrollArea):
    def closeEvent(self, event):
        # The worker may already have returned while its result is queued.
        # Only the form's UI-thread completion clears this marker.
        pending = [
            form for form in self.findChildren(QWidget) if form.property("hugPending")
        ]
        if not pending:
            super().closeEvent(event)
            return
        event.ignore()
        first = None
        for form in pending:
            status = form.findChild(QLabel, "status")
            if status is not None:
                status.setText("Wait for the result before closing.")
                if first is None:
                    first = status
        if first is not None:
            self.ensureWidgetVisible(first)
