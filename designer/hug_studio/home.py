"""First actions and frequently used commands for the native editor."""

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


def studio_icon():
    return QIcon(str(Path(__file__).with_name("icon.png")))


def wordmark(window):
    window.setWindowIcon(studio_icon())
    brand = QWidget()
    brand.setToolTip("embrace simplicity.")
    layout = QHBoxLayout(brand)
    layout.setContentsMargins(8, 0, 0, 0)
    layout.setSpacing(0)
    logo = QLabel()
    icon = QIcon(str(Path(__file__).with_name("logo.png")))
    logo.setPixmap(icon.pixmap(QSize(32, 32), window.devicePixelRatioF()))
    layout.addWidget(logo)
    text = QLabel("<b>hug</b> studio")
    text.setObjectName("wordmark")
    layout.addWidget(text)
    return brand


class Commands(QToolBar):
    """Keep review and run in view. Preserve File and Edit shortcuts."""

    def __init__(self, window):
        super().__init__("Design", window)
        self.setMovable(False)
        self.buttons = []
        self.brand = wordmark(window)
        self.addWidget(self.brand)
        self.more = QToolButton()
        self.more.setText("More")
        self.more.setAccessibleName("More design commands")
        self.more.setMenu(QMenu(self.more))
        self.more.setPopupMode(QToolButton.InstantPopup)
        self.overflow = self.addWidget(self.more)
        self.overflow.setVisible(False)

    def bind(self, *actions, first=False):
        for action in actions:
            button = QToolButton()
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonTextOnly)
            if action.text() == "Run app":
                button.setObjectName("run")
            index = 0 if first else len(self.buttons)
            before = self.buttons[0][1] if first else self.overflow
            wrapper = self.insertWidget(before, button)
            self.buttons.insert(index, (button, wrapper))

    def unbind(self, action):
        for item in self.buttons:
            button, wrapper = item
            if button.defaultAction() is action:
                self.buttons.remove(item)
                self.removeAction(wrapper)
                wrapper.deleteLater()
                self.arrange()
                break

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def arrange(self):
        if not self.buttons:
            return
        widths = [button.sizeHint().width() + 8 for button, _ in self.buttons]
        space = self.width() - self.brand.sizeHint().width() - 36
        if sum(widths) > space:
            space -= self.more.sizeHint().width() + 10
        hidden = []
        for (button, wrapper), width in zip(self.buttons, widths, strict=True):
            space -= width
            wrapper.setVisible(space >= 0)
            if space < 0:
                hidden.append(button.defaultAction())
        menu = self.more.menu()
        if menu.actions() != hidden:
            menu.clear()
            menu.addActions(hidden)
        self.overflow.setVisible(bool(hidden))


class Welcome(QScrollArea):
    """Offer real project operations before a target has been selected."""

    def __init__(self, window):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setAccessibleName("Get started")
        self.setStyleSheet("""
            QWidget#home { background: #f2f7fc }
            QLabel { color:#385772; font-size:14px }
            QLabel#title { color:#143856; font-size:30px; font-weight:650 }
            QLabel#section { color:#245c90; font-weight:600 }
            QFrame#choices { background:white; border:1px solid #c7d9ea; border-radius:12px }
            QPushButton { background:#e9f3fe; color:#164d80; border:2px solid transparent;
                          border-radius:6px; padding:9px 14px; font-size:14px; font-weight:600 }
            QPushButton#first { background:#245c90; color:white }
            QPushButton:hover, QPushButton#first:hover { background:#173f67; color:white }
            QPushButton:focus {border-color:#134471}
            QPushButton#first:focus {border-color:#092b4c; background:#174d7d; text-decoration:underline}
            QPushButton:disabled {color:#59758e;background:#eef4fa}
        """)
        home = QWidget()
        home.setObjectName("home")
        self.setWidget(home)
        outer = QVBoxLayout(home)
        outer.setContentsMargins(20, 28, 20, 28)
        outer.addStretch()
        body = QWidget()
        body.setMaximumWidth(720)
        body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        center = QHBoxLayout()
        center.addStretch()
        center.addWidget(body, 100)
        center.addStretch()
        outer.addLayout(center)
        layout = QVBoxLayout(body)
        layout.setSpacing(16)
        self.title = QLabel("Opening project…")
        self.title.setObjectName("title")
        self.title.setWordWrap(True)
        layout.addWidget(self.title)
        self.detail = QLabel()
        self.detail.setTextFormat(Qt.PlainText)
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        choices = QFrame()
        choices.setObjectName("choices")
        rows = QVBoxLayout(choices)
        rows.setContentsMargins(22, 12, 22, 12)
        layout.addWidget(choices)
        self.buttons = []
        for action, description in (
            (
                window.function_action,
                "Choose inputs and preview the form. Write the function body in your Python editor.",
            ),
            (
                window.new_action,
                "Create a page with a heading, text and a route. Add forms and tables from your project.",
            ),
            (
                window.choose_action,
                "Find a public function or page. Use Refresh to pick up files you added in your editor.",
            ),
        ):
            if self.buttons:
                line = QFrame()
                line.setFixedHeight(1)
                line.setStyleSheet("background:#dce8f3")
                rows.addWidget(line)
            row = QHBoxLayout()
            row.setContentsMargins(0, 12, 0, 12)
            row.setSpacing(20)
            button = QPushButton(action.text())
            button.setMinimumWidth(146)
            button.setAccessibleDescription(description)
            button.clicked.connect(action.trigger)
            button.setEnabled(action.isEnabled())
            action.enabledChanged.connect(button.setEnabled)
            self.buttons.append(button)
            row.addWidget(button)
            note = QLabel(description)
            note.setWordWrap(True)
            row.addWidget(note, 1)
            rows.addLayout(row)
        self.buttons[0].setObjectName("first")
        footer = QLabel(
            "Previewing does not run Python. Review the exact file changes before saving."
        )
        footer.setWordWrap(True)
        footer.setObjectName("section")
        layout.addWidget(footer)
        outer.addStretch()

    def ready(self, has_targets):
        self.title.setText(
            "Choose what to work on" if has_targets else "Start your first app"
        )
        self.detail.setText(
            "Open an existing project item or create something new."
            if has_targets
            else "This folder has no public functions or pages yet."
        )
        self.buttons[2 if has_targets else 0].setFocus()
