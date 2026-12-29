"""Open a field from an import-free overview of a small group of forms."""

from functools import partial

from PySide6.QtCore import QEvent, QPoint, QRect, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .canvas import _form


class _Caption(QLabel):
    """Keep long identifiers within the pane, with full text for assistive tools."""

    def setText(self, text):
        self.setAccessibleName(text)
        metrics = self.fontMetrics()
        width = self.contentsRect().width()
        super().setText(
            " ".join(
                metrics.elidedText(word, Qt.ElideMiddle, width)
                for word in text.split(" ")
            )
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(self.accessibleName())


def _label(text, name=""):
    label = (
        _Caption(objectName=name)
        if name in {"group", "origin"}
        else QLabel(objectName=name)
    )
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    if isinstance(label, _Caption):
        policy = label.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Ignored)
        label.setSizePolicy(policy)
    label.setText(text)
    return label


def _layout_reason(plan):
    reason = (plan.get("origins") or {}).get("layout_reason")
    return reason.strip() if isinstance(reason, str) else ""


def origins(plan):
    source = plan.get("origins") or {}
    layout = source.get("layout")
    order = " → ".join(source.get("order", []))
    details = []
    if reason := _layout_reason(plan):
        details.append(reason)
    if layout or not reason:
        details.append(f"Layout from {layout}" if layout else "Automatic layout")
    details.append(f"Order from {order}" if order else "Discovery order")
    return "    ·    ".join(details)


def form_key(entry):
    return entry["file"].replace("\\", "/") + ":" + entry["name"]


def organized(plan):
    """Follow the renderer's sections without changing the editable source order."""
    organization = (plan.get("origins") or {}).get("organization") or {}
    hidden = set(organization.get("hidden", ()))
    visible, excluded = [], []
    for entry in plan["entries"]:
        (excluded if form_key(entry) in hidden else visible).append(entry)
    titles = {}
    if sections := plan.get("sections"):
        labels = {
            name: section["label"] for section in sections for name in section["names"]
        }
        rank = {name: i for i, name in enumerate(labels)}
        visible.sort(key=lambda e: rank.get(e["name"], len(rank)))
        for entry in visible:
            if title := labels.get(entry["name"]):
                titles[entry["target"]] = title
    return visible, titles, excluded


class _Card(QFrame):
    """Keep the rendered form disabled. Only the editor handles take focus."""

    def __init__(self, entry, opened, error, select):
        super().__init__(objectName="formCard")
        self.target = entry["target"]
        name = entry["name"]
        source = f"{entry['file']} · {name}"
        self.setAccessibleName(source)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)
        row = QHBoxLayout()
        row.addWidget(_label(source, "origin"), 1)
        self.edit = QPushButton("Edit form")
        self.edit.setAutoDefault(True)
        self.edit.setAccessibleName("Edit form · " + source)
        self.edit.clicked.connect(partial(select, self.target, "@form"))
        row.addWidget(self.edit)
        layout.addLayout(row)
        self.handles = {}
        if error or any(
            opened.get(key) for key in ("source_only", "repair", "page", "readonly")
        ):
            self.edit.setText("Open")
            self.edit.setAccessibleName("Open · " + source)
            layout.addWidget(
                _label(
                    error
                    or "Open this item individually to review its source or settings."
                )
            )
            return

        from hug.rendering import form_widget

        form = _form(opened, opened.get("overrides", {}))
        self.view = form_widget(form, heading_level=2)
        layout.addWidget(self.view)
        layout.addStretch()
        self.view.findChild(QLabel, "status").hide()
        captions = {
            "@form": "Form title",
            "@button": "Submit button",
            "@result": "Result",
            **{field["name"]: field["label"] for field in form["fields"]},
        }
        for item in self.view.findChildren(QWidget):
            key = item.property("hugKey")
            if key not in captions:
                continue
            handle = QPushButton(self, objectName="editLayer")
            handle.setAutoDefault(True)
            handle.setAccessibleName(f"Edit {captions[key]} · {source}")
            handle.setCursor(Qt.PointingHandCursor)
            handle.clicked.connect(partial(select, self.target, key))
            if key == "@form":
                handle.setFocusPolicy(Qt.ClickFocus)
            self.handles[key] = handle
            item.installEventFilter(self)
        self.view.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Show, QEvent.Move, QEvent.Resize):
            if watched is self.view:
                for child in self.view.findChildren(QWidget):
                    self._place(child)
            else:
                self._place(watched)
        return super().eventFilter(watched, event)

    def _place(self, widget):
        handle = self.handles.get(widget.property("hugKey"))
        if handle:
            corner = widget.mapTo(self, QPoint())
            handle.setGeometry(QRect(corner, widget.size()).adjusted(-3, -3, 3, 3))


class _Navigation(QWidget):
    """Filter the static catalog. Opening a branch never opens a function."""

    def __init__(self, entries, preview, titles):
        super().__init__()
        self.preview = preview
        self.grouped = bool(titles)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("Search functions and files")
        self.search.setAccessibleName("Search project functions")
        self.search.setAccessibleDescription(
            "Search names, paths, signatures and documentation."
        )
        self.tree = QTreeWidget()
        self.tree.setAccessibleName("Folders, modules and functions")
        self.tree.setUniformRowHeights(True)
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumHeight(170)
        self.tree.setExpandsOnDoubleClick(False)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.search)
        column.addWidget(self.tree)
        self.items = {}
        self.branches = {}
        self.entries = {e["target"]: e for e in entries}
        self.terms = {}
        for target, entry in self.entries.items():
            path = entry["file"].replace("\\", "/")
            parent = self.tree
            parts = path.split("/")
            for i, part in enumerate(parts):
                branch = "/".join(parts[: i + 1])
                if branch not in self.branches:
                    self.branches[branch] = QTreeWidgetItem(parent, [part])
                parent = self.branches[branch]
            group = titles.get(target, "")
            if group:
                branch = (path, group)
                if branch not in self.branches:
                    self.branches[branch] = QTreeWidgetItem(parent, [group])
                parent = self.branches[branch]
            item = QTreeWidgetItem(parent, [entry["name"]])
            item.setData(0, Qt.UserRole, target)
            item.setData(0, Qt.AccessibleTextRole, f"{entry['name']} · {path}")
            self.items[target] = item
            self.terms[target] = " ".join(
                (path, group, entry["name"], entry["signature"], entry["doc"])
            ).casefold()
        self.tree.expandAll()
        for leaf in self.items.values():
            leaf.setExpanded(False)  # Left should reach the parent immediately.
        self.tree.currentItemChanged.connect(self.selected)
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.tree.setFocus)
        self.tree.installEventFilter(self)
        self.tree.itemDoubleClicked.connect(self.activate)

    def filter(self, text):
        query = text.casefold().split()
        matches = []
        with QSignalBlocker(self.tree):
            for target, item in self.items.items():
                match = all(word in self.terms[target] for word in query)
                item.setHidden(not match)
                if match:
                    matches.append(item)
            for branch in reversed(self.branches.values()):
                branch.setHidden(
                    all(branch.child(i).isHidden() for i in range(branch.childCount()))
                )
                if query and not branch.isHidden():
                    branch.setExpanded(True)
        current = self.tree.currentItem()
        if not matches:
            self.tree.setCurrentItem(None)
            self.preview(None)
        elif current not in matches:
            self.tree.setCurrentItem(matches[0])

    def selected(self, item, _old):
        self.preview(self.entries.get(item.data(0, Qt.UserRole)) if item else None)

    def activate(self, item):
        if item.childCount():
            item.setExpanded(not item.isExpanded())
        else:
            self.preview(self.entries[item.data(0, Qt.UserRole)], edit=True)

    def eventFilter(self, watched, event):
        if (
            self.grouped
            and event.type() == QEvent.KeyPress
            and event.modifiers() == Qt.NoModifier
            and event.key() in (Qt.Key_Home, Qt.Key_End)
        ):
            items = self.items.values()
            for item in items if event.key() == Qt.Key_Home else reversed(items):
                # Filtered items and descendants of collapsed branches have no row.
                if not self.tree.visualItemRect(item).isEmpty():
                    self.tree.setCurrentItem(item)
                    self.tree.scrollToItem(item)
                    return True
        if (
            event.type() == QEvent.KeyPress
            and event.key() in (Qt.Key_Return, Qt.Key_Enter)
            and (item := self.tree.currentItem())
        ):
            self.activate(item)
            return True
        return super().eventFilter(watched, event)


_BATCH = 4


class Overview(QScrollArea):
    selected = Signal(int, str, str)

    def __init__(self, window, plan):
        super().__init__()
        self.studio = window
        self.plan = plan
        self.scope = plan.get("scope", "project")
        visible, self.titles, hidden = organized(plan)
        self.forms = [e for e in visible if e["eligible"]]
        self.setAccessibleName("Form overview")
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.NoFocus)
        self.setWidgetResizable(True)
        self.setStyleSheet(_STYLE)
        body = QWidget(objectName="overview")
        outer = QVBoxLayout(body)
        outer.setContentsMargins(20, 16, 20, 20)
        outer.setSpacing(12)
        self.header = QHBoxLayout()
        self.header.addWidget(_label("Form overview", "title"), 1)
        actions = QHBoxLayout()
        for action in (window.choose_action, window.function_action, window.new_action):
            button = QToolButton()
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonTextOnly)
            actions.addWidget(button)
        self.header.addLayout(actions)
        outer.addLayout(self.header)
        outer.addWidget(
            _label(
                "Select a form or field to edit. Previews use sample data without running your code.",
                "intro",
            )
        )
        if plan.get("warning"):
            outer.addWidget(_label(plan["warning"], "origin"))
        options = [group for group in plan.get("scopes", ()) if group["count"]]
        if len(options) > 1:
            self.add_groups(outer, options)
        if options or _layout_reason(plan):
            group = "Project" if self.scope == "project" else self.scope
            if not _layout_reason(plan):
                group += " · " + plan["layout"].capitalize()
            self.origin = _label(f"{group}    ·    {origins(plan)}", "origin")
            outer.addWidget(self.origin)
        self.tools = QHBoxLayout()
        self.edit_buttons = []
        if hidden:
            module = hidden[0]["file"].replace("\\", "/")
            restore = (
                "Use Edit layout to restore hidden forms."
                if plan.get("editable") and self.scope == module
                else f"Select {module} and choose Edit layout to restore forms."
                if plan.get("editable")
                else "Open the project and edit the module layout to restore forms."
            )
            outer.addWidget(_label(f"{len(hidden)} hidden. {restore}", "origin"))
        if plan.get("editable") and sum(e["eligible"] for e in plan["entries"]) >= 2:
            self.settings = QPushButton(
                "Project layout" if self.scope == "project" else "Edit layout"
            )
            self.settings.setAutoDefault(True)
            self.settings.clicked.connect(lambda: self.configure(False))
            self.edit_buttons.append(self.settings)
            if history := plan.get("history"):
                self.history = QPushButton(history.capitalize() + " layout")
                self.history.setAutoDefault(True)
                self.history.clicked.connect(lambda: self.configure(True))
                self.edit_buttons.append(self.history)
            layout_tools = QHBoxLayout()
            for button in self.edit_buttons:
                layout_tools.addWidget(button)
            self.tools.addLayout(layout_tools)
            self.tools.addStretch()
        self.run_scope = plan.get("run_scope")
        if self.run_scope:
            run_tools = QHBoxLayout()
            self.desktop_run = QPushButton("Run desktop")
            self.web_run = QPushButton("Run browser")
            self.stop = QPushButton("Stop app")
            self.stop.clicked.connect(window.runner.action.trigger)
            for button, surface in (
                (self.desktop_run, "native"),
                (self.web_run, "web"),
            ):
                button.setAutoDefault(True)
                button.setAccessibleName(f"{button.text()} · {self.run_scope}")
                button.clicked.connect(
                    lambda checked=False, surface=surface: window.runner.choose(
                        surface, self
                    )
                )
                run_tools.addWidget(button)
            run_tools.addWidget(self.stop)
            self.tools.addLayout(run_tools)
        if self.run_scope or self.edit_buttons:
            outer.addLayout(self.tools)
        if len(options) > 1:
            self.groups.currentIndexChanged.connect(self.update_tools)
        self.columns = 0
        self.cards = []
        self.headings = {}
        self.serial = 0
        self.grid = QGridLayout()
        self.grid.setSpacing(16)
        self.notice = _label("", "origin")
        self.nav = None
        self.panes = QHBoxLayout()
        if plan["layout"] == "sidebar":
            self.nav = _Navigation(visible, self.preview, self.titles)
            self.panes.addWidget(self.nav, 1)
            self.reveal = QTimer(self, singleShot=True)
            self.reveal.timeout.connect(self.reveal_row)
            self.nav.tree.currentItemChanged.connect(lambda: self.reveal.start(0))
            self.nav.tree.installEventFilter(self)
            QShortcut(
                QKeySequence.StandardKey.Find,
                self,
                self.nav.search.setFocus,
                context=Qt.WidgetWithChildrenShortcut,
            )
        elif len(self.forms) > _BATCH:
            pages = QHBoxLayout()
            self.previous = QPushButton("Previous forms")
            self.next = QPushButton("Next forms")
            self.previous.clicked.connect(lambda: self.batch(self.start - _BATCH))
            self.next.clicked.connect(lambda: self.batch(self.start + _BATCH))
            pages.addWidget(self.previous)
            pages.addWidget(self.next)
            pages.addStretch()
            outer.addLayout(pages)
        content = QVBoxLayout()
        content.addWidget(self.notice)
        content.addLayout(self.grid)
        content.addStretch()
        self.panes.addLayout(content, 2)
        outer.addLayout(self.panes)
        if not self.nav:
            excluded = len(visible) - len(self.forms)
            if excluded:
                outer.addWidget(
                    _label(
                        f"Other project items ({excluded}) are available through Open.",
                        "intro",
                    )
                )
            outer.addStretch()
        self.setWidget(body)

    def eventFilter(self, watched, event):
        if (
            event.type() in (QEvent.FocusIn, QEvent.Resize)
            and self.nav
            and watched is self.nav.tree
        ):
            self.reveal.start(0)
        return super().eventFilter(watched, event)

    def reveal_row(self):
        # The tree scrolls its own viewport. Reveal the row in the outer sheet too.
        tree = self.nav.tree
        if tree.hasFocus() and (item := tree.currentItem()):
            row = tree.visualItemRect(item)
            center = tree.viewport().mapTo(self.widget(), row.center())
            self.ensureVisible(center.x(), center.y(), 0, row.height() // 2 + 6)

    def update_tools(self):
        runner = self.studio.runner
        current = not hasattr(self, "groups") or self.groups.currentData() == self.scope
        enabled = current and not runner.process and not runner.busy
        for button in self.edit_buttons:
            button.setEnabled(enabled)
        if self.run_scope:
            self.desktop_run.setEnabled(enabled)
            self.web_run.setEnabled(enabled)
            self.stop.setVisible(bool(runner.process))
            self.stop.setEnabled(not runner.busy)
        if hasattr(self, "browse"):
            self.browse.setEnabled(
                not current and not runner.process and not runner.busy
            )
        if hasattr(self, "home"):
            self.home.setEnabled(self.studio.overview_action.isEnabled())

    def matches(self, data, surface):
        names = data.get("functions")
        sections = self.plan.get("sections")
        return (
            self.studio.stack.currentWidget() is self
            and data.get("file") == self.run_scope
            and data.get("kind") == surface
            and data.get("route") in (None, "/")
            and isinstance(names, list)
            and all(isinstance(name, str) for name in names)
            and sorted(names) == sorted(entry["name"] for entry in self.forms)
            and (
                sections is None
                or sorted(names)
                == sorted(name for section in sections for name in section["names"])
            )
        )

    def add_groups(self, outer, options):
        row = QHBoxLayout()
        self.groups = QComboBox()
        self.groups.setAccessibleName("Browse project, packages and modules")
        self.groups.setAccessibleDescription(
            "Choose a project, package or module, then press View."
        )
        self.groups.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.groups.setMinimumContentsLength(12)
        for item in sorted(options, key=lambda o: o["kind"] != "project"):
            name = item["scope"]
            title = "Project" if name == "project" else f"{name} · {item['kind']}"
            self.groups.addItem(f"{title} ({item['count']})", name)
        self.groups.setCurrentIndex(self.groups.findData(self.scope))
        row.addWidget(self.groups, 1)
        self.browse = QPushButton("View")
        self.browse.setAccessibleName("View selected group")
        self.browse.setAutoDefault(True)
        self.browse.setEnabled(False)
        self.browse.clicked.connect(
            lambda: self.studio.refresh_overview(self.groups.currentData())
        )
        row.addWidget(self.browse)
        self.scope_row = QHBoxLayout()
        self.scope_row.addLayout(row, 1)
        if self.scope != "project":
            self.home = QPushButton("Back to project")
            self.home.setAutoDefault(True)
            self.home.clicked.connect(self.studio.overview_action.trigger)
            self.scope_row.addWidget(self.home)
        outer.addLayout(self.scope_row)

    def configure(self, history):
        from .overview_settings import Settings

        d = Settings(self.studio, self.plan, history)
        d.accepted.connect(partial(self.studio.refresh_overview, self.scope))
        d.finished.connect(d.deleteLater)
        d.open()

    def focus_target(self, target, key):
        if not self.forms:
            self.notice.setText("No visible forms. Review the module layout.")
            return
        index = next((i for i, e in enumerate(self.forms) if e["target"] == target), 0)
        if self.nav:
            self.nav.tree.setCurrentItem(self.nav.items[self.forms[index]["target"]])
            self.nav.search.setFocus()
        else:
            self.batch(index // _BATCH * _BATCH, target, key)

    def batch(self, start, target=None, key=None):
        self.start = start
        entries = self.forms[start : start + _BATCH]
        if len(self.forms) > _BATCH:
            self.previous.setEnabled(start > 0)
            self.next.setEnabled(start + _BATCH < len(self.forms))
            self.notice.setText(
                f"Forms {start + 1}–{start + len(entries)} of {len(self.forms)}"
            )
        else:
            self.notice.hide()
        self.render(entries, (target, key))

    def preview(self, entry, *, edit=False):
        if not entry:
            self.notice.setText(
                "Choose a function."
                if self.nav.tree.currentItem()
                else "No matches. Try a different name or path."
            )
            self.render([])
            return
        if edit:
            if self.cards and self.cards[0].target == entry["target"]:
                self.cards[0].edit.click()
            else:
                # Keyboard activation may arrive before this row’s preview.
                self.selected.emit(entry["target"], "@form", "")
            return
        parts = entry["file"].replace("\\", "/").split("/")
        if title := self.titles.get(entry["target"]):
            parts.append(title)
        self.notice.setText(" › ".join([*parts, entry["name"]]))
        self.render([entry])

    def render(self, entries, focus=None):
        self.serial += 1
        serial = self.serial
        for card in (*self.cards, *self.headings.values()):
            self.grid.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards.clear()
        self.headings.clear()
        self.columns = 0
        docs = {}

        def opened(target, doc, error):
            if self.studio.stack.currentWidget() is not self or serial != self.serial:
                return
            docs[target] = (doc, error)
            if len(docs) != len(entries):
                return
            previous = None
            for entry in entries:
                doc, error = docs[entry["target"]]
                revision = doc["revision"] if doc else ""

                def select(target, key, *, revision=revision):
                    self.selected.emit(target, key, revision)

                group = self.titles.get(entry["target"])
                if group and not self.nav and group != previous:
                    self.headings[entry["target"]] = _label(group, "group")
                previous = group
                self.cards.append(_Card(entry, doc, error, select))
            self.columns = 0
            self._arrange()
            for card in (*self.cards, *self.headings.values()):
                card.show()
            self.widget().layout().activate()
            if focus:
                target, key = focus
                card = next(
                    (c for c in self.cards if c.target == target), self.cards[0]
                )
                button = (
                    card.handles.get(key, card.edit) if key != "@form" else card.edit
                )
                button.setFocus()
                self.ensureWidgetVisible(button)

        for entry in entries:
            target = entry["target"]
            if entry["eligible"]:
                self.studio.request("open", {"target": target}, partial(opened, target))
            else:
                opened(target, None, entry["reason"] or "Open individually to review.")

    def _arrange(self):
        width = self.viewport().width()
        margin = 20 if width >= 420 else 8
        self.widget().layout().setContentsMargins(margin, 16, margin, 20)
        if hasattr(self, "scope_row"):
            self.scope_row.setDirection(
                QBoxLayout.LeftToRight if width >= 430 else QBoxLayout.TopToBottom
            )
        self.header.setDirection(
            QBoxLayout.LeftToRight if width >= 570 else QBoxLayout.TopToBottom
        )
        self.tools.setDirection(
            QBoxLayout.LeftToRight if width >= 600 else QBoxLayout.TopToBottom
        )
        self.panes.setDirection(
            QBoxLayout.LeftToRight if width >= 780 else QBoxLayout.TopToBottom
        )
        minimum = max([380, *(c.minimumSizeHint().width() for c in self.cards)])
        columns = (
            2 if self.plan["layout"] == "grid" and width >= minimum * 2 + 56 else 1
        )
        if columns != self.columns:
            self.columns = columns
            row = column = 0
            for card in self.cards:
                if heading := self.headings.get(card.target):
                    if column:
                        row += 1
                        column = 0
                    self.grid.addWidget(heading, row, 0, 1, columns)
                    row += 1
                self.grid.addWidget(card, row, column)
                column = (column + 1) % columns
                if not column:
                    row += 1
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, columns - 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange()


_STYLE = """
QWidget#overview {background:#f2f7fc}
QLabel#title {color:#143856; font-size:25px; font-weight:650}
QLabel#group {color:#143856; font-size:18px; font-weight:650}
QLabel#intro, QLabel#origin {color:#385772; font-size:14px}
QLabel#origin {font-weight:600}
QFrame#formCard {background:white; border:1px solid #bdd1e5; border-radius:10px; color:#17324b}
QFrame#formCard QLabel {color:#17324b}
QFrame#formCard QCheckBox:disabled, QFrame#formCard QLineEdit:disabled,
QFrame#formCard QComboBox:disabled, QFrame#formCard QPlainTextEdit:disabled {color:#435d75}
QFrame#formCard QPushButton:disabled {background:#e4eef9; color:#295375;
    border:1px solid #b3cbe2; border-radius:5px; padding:5px}
QWidget#overview QPushButton:enabled {
    background:#245c90; color:white; border:2px solid transparent;
    border-radius:6px; padding:6px 12px; font-weight:600
}
QWidget#overview QPushButton:enabled:hover, QWidget#overview QPushButton:enabled:focus {
    background:#173f67; border-color:#092b4c; text-decoration:underline
}
QWidget#overview QPushButton#editLayer:enabled {background:transparent; border:2px solid transparent; padding:0}
QWidget#overview QPushButton#editLayer:enabled:hover,
QWidget#overview QPushButton#editLayer:enabled:focus {background:rgba(43,104,161,0.09); border-color:#245c90}
"""
