"""Keep the same editor widgets and selection across wide and narrow windows."""

from functools import partial

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QLineEdit,
    QSplitter,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

_TABS = """
QTabBar::tab {
    background: #f2f7fc; color: #245c90; font-weight: 600;
    border-bottom: 3px solid #d4e3f2; padding: 9px 6px;
}
QTabBar::tab:hover { background: #dcecff; }
QTabBar::tab:selected { background: white; color: #17324b; border-bottom-color: #245c90; }
QTabBar::tab:disabled { color: #657786; }
QTabBar::tab:selected:focus { background: #245c90; color: white; border-bottom-color: #17324b; }
"""


def _stack(widget):
    box = QVBoxLayout(widget)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(0)
    return box


class Workspace(QWidget):
    """Three resizable panes, or one full-width pane at a time below 960 px."""

    def __init__(self, left, canvas, inspector):
        super().__init__()
        self.narrow = False
        self.canvas = canvas
        self.inspector = inspector
        self.tabs = QTabBar()
        self.tabs.setAccessibleName("Editor panes")
        self.tabs.setStyleSheet(_TABS)
        self.tabs.setExpanding(True)
        self.tabs.setDocumentMode(True)
        self.tabs.hide()
        self.splitter = QSplitter()
        self.splitter.setChildrenCollapsible(False)
        box = _stack(self)
        box.addWidget(self.tabs)
        box.addWidget(self.splitter)

        # The shell hides just the canvas for source-only targets. Hide its
        # container for a tab change so the two visibility states stay separate.
        self.panes = []
        self.names = ("Layers", "Canvas", "Properties")
        for index, widget in enumerate((left, canvas, inspector)):
            pane = QWidget()
            _stack(pane).addWidget(widget)
            self.panes.append(pane)
            self.splitter.addWidget(pane)
            self.tabs.addTab(self.names[index])
            sequence = QKeySequence(f"Alt+{index + 1}")
            QShortcut(sequence, self, partial(self._activate, index))
            self.tabs.setTabToolTip(
                index,
                f"{self.names[index]} ({sequence.toString(QKeySequence.NativeText)})",
            )

        self.splitter.setSizes([245, 635, 300])
        self.splitter.setStretchFactor(1, 1)
        self.tabs.setCurrentIndex(1)
        self.tabs.currentChanged.connect(self._arrange)
        self.canvas.installEventFilter(self)

    def _index(self, widget):
        for i, pane in enumerate(self.panes):
            if widget is not None and (widget is pane or pane.isAncestorOf(widget)):
                return i
        return -1

    def reveal(self, widget):
        """Expose a focus destination after a dialog, before calling setFocus."""
        i = self._index(widget)
        if i >= 0 and self.tabs.isTabEnabled(i):
            self.tabs.setCurrentIndex(i)

    def _activate(self, index):
        if not self.tabs.isTabEnabled(index):
            return
        self.tabs.setCurrentIndex(index)
        self._focus(index)

    def _focus(self, index):
        pane = self.panes[index]

        # QWidget keeps track of the last child with focus, including its
        # lifetime. The inspector and canvas can be rebuilt between visits.
        def usable(w):
            return (
                w is not None
                and w.isEnabled()
                and w.isVisibleTo(pane)
                and w.focusPolicy() & Qt.TabFocus
            )

        previous = pane.focusWidget()
        if usable(previous) and previous is not self.inspector:
            previous.setFocus(Qt.OtherFocusReason)
            return
        for child in pane.findChildren(QWidget):
            if child is not self.inspector and usable(child):
                child.setFocus(Qt.ShortcutFocusReason)
                return
        if index == 2 and self.inspector.isEnabled():
            self.inspector.setFocus(Qt.ShortcutFocusReason)
        elif self.narrow:
            self.tabs.setFocus(Qt.ShortcutFocusReason)

    def _arrange(self):
        active = self.tabs.currentIndex()
        for index, pane in enumerate(self.panes):
            pane.setVisible(
                (not self.narrow or active == index) and self.tabs.isTabEnabled(index)
            )

    def eventFilter(self, watched, event):
        if watched is self.canvas and event.type() in (
            QEvent.HideToParent,
            QEvent.ShowToParent,
        ):
            if self.canvas.isHidden() and self.tabs.currentIndex() == 1:
                self.tabs.setCurrentIndex(2)
            self.tabs.setTabEnabled(1, not self.canvas.isHidden())
            self._arrange()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        narrow = self.width() < 960
        if narrow:
            for i, title in enumerate(self.names):
                key = self.tabs.tabToolTip(i)
                self.tabs.setTabText(i, key if self.width() >= 490 else title)
        if self.narrow == narrow:
            return
        focused = QApplication.focusWidget()
        index = self._index(focused)
        # An untouched search box receives initial focus at full width.
        # Keep the design visible until a layer search is under way.
        initial_search = (
            index == 0 and isinstance(focused, QLineEdit) and not focused.text()
        )
        if narrow and not initial_search:
            self.reveal(focused)
        self.narrow = narrow
        self.tabs.setVisible(narrow)
        self._arrange()
        if focused is self.tabs or (
            narrow and index >= 0 and index != self.tabs.currentIndex()
        ):
            self._focus(self.tabs.currentIndex())
