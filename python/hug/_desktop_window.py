"""Keep a pending write's outcome visible on an ordinary window close."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel, QScrollArea, QWidget


class Window(QScrollArea):
    def resizeEvent(self, event):
        super().resizeEvent(event)
        control = self.focusWidget()
        body = self.widget()
        if not (control and control.hasFocus() and body and body.isAncestorOf(control)):
            return
        # Reflow first, then allow the scroll bars to adjust to the new height.
        if body.layout():
            body.layout().activate()

        def reveal():
            if control.hasFocus() and control.visibleRegion().isEmpty():
                self.ensureWidgetVisible(control, 8, 12)

        QTimer.singleShot(0, control, reveal)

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
