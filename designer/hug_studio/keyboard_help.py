"""Native, local help. Display the editor's bindings without invoking actions."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

_STYLE = """
QDialog {background:#f2f7fc}
QTabWidget::pane {border:1px solid #bdcfe1; background:white}
QTabBar::tab {padding:8px 10px; font-weight:600; color:#245c90; background:#e5f0fb;
    border-bottom:3px solid #bdcfe1}
QTabBar::tab:selected {background:white; color:#17324b; border-bottom-color:#245c90}
QTabBar::tab:selected:focus {background:#245c90; color:white}
QScrollArea {border:2px solid white; background:white}
QScrollArea:focus {border-color:#245c90}
QWidget#topic {background:white}
QLabel {color:#17324b}
QLabel#title {font-size:17px; font-weight:650}
QLabel#key {background:#e9f2fb; border:1px solid #c6d8e9; padding:4px 8px;
    color:#19456c; font-weight:600; border-radius:4px}
QLabel#tip {color:#385772}
"""


def _label(text, style=""):
    label = QLabel()
    label.setObjectName(style)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(style != "key")
    label.setText(text)
    return label


def _shortcut(binding):
    if isinstance(binding, QAction):
        sequence = binding.shortcut()
    else:
        sequence = QKeySequence(binding)
    return sequence.toString(QKeySequence.NativeText)


class KeyboardHelp(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("Keyboard shortcuts and guide")
        self.setStyleSheet(_STYLE)
        self.resize(min(570, window.width()), min(550, window.height()))
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.tabBar().setAccessibleName("Guide topics")
        layout.addWidget(self.tabs)
        self._topic(
            "Start",
            "Try a label change",
            "Open a function and select an input in Layers. Edit Label in Properties "
            "and check the canvas. The preview uses sample data and never runs your Python.",
            [
                ("Open a function or page", window.choose_action),
                ("New function", window.function_action),
                ("New page", window.new_action),
                ("Python source", window.source_action),
                ("Accessibility and behavior", window.checks_action),
                ("Review changes", window.review_action),
            ],
            "New here? Create a function and choose its inputs. After saving, "
            "open Python source to find the placeholder body and implement it in your editor.",
        )
        self._topic(
            "Navigate",
            "Move between panes",
            "Tab and Shift+Tab move between controls. In Layers, Tab moves from "
            "search to the tree. Use the arrow keys to select a layer.",
            [
                ("Layers", "Alt+1"),
                ("Canvas", "Alt+2"),
                ("Properties", "Alt+3"),
                ("Move up among siblings", "Alt+Up"),
                ("Move down among siblings", "Alt+Down"),
                ("Undo draft change", window.undo_action),
                ("Redo draft change", window.redo_action),
            ],
            "Clear layer search before moving. A field move edits the draft. A saved "
            "page move opens a review. In text fields, Undo can edit the text first.",
        )
        self._topic(
            "Pages",
            "Place a saved layer",
            "In Layers or Canvas, clear the layer search and select a layer. Copy "
            "or cut, then select a destination. Paste adds to the end of a group "
            "or after a single layer. Check the proposed changes before saving.",
            [
                ("Insert component", window.commands["insert"]),
                ("Find inside Insert component", QKeySequence.StandardKey.Find),
                ("Copy layer for paste", window.clip.copy),
                ("Cut layer", window.clip.cut),
                ("Paste layer", window.clip.paste),
                ("Cancel placement", window.clip.cancel),
            ],
            "Cut leaves the source in place until you save. The reference stays "
            "in this editor and leaves your system clipboard alone.",
        )
        self._topic(
            "Save and run",
            "Review before writing",
            "Draft edits stay in memory. Review changes opens a diff. Save writes "
            "the file. Run app opens a desktop window. File → Run web app starts a "
            "local server. Select its address to open a browser. Each asks for trust "
            "before running saved Python and its imports with your permissions.",
            [
                ("Review changes", window.review_action),
                ("Compare with disk", window.compare_action),
                ("Reload", window.reload_action),
                ("Run or stop app", window.runner.action),
            ],
            "If a file changes elsewhere, compare with disk before discarding your "
            "draft. Only run projects you trust. Code can write files, contact services "
            "or expose data. Stop app can interrupt writes.",
        )
        controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        controls.rejected.connect(self.reject)
        guide = _label(
            "Left or Right switches tabs. Tab then Page Down scrolls. Esc closes.",
            "tip",
        )
        layout.addWidget(guide)
        layout.addWidget(controls)
        self.tabs.tabBar().setFocus()

    def _topic(self, tab, title, intro, rows, note):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.StrongFocus)
        scroll.setAccessibleName(title)
        sheet = QWidget(objectName="topic")
        body = QVBoxLayout(sheet)
        body.setContentsMargins(16, 14, 16, 14)
        body.setSpacing(12)
        body.addWidget(_label(title, "title"))
        body.addWidget(_label(intro))
        commands = QGridLayout()
        commands.setColumnStretch(0, 1)
        for row, (description, binding) in enumerate(rows):
            commands.addWidget(_label(description), row, 0)
            commands.addWidget(_label(_shortcut(binding), "key"), row, 1, Qt.AlignRight)
        body.addLayout(commands)
        body.addWidget(_label(note, "tip"))
        body.addStretch()
        scroll.setWidget(sheet)
        self.tabs.addTab(scroll, tab)


def install_help(window):
    """Offer help even before there is a project or selection."""

    def show_help():
        dialog = KeyboardHelp(window)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.open()

    action = window.menuBar().addMenu("&Help").addAction("Keyboard shortcuts and guide")
    action.setShortcut("F1")
    action.triggered.connect(show_help)
    return action
